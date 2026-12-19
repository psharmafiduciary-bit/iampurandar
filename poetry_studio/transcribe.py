import hashlib
import json
import subprocess
import tempfile
import wave
from pathlib import Path

from quality import project_file


def transcribe(folder, download_model=False):
    import imageio_ffmpeg
    import numpy as np
    from faster_whisper import WhisperModel

    folder = Path(folder).resolve()
    project = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    language = project.get("language", "bn")
    if not isinstance(language, str) or not language.strip():
        raise ValueError("Project language must be a nonempty language code.")
    source = project_file(folder, project["narration"])
    fingerprint = hashlib.sha256(source.read_bytes()).hexdigest()
    checkpoint_path = folder / "transcription.json"
    checkpoint = {"source_sha256": fingerprint, "language": language, "model": "large-v3-turbo", "chunk_seconds": 15, "overlap_seconds": 5, "next_sample": 0, "segments": [], "status": "in_progress"}
    if checkpoint_path.exists():
        saved = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if all(saved.get(key, "bn" if key == "language" else None) == checkpoint[key] for key in ("source_sha256", "language", "model", "chunk_seconds", "overlap_seconds")):
            checkpoint = saved
            if saved.get("status") == "complete":
                print(f"Reusing completed transcription: {checkpoint_path}")
                return checkpoint_path
    model = WhisperModel(checkpoint["model"], device="cpu", compute_type="int8", local_files_only=not download_model)
    with tempfile.TemporaryDirectory() as temp_dir:
        normalized = Path(temp_dir) / "asr.wav"
        result = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(source), "-af", "loudnorm=I=-23:TP=-2:LRA=7", "-ac", "1", "-ar", "16000", str(normalized)],
            capture_output=True, text=True,
        )
        if result.returncode:
            raise RuntimeError(result.stderr)
        with wave.open(str(normalized), "rb") as audio:
            samples = np.frombuffer(audio.readframes(audio.getnframes()), dtype="<i2").astype(np.float32) / 32768
        chunk_size = checkpoint["chunk_seconds"] * 16000
        overlap = checkpoint["overlap_seconds"] * 16000
        step = chunk_size - overlap
        for offset in range(checkpoint["next_sample"], len(samples), step):
            segments, _ = model.transcribe(samples[offset:offset + chunk_size], language=language, beam_size=5, vad_filter=False, condition_on_previous_text=False, word_timestamps=True)
            seconds = offset / 16000
            first = 0 if offset == 0 else overlap / 32000
            last = float("inf") if offset + chunk_size >= len(samples) else (chunk_size - overlap / 2) / 16000
            for segment in segments:
                words = [word for word in segment.words or [] if first <= (word.start + word.end) / 2 < last]
                if words:
                    checkpoint["segments"].append({
                        "start": seconds + words[0].start, "end": seconds + words[-1].end,
                        "text": "".join(word.word for word in words),
                        "words": [{"start": seconds + word.start, "end": seconds + word.end, "text": word.word} for word in words],
                    })
            checkpoint["next_sample"] = offset + step
            checkpoint["source_duration"] = len(samples) / 16000
            checkpoint_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"Saved transcription through {min(len(samples), offset + chunk_size) / 16000:.1f}s", flush=True)
        checkpoint["status"] = "complete"
        checkpoint_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return checkpoint_path