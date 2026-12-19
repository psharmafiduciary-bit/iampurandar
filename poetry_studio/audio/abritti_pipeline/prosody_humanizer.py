"""Stage 2: formant-safe cadence and pitch micro-variation per phrase.

Uses Rubber Band (via pedalboard.time_stretch) with ``preserve_formants=True`` so
Bengali vowel colour and consonants are not warped. Variations are a smooth,
seeded random walk across phrases (not per-phrase jitter), plus a deliberate
slowing and gentle downward inflection on stanza endings and the final line.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pedalboard import time_stretch

from audio_utils import apply_edge_fades
from text_aligner import Phrase

FADE_SECONDS = 0.025
CONTEXT_SECONDS = 0.10


@dataclass(frozen=True)
class Level:
    rate_range: tuple[float, float]       # base speaking-rate multiplier
    pitch_limit: float                    # +/- semitones for base micro-contour
    end_rate: tuple[float, float]         # rate reached at stanza/final endings
    end_pitch: tuple[float, float]        # inflection (semitones) at stanza endings
    final_pitch: tuple[float, float]      # inflection at the closing line
    line_end_rate: tuple[float, float]    # mild easing at ordinary line ends


LEVELS = {
    "subtle": Level((0.98, 1.02), 0.15, (0.96, 0.97), (-0.25, -0.32), (-0.32, -0.36), (0.985, 0.995)),
    "medium": Level((0.96, 1.03), 0.35, (0.95, 0.96), (-0.30, -0.40), (-0.36, -0.40), (0.97, 0.99)),
}


@dataclass
class Shape:
    rate: float = 1.0
    end_rate: float = 1.0
    pitch: float = 0.0
    end_pitch: float = 0.0
    tail_fraction: float = 0.4

    def is_identity(self) -> bool:
        return all(abs(v) < 1e-9 for v in (self.rate - 1, self.end_rate - 1, self.pitch, self.end_pitch))


def plan_shapes(phrases: list[Phrase], expressiveness: str, seed: int) -> list[Shape]:
    if expressiveness == "off":
        return [Shape() for _ in phrases]
    lv = LEVELS[expressiveness]
    rng = np.random.default_rng(seed)
    shapes = []
    walk_rate, walk_pitch = 0.0, 0.0
    for p in phrases:
        # AR(1) walk in [-1, 1]: neighbouring phrases drift gently, never jump.
        walk_rate = float(np.clip(0.6 * walk_rate + 0.4 * rng.uniform(-1, 1), -1, 1))
        walk_pitch = float(np.clip(0.6 * walk_pitch + 0.4 * rng.uniform(-1, 1), -1, 1))
        lo, hi = lv.rate_range
        rate = (lo + hi) / 2 + walk_rate * (hi - lo) / 2
        pitch = walk_pitch * lv.pitch_limit
        role = p.role
        if role in ("stanza_end", "final"):
            end_rate = float(rng.uniform(*sorted(lv.end_rate)))
            end_pitch = float(rng.uniform(*sorted(lv.final_pitch if role == "final" else lv.end_pitch)))
            rate = min(rate, 1.0)  # an ending line never starts hurried
            shapes.append(Shape(rate, end_rate, pitch, end_pitch, 0.45 if role == "final" else 0.4))
        elif role == "line_end":
            shapes.append(Shape(rate, min(rate, float(rng.uniform(*lv.line_end_rate))), pitch, pitch, 0.3))
        else:
            shapes.append(Shape(rate, rate, pitch, pitch, 0.3))
    return shapes


def _contour(n_ctx_pre: int, n_body: int, n_ctx_post: int, start: float, end: float, tail_fraction: float, sr: int):
    """Constant `start`, then a raised-cosine glide to `end` over the phrase tail."""
    tail = min(n_body, max(int(tail_fraction * n_body), int(0.35 * sr)))
    head = n_body - tail
    glide = start + (end - start) * (0.5 - 0.5 * np.cos(np.linspace(0, np.pi, tail)))
    return np.concatenate([
        np.full(n_ctx_pre + head, start), glide, np.full(n_ctx_post, end),
    ]).astype(np.float64)


def humanize_phrase(y: np.ndarray, phrase: Phrase, shape: Shape, sr: int) -> np.ndarray:
    body = y[phrase.start:phrase.end]
    if shape.is_identity():
        return apply_edge_fades(body, sr, FADE_SECONDS)
    ctx = int(CONTEXT_SECONDS * sr)
    a, b = max(0, phrase.start - ctx), min(len(y), phrase.end + ctx)
    pre, post = phrase.start - a, b - phrase.end
    seg = y[a:b]
    rate = _contour(pre, len(body), post, shape.rate, shape.end_rate, shape.tail_fraction, sr)
    pitch = _contour(pre, len(body), post, shape.pitch, shape.end_pitch, shape.tail_fraction, sr)
    out = time_stretch(
        seg[None, :].astype(np.float32), float(sr),
        stretch_factor=rate, pitch_shift_in_semitones=pitch,
        high_quality=True, transient_mode="mixed", preserve_formants=True,
    )[0]
    # Map the context boundaries into output time (output advances 1/rate per input sample).
    out_pos = np.concatenate([[0.0], np.cumsum(1.0 / rate)])
    s = int(round(out_pos[pre]))
    e = int(round(out_pos[pre + len(body)]))
    e = min(e, len(out))
    return apply_edge_fades(out[s:e].astype(np.float32), sr, FADE_SECONDS)


def humanize(y: np.ndarray, sr: int, phrases: list[Phrase], expressiveness: str = "subtle", seed: int = 42):
    shapes = plan_shapes(phrases, expressiveness, seed)
    segments = [humanize_phrase(y, p, s, sr) for p, s in zip(phrases, shapes)]
    return segments, shapes
