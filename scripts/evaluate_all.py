"""Evalúa en replay TODOS los activos con modelo: modelo sin LLM vs comprar y mantener (y agente con LLM si se pide).
Genera docs/evaluacion_<SYMBOL>.csv y docs/evaluacion_multiactivo.csv.  Uso:
   python scripts/evaluate_all.py --last 297                  # sin LLM (rápido)
   python scripts/evaluate_all.py --last 30 --llm --llm-key <GATEWAY_KEY>   # con LLM (lento: ~10 s por decisión)"""
import argparse, csv, glob, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..")
ap = argparse.ArgumentParser()
ap.add_argument("--last", type=int, default=297); ap.add_argument("--fee", type=float, default=0.0)
ap.add_argument("--llm", action="store_true"); ap.add_argument("--llm-key", default=os.getenv("OLLAMA_GATEWAY_KEY", "")); ap.add_argument("--llm-url", default="http://127.0.0.1:8001"); ap.add_argument("--llm-model", default="llama3.2:3b")
ap.add_argument("--only", default=""); a = ap.parse_args()
syms = [s.strip().upper() for s in a.only.split(",") if s.strip()] or sorted(os.path.basename(p).split("_1d.csv")[0] for p in glob.glob(os.path.join(ROOT, "backend", "data", "*_1d.csv")))
merged, failed = [], {}
for sym in syms:
    out = os.path.join(ROOT, "docs", f"evaluacion_{sym}.csv")
    cmd = [sys.executable, os.path.join(HERE, "evaluate.py"), "--csv", os.path.join(ROOT, "backend", "data", f"{sym}_1d.csv"), "--symbol", sym, "--last", str(a.last),
           "--model-dir", os.path.join(ROOT, "backend", "model"), "--fee", str(a.fee), "--out", out]
    if a.llm: cmd += ["--llm", "--llm-key", a.llm_key, "--llm-url", a.llm_url, "--llm-model", a.llm_model]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(out):
        failed[sym] = (r.stderr.strip().splitlines() or ["sin mensaje"])[-1][:200]; print(f"[FALLÓ] {sym}: {failed[sym]}"); continue
    merged += list(csv.DictReader(open(out, encoding="utf-8"))); print(f"[OK] {sym}")
if merged:
    with open(os.path.join(ROOT, "docs", "evaluacion_multiactivo.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(merged[0])); w.writeheader(); w.writerows(merged)
print(f"\n{len(set(r['symbol'] for r in merged))} activos evaluados, {len(failed)} fallidos. -> docs/evaluacion_multiactivo.csv (replay, costo {a.fee:.2%})")
