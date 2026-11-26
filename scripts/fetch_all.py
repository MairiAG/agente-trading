"""Descarga varios activos de MEXC y conserva solo los que cumplen >=1,500 velas diarias (protocolo §2).
Se detiene cuando reúne --target activos válidos (por defecto 16 = BTCUSDT + 15 más). Genera backend/data/assets.json.
Uso:  python scripts/fetch_all.py --target 16"""
import argparse, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "backend"))
from app.assets import DEFAULT_SYMBOLS
from app.errors import AgentError
from fetch_mexc_csv import fetch_symbol

ap = argparse.ArgumentParser()
ap.add_argument("--target", type=int, default=16); ap.add_argument("--min-obs", type=int, default=1500)
ap.add_argument("--data-dir", default=os.path.join(HERE, "..", "backend", "data")); ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
a = ap.parse_args()
valid, discarded = [], {}
for sym in [s.strip().upper() for s in a.symbols.split(",") if s.strip()]:
    if len(valid) >= a.target: break
    out = os.path.join(a.data_dir, f"{sym}_1d.csv")
    try:
        n = fetch_symbol(sym, out, min_obs=a.min_obs)
    except AgentError as e:                                   # símbolo inexistente, sin respuesta, etc.: se informa y se sigue
        discarded[sym] = str(e)[:160]; print(f"[DESCARTADO] {sym}: {discarded[sym]}"); continue
    if n < a.min_obs:
        discarded[sym] = f"solo {n} velas (< {a.min_obs})"; print(f"[DESCARTADO] {sym}: {discarded[sym]}"); os.remove(out); os.remove(out + ".meta.json"); continue
    valid.append({"symbol": sym, "n_rows": n}); print(f"[OK] {sym}: {n} velas")
json.dump({"valid": valid, "discarded": discarded}, open(os.path.join(a.data_dir, "assets.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(f"\n{len(valid)} activos válidos (objetivo {a.target}). Descartados: {len(discarded)}")
if len(valid) < a.target:
    print("ADVERTENCIA: no se alcanzó el objetivo. Agrega más símbolos con --symbols (separados por coma).", file=sys.stderr); sys.exit(1)
