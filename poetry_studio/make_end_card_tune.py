import json
import subprocess
from pathlib import Path

import imageio_ffmpeg


ROOT = Path(__file__).resolve().parent
PROFILE = ROOT / "profile.json"


def main():
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    closing = profile["closing"]
    source = (ROOT / closing["end_card_tune_source"]).resolve()
    output = (ROOT / closing["end_card_tune"]).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Missing end-card source music: {source}")
    if not source.is_relative_to(ROOT) or not output.is_relative_to(ROOT):
        raise ValueError("End-card tune paths must stay inside poetry_studio.")
    start = closing["end_card_tune_source_start_seconds"]
    duration = closing["end_card_tune_duration_seconds"]
    pending = output.with_name(output.stem + ".pending.wav")
    if pending.exists():
        raise FileExistsError(f"Refusing to overwrite an existing staging tune: {pending}")
    output.parent.mkdir(exist_ok=True)
    result = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(source), "-af",
            f"atrim=start={start}:duration={duration},asetpts=PTS-STARTPTS",
            "-t", str(duration), "-ar", "48000", "-ac", "2",
            "-c:a", "pcm_s16le", str(pending),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        pending.unlink(missing_ok=True)
        raise RuntimeError(result.stderr)
    pending.replace(output)
    print(f"Extracted {duration:.1f}s from {source.name} at {start:.2f}s: {output}")


if __name__ == "__main__":
    main()
