"""Stage 4: intimate small-room vocal warmth and safe mastering."""
from __future__ import annotations

import numpy as np
from pedalboard import (Compressor, HighpassFilter, HighShelfFilter, LowpassFilter,
                        Pedalboard, PeakFilter, Reverb)

from audio_utils import db_to_gain, peak_db

PEAK_CEILING_DBFS = -1.5
TARGET_LUFS = -16.0


TONES = ("standard", "soft")


def voice_chain(tone: str = "standard") -> Pedalboard:
    if tone == "soft":
        # Darker, rounder voice: more chest, deeper high-mid cut, tamed sibilance, earlier roll-off.
        return Pedalboard([
            HighpassFilter(cutoff_frequency_hz=80),
            PeakFilter(cutoff_frequency_hz=200, gain_db=2.5, q=0.9),
            PeakFilter(cutoff_frequency_hz=3200, gain_db=-3.5, q=1.2),
            PeakFilter(cutoff_frequency_hz=6800, gain_db=-3.0, q=2.0),
            HighShelfFilter(cutoff_frequency_hz=5000, gain_db=-2.0, q=0.7),
            LowpassFilter(cutoff_frequency_hz=9500),
            Compressor(threshold_db=-20, ratio=2.0, attack_ms=25, release_ms=160),
            Reverb(room_size=0.16, damping=0.80, wet_level=0.08, dry_level=0.92, width=0.6),
        ])
    return Pedalboard([
        HighpassFilter(cutoff_frequency_hz=80),
        PeakFilter(cutoff_frequency_hz=180, gain_db=2.0, q=1.0),     # chest warmth
        PeakFilter(cutoff_frequency_hz=3500, gain_db=-2.0, q=1.5),   # soften TTS edge
        LowpassFilter(cutoff_frequency_hz=11500),
        Compressor(threshold_db=-18, ratio=2.2, attack_ms=15, release_ms=120),
        Reverb(room_size=0.14, damping=0.72, wet_level=0.07, dry_level=0.93, width=0.6),
    ])


def loudness(x: np.ndarray, sr: int) -> float | None:
    try:
        import pyloudnorm as pyln
    except ImportError:
        return None
    data = x.T if x.ndim == 2 else x
    value = pyln.Meter(sr).integrated_loudness(np.asarray(data, dtype=np.float64))
    return float(value) if np.isfinite(value) else None


def peak_limit(y: np.ndarray, sr: int, threshold: float,
               attack_s: float = 0.005, release_s: float = 0.060) -> tuple[np.ndarray, float]:
    """Lookahead gain-reduction-only limiter (pedalboard's Limiter adds makeup gain).

    The min-filter window spans the attack-average window, so the smoothed gain never
    exceeds the instantaneous gain needed at any sample."""
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    level = np.max(np.abs(np.atleast_2d(y)), axis=0) if y.ndim == 2 else np.abs(y)
    need = np.minimum(1.0, threshold / np.maximum(level, 1e-12))
    attack = max(1, int(attack_s * sr))
    held = minimum_filter1d(need, size=2 * attack + int(release_s * sr) + 1, mode="nearest")
    gain = np.minimum(uniform_filter1d(held, size=attack, mode="nearest"), need)
    return (y * gain).astype(np.float32), float(-20 * np.log10(max(gain.min(), 1e-9)))


def finalize_level(x: np.ndarray, sr: int, target_lufs: float | None = TARGET_LUFS,
                   ceiling_dbfs: float = PEAK_CEILING_DBFS) -> tuple[np.ndarray, dict]:
    """Loudness-normalise (if pyloudnorm present) else peak-normalise; never exceed the ceiling."""
    ceiling = db_to_gain(ceiling_dbfs)
    measured = loudness(x, sr) if target_lufs is not None else None
    if measured is not None:
        y = x * db_to_gain(target_lufs - measured)
        mode = "lufs"
    else:
        y = x * (ceiling / max(float(np.max(np.abs(x))), 1e-9))
        mode = "peak"
    limited = False
    max_reduction_db = 0.0
    if np.max(np.abs(y)) > ceiling:
        y, max_reduction_db = peak_limit(y, sr, db_to_gain(ceiling_dbfs - 0.3))
        limited = True
    hard_clipped = int(np.count_nonzero(np.abs(y) > ceiling))
    y = np.clip(y, -ceiling, ceiling).astype(np.float32)   # last-resort protection
    return y, {
        "normalization": mode,
        "input_lufs": measured,
        "output_lufs": loudness(y, sr),
        "output_peak_dbfs": round(peak_db(y), 2),
        "limiter_engaged": limited,
        "limiter_max_reduction_db": round(max_reduction_db, 2),
        "hard_clipped_samples": hard_clipped,
    }


def master(voice: np.ndarray, sr: int, target_lufs: float | None = TARGET_LUFS,
           ceiling_dbfs: float = PEAK_CEILING_DBFS, tone: str = "standard") -> tuple[np.ndarray, dict]:
    wet = voice_chain(tone)(voice[None, :].astype(np.float32), sr)[0]
    return finalize_level(wet, sr, target_lufs, ceiling_dbfs)
