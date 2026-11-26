"""Fuentes de velas: en vivo (MEXC público) y replay histórico (CSV). Replay se etiqueta como replay."""
import csv
import time
from .mexc import MexcClient, parse_klines, split_closed, INTERVAL_MS


class LiveSource:
    kind = "live"
    def __init__(self, client: MexcClient, clock=time.time):
        self.client, self.clock = client, clock
    def now_ms(self): return int(self.clock() * 1000)
    def get(self):
        candles = parse_klines(self.client.klines(limit=100), self.client.interval)
        return split_closed(candles, self.now_ms(), self.client.interval)


class ReplaySource:
    """Reproduce velas históricas una a una; no acelera el modelo, solo reproduce el calendario."""
    kind = "replay"
    def __init__(self, candles, start_idx=60, interval="1d"):
        self.c, self.k, self.interval = candles, start_idx, interval
    @classmethod
    def from_csv(cls, path, **kw):
        with open(path) as f:
            rows = [{"open_time": int(r["open_time"]), **{k: float(r[k]) for k in ("open", "high", "low", "close", "volume")}} for r in csv.DictReader(f)]
        return cls(rows, **kw)
    def now_ms(self): return self.c[self.k]["open_time"] + 60_000      # justo después de abrir la vela k
    def get(self):
        return self.c[: self.k], (self.c[self.k] if self.k < len(self.c) else None)
    def advance(self):
        self.k += 1
        return self.k < len(self.c)
