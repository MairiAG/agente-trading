"""Entrena un MLP por activo en Colab T4 (un modelo y escalador PROPIOS por activo; no se reutilizan pesos entre activos).
Para cada símbolo ejecuta training/train_colab.py --final (selección con VA y TE abierto UNA vez al final).
Es reanudable: omite activos que ya tienen modelo. Uso en Colab:
   !python training/train_all.py
"""
import argparse, csv, glob, json, os, subprocess, sys, time
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ap = argparse.ArgumentParser()
ap.add_argument("--data-dir", default=os.path.join(ROOT, "backend", "data")); ap.add_argument("--only", default="")
ap.add_argument("--force", action="store_true"); ap.add_argument("--allow-cpu", action="store_true", help="solo pruebas; invalida la evidencia T4")
a = ap.parse_args()
syms = [s.strip().upper() for s in a.only.split(",") if s.strip()] or sorted(os.path.basename(p).split("_1d.csv")[0] for p in glob.glob(os.path.join(a.data_dir, "*_1d.csv")))
if not syms: sys.exit("No hay CSV en backend/data. Ejecuta primero scripts/fetch_all.py")
done, failed = [], {}
for i, sym in enumerate(syms, 1):
    mdir, odir = os.path.join(ROOT, "backend", "model", sym), os.path.join(ROOT, "training", "out", sym)
    legacy = sym == "BTCUSDT" and os.path.exists(os.path.join(ROOT, "backend", "model", "model_meta.json"))     # BTC ya entrenado (raíz)
    if (os.path.exists(os.path.join(mdir, "model_meta.json")) or legacy) and not a.force:
        print(f"[{i}/{len(syms)}] {sym}: ya entrenado, se omite"); done.append(sym); continue
    print(f"\n[{i}/{len(syms)}] Entrenando {sym} ...", flush=True); t0 = time.time()
    cmd = [sys.executable, os.path.join(ROOT, "training", "train_colab.py"), "--csv", os.path.join(a.data_dir, f"{sym}_1d.csv"), "--out", odir, "--model-dir", mdir, "--final"] + (["--allow-cpu"] if a.allow_cpu else [])
    r = subprocess.run(cmd, capture_output=True, text=True)
    open(os.path.join(ROOT, "training", f"log_{sym}.txt"), "w", encoding="utf-8").write(r.stdout[-6000:] + "\n--- STDERR ---\n" + r.stderr[-3000:])
    if r.returncode != 0:                                      # no se oculta el fallo: se registra y se continúa con el siguiente
        failed[sym] = (r.stderr.strip().splitlines() or ["error sin mensaje"])[-1][:200]; print(f"  FALLÓ {sym}: {failed[sym]}"); continue
    done.append(sym); print(f"  OK {sym} en {time.time() - t0:.0f} s", flush=True)
print(f"\nEntrenados/omitidos: {len(done)} · Fallidos: {len(failed)}")
for k, v in failed.items(): print(" -", k, v)
json.dump({"done": done, "failed": failed}, open(os.path.join(ROOT, "training", "train_all_status.json"), "w"), indent=2)
sys.exit(1 if failed else 0)
