"""API privada (FastAPI). Todas las rutas /api exigen X-API-Key. Falla cerrado si no hay clave. Multi-activo: ?symbol=."""
import asyncio
import csv
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from .agent import Agent
from .assets import build_live_agents
from .config import load_settings
from .db import DB
from .llm import LLMClient


def make_auth(expected: str):
    def auth(x_api_key: str | None = Header(default=None)):
        if not x_api_key or not hmac.compare_digest(x_api_key.encode(), expected.encode()):
            raise HTTPException(401, "API key ausente o incorrecta")
    return auth


def _norm(a: Agent | dict | None):
    if a is None or isinstance(a, dict):
        return a
    return {a.st.symbol: a}


def create_app(agent: Agent | dict | None = None, api_key: str | None = None, start_loop: bool = True) -> FastAPI:
    agents: dict[str, Agent] | None = _norm(agent)
    if agents is None:
        st = load_settings()
        os.makedirs(os.path.dirname(st.db_path) or ".", exist_ok=True)
        llm = LLMClient(st.ollama_url, st.ollama_gateway_key, st.ollama_model, st.llm_timeout_s)
        agents = build_live_agents(st, DB(st.db_path), list(st.symbols), llm, set(st.llm_symbols) or None)
        api_key = st.api_key
    assert api_key and len(api_key) >= 16
    first = next(iter(agents))
    db = agents[first].db
    poll = agents[first].st.poll_seconds

    def ag(symbol: str | None) -> Agent:
        s = (symbol or first).upper()
        if s not in agents:
            raise HTTPException(404, f"Símbolo no configurado: {s}. Disponibles: {', '.join(agents)}")
        return agents[s]

    @asynccontextmanager
    async def lifespan(app):
        task = None
        if start_loop:
            async def loop():
                while True:
                    for a in agents.values():
                        await asyncio.to_thread(a.run_cycle)
                    await asyncio.sleep(poll)
            task = asyncio.create_task(loop())
        yield
        if task: task.cancel()

    app = FastAPI(title="Agente Trading Paper", version="2.0", lifespan=lifespan,
                  description="Backend del agente (multi-activo). Solo simulación Paper: no existe ruta de órdenes reales.")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["GET", "POST", "PUT"], allow_headers=["X-API-Key", "Content-Type"])
    auth = Depends(make_auth(api_key))

    @app.get("/health")
    def health(): return {"ok": True}

    @app.get("/api/assets", dependencies=[auth])
    def assets():
        """Resumen de todos los activos: una fila por cartera."""
        out = []
        for sym, a in agents.items():
            s = a.snapshot()
            eq = db.q("SELECT equity FROM equity WHERE symbol=? ORDER BY candle_time", (sym,))
            e0 = eq[0]["equity"] if eq else a.st.initial_capital
            out.append({"symbol": sym, "status": s["status"], "equity": s["equity"], "ret": s["equity"] / e0 - 1, "qty": s["qty"], "mode": s["mode"],
                        "closed_trades": s["closed_trades"], "wins": s["wins"], "last_candle": s["last_candle"], "model_version": s["model_version"],
                        "last_action": (s["last_decision"] or {}).get("final_action"), "forecast": (s["last_decision"] or {}).get("forecast"),
                        "risk_verdict": (s["last_decision"] or {}).get("risk_verdict")})
        return out

    @app.get("/api/status", dependencies=[auth])
    def status(symbol: str | None = None): return ag(symbol).snapshot()

    @app.get("/api/decisions", dependencies=[auth])
    def decisions(symbol: str | None = None, limit: int = 50):
        return db.q("SELECT * FROM decisions WHERE symbol=? ORDER BY candle_time DESC LIMIT ?", (ag(symbol).st.symbol, min(limit, 500)))

    @app.get("/api/orders", dependencies=[auth])
    def orders(symbol: str | None = None, limit: int = 50):
        return db.q("SELECT * FROM orders WHERE symbol=? ORDER BY id DESC LIMIT ?", (ag(symbol).st.symbol, min(limit, 500)))

    @app.get("/api/equity", dependencies=[auth])
    def equity(symbol: str | None = None):
        return db.q("SELECT * FROM equity WHERE symbol=? ORDER BY candle_time", (ag(symbol).st.symbol,))

    @app.get("/api/candles", dependencies=[auth])
    def candles(symbol: str | None = None, limit: int = 400):
        rows = db.q("SELECT open_time, open, high, low, close FROM candles WHERE symbol=? ORDER BY open_time DESC LIMIT ?", (ag(symbol).st.symbol, min(limit, 2000)))
        return rows[::-1]

    @app.get("/api/events", dependencies=[auth])
    def events(symbol: str | None = None, limit: int = 100):
        if symbol:
            return db.q("SELECT * FROM events WHERE symbol=? OR symbol IS NULL ORDER BY id DESC LIMIT ?", (ag(symbol).st.symbol, min(limit, 500)))
        return db.q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (min(limit, 500),))

    # ---- evidencia de entrenamiento / evaluación ----
    root = Path(os.getenv("PROJECT_ROOT", Path(__file__).resolve().parents[2]))
    problems: list[str] = []

    def read_text(rel):
        f = root / rel
        if not f.exists():
            return None
        raw = f.read_bytes()
        for enc in ("utf-8-sig", "cp1252"):          # los CSV generados en Windows suelen venir en cp1252
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        problems.append(f"{rel}: codificación no reconocida")
        return None

    def rd_csv(rel):
        t = read_text(rel)
        return list(csv.DictReader(t.splitlines())) if t is not None else None

    def rd_json(rel):
        t = read_text(rel)
        if t is None:
            return None
        try:
            return json.loads(t)
        except ValueError as e:
            problems.append(f"{rel}: JSON inválido ({e})")
            return None

    def out_dir(sym):          # training/out/<SYMBOL>/ ; el BTCUSDT original quedó en training/out/
        return f"training/out/{sym}" if (root / f"training/out/{sym}/experimentos.csv").exists() else "training/out"

    def model_meta(sym):
        base = os.getenv("MODEL_DIR", "backend/model").replace("\\", "/")
        return rd_json(f"{base}/{sym}/model_meta.json") or rd_json(f"{base}/model_meta.json") or rd_json(f"backend/model/{sym}/model_meta.json") or rd_json("backend/model/model_meta.json")

    @app.get("/api/results", dependencies=[auth])
    def results(symbol: str | None = None):
        sym = ag(symbol).st.symbol
        problems.clear()
        od = out_dir(sym)
        smi = read_text(f"{od}/nvidia_smi.txt") or read_text("training/out/nvidia_smi.txt")
        ev = rd_csv(f"docs/evaluacion_{sym}.csv") or rd_csv("docs/evaluacion.csv")
        return {"symbol": sym, "experiments": rd_csv(f"{od}/experimentos.csv"), "delta": rd_json(f"{od}/delta_VA.json"), "timing": rd_json(f"{od}/tiempos.json"),
                "smi": smi[:3000] if smi else None, "evaluation": ev, "model_meta": model_meta(sym), "problems": list(problems)}

    @app.get("/api/results/summary", dependencies=[auth])
    def results_summary():
        """Una fila por activo: ¿el MLP redujo el error frente al pronóstico cero? (RMSE en VA y TE)."""
        problems.clear()
        rows = []
        for sym in agents:
            ex = rd_csv(f"{out_dir(sym)}/experimentos.csv")
            if not ex:
                rows.append({"symbol": sym, "trained": False}); continue
            def pick(model, conj):
                v = [float(x["RMSE"]) for x in ex if x["modelo"] == model and x["conjunto"] == conj]
                return min(v) if v else None
            va_c, va_l, va_m, te_c, te_l, te_m = pick("cero", "VA"), pick("lineal", "VA"), pick("mlp_mejor", "VA"), pick("cero", "TE"), pick("lineal", "TE"), pick("mlp_final", "TE")
            meta = model_meta(sym) or {}
            rows.append({"symbol": sym, "trained": True, "rmse_va_cero": va_c, "rmse_va_lineal": va_l, "rmse_va_mlp": va_m, "rmse_te_cero": te_c, "rmse_te_lineal": te_l, "rmse_te_mlp": te_m,
                         "mlp_beats_zero_va": (va_m < va_c) if None not in (va_m, va_c) else None, "mlp_beats_zero_te": (te_m < te_c) if None not in (te_m, te_c) else None,
                         "mlp_beats_linear_te": (te_m < te_l) if None not in (te_m, te_l) else None,
                         "delta": meta.get("delta"), "partitions": meta.get("partitions"), "device": meta.get("device")})
        return {"assets": rows, "evaluation": rd_csv("docs/evaluacion_multiactivo.csv"), "problems": list(problems)}

    # ---- control (protegido por API key) ----
    @app.post("/api/agent/start", dependencies=[auth])
    def start(symbol: str | None = None): a = ag(symbol); a.start(); return a.snapshot()

    @app.post("/api/agent/pause", dependencies=[auth])
    def pause(symbol: str | None = None): a = ag(symbol); a.pause(); return a.snapshot()

    @app.post("/api/agent/stop", dependencies=[auth])
    def stop(symbol: str | None = None): a = ag(symbol); a.stop(); return a.snapshot()

    @app.post("/api/agent/liquidate", dependencies=[auth])
    def liquidate(symbol: str | None = None): return ag(symbol).liquidate()

    @app.post("/api/agent/run-once", dependencies=[auth])
    def run_once(symbol: str | None = None): return ag(symbol).run_cycle()

    @app.post("/api/agents/{action}", dependencies=[auth])
    def all_agents(action: str):
        """Control masivo: start | pause | stop (stop NO liquida)."""
        if action not in ("start", "pause", "stop"):
            raise HTTPException(404, "Acción no válida (start|pause|stop)")
        for a in agents.values():
            getattr(a, action)()
        return {"ok": True, "action": action, "agents": len(agents)}

    class RiskIn(BaseModel):
        max_exposure_pct: float | None = None
        max_daily_loss_pct: float | None = None
        max_data_age_hours: float | None = None

    @app.put("/api/risk-config", dependencies=[auth])
    def risk_config(body: RiskIn):
        new = {k: v for k, v in body.model_dump().items() if v is not None}
        try:
            for a in agents.values():
                a.set_risk(new)
        except ValueError as e:
            raise HTTPException(422, str(e))
        return agents[first].rc.__dict__

    return app
