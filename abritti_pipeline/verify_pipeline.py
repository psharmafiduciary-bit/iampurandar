"""Automated verification pass.

Uses input.wav if present; otherwise synthesises a speech-like test recitation
(plus a matching poem and an ambient bed) in a temp folder that is removed afterwards.
Exits non-zero on any runtime error, clipping, NaN, or out-of-spec level.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter

import process_poem
from audio_utils import db_to_gain

SR = 44100


def _resonator(x, f, bw, sr):
    r = np.exp(-np.pi * bw / sr)
    a = [1, -2 * r * np.cos(2 * np.pi * f / sr), r * r]
    return lfilter([1 - r], a, x)


def synth_phrase(seconds: float, rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    """Glottal-pulse source with declining f0, shifting formants and syllable envelopes."""
    n = int(seconds * sr)
    t = np.arange(n) / sr
    f0 = rng.uniform(125, 165) * (1 - 0.12 * t / seconds) * (1 + 0.01 * np.sin(2 * np.pi * 5.5 * t))
    phase = np.cumsum(f0 / sr)
    src = (np.diff(np.floor(phase), prepend=0) > 0).astype(float)
    src = lfilter([1], [1, -0.97], src) + 0.02 * rng.standard_normal(n)
    out = np.zeros(n)
    syl = int(sr / rng.uniform(4.2, 5.2))
    vowels = [(700, 1200), (400, 2000), (300, 900), (550, 1700), (450, 1000)]
    for s in range(0, n, syl):
        e = min(n, s + syl)
        f1, f2 = vowels[rng.integers(len(vowels))]
        seg = _resonator(src[s:e], f1, 90, sr) + 0.6 * _resonator(src[s:e], f2, 120, sr) + 0.25 * _resonator(src[s:e], 2700, 200, sr)
        env = np.sin(np.linspace(0, np.pi, e - s)) ** 0.6
        burst = np.zeros(e - s)
        k = min(int(0.03 * sr), e - s)
        burst[:k] = rng.standard_normal(k) * 0.15 * np.linspace(1, 0, k)
        out[s:e] = seg * env + burst
    return out / (np.max(np.abs(out)) + 1e-9) * 0.5


def make_fixture(folder: Path) -> tuple[Path, Path, Path]:
    rng = np.random.default_rng(7)
    stanzas = [
        ["হঠাৎ একদিন দেখা,", "ঘন কুয়াশার মধ্যে..."],
        ["আমি প্রথমে একদম চিনতে পারিনি,", "হাতে শাঁখা, মাথায় সিঁদুর", "আর পরনে একটা হলুদ শাড়ি।"],
        ["আমি কথা দিলাম, স্নেহময়ী,", "আমি কথা দিলাম..."],
    ]
    parts = [np.zeros(int(0.3 * SR))]
    for si, stanza in enumerate(stanzas):
        for li, line in enumerate(stanza):
            parts.append(synth_phrase(0.09 * len(line) + 0.4, rng))
            gap = 0.75 if li == len(stanza) - 1 else 0.32   # flat, robotic TTS-like pauses
            parts.append(np.zeros(int(gap * SR)))
    audio = np.concatenate(parts).astype(np.float32)
    inp, poem, amb = folder / "input.wav", folder / "poem.txt", folder / "ambient.wav"
    sf.write(inp, audio, SR)
    poem.write_text("\n\n".join("\n".join(s) for s in stanzas), encoding="utf-8")
    t = np.arange(int(4.0 * SR)) / SR   # short stereo pad, forces looping
    pad = sum(np.sin(2 * np.pi * f * t) for f in (220, 277.2, 329.6)) * 0.2
    sf.write(amb, np.stack([pad, np.roll(pad, 300)], axis=1), SR)
    return inp, poem, amb


def check(path: Path, ceiling_dbfs: float, errors: list[str]) -> None:
    data, sr = sf.read(str(path), always_2d=True)
    peak = float(np.max(np.abs(data)))
    if not np.all(np.isfinite(data)):
        errors.append(f"{path.name}: non-finite samples")
    if peak > db_to_gain(ceiling_dbfs) + 1e-3:
        errors.append(f"{path.name}: peak {20 * np.log10(peak):.2f} dBFS above ceiling")
    if np.count_nonzero(np.abs(data) >= 0.999):
        errors.append(f"{path.name}: clipped samples")
    if len(data) < sr:
        errors.append(f"{path.name}: suspiciously short")
    print(f"  ok? {path.name:<34} {len(data) / sr:7.2f}s  peak {20 * np.log10(peak):6.2f} dBFS")


def main() -> int:
    errors: list[str] = []
    real = process_poem.find_default(["input.wav"])
    temp = Path(tempfile.mkdtemp(prefix="abritti_verify_"))
    try:
        if real:
            print(f"Verifying with {real}")
            inp, poem, amb = real, process_poem.find_default(["poem.txt"]), None
        else:
            print("No input.wav found - using a synthetic speech-like fixture")
            inp, poem, amb = make_fixture(temp)
        runs = [
            ["--expressiveness", "subtle", "--export-comparison"],
            ["--expressiveness", "medium"],
            ["--expressiveness", "off", "--no-poem"],
        ]
        if amb:
            runs.append(["--expressiveness", "subtle", "--ambient", str(amb), "--peak-only"])
        for i, extra in enumerate(runs):
            out = temp / f"run{i}" / "final_recitation.wav"
            argv = ["--input", str(inp), "--output", str(out), "--quiet"] + extra
            if poem and "--no-poem" not in extra:
                argv += ["--poem", str(poem)]
            print("run:", " ".join(extra))
            summary = process_poem.run(argv)
            for p in summary["outputs"]:
                check(Path(p), -1.5, errors)
            for name, rep in summary["variants"].items():
                if rep.get("hard_clipped_samples"):
                    errors.append(f"{name}: hard clip engaged on {rep['hard_clipped_samples']} samples")
                floor = rep.get("room_tone_floor_dbfs")
                print(f"     {name}: structure {summary['structure']}  floor {floor} dBFS  LUFS {rep['output_lufs'] and round(rep['output_lufs'], 1)}")
                if floor is not None and not -60.5 <= floor <= -55.5:
                    errors.append(f"{name}: room-tone floor {floor} dBFS outside -56..-60")
            if not real and (summary["structure"]["stanza"], summary["structure"]["line"]) != (2, 4):
                errors.append(f"expected 2 stanza + 4 line breaks, got {summary['structure']} ({' '.join(extra)})")
        if "--export-comparison" in runs[0]:
            out = temp / "run0"
            for suffix in ("", "_clean", "_expressive"):
                if not (out / f"final_recitation{suffix}.wav").is_file():
                    errors.append(f"missing final_recitation{suffix}.wav")
    except Exception as exc:  # noqa: BLE001 - report any runtime failure
        import traceback

        traceback.print_exc()
        errors.append(f"runtime error: {exc!r}")
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    print("\nVERIFICATION", "FAILED" if errors else "PASSED")
    for e in errors:
        print("  -", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
