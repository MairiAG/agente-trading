"""Multi-activo: un agente (cartera, estado y modelo propios) por símbolo, todos sobre la misma base SQLite."""
import dataclasses
import os
from pathlib import Path
from .agent import Agent
from .config import Settings
from .db import DB
from .errors import ModelError
from .llm import LLMClient
from .mexc import MexcClient
from .model import Predictor
from .sources import LiveSource

# Candidatos spot USDT de MEXC. El protocolo exige >=1,500 velas diarias; los que no lleguen se descartan en fetch_all.py.
DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "SOLUSDT", "ADAUSDT", "DOGEUSDT", "TRXUSDT", "LTCUSDT", "LINKUSDT",
                   "DOTUSDT", "AVAXUSDT", "ATOMUSDT", "BCHUSDT", "ETCUSDT", "XLMUSDT", "UNIUSDT", "NEARUSDT", "FILUSDT", "AAVEUSDT"]


def model_dir_for(base: str, symbol: str, default_symbol: str = "BTCUSDT") -> str:
    """model/<SYMBOL>/ ; el BTCUSDT original (model/ en la raíz) se sigue aceptando."""
    b = Path(base)
    if (b / symbol / "model_meta.json").exists():
        return str(b / symbol)
    if symbol == default_symbol and (b / "model_meta.json").exists():
        return str(b)
    raise ModelError(f"No hay modelo para {symbol}: falta {b / symbol / 'model_meta.json'}. Entrénalo con training/train_all.py.")


def build_live_agents(st: Settings, db: DB, symbols: list[str], llm: LLMClient | None, llm_symbols: set[str] | None = None) -> dict[str, Agent]:
    agents: dict[str, Agent] = {}
    skipped: dict[str, str] = {}
    for sym in symbols:
        try:
            pred = Predictor(model_dir_for(st.model_dir, sym))
        except ModelError as e:
            skipped[sym] = str(e)                       # se informa; no se inventa un modelo
            continue
        s = dataclasses.replace(st, symbol=sym)
        client = MexcClient(st.mexc_base_url, sym, st.interval, st.max_retries, st.backoff_base_s)
        use_llm = llm is not None and (llm_symbols is None or sym in llm_symbols)
        agents[sym] = Agent(s, db, LiveSource(client), pred, llm if use_llm else None, "llm" if use_llm else "model_only")
    if not agents:
        raise ModelError("Ningún símbolo tiene modelo: " + "; ".join(skipped.values()))
    for sym, why in skipped.items():
        db.event("arranque", "símbolo omitido", why, "continuar sin ese símbolo", "omitido", symbol=sym)
    return agents
