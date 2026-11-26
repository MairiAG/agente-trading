"""Variables del modelo. MISMA función en entrenamiento y en producción (contrato v1).

Vector de 22 variables en el cierre t (solo historia <= t):
  r_{t-19..t}  (20 rendimientos simples más recientes, el último es el de t)
  dist_sma20   = cierre_t / SMA20(cierres t-19..t) - 1
  vol20        = desviación estándar muestral (ddof=1) de los últimos 20 rendimientos
Primera fila válida: índice 20 (se necesitan 21 cierres). No se rellena hacia atrás.
"""
import numpy as np

FEATURE_VERSION = "1"
LOOKBACK = 20
N_FEATURES = LOOKBACK + 2
MIN_CLOSES = LOOKBACK + 1
FEATURE_NAMES = [f"ret_lag{k}" for k in range(LOOKBACK - 1, -1, -1)] + ["dist_sma20", "vol20"]


def feature_matrix(closes) -> np.ndarray:
    c = np.asarray(closes, dtype=float)
    if c.ndim != 1:
        raise ValueError(f"closes debe ser 1-D, recibido {c.shape}")
    if not np.all(np.isfinite(c)) or np.any(c <= 0):
        raise ValueError("closes contiene valores no finitos o no positivos")
    n = len(c)
    out = np.full((n, N_FEATURES), np.nan)
    if n < MIN_CLOSES:
        return out
    ret = np.full(n, np.nan)
    ret[1:] = c[1:] / c[:-1] - 1
    for t in range(LOOKBACK, n):
        w = ret[t - LOOKBACK + 1: t + 1]
        sma = c[t - LOOKBACK + 1: t + 1].mean()
        out[t, :LOOKBACK] = w
        out[t, LOOKBACK] = c[t] / sma - 1
        out[t, LOOKBACK + 1] = w.std(ddof=1)
    return out


def latest_features(closes) -> np.ndarray:
    if len(closes) < MIN_CLOSES:
        raise ValueError(f"Ventana insuficiente: esperadas >= {MIN_CLOSES} velas, recibidas {len(closes)}")
    x = feature_matrix(closes)[-1]
    if not np.all(np.isfinite(x)):
        raise ValueError("Features no finitas")
    return x
