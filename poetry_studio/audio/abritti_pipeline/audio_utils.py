"""Shared audio I/O and level helpers."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf


def db_to_gain(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def gain_to_db(gain: float, floor: float = -200.0) -> float:
    return float(20.0 * np.log10(gain)) if gain > 0 else floor


def rms_db(x: np.ndarray) -> float:
    if x.size == 0:
        return -200.0
    return gain_to_db(float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))))


def peak_db(x: np.ndarray) -> float:
    return gain_to_db(float(np.max(np.abs(x))) if x.size else 0.0)


def load_audio(path: str | Path, target_sr: int | None = None, mono: bool = True):
    """Return (audio, sr). Mono audio is 1-D; multichannel is (channels, samples)."""
    path = Path(path)
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        data = data.T
    except Exception:
        import librosa

        data, sr = librosa.load(str(path), sr=None, mono=False)
        data = np.atleast_2d(data).astype(np.float32)
    if target_sr and sr != target_sr:
        import soxr

        data = soxr.resample(data.T, sr, target_sr, quality="HQ").T.astype(np.float32)
        sr = target_sr
    if mono:
        data = data.mean(axis=0)
    return np.ascontiguousarray(data, dtype=np.float32), int(sr)


def write_audio(path: str | Path, audio: np.ndarray, sr: int) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = audio.T if audio.ndim == 2 else audio
    sf.write(str(path), data, sr, subtype="PCM_24")
    return path


def cosine_fade(n: int) -> np.ndarray:
    """Raised-cosine ramp 0 -> 1 of length n."""
    if n <= 0:
        return np.ones(0, dtype=np.float32)
    return (0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, n))).astype(np.float32)


def apply_edge_fades(x: np.ndarray, sr: int, seconds: float = 0.025) -> np.ndarray:
    n = min(int(round(seconds * sr)), x.shape[-1] // 2)
    if n <= 0:
        return x
    y = x.copy()
    ramp = cosine_fade(n)
    y[..., :n] *= ramp
    y[..., -n:] *= ramp[::-1]
    return y
