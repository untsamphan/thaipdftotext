#!/usr/bin/env python3
"""Offline C-accelerated trainer wrapper (runtime inference remains 100% pure Python stdlib)."""

from __future__ import annotations

import ctypes
import math
import subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent
_C_PATH = _DIR / "trainer.c"
_SO_PATH = _DIR / "_trainer.so"
_LIB: ctypes.CDLL | None = None


def _get_lib() -> ctypes.CDLL:
    global _LIB
    if _LIB is not None:
        return _LIB
    if not _SO_PATH.exists() or _SO_PATH.stat().st_mtime < _C_PATH.stat().st_mtime:
        subprocess.run(
            ["clang", "-O3", "-shared", "-fPIC", str(_C_PATH), "-o", str(_SO_PATH), "-lm"],
            check=True,
        )
    lib = ctypes.CDLL(str(_SO_PATH))
    lib.train_logreg_c.argtypes = [
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int, ctypes.c_int,
        ctypes.c_double, ctypes.c_double,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_double),
    ]
    lib.train_mlp_c.argtypes = [
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int, ctypes.c_int,
        ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_double),
    ]
    _LIB = lib
    return lib


def fit_standardizer(X: list[list[float]]) -> tuple[list[float], list[float]]:
    n = len(X)
    d = len(X[0])
    mean = [0.0] * d
    for row in X:
        for j, v in enumerate(row):
            mean[j] += v
    inv_n = 1.0 / n
    mean = [m * inv_n for m in mean]
    var = [0.0] * d
    for row in X:
        for j, v in enumerate(row):
            dv = v - mean[j]
            var[j] += dv * dv
    std = [math.sqrt(v * inv_n) + 1e-4 for v in var]
    return mean, std


def apply_standardizer(x: list[float], mean: list[float], std: list[float]) -> list[float]:
    return [(v - m) / s for v, m, s in zip(x, mean, std)]


def train_logreg_fast(
    X: list[list[float]],
    y: list[int],
    n_classes: int,
    *,
    epochs: int = 120,
    batch_size: int = 32,
    lr: float = 0.03,
    wd: float = 1e-3,
    seed: int = 42,
) -> tuple[list[list[float]], list[float], list[float]]:
    lib = _get_lib()
    N = len(X)
    D = len(X[0])
    flat_X = (ctypes.c_double * (N * D))(*[v for row in X for v in row])
    arr_y = (ctypes.c_int * N)(*y)
    W = (ctypes.c_double * (n_classes * D))()
    b = (ctypes.c_double * n_classes)()
    losses = (ctypes.c_double * epochs)()
    lib.train_logreg_c(flat_X, arr_y, N, D, n_classes, W, b, epochs, batch_size, lr, wd, seed, losses)
    W_py = [list(W[c * D : (c + 1) * D]) for c in range(n_classes)]
    return W_py, list(b), list(losses)


def train_mlp_fast(
    X: list[list[float]],
    y: list[int],
    n_classes: int,
    *,
    hidden: int = 128,
    epochs: int = 180,
    batch_size: int = 32,
    lr: float = 0.003,
    wd: float = 1e-2,
    dropout: float = 0.25,
    input_noise: float = 0.05,
    seed: int = 42,
) -> tuple[list[list[float]], list[float], list[list[float]], list[float], list[float]]:
    lib = _get_lib()
    N = len(X)
    D = len(X[0])
    flat_X = (ctypes.c_double * (N * D))(*[v for row in X for v in row])
    arr_y = (ctypes.c_int * N)(*y)
    W1 = (ctypes.c_double * (hidden * D))()
    b1 = (ctypes.c_double * hidden)()
    W2 = (ctypes.c_double * (n_classes * hidden))()
    b2 = (ctypes.c_double * n_classes)()
    losses = (ctypes.c_double * epochs)()
    lib.train_mlp_c(
        flat_X, arr_y, N, D, hidden, n_classes,
        W1, b1, W2, b2,
        epochs, batch_size, lr, wd, dropout, input_noise, seed, losses,
    )
    W1_py = [list(W1[h * D : (h + 1) * D]) for h in range(hidden)]
    W2_py = [list(W2[c * hidden : (c + 1) * hidden]) for c in range(n_classes)]
    return W1_py, list(b1), W2_py, list(b2), list(losses)


def predict_mlp_pure_python(
    x: list[float],
    W1: list[list[float]],
    b1: list[float],
    W2: list[list[float]],
    b2: list[float],
    classes: list[str],
) -> list[tuple[str, float]]:
    """100% pure-Python MLP inference using stdlib math.sumprod."""
    sp = math.sumprod
    h_act = [v if (v := sp(w, x) + b) > 0.0 else 0.0 for w, b in zip(W1, b1)]
    logits = [sp(w, h_act) + b for w, b in zip(W2, b2)]
    m = max(logits)
    exps = [math.exp(v - m) for v in logits]
    inv_s = 1.0 / sum(exps)
    scored = [(classes[c], exps[c] * inv_s) for c in range(len(classes))]
    scored.sort(key=lambda t: t[1], reverse=True)
    return scored
