"""MODELO DE DESARROLLO (regresión lineal ajustada solo con TR) para probar el pipeline SIN T4.
Marca dev_only=true: la UI lo muestra. NO sustituye al modelo profundo entrenado en Colab T4.
Uso: python scripts/make_dev_model.py --csv backend/data/BTCUSDT_1d.csv --out backend/model"""
import argparse, csv, json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.features import feature_matrix, FEATURE_VERSION, N_FEATURES

ap = argparse.ArgumentParser(); ap.add_argument("--csv", required=True); ap.add_argument("--out", default="backend/model"); a = ap.parse_args()
close = np.array([float(r["close"]) for r in csv.DictReader(open(a.csv))])
X = feature_matrix(close)[:-1]; y = close[1:] / close[:-1] - 1
ok = np.isfinite(X).all(1); X, y = X[ok], y[ok]
n = len(X); ntr = int(n * .70)
mu, sd = X[:ntr].mean(0), X[:ntr].std(0) + 1e-12            # escalador solo con TR
Z = (X[:ntr] - mu) / sd
w = np.linalg.solve(Z.T @ Z + 1.0 * np.eye(N_FEATURES), Z.T @ (y[:ntr] - y[:ntr].mean()))
os.makedirs(a.out, exist_ok=True)
np.savez(os.path.join(a.out, "model_weights.npz"), scaler_mean=mu, scaler_scale=sd, W0=w.reshape(-1, 1), b0=np.array([y[:ntr].mean()]))
json.dump({"model_version": "dev-linear-1", "feature_version": FEATURE_VERSION, "n_features": N_FEATURES, "activations": ["linear"],
           "delta": 0.0, "dev_only": True, "train_rows": int(ntr)}, open(os.path.join(a.out, "model_meta.json"), "w"), indent=2)
print("Modelo de desarrollo guardado en", a.out)
