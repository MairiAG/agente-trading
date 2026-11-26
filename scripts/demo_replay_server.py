"""Servidor de DEMO en modo REPLAY (histórico CSV, sin MEXC). Multi-activo: un agente por CSV con modelo en backend/model/<SYMBOL>.
El LLM (Ollama real vía gateway) se usa en --llm-symbols; el resto opera con la regla del modelo (model_only) para que el replay sea ágil.
  AGENT_API_KEY=... python scripts/demo_replay_server.py --data-dir backend/data --last 300 --llm-symbols BTCUSDT
  Opciones: --llm-mock (LLM simulado, solo ensayo) · --llm-all (LLM en todos; lento ~10 s por activo y día)
Etiqueta los resultados como REPLAY, no como conexión en vivo."""
import argparse, dataclasses, glob, json, os, sys, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
import httpx, uvicorn
from app.agent import Agent
from app.assets import model_dir_for
from app.config import load_settings
from app.db import DB
from app.errors import ModelError
from app.llm import LLMClient
from app.main import create_app
from app.model import Predictor
from app.sources import ReplaySource

ap = argparse.ArgumentParser()
ap.add_argument("--data-dir", default=os.path.join(HERE, "..", "backend", "data")); ap.add_argument("--csv", help="(compat) un solo CSV")
ap.add_argument("--symbols", default=""); ap.add_argument("--last", type=int, default=300, help="días de replay por activo")
ap.add_argument("--start", type=int, default=0, help="(compat) índice inicial; si es 0 se usa --last")
ap.add_argument("--every", type=float, default=3.0); ap.add_argument("--llm-symbols", default="BTCUSDT")
ap.add_argument("--llm-all", action="store_true"); ap.add_argument("--llm-mock", action="store_true"); a = ap.parse_args()

st = load_settings(); st.db_path = ":memory:"; db = DB(":memory:")
if a.llm_mock:
    def h(req):
        ctx = json.loads(json.loads(req.content)["messages"][1]["content"].split("\n", 1)[1])
        act = "BUY" if ctx["forecast_next_return"] > ctx["delta"] and ctx["indicators"]["dist_sma20"] > 0 else ("SELL" if ctx["portfolio"]["has_position"] else "STAY_CASH")
        return httpx.Response(200, json={"message": {"content": json.dumps({"action": act, "symbol": ctx["symbol"], "candle_time": ctx["candle_time"], "justification": "[MOCK] regla forecast>delta y precio>SMA20"})}})
    llm = LLMClient("http://mock", "", "MOCK", transport=httpx.MockTransport(h))
else:
    llm = LLMClient(st.ollama_url, st.ollama_gateway_key, st.ollama_model, st.llm_timeout_s)

paths = {os.path.basename(a.csv).split("_1d.csv")[0].upper(): a.csv} if a.csv else {os.path.basename(p).split("_1d.csv")[0]: p for p in glob.glob(os.path.join(a.data_dir, "*_1d.csv"))}
wanted = [s.strip().upper() for s in a.symbols.split(",") if s.strip()] or sorted(paths)
llm_set = set(paths) if a.llm_all else {s.strip().upper() for s in a.llm_symbols.split(",") if s.strip()}
agents, srcs = {}, {}
for sym in wanted:
    try:
        pred = Predictor(model_dir_for(st.model_dir, sym))
    except ModelError as e:
        print(f"[omitido] {sym}: {e}"); continue
    src = ReplaySource.from_csv(paths[sym], start_idx=a.start or 0)
    src.k = a.start if a.start else max(60, len(src.c) - a.last - 1)
    use_llm = sym in llm_set
    agents[sym] = Agent(dataclasses.replace(st, symbol=sym), db, src, pred, llm if use_llm else None, "llm" if use_llm else "model_only", auto_status="STOPPED")
    srcs[sym] = src
if not agents: sys.exit("No hay activos con CSV y modelo. Revisa backend/data y backend/model (MODEL_DIR).")
print(f"Activos en replay: {len(agents)} -> {', '.join(agents)} · con LLM: {', '.join(s for s in agents if agents[s].mode == 'llm') or 'ninguno'}")

def advance():
    while True:
        time.sleep(a.every)
        for sym, ag in agents.items():
            if ag.s["status"] == "RUNNING":
                r = ag.run_cycle()
                if r.get("ok", True) and not srcs[sym].advance():
                    ag.pause()                                   # fin del histórico de ese activo
threading.Thread(target=advance, daemon=True).start()
uvicorn.run(create_app(agents, st.api_key, start_loop=False), host="127.0.0.1", port=8000)
