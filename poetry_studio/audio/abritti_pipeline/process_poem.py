"""Unified CLI: raw Bengali TTS poem -> warm, intimate abritti recitation.

    python process_poem.py --input input.wav --poem poem.txt --output final_recitation.wav
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

import mix_ambient
import pause_shaper
import prosody_humanizer
import text_aligner
from audio_utils import load_audio, rms_db, write_audio
from master_voice import PEAK_CEILING_DBFS, TARGET_LUFS, TONES, master

HERE = Path(__file__).resolve().parent
SEARCH_DIRS = [Path.cwd(), HERE.parent]


def find_default(names: list[str]) -> Path | None:
    for folder in SEARCH_DIRS:
        for name in names:
            if (folder / name).is_file():
                return folder / name
    return None


def pause_floor_db(audio: np.ndarray, sr: int, timeline: pause_shaper.Timeline) -> float | None:
    """RMS inside pauses, skipping the reverb/decay region right after speech."""
    mono = audio.mean(axis=0) if audio.ndim == 2 else audio
    chunks = []
    for s, e, kind in timeline.pauses:
        a, b = s + int(0.30 * sr), e - int(0.05 * sr)
        if kind == "lead_in":
            a = int(0.05 * sr)
        if b - a > int(0.1 * sr):
            chunks.append(mono[a:b])
    return round(rms_db(np.concatenate(chunks)), 1) if chunks else None


def render_variant(y, sr, phrases, expressiveness, args) -> tuple[np.ndarray, dict, pause_shaper.Timeline]:
    t0 = time.perf_counter()
    segments, shapes = prosody_humanizer.humanize(y, sr, phrases, expressiveness, args.seed)
    target = None if args.peak_only else args.target_lufs
    # Mastering gain lifts the floor too, so re-assemble once or twice to land the
    # measured room tone on the requested level (speech is unaffected by this).
    tone_db = args.room_tone_db
    for _ in range(3):
        voice, timeline = pause_shaper.assemble(
            segments,
            phrases,
            sr,
            args.seed,
            tone_db,
            lead_in_seconds=args.lead_in_seconds,
            tail_seconds=args.tail_seconds,
            stanza_pause_seconds=args.stanza_pause_seconds,
        )
        out, report = master(voice, sr, target, args.peak_dbfs, args.tone)
        floor = pause_floor_db(out, sr, timeline)
        if floor is None or abs(floor - args.room_tone_db) <= 0.5:
            break
        tone_db += args.room_tone_db - floor
    report["room_tone_floor_dbfs"] = floor
    report["room_tone_pre_master_db"] = round(tone_db, 1)
    if args.ambient:
        out, mix_report = mix_ambient.mix(out, sr, args.ambient, timeline, target, args.peak_dbfs)
        report["ambient_mix"] = mix_report
    report.update(
        expressiveness=expressiveness,
        tone=args.tone,
        duration_s=round(timeline.length / sr, 3),
        processing_s=round(time.perf_counter() - t0, 2),
        shapes=[{k: round(v, 4) for k, v in vars(s).items()} for s in shapes],
        pauses=[{"start_s": round(a / sr, 3), "end_s": round(b / sr, 3), "kind": k} for a, b, k in timeline.pauses],
    )
    return out, report, timeline


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", help="raw TTS recording (default: input.wav or input.mp3)")
    ap.add_argument("--poem", help="UTF-8 poem text; blank lines separate stanzas (default: poem.txt if present)")
    ap.add_argument("--no-poem", action="store_true", help="ignore poem.txt and infer stanzas from pauses")
    ap.add_argument("--ambient", help="optional background music (.wav/.mp3)")
    ap.add_argument("--output", default="final_recitation.wav")
    ap.add_argument("--expressiveness", choices=["subtle", "medium", "off"], default="subtle")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tone", choices=list(TONES), default="standard",
                    help="voice colour: standard (spec EQ) or soft (darker, gentler, less sibilant)")
    ap.add_argument("--export-comparison", action="store_true",
                    help="also write <output>_clean.wav (no prosody) and <output>_expressive.wav")
    ap.add_argument("--room-tone-db", type=float, default=-58.0, help="room-tone RMS level (-56..-60)")
    ap.add_argument("--lead-in-seconds", type=float, default=pause_shaper.LEAD_IN)
    ap.add_argument("--tail-seconds", type=float, default=pause_shaper.TAIL)
    ap.add_argument("--stanza-pause-seconds", type=float,
                    help="exact duration for each stanza break; default preserves natural variation")
    ap.add_argument("--target-lufs", type=float, default=TARGET_LUFS)
    ap.add_argument("--peak-only", action="store_true", help="peak-normalise instead of LUFS")
    ap.add_argument("--peak-dbfs", type=float, default=PEAK_CEILING_DBFS)
    ap.add_argument("--top-db", type=float, default=35.0, help="silence threshold below peak for phrase detection")
    ap.add_argument("--quiet", action="store_true")
    return ap


def run(argv: list[str] | None = None) -> dict:
    args = build_parser().parse_args(argv)
    log = (lambda *a: None) if args.quiet else print
    if not -60.0 <= args.room_tone_db <= -56.0:
        log(f"note: room tone {args.room_tone_db} dB is outside the recommended -56..-60 dB")

    in_path = Path(args.input) if args.input else find_default(["input.wav", "input.mp3"])
    if not in_path or not in_path.is_file():
        raise SystemExit("No input found. Pass --input or place input.wav / input.mp3 in the working folder.")
    poem_path = None
    if not args.no_poem:
        poem_path = Path(args.poem) if args.poem else find_default(["poem.txt"])
        if args.poem and not poem_path.is_file():
            raise SystemExit(f"Poem file not found: {poem_path}")
    if args.ambient and not Path(args.ambient).is_file():
        raise SystemExit(f"Ambient file not found: {args.ambient}")

    y, sr = load_audio(in_path, mono=True)
    log(f"input   {in_path}  ({len(y) / sr:.2f}s, {sr} Hz, mono mixdown)")
    poem_text = text_aligner.read_poem(poem_path)
    phrases = text_aligner.analyse(y, sr, poem_text, top_db=args.top_db)
    counts = {k: sum(p.boundary_after == k for p in phrases) for k in ("intra", "line", "stanza", "end")}
    log(f"aligner {len(phrases)} phrases | {'poem: ' + str(poem_path) if poem_text else 'stanzas inferred from pauses'} | {counts}")

    output = Path(args.output)
    variants = {"expressive": args.expressiveness}
    if args.export_comparison:
        variants["clean"] = "off"
    results, reports = {}, {}
    for name, level in variants.items():
        audio, report, _ = render_variant(y, sr, phrases, level, args)
        results[name] = audio
        reports[name] = report
        log(f"{name:<10} {report['duration_s']:.2f}s  peak {report['output_peak_dbfs']} dBFS  "
            f"LUFS {report['output_lufs'] and round(report['output_lufs'], 1)}  "
            f"floor {report['room_tone_floor_dbfs']} dBFS  ({report['processing_s']}s)")

    written = [write_audio(output, results["expressive"], sr)]
    if args.export_comparison:
        written.append(write_audio(output.with_name(f"{output.stem}_expressive{output.suffix}"), results["expressive"], sr))
        written.append(write_audio(output.with_name(f"{output.stem}_clean{output.suffix}"), results["clean"], sr))

    summary = {
        "input": str(in_path),
        "poem": str(poem_path) if poem_text else None,
        "ambient": args.ambient,
        "sample_rate": sr,
        "seed": args.seed,
        "outputs": [str(p) for p in written],
        "structure": counts,
        "pause_settings": {
            "lead_in_seconds": args.lead_in_seconds,
            "tail_seconds": args.tail_seconds,
            "stanza_pause_seconds": args.stanza_pause_seconds,
        },
        "phrases": [p.to_dict(sr) for p in phrases],
        "variants": reports,
    }
    report_path = output.with_name(f"{output.stem}_report.json")
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    for p in written + [report_path]:
        log(f"wrote   {p}")
    return summary


if __name__ == "__main__":
    run(sys.argv[1:])
