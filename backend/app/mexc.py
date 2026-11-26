"""Cliente de datos PÚBLICOS de MEXC spot. Sin claves, sin rutas de órdenes reales."""
import time
import httpx
from .errors import DataError, ExchangeUnavailable, StaleDataError

INTERVAL_MS = {"1d": 86_400_000, "4h": 14_400_000, "60m": 3_600_000}


class MexcClient:
    def __init__(self, base_url, symbol, interval="1d", retries=3, backoff=1.0, transport=None, sleep=time.sleep):
        self.symbol, self.interval, self.retries, self.backoff, self.sleep = symbol, interval, retries, backoff, sleep
        self.http = httpx.Client(base_url=base_url, timeout=10, transport=transport)

    def _get(self, path, params):
        last = None
        for i in range(self.retries):
            try:
                r = self.http.get(path, params=params)
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"HTTP {r.status_code}"
                else:
                    r.raise_for_status()
                    return r.json()
            except httpx.HTTPStatusError as e:
                raise ExchangeUnavailable(f"MEXC respondió {e.response.status_code}: {e.response.text[:120]}") from e
            except (httpx.TransportError, ValueError) as e:
                last = repr(e)
            if i < self.retries - 1:
                self.sleep(self.backoff * 2 ** i)  # espera creciente
        raise ExchangeUnavailable(f"MEXC sin respuesta válida tras {self.retries} intentos ({last}). "
                                  "Revisa conectividad o límite de solicitudes; el agente queda en pausa.")

    def klines(self, limit=100, start=None, end=None):
        p = {"symbol": self.symbol, "interval": self.interval, "limit": limit}
        if start: p["startTime"] = start
        if end: p["endTime"] = end
        return self._get("/api/v3/klines", p)


def parse_klines(raw, interval="1d"):
    """-> lista de dicts ordenada. Valida estructura, finitud, positividad, orden y duplicados."""
    if not isinstance(raw, list) or not raw:
        raise DataError("MEXC devolvió una lista de velas vacía o con formato inesperado.")
    out = []
    for row in raw:
        try:
            t, o, h, l, c, v = int(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
        except (IndexError, TypeError, ValueError) as e:
            raise DataError(f"Vela malformada: {str(row)[:100]}") from e
        if not all(x == x and abs(x) != float("inf") for x in (o, h, l, c, v)) or min(o, h, l, c) <= 0:
            raise DataError(f"Vela con valores no finitos o no positivos en open_time={t}")
        out.append({"open_time": t, "open": o, "high": h, "low": l, "close": c, "volume": v})
    times = [x["open_time"] for x in out]
    if len(set(times)) != len(times):
        raise DataError("Velas duplicadas en la respuesta de MEXC.")
    if times != sorted(times):
        out.sort(key=lambda x: x["open_time"])
    return out


def split_closed(candles, now_ms, interval="1d"):
    """Separa velas CERRADAS de la vela en formación. Devuelve (cerradas, vela_actual|None).
    Una vela cerrada cumple open_time + intervalo <= now."""
    ms = INTERVAL_MS[interval]
    closed = [c for c in candles if c["open_time"] + ms <= now_ms]
    forming = [c for c in candles if c["open_time"] + ms > now_ms]
    return closed, (forming[-1] if forming else None)


def check_freshness(last_closed, now_ms, max_age_hours, interval="1d"):
    age_h = (now_ms - (last_closed["open_time"] + INTERVAL_MS[interval])) / 3_600_000
    if age_h > max_age_hours:
        raise StaleDataError(f"Dato atrasado: última vela cerrada hace {age_h:.1f} h (máximo {max_age_hours} h).")
    return age_h
