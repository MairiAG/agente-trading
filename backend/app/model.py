"""Modelo versionado: pesos (npz) + escalador (ajustado SOLO con TR) + metadatos. Inferencia en NumPy."""
import json
import os
import numpy as np
from .errors import ModelError
from .features import FEATURE_VERSION, N_FEATURES


class Predictor:
    def __init__(self, model_dir: str):
        meta_p, npz_p = os.path.join(model_dir, "model_meta.json"), os.path.join(model_dir, "model_weights.npz")
        if not (os.path.exists(meta_p) and os.path.exists(npz_p)):
            raise ModelError(f"Faltan model_meta.json / model_weights.npz en '{model_dir}'. "
                             "Genera el modelo con training/train_colab.py (T4) o scripts/make_dev_model.py (solo desarrollo).")
        self.meta = json.load(open(meta_p))
        if self.meta.get("feature_version") != FEATURE_VERSION or self.meta.get("n_features") != N_FEATURES:
            raise ModelError("Contrato de variables incompatible entre modelo y backend.")
        z = np.load(npz_p)
        self.mean, self.scale = z["scaler_mean"], z["scaler_scale"]
        self.layers = [(z[f"W{i}"], z[f"b{i}"], a) for i, a in enumerate(self.meta["activations"])]
        self.version = self.meta["model_version"]
        self.delta = float(self.meta.get("delta", 0.0))
        self.dev_only = bool(self.meta.get("dev_only", False))

    def predict(self, x: np.ndarray) -> float:
        x = np.asarray(x, dtype=float)
        if x.shape != (N_FEATURES,) or not np.all(np.isfinite(x)):
            raise ModelError(f"Entrada inválida: forma {x.shape}, se esperaba ({N_FEATURES},) finita.")
        h = (x - self.mean) / self.scale
        for W, b, act in self.layers:
            h = h @ W + b
            if act == "relu":
                h = np.maximum(h, 0)
        y = float(np.ravel(h)[0])
        if not np.isfinite(y):
            raise ModelError("Predicción no finita.")
        return y
