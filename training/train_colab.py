"""Entrenamiento del modelo del agente en Google Colab con T4 (capítulos 7-11 del protocolo).
Genera: backend/model/{model_weights.npz, model_meta.json}, training/out/{experimentos.csv, nvidia_smi.txt, tiempos.json, predicciones_TE.csv}
Uso en Colab:   !python training/train_colab.py --csv backend/data/BTCUSDT_1d.csv
TE se evalúa UNA sola vez, al final, con la configuración congelada (usa --final para abrirlo)."""
import argparse, csv, json, os, platform, subprocess, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.features import feature_matrix, FEATURE_VERSION, N_FEATURES

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True); ap.add_argument("--out", default="training/out"); ap.add_argument("--model-dir", default="backend/model")
ap.add_argument("--final", action="store_true", help="abre TE (una sola vez)"); ap.add_argument("--allow-cpu", action="store_true", help="SOLO pruebas locales; invalida la evidencia T4")
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
LOG = os.path.join(a.out, "bitacora.csv")
def log(etapa, error, causa, accion, res):
    new = not os.path.exists(LOG)
    with open(LOG, "a", newline="") as f:
        w = csv.writer(f); new and w.writerow(["fecha", "etapa", "error", "causa", "accion_correctiva", "verificacion"]); w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), etapa, error, causa, accion, res])

import tensorflow as tf
# ---------- Evidencia T4 (obligatoria) ----------
try:
    smi = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=20).stdout
except (FileNotFoundError, subprocess.TimeoutExpired):
    smi = ""
open(os.path.join(a.out, "nvidia_smi.txt"), "w").write(smi or "nvidia-smi no disponible")
gpus = tf.config.list_physical_devices("GPU")
is_t4 = "T4" in smi
if not (gpus and is_t4):
    log("GPU", "T4 ausente o TensorFlow no usa GPU", f"gpus={gpus}, T4_en_smi={is_t4}", "detener entrenamiento profundo", "no se entrenó")
    if not a.allow_cpu:
        sys.exit("DETENIDO: no hay GPU T4 utilizable. En Colab: Entorno de ejecución > Cambiar tipo > T4 GPU. Incidente registrado en bitacora.csv.")
    print("ADVERTENCIA: --allow-cpu activo; esta ejecución NO sirve como evidencia T4.")
with tf.device("/GPU:0" if gpus else "/CPU:0"):
    probe = tf.reduce_sum(tf.random.normal((1000, 1000)) @ tf.random.normal((1000, 1000))).numpy()
device_used = (gpus[0].name if gpus else "CPU")
print("Dispositivo:", device_used, "| operación de prueba:", float(probe))

# ---------- Datos: objetivo y partición TEMPORAL ----------
rows = list(csv.DictReader(open(a.csv)))
t = np.array([int(r["open_time"]) for r in rows]); close = np.array([float(r["close"]) for r in rows])
if len(set(t)) != len(t) or np.any(np.diff(t) <= 0) or not np.isfinite(close).all() or (close <= 0).any():
    raise SystemExit("Datos inválidos (duplicados/desorden/no finitos). Corrige el CSV; ver bitácora.")
X = feature_matrix(close)[:-1]; y = close[1:] / close[:-1] - 1; tt = t[1:]          # objetivo en t+1
ok = np.isfinite(X).all(1); X, y, tt, c0 = X[ok], y[ok], tt[ok], close[:-1][ok]
n = len(X); i1, i2 = int(n * .70), int(n * .85)
assert tt[:i1].max() < tt[i1:i2].min() and tt[i1:i2].max() < tt[i2:].min()
sets = {"TR": slice(0, i1), "VA": slice(i1, i2), "TE": slice(i2, n)}
tab = {k: (str(time.strftime("%Y-%m-%d", time.gmtime(tt[s][0] / 1000))), str(time.strftime("%Y-%m-%d", time.gmtime(tt[s][-1] / 1000))), len(tt[s])) for k, s in sets.items()}
print("Particiones (fecha objetivo inicial, final, n):", tab)
mu, sd = X[sets["TR"]].mean(0), X[sets["TR"]].std(0) + 1e-12           # escalador SOLO con TR
Z = (X - mu) / sd
rmse = lambda e: float(np.sqrt(np.mean(e ** 2))); mae = lambda e: float(np.mean(np.abs(e)))
exp_rows = []
def reg(name, cfg, seed, split, pred, yy, secs=0.0):
    e = pred - yy; ds = np.sign(pred) == np.sign(yy)
    exp_rows.append({"modelo": name, "config": json.dumps(cfg), "semilla": seed, "conjunto": split, "MAE": mae(e), "RMSE": rmse(e),
                     "dir_acc": float(ds.mean()), "dispositivo": device_used, "tiempo_s": round(secs, 2), "tf": tf.__version__})

# ---------- Referencias: cero y regresión lineal ----------
for s in ("TR", "VA"): reg("cero", {}, 0, s, np.zeros_like(y[sets[s]]), y[sets[s]])
Ztr = np.c_[np.ones(i1), Z[sets["TR"]]]; beta = np.linalg.lstsq(Ztr, y[sets["TR"]], rcond=None)[0]
lin = lambda s: np.c_[np.ones(len(Z[sets[s]])), Z[sets[s]]] @ beta
for s in ("TR", "VA"): reg("lineal", {}, 0, s, lin(s), y[sets[s]])

# ---------- MLP en T4: 3 configuraciones, parada temprana con VA ----------
def build(neurons, lr, seed):
    tf.keras.utils.set_random_seed(seed)
    m = tf.keras.Sequential([tf.keras.Input((N_FEATURES,)), tf.keras.layers.Dense(neurons, activation="relu"), tf.keras.layers.Dense(neurons, activation="relu"), tf.keras.layers.Dense(1)])
    m.compile(optimizer=tf.keras.optimizers.Adam(lr), loss="mse"); return m
def fit(neurons, lr, seed):
    m = build(neurons, lr, seed); t0 = time.time()
    cb = tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=15, restore_best_weights=True)
    with tf.device("/GPU:0" if gpus else "/CPU:0"):
        h = m.fit(Z[sets["TR"]], y[sets["TR"]], validation_data=(Z[sets["VA"]], y[sets["VA"]]), epochs=300, batch_size=64, callbacks=[cb], verbose=0)
    return m, time.time() - t0, len(h.history["loss"])
cfgs = [{"neurons": 16, "lr": 1e-3}, {"neurons": 32, "lr": 1e-3}, {"neurons": 64, "lr": 1e-3}]
best = None
for cfg in cfgs:
    m, secs, ep = fit(cfg["neurons"], cfg["lr"], 42); pv = m.predict(Z[sets["VA"]], verbose=0).ravel()
    reg("mlp", {**cfg, "epocas": ep}, 42, "VA", pv, y[sets["VA"]], secs); reg("mlp", {**cfg, "epocas": ep}, 42, "TR", m.predict(Z[sets["TR"]], verbose=0).ravel(), y[sets["TR"]], secs)
    r = rmse(pv - y[sets["VA"]])
    if not np.isfinite(r): log("entrenamiento", "pérdida no finita", str(cfg), "detener; revisar escalas/hiperparámetros", "detenido"); raise SystemExit("Pérdida no finita")
    if best is None or r < best[0]: best = (r, cfg)
cfg = best[1]; seeds = {}
for sd_ in (1, 2, 3):                                                      # repetición de la mejor con 3 semillas
    m, secs, ep = fit(cfg["neurons"], cfg["lr"], sd_); pv = m.predict(Z[sets["VA"]], verbose=0).ravel()
    reg("mlp_mejor", {**cfg, "epocas": ep}, sd_, "VA", pv, y[sets["VA"]], secs); seeds[sd_] = (m, rmse(pv - y[sets["VA"]]))
mfin = min(seeds.values(), key=lambda v: v[1])[0]                          # pesos finales: mejor semilla por VA

# ---------- Regla de señal: δ elegido en VA (precio > SMA20 y pronóstico > δ), costo académico 0.10% ----------
pv = mfin.predict(Z[sets["VA"]], verbose=0).ravel(); yv = y[sets["VA"]]; sma_ok = X[sets["VA"]][:, -2] > 0
def sim(pred, yy, ok, delta, fee=0.001):
    pos, eq = 0, 1.0
    for p, r, o in zip(pred, yy, ok):
        want = int(p > delta and o)
        if want != pos: eq *= (1 - fee); pos = want
        if pos: eq *= (1 + r)
    return eq - 1
deltas = [0.0, 0.0005, 0.001, 0.002, 0.003]; res = {d: sim(pv, yv, sma_ok, d) for d in deltas}; delta = max(res, key=res.get)
json.dump({"deltas_VA": {str(k): v for k, v in res.items()}, "delta": delta}, open(os.path.join(a.out, "delta_VA.json"), "w"), indent=2)

# ---------- Exportar modelo versionado (NumPy) ----------
os.makedirs(a.model_dir, exist_ok=True)
ws = {"scaler_mean": mu, "scaler_scale": sd}
for i, l in enumerate([l for l in mfin.layers if hasattr(l, "kernel")]): ws[f"W{i}"], ws[f"b{i}"] = [v.numpy() for v in l.weights]
np.savez(os.path.join(a.model_dir, "model_weights.npz"), **ws); mfin.save(os.path.join(a.out, "mlp_final.keras"))
ver = f"mlp-{cfg['neurons']}n-{time.strftime('%Y%m%d')}"
json.dump({"model_version": ver, "feature_version": FEATURE_VERSION, "n_features": N_FEATURES, "activations": ["relu", "relu", "linear"], "delta": delta, "dev_only": False,
           "config": cfg, "partitions": tab, "tf_version": tf.__version__, "python": platform.python_version(), "device": device_used, "t4_in_smi": is_t4,
           "asset_csv": os.path.basename(a.csv)}, open(os.path.join(a.model_dir, "model_meta.json"), "w"), indent=2)

# ---------- Prueba (TE): UNA sola vez, configuración congelada ----------
if a.final:
    if not (np.isfinite(Z).all() and np.isfinite(pv).all()): raise SystemExit("Controles previos a TE fallaron (datos/predicciones no finitos)")
    pt = mfin.predict(Z[sets["TE"]], verbose=0).ravel(); yt = y[sets["TE"]]
    for nm, p in (("cero", np.zeros_like(yt)), ("lineal", lin("TE")), ("mlp_final", pt)): reg(nm, {"delta": delta}, 0, "TE", p, yt)
    with open(os.path.join(a.out, "predicciones_TE.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["emision_ms", "objetivo_ms", "real", "estimado", "error", "senal"])
        te_t = tt[sets["TE"]]
        for k in range(len(yt)): w.writerow([te_t[k] - 86_400_000, te_t[k], yt[k], pt[k], pt[k] - yt[k], int(pt[k] > delta and X[sets["TE"]][k, -2] > 0)])
    print("TE evaluado una vez. No vuelvas a elegir modelo con TE.")
with open(os.path.join(a.out, "experimentos.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(exp_rows[0])); w.writeheader(); w.writerows(exp_rows)
json.dump({"tf": tf.__version__, "python": platform.python_version(), "device": device_used, "seed_principal": 42, "tiempo_total_s": round(sum(r["tiempo_s"] for r in exp_rows if r["modelo"].startswith("mlp") and r["conjunto"] == "VA"), 1)}, open(os.path.join(a.out, "tiempos.json"), "w"), indent=2)
print("Listo. Mejor config:", cfg, "| δ =", delta, "| modelo:", ver, "\nGuarda training/out y backend/model en Drive/GitHub antes de cerrar Colab.")
