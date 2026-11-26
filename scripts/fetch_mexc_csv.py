"""Descarga velas diarias públicas de MEXC (paginadas) a CSV con trazabilidad. Uso:
   python scripts/fetch_mexc_csv.py --symbol BTCUSDT --out backend/data/BTCUSDT_1d.csv"""
import argparse, csv, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from app.errors import AgentError
from app.mexc import MexcClient, parse_klines, split_closed

DAY = 86_400_000


def fetch_symbol(symbol, out, base_url="https://api.mexc.com", min_obs=1500, pause=0.25):
    """Descarga hasta min_obs+100 velas cerradas. Devuelve el número de velas guardadas. No rellena huecos ni inventa volumen."""
    c = MexcClient(base_url, symbol, "1d")
    now = int(time.time() * 1000)
    rows, end, WIN = {}, now, 500 * DAY
    for _ in range(20):                                   # ventanas hacia atrás con startTime Y endTime (MEXC ignora endTime solo)
        chunk = parse_klines(c.klines(limit=500, start=end - WIN, end=end))
        rows.update({r["open_time"]: r for r in chunk})
        end -= WIN
        time.sleep(pause)
        if len(rows) >= min_obs + 100: break
        if not chunk and rows and end < min(rows) - 2 * WIN: break      # se acabó el historial
    closed, _ = split_closed(sorted(rows.values(), key=lambda r: r["open_time"]), now)
    if not closed:
        raise AgentError(f"{symbol}: MEXC no devolvió velas cerradas")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["open_time", "open", "high", "low", "close", "volume"]); w.writeheader(); w.writerows(closed)
    gaps = sum(1 for a, b in zip(closed, closed[1:]) if b["open_time"] - a["open_time"] != DAY)
    json.dump({"source": "MEXC spot /api/v3/klines (público)", "symbol": symbol, "interval": "1d", "downloaded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "n_rows": len(closed), "first": closed[0]["open_time"], "last": closed[-1]["open_time"], "gaps_detected": gaps,
               "tz": "UTC (velas diarias 00:00 UTC)", "adjustments": "ninguno (cripto, sin dividendos/splits); sin relleno de huecos"},
              open(out + ".meta.json", "w", encoding="utf-8"), indent=2)
    return len(closed)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="BTCUSDT"); ap.add_argument("--out", required=True)
    ap.add_argument("--base-url", default="https://api.mexc.com"); ap.add_argument("--min-obs", type=int, default=1500)
    a = ap.parse_args()
    n = fetch_symbol(a.symbol, a.out, a.base_url, a.min_obs)
    print(f"{n} velas cerradas -> {a.out}")
    if n < a.min_obs:
        print(f"ADVERTENCIA: {n} < {a.min_obs} observaciones; el protocolo exige >= {a.min_obs}.", file=sys.stderr)
