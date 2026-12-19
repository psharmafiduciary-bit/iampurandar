"""Stage 3: rebuild pauses with natural breathing lengths over a continuous room tone."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, sosfilt

from audio_utils import db_to_gain, rms_db
from text_aligner import END, INTRA, LINE, STANZA, Phrase

PAUSE_RANGES = {
    LINE: (0.40, 0.55),
    STANZA: (0.95, 1.25),
    INTRA: (0.15, 0.36),   # breaths inside a line stay shorter than any line break
}
LEAD_IN = 0.50
TAIL = 1.20
PRE_MASTER_LUFS = -18.0   # voice is levelled here so mastering gain (and the room-tone level) barely moves


@dataclass
class Timeline:
    speech: list[tuple[int, int]]          # output sample spans of each phrase
    pauses: list[tuple[int, int, str]]     # (start, end, kind) incl. lead_in/tail
    length: int


def pink_noise(n: int, sr: int, rng: np.random.Generator, kind: str = "pink") -> np.ndarray:
    """Pink (1/f) or brown (1/f^2) noise, high-passed at 40 Hz, unit RMS."""
    spectrum = np.fft.rfft(rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    freqs[0] = freqs[1]
    spectrum /= freqs ** (0.5 if kind == "pink" else 1.0)
    x = np.fft.irfft(spectrum, n)
    x = sosfilt(butter(2, 40, "highpass", fs=sr, output="sos"), x)
    return (x / (np.sqrt(np.mean(x ** 2)) + 1e-12)).astype(np.float32)


def plan_pauses(phrases: list[Phrase], seed: int, stanza_pause_seconds: float | None = None,
                tail_seconds: float = TAIL) -> list[float]:
    """Pause after each phrase. Longer original pauses map to the longer end of each range."""
    for name, duration in (("stanza pause", stanza_pause_seconds), ("tail", tail_seconds)):
        if duration is not None and (not np.isfinite(duration) or duration < 0):
            raise ValueError(f"{name} duration must be finite and non-negative.")
    rng = np.random.default_rng(seed + 1)
    out = [0.0] * len(phrases)
    for kind, (lo, hi) in PAUSE_RANGES.items():
        idx = [i for i, p in enumerate(phrases) if p.boundary_after == kind]
        if not idx:
            continue
        if kind == STANZA and stanza_pause_seconds is not None:
            for i in idx:
                out[i] = float(stanza_pause_seconds)
            continue
        orig = np.array([phrases[i].gap_after for i in idx])
        rank = (np.argsort(np.argsort(orig)) / max(len(idx) - 1, 1)) if len(idx) > 1 else np.array([0.5])
        frac = 0.7 * rank + 0.3 * rng.uniform(0, 1, len(idx))
        for i, fr in zip(idx, frac):
            dur = lo + fr * (hi - lo)
            if kind == INTRA:
                dur = min(dur, max(lo, phrases[i].gap_after))  # never lengthen a mid-line breath
            out[i] = float(dur)
    for i, p in enumerate(phrases):
        if p.boundary_after == END:
            out[i] = tail_seconds
    return out


def _level_voice(segments: list[np.ndarray], sr: int) -> float:
    voice = np.concatenate(segments) if segments else np.zeros(1, np.float32)
    try:
        import pyloudnorm as pyln

        loud = pyln.Meter(sr).integrated_loudness(voice.astype(np.float64))
        if np.isfinite(loud):
            return db_to_gain(PRE_MASTER_LUFS - loud)
    except Exception:
        pass
    return db_to_gain(PRE_MASTER_LUFS - rms_db(voice))


def assemble(segments: list[np.ndarray], phrases: list[Phrase], sr: int, seed: int = 42,
             room_tone_db: float = -58.0, room_tone_kind: str = "pink",
             lead_in_seconds: float = LEAD_IN, tail_seconds: float = TAIL,
             stanza_pause_seconds: float | None = None) -> tuple[np.ndarray, Timeline]:
    if not np.isfinite(lead_in_seconds) or lead_in_seconds < 0:
        raise ValueError("Lead-in duration must be finite and non-negative.")
    pauses = plan_pauses(phrases, seed, stanza_pause_seconds, tail_seconds)
    gain = _level_voice(segments, sr)
    lead = int(round(lead_in_seconds * sr))
    total = lead + sum(len(s) for s in segments) + sum(int(round(d * sr)) for d in pauses)
    voice = np.zeros(total, np.float32)
    speech, gaps = [], [(0, lead, "lead_in")]
    pos = lead
    for seg, p, pause in zip(segments, phrases, pauses):
        voice[pos:pos + len(seg)] += seg * gain
        speech.append((pos, pos + len(seg)))
        pos += len(seg)
        n = int(round(pause * sr))
        gaps.append((pos, pos + n, "tail" if p.boundary_after == END else p.boundary_after))
        pos += n
    # One continuous floor under everything, so pauses are never digitally gated.
    rng = np.random.default_rng(seed + 2)
    voice += pink_noise(total, sr, rng, room_tone_kind) * db_to_gain(room_tone_db)
    return voice, Timeline(speech, gaps, total)
