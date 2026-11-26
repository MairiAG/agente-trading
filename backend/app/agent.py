"""Ciclo del agente: observar -> modelo -> LLM -> riesgo -> Paper -> registrar. Idempotente por vela."""
import threading
import time
from .config import Settings, RiskConfig
from .db import DB
from .errors import AgentError, OrderRejected, DataError, LLMInvalidResponse
from .features import latest_features, FEATURE_NAMES
from .llm import LLMClient
from .mexc import check_freshness
from .model import Predictor
from .paper import PaperBroker
from . import risk

MODES = ("llm", "model_only")
MAX_INVALID_LLM = 3        # fallos de formato consecutivos antes de pausar


# ---- herramientas de SOLO LECTURA entregadas al LLM (permisos definidos) ----
def tool_get_portfolio(broker, price): return {"cash": broker.cash, "qty": broker.qty, "equity": broker.equity(price), "has_position": broker.qty > 0}
def tool_get_indicators(x): return {"dist_sma20": float(x[-2]), "vol20": float(x[-1]), "last_returns": [float(v) for v in x[-7:-2]]}
def tool_get_risk_limits(rc: RiskConfig): return {"max_exposure_pct": rc.max_exposure_pct, "max_daily_loss_pct": rc.max_daily_loss_pct, "short_selling": False, "leverage": False}


class Agent:
    def __init__(self, st: Settings, db: DB, source, predictor: Predictor, llm: LLMClient | None = None, mode="llm", auto_status=None):
        assert mode in MODES
        self.st, self.db, self.source, self.pred, self.llm, self.mode = st, db, source, predictor, llm, mode
        self.lock = threading.RLock()
        self.rc = RiskConfig(**(db.get("risk_config") or st.risk.__dict__))
        s = db.get(self._key(st.symbol, mode))
        if s is None:
            s = {"cash": st.initial_capital, "qty": 0.0, "cost_basis": 0.0, "status": auto_status or "STOPPED",
                 "prev_equity": st.initial_capital, "last_candle": None, "closed_trades": 0, "wins": 0}
        self.s = s
        self._save()

    # ---------- infraestructura ----------
    def _broker(self):
        return PaperBroker(self.s["cash"], self.s["qty"], self.s["cost_basis"], self.rc.fee_rate, self.rc.step_size, self.rc.min_notional, self.rc.slippage_bps)

    @staticmethod
    def _key(symbol, mode): return f"state:{symbol}:{mode}"

    def _save(self): self.db.put(self._key(self.st.symbol, self.mode), self.s)

    def _ev(self, stage, error, cause="", action="", result=""):
        self.db.event(stage, error, cause, action, result, symbol=self.st.symbol)

    def _fail(self, stage, e: Exception, action="pausar nuevas decisiones"):
        self.s["status"] = "PAUSED_ERROR"; self._save()
        self._ev(stage, type(e).__name__, str(e), action, "estado=PAUSED_ERROR")
        return {"ok": False, "status": "PAUSED_ERROR", "error": str(e), "stage": stage}

    # ---------- controles humanos ----------
    def start(self):
        with self.lock:
            self.s["status"] = "RUNNING"; self._save(); self._ev("control", "-", "", "start", "RUNNING")
    def pause(self):
        with self.lock:
            self.s["status"] = "PAUSED"; self._save(); self._ev("control", "-", "", "pause", "PAUSED")
    def stop(self):
        """Detener = bloquear nuevas órdenes. NO liquida; la posición se conserva y se muestra."""
        with self.lock:
            self.s["status"] = "STOPPED"; self._save(); self._ev("control", "-", "", "stop (sin liquidar)", f"qty={self.s['qty']}")
    def liquidate(self):
        """Acción explícita y separada: cierra la posición Paper al precio de apertura vigente."""
        with self.lock:
            b = self._broker()
            if b.qty <= 0:
                return {"ok": True, "msg": "No hay posición"}
            closed, forming = self.source.get()
            px = forming["open"] if forming else closed[-1]["close"]
            o = b.sell_all(px)
            self._apply_fill(b, o)
            self.db.x("INSERT INTO orders(symbol,candle_time,ts,side,qty,price,fee,status,reason) VALUES(?,?,?,?,?,?,?,?,?)",
                      (self.st.symbol, closed[-1]["open_time"], time.time(), "SELL", o["qty"], o["price"], o["fee"], "FILLED", "liquidación manual"))
            self._save(); self._ev("control", "-", "", "liquidate", f"vendidas {o['qty']}")
            return {"ok": True, "order": o}
    def set_risk(self, new: dict):
        with self.lock:
            rc = RiskConfig(**{**self.rc.__dict__, **{k: float(v) for k, v in new.items() if k in self.rc.__dict__}})
            if not (0 < rc.max_exposure_pct <= 1 and 0 < rc.max_daily_loss_pct < 1):
                raise ValueError("max_exposure_pct debe estar en (0,1] y max_daily_loss_pct en (0,1)")
            self.rc = rc; self.db.put("risk_config", rc.__dict__); self._ev("control", "-", "", "set_risk", str(rc.__dict__))

    def _apply_fill(self, b: PaperBroker, o):
        if o["side"] == "SELL":
            self.s["closed_trades"] += 1
            self.s["wins"] += 1 if o["qty"] * o["price"] - o["fee"] > self.s["cost_basis"] * o["qty"] else 0
        self.s.update(cash=b.cash, qty=b.qty, cost_basis=b.cost_basis)

    # ---------- ciclo ----------
    def run_cycle(self):
        with self.lock:
            if self.s["status"] != "RUNNING":
                return {"ok": True, "skipped": True, "status": self.s["status"]}
            t0 = time.time()
            try:
                closed, forming = self.source.get()                           # 1. velas cerradas
                if not closed:
                    raise DataError("Sin velas cerradas disponibles.")
                last = closed[-1]
                check_freshness(last, self.source.now_ms(), self.rc.max_data_age_hours, self.st.interval)
                if self.db.q("SELECT 1 FROM decisions WHERE symbol=? AND candle_time=? AND mode=?", (self.st.symbol, last["open_time"], self.mode)):
                    self._ev("ciclo", "evento duplicado", f"vela {last['open_time']} ya procesada", "ignorar", "sin operación")
                    return {"ok": True, "duplicate": True, "candle_time": last["open_time"]}
                if forming is None:
                    raise DataError("No hay vela de ejecución (apertura de t+1) disponible todavía.")
                x = latest_features([c["close"] for c in closed])             # 2. variables + pronóstico
                forecast = self.pred.predict(x)
                b = self._broker()
                equity_mark = b.equity(last["close"])
                has_pos = b.qty > 0
                sma_ok = x[-2] > 0                                            # cierre > SMA20
                llm_action = llm_reason = None
                llm_invalid = False
                if self.mode == "llm":                                        # 3-4. LLM + JSON validado
                    ctx = {"symbol": self.st.symbol, "candle_time": last["open_time"], "close": last["close"],
                           "forecast_next_return": forecast, "delta": self.pred.delta,
                           "portfolio": tool_get_portfolio(b, last["close"]), "indicators": tool_get_indicators(x),
                           "risk_limits": tool_get_risk_limits(self.rc)}
                    try:
                        p = self.llm.propose(ctx, self.st.symbol, last["open_time"])
                        self.s["llm_fails"] = 0
                        proposed, llm_action, llm_reason = p.action, p.action, p.justification
                    except LLMInvalidResponse as e:                           # propuesta mal formada: se rechaza, no se opera
                        self.s["llm_fails"] = self.s.get("llm_fails", 0) + 1
                        self._ev("llm", "respuesta inválida", str(e)[:300], "rechazar propuesta; sin operación", f"fallos consecutivos={self.s['llm_fails']}")
                        if self.s["llm_fails"] >= MAX_INVALID_LLM:
                            raise                                              # demasiados fallos: pausa
                        proposed, llm_action, llm_reason = ("HOLD_POSITION" if has_pos else "STAY_CASH"), "INVALID", "[rechazada] " + str(e)[:200]
                        llm_invalid = True
                else:                                                         # referencia: regla del protocolo
                    want = forecast > self.pred.delta and sma_ok
                    proposed = ("HOLD_POSITION" if has_pos else "BUY") if want else ("SELL" if has_pos else "STAY_CASH")
                    llm_reason = f"regla: forecast {forecast:.5f} {'>' if forecast > self.pred.delta else '<='} delta {self.pred.delta} y cierre {'>' if sma_ok else '<='} SMA20"
                pos_val = b.qty * last["close"]
                v = risk.check(proposed, has_position=has_pos, equity=equity_mark, day_start_equity=self.s["prev_equity"],  # 5. riesgo
                               status=self.s["status"], rc=self.rc, position_value=pos_val)
                order, order_status, reason = None, "NONE", ("propuesta LLM inválida; sin operación" if llm_invalid else v.reason)
                if v.allowed and v.action in ("BUY", "SELL"):                  # 6. ejecución Paper (apertura t+1)
                    try:
                        order = b.buy(forming["open"], self.rc.max_exposure_pct) if v.action == "BUY" else b.sell_all(forming["open"])
                        order_status = "FILLED"
                    except OrderRejected as e:
                        order_status, reason, order = "REJECTED", str(e), None
                        self._ev("paper", "OrderRejected", str(e), "no operar", "rechazo registrado")
                lat = (time.time() - t0) * 1000
                with self.db.tx() as d:                                       # persistencia atómica
                    for c in closed[-5:] + [forming]:
                        d.conn.execute("INSERT OR IGNORE INTO candles VALUES(?,?,?,?,?,?,?)", (self.st.symbol, c["open_time"], c["open"], c["high"], c["low"], c["close"], c["volume"]))
                    d.conn.execute("INSERT INTO equity VALUES(?,?,?,?,?,?)", (self.st.symbol, last["open_time"], self.s["cash"], self.s["qty"], last["close"], equity_mark))
                    d.conn.execute("INSERT INTO decisions(symbol,candle_time,ts,mode,forecast,features,llm_action,llm_reason,final_action,risk_verdict,latency_ms,model_version) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                              (self.st.symbol, last["open_time"], time.time(), self.mode, forecast, str(dict(zip(FEATURE_NAMES[-2:], map(float, x[-2:])))),
                               llm_action, llm_reason, v.action if order_status != "REJECTED" else proposed, reason, lat, self.pred.version))
                    if order or order_status == "REJECTED":
                        d.conn.execute("INSERT INTO orders(symbol,candle_time,ts,side,qty,price,fee,status,reason) VALUES(?,?,?,?,?,?,?,?,?)",
                                  (self.st.symbol, last["open_time"], time.time(), v.action, order["qty"] if order else 0, order["price"] if order else forming["open"], order["fee"] if order else 0, order_status, reason))
                    if order: self._apply_fill(b, order)
                    self.s["prev_equity"] = equity_mark
                    self.s["last_candle"] = last["open_time"]
                    if v.limit_hit: self.s["status"] = "LIMIT_HIT"
                    d.conn.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (self._key(self.st.symbol, self.mode), __import__('json').dumps(self.s)))
                if v.limit_hit: self._ev("riesgo", "límite alcanzado", v.reason, "bloquear nuevas órdenes", "LIMIT_HIT")
                return {"ok": True, "candle_time": last["open_time"], "forecast": forecast, "proposed": proposed,
                        "final": v.action, "risk": reason, "order": order, "order_status": order_status, "latency_ms": lat}
            except AgentError as e:
                return self._fail("ciclo", e)
            except ValueError as e:                                           # features/ventanas inválidas
                return self._fail("features", DataError(str(e)))

    def snapshot(self):
        rows = self.db.q("SELECT * FROM decisions WHERE mode=? AND symbol=? ORDER BY candle_time DESC LIMIT 1", (self.mode, self.st.symbol))
        px = (self.db.q("SELECT close FROM candles WHERE symbol=? ORDER BY open_time DESC LIMIT 1", (self.st.symbol,)) or [{"close": None}])[0]["close"]
        eq = self.s["cash"] + self.s["qty"] * px if px else self.s["cash"]
        return {"mode": self.mode, "status": self.s["status"], "symbol": self.st.symbol, "cash": self.s["cash"], "qty": self.s["qty"],
                "equity": eq, "last_candle": self.s["last_candle"], "last_decision": rows[0] if rows else None,
                "model_version": self.pred.version, "dev_model": self.pred.dev_only, "risk": self.rc.__dict__,
                "source": getattr(self.source, "kind", "live"), "closed_trades": self.s["closed_trades"], "wins": self.s["wins"], "llm_model": self.llm.model if self.llm else None}
