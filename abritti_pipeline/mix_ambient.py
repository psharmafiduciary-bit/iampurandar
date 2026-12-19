"""Stage 5: optional ambient bed, looped to length and auto-ducked under the voice."""
from __future__ import annotations

import numpy as np
from scipy.ndimage import minimum_filter1d

from audio_utils import cosine_fade, load_audio, rms_db
from master_voice import PEAK_CEILING_DBFS, finalize_level
from pause_shaper import Timeline

DUCK_BELOW_VOICE_DB = 25.0
SWELL_DB = {"stanza": 3.0, "lead_in": 3.0, "tail": 3.0, "line": 1.0, "intra": 0.0}
FADE_IN, FADE_OUT, LOOP_XFADE = 2.0, 3.0, 1.0
CONTROL_HZ = 100
ATTACK_S, RELEASE_S, LOOKAHEAD_S = 0.12, 0.70, 0.18


def fit_length(music: np.ndarray, n: int, sr: int) -> np.ndarray:
    """Loop with equal-power crossfades (or trim) to exactly n samples. music: (ch, samples)."""
    x = int(LOOP_XFADE * sr)
    if music.shape[1] >= n:
        return music[:, :n].copy()
    x = min(x, music.shape[1] // 4)
    out = music.copy()
    fade_in = np.sqrt(cosine_fade(x))
    fade_out = fade_in[::-1]
    while out.shape[1] < n:
        head = music[:, :x] * fade_in + out[:, -x:] * fade_out
        out = np.concatenate([out[:, :-x], head, music[:, x:]], axis=1)
    return out[:, :n]


def gain_curve(timeline: Timeline, n: int, sr: int, base_db: float) -> np.ndarray:
    steps = int(np.ceil(n / sr * CONTROL_HZ)) + 1
    target = np.full(steps, base_db)
    for s, e, kind in timeline.pauses:
        a, b = int(s / sr * CONTROL_HZ), int(e / sr * CONTROL_HZ)
        target[a:b] = base_db + SWELL_DB.get(kind, 0.0)
    # Symmetric min-filter: duck slightly before speech returns, swell only after it ends.
    look = max(1, int(LOOKAHEAD_S * CONTROL_HZ))
    target = minimum_filter1d(target, size=2 * look + 1)
    a_att = np.exp(-1.0 / (ATTACK_S * CONTROL_HZ))
    a_rel = np.exp(-1.0 / (RELEASE_S * CONTROL_HZ))
    smooth = np.empty_like(target)
    cur = target[0]
    for i, t in enumerate(target):
        coef = a_att if t < cur else a_rel
        cur = coef * cur + (1 - coef) * t
        smooth[i] = cur
    t_ctrl = np.arange(steps) / CONTROL_HZ
    return 10 ** (np.interp(np.arange(n) / sr, t_ctrl, smooth) / 20.0)


def mix(voice: np.ndarray, sr: int, ambient_path: str, timeline: Timeline,
        target_lufs: float | None, ceiling_dbfs: float = PEAK_CEILING_DBFS) -> tuple[np.ndarray, dict]:
    music, _ = load_audio(ambient_path, target_sr=sr, mono=False)
    music = np.atleast_2d(music)
    n = len(voice)
    music = fit_length(music, n, sr)
    speech_mask = np.zeros(n, bool)
    for s, e in timeline.speech:
        speech_mask[s:e] = True
    voice_db = rms_db(voice[speech_mask]) if speech_mask.any() else rms_db(voice)
    music_db = rms_db(music)
    base_db = voice_db - DUCK_BELOW_VOICE_DB - music_db
    gain = gain_curve(timeline, n, sr, base_db).astype(np.float32)
    fades = np.ones(n, np.float32)
    fi, fo = min(int(FADE_IN * sr), n // 2), min(int(FADE_OUT * sr), n // 2)
    fades[:fi] = cosine_fade(fi)
    fades[n - fo:] = cosine_fade(fo)[::-1]
    music = music * gain * fades
    channels = music.shape[0]
    mixed = np.repeat(voice[None, :], channels, axis=0) + music
    mixed = mixed[0] if channels == 1 else mixed
    out, report = finalize_level(mixed, sr, target_lufs, ceiling_dbfs)
    speech_music = music[:, speech_mask] if speech_mask.any() else music
    report.update(
        ambient=str(ambient_path),
        ambient_channels=channels,
        music_under_speech_vs_voice_db=round(rms_db(speech_music) - voice_db, 1),
    )
    return out, report
