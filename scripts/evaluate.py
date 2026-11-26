"""Compara en el MISMO periodo y costos: modelo sin LLM, agente con LLM y comprar-y-mantener (replay histórico).
Los resultados son de REPLAY (no de conexión en vivo). Uso:
  python scripts/evaluate.py --csv backend/data/BTCUSDT_1d.csv --last 120 --model-dir backend/model [--llm --llm-url http://127.0.0.1:8001 --llm-key $OLLAMA_GATEWAY_KEY --llm-model llama3.2:3b]"""
import argparse, csv, json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.agent import Agent
from app.config import Settings, RiskConfig
from app.db import DB
from app.llm import LLMClient
from app.model import Predictor
from app.assets import model_dir_for
from app.paper import PaperBroker
from app.sources import ReplaySource

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True); ap.add_argument("--symbol", default="BTCUSDT"); ap.add_argument("--last", type=int, default=120); ap.add_argument("--model-dir", default="backend/model")
ap.add_argument("--fee", type=float, default=0.0); ap.add_argument("--llm", action="store_true")
ap.add_argument("--llm-url", default="http://127.0.0.1:8001"); ap.add_argument("--llm-key", default=os.getenv("OLLAMA_GATEWAY_KEY", "")); ap.add_argument("--llm-model", default="llama3.2:3b")
ap.add_argument("--out", default="docs/evaluacion.csv"); a = ap.parse_args()

candles = [{"open_time": int(r["open_time"]), **{k: float(r[k]) for k in ("open", "high", "low", "close", "volume")}} for r in csv.DictReader(open(a.csv))]
start = len(candles) - a.last - 1
pred = Predictor(model_dir_for(a.model_dir, a.symbol))
rc = RiskConfig(fee_rate=a.fee)

def mdd(eq):
    eq = np.array(eq); peak = np.maximum.accumulate(eq); return float(((peak - eq) / peak).max())

def run(mode):
    st = Settings(api_key="x" * 20, symbol=a.symbol, risk=rc); db = DB(":memory:"); src = ReplaySource(candles, start_idx=start)
    llm = LLMClient(a.llm_url, a.llm_key, a.llm_model, timeout=120) if mode == "llm" else None
    ag = Agent(st, db, src, pred, llm, mode, auto_status="RUNNING")
    while src.k < len(candles):
        r = ag.run_cycle()
        if not r["ok"]: print(mode, "pausado:", r.get("error")); break
        if not src.advance(): break
    rows = db.q("SELECT * FROM equity ORDER BY candle_time"); last_close = candles[min(src.k, len(candles)) - 1]["close"]
    b = PaperBroker(ag.s["cash"], ag.s["qty"], ag.s["cost_basis"], a.fee, rc.step_size, rc.min_notional)
    if b.qty > 0: ag._apply_fill(b, b.sell_all(last_close))          # liquidación final con costo de venta
    eq = [r["equity"] for r in rows] + [ag.s["cash"]]
    dec = db.q("SELECT * FROM decisions"); fills = db.q("SELECT * FROM orders WHERE status='FILLED'")
    return {"symbol": a.symbol, "estrategia": "agente_LLM" if mode == "llm" else "modelo_sin_LLM", "retorno_neto": ag.s["cash"] / 50_000 - 1, "max_drawdown": mdd(eq),
            "win_rate": (ag.s["wins"] / ag.s["closed_trades"]) if ag.s["closed_trades"] else "no definido", "operaciones": len(fills),
            "latencia_media_ms": float(np.mean([d["latency_ms"] for d in dec])) if dec else 0, "acciones_rechazadas": sum(1 for d in dec if d["risk_verdict"] != "ok") + len(db.q("SELECT 1 FROM orders WHERE status='REJECTED'"))}

res = [run("model_only")] + ([run("llm")] if a.llm else [])
px0, pxN = candles[start]["open"], candles[-1]["close"]                  # comprar y mantener, mismos costos
q = 50_000 / (px0 * (1 + a.fee)); end = q * pxN * (1 - a.fee)
bh = [q * c["close"] for c in candles[start:]]
res.append({"symbol": a.symbol, "estrategia": "comprar_y_mantener", "retorno_neto": end / 50_000 - 1, "max_drawdown": mdd(bh), "win_rate": "no definido (1 operación abierta-cerrada)" if end <= 50_000 else 1.0, "operaciones": 2, "latencia_media_ms": 0, "acciones_rechazadas": 0})
os.makedirs(os.path.dirname(a.out), exist_ok=True)
with open(a.out, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(res[0])); w.writeheader(); w.writerows(res)
for r in res: print(json.dumps(r, default=str, ensure_ascii=False))
print(f"\nPeriodo replay: últimas {a.last} velas, costo={a.fee:.2%}. Guardado en {a.out}. Si no usaste --llm, falta la fila del agente con LLM (pendiente).")
