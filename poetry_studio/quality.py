import json
import math
import subprocess
from pathlib import Path

from studio import asset_path, check_profile, end_card_duration, poem_path


def project_file(folder, relative):
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError("Poem assets must stay inside their poem folder.")
    return path


def read_project(folder):
    folder = Path(folder).resolve()
    project = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    poem_path(project["slug"])
    profile = check_profile()
    if project.get("profile") != "../poetry_studio/profile.json":
        raise ValueError("Use the workspace's shared production profile.")
    duration = project.get("source_duration")
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("source_duration must be the reviewed narration end in seconds.")
    overrides = project.get("render_override", {})
    speed = overrides.get("narration_speed", profile["speed"])
    if not isinstance(speed, (int, float)) or not math.isfinite(speed) or speed <= 0:
        raise ValueError("render_override.narration_speed must be finite and positive.")
    music_lufs = overrides.get("music_lufs", profile["audio"]["music_lufs"])
    if not isinstance(music_lufs, (int, float)) or not math.isfinite(music_lufs):
        raise ValueError("render_override.music_lufs must be finite.")
    font = overrides.get("font")
    if font is not None:
        if not isinstance(font, dict) or not all(isinstance(font.get(key), str) and font[key].strip() for key in ("family", "file", "license")):
            raise ValueError("Project font requires family, file and license.")
        for key in ("file", "license"):
            if not project_file(folder, font[key]).is_file():
                raise ValueError(f"Missing project font {key}.")
        profile = {**profile, "font": font}
    lead = project.get("lead_in_seconds", 0)
    if not isinstance(lead, (int, float)) or not math.isfinite(lead) or lead < 0:
        raise ValueError("lead_in_seconds must be finite and nonnegative.")
    lines = project.get("lines", [])
    if not lines:
        raise ValueError("Align the poem lines before rendering.")
    expected = project_file(folder, project["poem"]).read_text(encoding="utf-8-sig")
    if " ".join(expected.split()) != " ".join(" ".join(line["text"].split()) for line in lines):
        raise ValueError("Caption text must preserve every word of poem.txt in order.")
    previous_end = 0
    stanza_order = []
    for line in lines:
        start, end = line["source_start"], line["source_end"]
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start, end)):
            raise ValueError("Line timestamps must be finite numbers.")
        if start < previous_end - 0.02 or end <= start or end > duration + 0.02:
            raise ValueError("Line timing overlaps, is reversed, or falls outside narration.")
        previous_end = end
        if not stanza_order or stanza_order[-1] != line["stanza"]:
            stanza_order.append(line["stanza"])
    scenes = project.get("stanzas", [])
    if stanza_order != [scene["id"] for scene in scenes] or len(set(stanza_order)) != len(stanza_order):
        raise ValueError("Each stanza must have one ordered, dedicated visual scene.")
    from PIL import Image, ImageStat

    paths = [project["narration"], "title.png", "youtube_thumbnail.jpg"]
    if project.get("title_portrait"):
        paths.append(project["title_portrait"])
    paths.extend(scene["image"] for scene in scenes)
    paths.extend(scene["image_portrait"] for scene in scenes if scene.get("image_portrait"))
    intro_scenes = project.get("intro_scenes", [])
    previous_intro_end = 0.0
    for intro in intro_scenes:
        start, end = intro.get("source_start"), intro.get("source_end")
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start, end)):
            raise ValueError("Intro scene timestamps must be finite numbers.")
        if start < previous_intro_end - 0.02 or end <= start or end > duration + 0.02:
            raise ValueError("Intro scene timing is reversed, overlapping, or outside narration.")
        previous_intro_end = end
        if not isinstance(intro.get("image"), str) or not isinstance(intro.get("image_portrait"), str):
            raise ValueError("Intro scenes require landscape and portrait image paths.")
        paths.extend([intro["image"], intro["image_portrait"]])
    title_start = project.get("title_start_source", 0)
    if not isinstance(title_start, (int, float)) or not math.isfinite(title_start) or title_start < 0 or title_start > duration:
        raise ValueError("title_start_source must be a valid source-audio time.")
    if intro_scenes and title_start < previous_intro_end - 0.02:
        raise ValueError("The title must follow the spoken-hook visual intro.")
    outro = project.get("outro")
    if outro:
        start, end = outro["source_start"], outro["source_end"]
        if not 0 <= previous_end <= start < end <= duration + 0.02:
            raise ValueError("Recorded outro must follow the poem and fit the source duration.")
        paths.append("closing.png")
        if outro.get("image_portrait"):
            paths.append(outro["image_portrait"])
    if "outro_text" in project:
        if not outro:
            raise ValueError("outro_text requires a recorded outro.")
        if not isinstance(project["outro_text"], str) or not project["outro_text"].strip():
            raise ValueError("outro_text must be a nonempty string.")
    closing = project.get("visual_closing")
    if closing is not None:
        if not isinstance(closing, dict):
            raise ValueError("visual_closing must specify image, text and seconds.")
        seconds = closing.get("seconds")
        if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("visual_closing.seconds must be finite and positive.")
        if not isinstance(closing.get("text"), str) or not closing["text"].strip():
            raise ValueError("visual_closing.text must not be empty.")
        if not isinstance(closing.get("image"), str):
            raise ValueError("visual_closing.image must be a project-local path.")
        paths.append(closing["image"])
        if closing.get("image_portrait"):
            paths.append(closing["image_portrait"])
    for relative in paths:
        path = project_file(folder, relative)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing poem input or artwork: {relative}")
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            with Image.open(path) as image:
                if max(ImageStat.Stat(image.convert("RGB")).stddev) < profile["quality"]["minimum_scene_luma_std"]:
                    raise ValueError(f"Blank or near-blank artwork: {relative}")
    with Image.open(folder / "youtube_thumbnail.jpg") as image:
        if image.size != (profile["thumbnail"]["width"], profile["thumbnail"]["height"]):
            raise ValueError("Thumbnail must be 1280x720.")
    if (folder / "youtube_thumbnail.jpg").stat().st_size >= profile["thumbnail"]["max_bytes"]:
        raise ValueError("Thumbnail exceeds the YouTube size limit in the shared profile.")
    return project, profile


def verify_exports(folder):
    import imageio_ffmpeg
    import numpy as np
    from PIL import Image, ImageStat

    folder = Path(folder).resolve()
    project, profile = read_project(folder)
    slug = project["slug"]
    speed = project.get("render_override", {}).get("narration_speed", profile["speed"])
    poem_end = project.get("lead_in_seconds", 0) + project["source_duration"] / speed
    report = {"status": "failed", "speed": speed, "automated_checks": {},
              "reviewed": project.get("reviews", {}), "manual_review_required": []}
    try:
        for name, platform in profile["platforms"].items():
            path = folder / f"{slug}_{name}.mp4"
            frames = imageio_ffmpeg.read_frames(str(path))
            try:
                metadata = next(frames)
            finally:
                frames.close()
            expected_duration = poem_end + project.get("visual_closing", {}).get("seconds", 0) + end_card_duration(platform)
            if tuple(metadata["size"]) != (platform["width"], platform["height"]):
                raise ValueError(f"{name}: incorrect output dimensions")
            if abs(metadata["duration"] - expected_duration) > profile["quality"]["duration_tolerance_seconds"]:
                raise ValueError(f"{name}: incorrect output duration")
            if abs(metadata["fps"] - profile["video"]["fps"]) > 0.1:
                raise ValueError(f"{name}: incorrect frame rate")
            subprocess.run(
                [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path),
                 "-map", "0:a:0", "-f", "null", "-"], check=True, capture_output=True,
            )
            times = [project.get("lead_in_seconds", 0) + next(line["source_start"] for line in project["lines"] if line["stanza"] == scene["id"]) / speed + 0.1 for scene in project["stanzas"]]
            times.append(expected_duration - 1)
            for index, timestamp in enumerate(times):
                sample = imageio_ffmpeg.read_frames(str(path), input_params=["-ss", str(timestamp)], output_params=["-frames:v", "1"])
                try:
                    next(sample)
                    pixels = np.frombuffer(next(sample), dtype=np.uint8).reshape(platform["height"], platform["width"], 3)
                finally:
                    sample.close()
                if max(ImageStat.Stat(Image.fromarray(pixels)).stddev) < profile["quality"]["minimum_scene_luma_std"]:
                    raise ValueError(f"{name}: blank frame at {timestamp:.2f}s")
                if index == len(times) - 1:
                    with Image.open(asset_path(platform["end_card"])) as image:
                        expected = np.asarray(image.convert("RGB")).astype(float)
                    if np.abs(pixels.astype(float) - expected).mean() > profile["quality"]["end_card_mean_pixel_error_max"]:
                        raise ValueError(f"{name}: incorrect final action card")
            report["automated_checks"][name] = {
                "duration": metadata["duration"],
                "size": metadata["size"],
                "fps": metadata["fps"],
                "audio_decoded": True,
                "end_card_tune_seconds": end_card_duration(platform) - platform["end_card_hold_seconds"],
                "cta_hold_seconds": platform["end_card_hold_seconds"],
                "final_card": platform["end_card"],
                "scene_samples": len(times),
            }
        report["manual_review_required"] = [name for name in ("alignment", "visuals", "audio") if project.get("reviews", {}).get(name) is not True]
        report["status"] = "review_required" if report["manual_review_required"] else "passed"
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        (folder / "quality_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report