import json
import numpy as np
import pytest
import httpx
from app.agent import Agent
from app.config import Settings
from app.db import DB
from app.features import N_FEATURES
from app.llm import LLMClient
from app.sources import ReplaySource

DAY = 86_400_000


def make_candles(n=120, seed=0, start=1_700_000_000_000 // DAY * DAY):
    rng = np.random.default_rng(seed)
    px = 30_000 * np.cumprod(1 + rng.normal(0.0005, 0.02, n))
    return [{"open_time": start + i * DAY, "open": float(px[i - 1] if i else px[0]), "high": float(px[i] * 1.01), "low": float(px[i] * 0.99), "close": float(px[i]), "volume": 100.0} for i in range(n)]


class FakePred:
    version, delta, dev_only, meta = "test-1", 0.0, True, {}
    def __init__(self, value=0.01): self.value = value
    def predict(self, x):
        assert x.shape == (N_FEATURES,)
        return self.value


def llm_transport(action="BUY", symbol="BTCUSDT", fail=None, content=None):
    def h(req: httpx.Request):
        if fail == "down": raise httpx.ConnectError("refused")
        if fail == "401": return httpx.Response(401, json={"detail": "no"})
        body = json.loads(req.content)
        ctx = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
        c = content if content is not None else json.dumps({"action": action, "symbol": symbol, "candle_time": ctx["candle_time"], "justification": "pronóstico positivo y precio sobre SMA20"})
        return httpx.Response(200, json={"message": {"content": c}})
    return httpx.MockTransport(h)


def make_agent(tmp_path=None, mode="llm", pred=None, transport=None, candles=None, k=60, db=None, status="RUNNING", **st_kw):
    st = Settings(api_key="x" * 20, **st_kw)
    db = db or DB(str(tmp_path / "t.sqlite") if tmp_path else ":memory:")
    src = ReplaySource(candles or make_candles(), start_idx=k)
    llm = LLMClient("http://gw", "k", "m", retries=2, backoff=0, transport=transport or llm_transport(), sleep=lambda s: None) if mode == "llm" else None
    return Agent(st, db, src, pred or FakePred(), llm, mode, auto_status=status), src, db
