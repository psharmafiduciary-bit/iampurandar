import argparse
import json
import re
import shutil
import wave
from pathlib import Path


STUDIO = Path(__file__).resolve().parent
WORKSPACE = STUDIO.parent


def load_profile():
    profile = json.loads((STUDIO / "profile.json").read_text(encoding="utf-8"))
    if profile["speed"] != 0.8:
        raise ValueError("The approved narration speed is 0.80x; change only with user approval.")
    return profile


def asset_path(relative):
    path = (STUDIO / relative).resolve()
    if not path.is_relative_to(STUDIO):
        raise ValueError("Shared asset paths must stay inside poetry_studio.")
    return path


def check_profile():
    profile = load_profile()
    paths = [profile["font"]["file"], profile["font"]["license"], profile["watermark"],
             profile["thumbnail"]["reference"], profile["closing"]["social_cta"]["image"],
             profile["closing"]["end_card_tune"], profile["closing"]["end_card_tune_source"]]
    for signature_font in profile["closing"]["signature_fonts"].values():
        paths.extend([signature_font["file"], signature_font["license"]])
    paths.extend(platform["end_card"] for platform in profile["platforms"].values())
    paths.extend(platform["portrait_end_card"] for platform in profile["platforms"].values()
                 if "portrait_end_card" in platform)
    for relative in paths:
        path = asset_path(relative)
        if not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing shared asset: {relative}")
    from PIL import Image
    for platform in profile["platforms"].values():
        with Image.open(asset_path(platform["end_card"])) as image:
            if image.size != (platform["width"], platform["height"]):
                raise ValueError("End card dimensions do not match the platform profile.")
        if "portrait_end_card" in platform:
            with Image.open(asset_path(platform["portrait_end_card"])) as image:
                portrait = profile["platforms"]["reels"]
                if image.size != (portrait["width"], portrait["height"]):
                    raise ValueError("Portrait end card dimensions do not match the portrait platform profile.")
        hold = platform["end_card_hold_seconds"]
        if not isinstance(hold, (int, float)) or hold <= 0:
            raise ValueError("End-card hold duration must be positive.")
    with wave.open(str(asset_path(profile["closing"]["end_card_tune"])), "rb") as tune:
        if tune.getnframes() <= 0 or tune.getframerate() <= 0 or tune.getnchannels() not in (1, 2):
            raise ValueError("The shared end-card music must be a non-empty mono or stereo WAV.")
        if tune.getsampwidth() not in (1, 2, 3, 4) or not any(tune.readframes(tune.getnframes())):
            raise ValueError("The shared end-card music is silent or has an invalid sample width.")
    return profile


def end_card_duration(platform):
    profile = load_profile()
    with wave.open(str(asset_path(profile["closing"]["end_card_tune"])), "rb") as tune:
        return tune.getnframes() / tune.getframerate() + platform["end_card_hold_seconds"]


def poem_path(slug):
    if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", slug):
        raise ValueError("Use a lowercase ASCII poem name separated by underscores.")
    if slug in {"poetry_studio", "assets"}:
        raise ValueError("This folder name is reserved.")
    return WORKSPACE / slug


def init_poem(slug, title, poem_file, audio_file):
    profile = check_profile()
    folder = poem_path(slug)
    if folder.exists():
        raise FileExistsError(f"Refusing to overwrite existing poem folder: {folder}")
    poem_file = Path(poem_file).resolve()
    audio_file = Path(audio_file).resolve()
    if not poem_file.is_file() or not audio_file.is_file():
        raise FileNotFoundError("Provide an existing UTF-8 poem file and audio recording.")
    text = poem_file.read_text(encoding="utf-8-sig")
    if not text.strip() or audio_file.stat().st_size == 0:
        raise ValueError("Poem and narration must not be empty.")
    folder.mkdir()
    (folder / "poem.txt").write_text(text, encoding="utf-8")
    voice_name = f"{slug}_voiceover{audio_file.suffix.lower()}"
    shutil.copy2(audio_file, folder / voice_name)
    project = {
        "version": 1,
        "slug": slug,
        "title": title,
        "author": profile["author_bengali"],
        "profile": "../poetry_studio/profile.json",
        "poem": "poem.txt",
        "narration": voice_name,
        "status": "awaiting_alignment",
        "source_duration": None,
        "lead_in_seconds": 0,
        "lines": [],
        "stanzas": [],
        "outro": None,
        "reviews": {"alignment": False, "visuals": False, "audio": False},
    }
    (folder / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return folder


def main():
    parser = argparse.ArgumentParser(description="Purandar poetry-video project tools")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("check-profile")
    for action in ("build", "validate"):
        action_parser = subparsers.add_parser(action)
        action_parser.add_argument("folder")
        if action == "build":
            action_parser.add_argument("--review-draft", action="store_true", help="Render for review without claiming alignment approval.")
    transcription_parser = subparsers.add_parser("transcribe")
    transcription_parser.add_argument("folder")
    transcription_parser.add_argument("--download-model", action="store_true")
    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("slug")
    init_parser.add_argument("--title", required=True)
    init_parser.add_argument("--poem", required=True)
    init_parser.add_argument("--audio", required=True)
    args = parser.parse_args()
    if args.command == "check-profile":
        check_profile()
        print("Shared profile and assets validated.")
    elif args.command == "init":
        print(init_poem(args.slug, args.title, args.poem, args.audio))
    elif args.command == "build":
        from render import build

        print(json.dumps(build(args.folder, review_draft=args.review_draft), ensure_ascii=False, indent=2))
    elif args.command == "transcribe":
        from transcribe import transcribe

        print(transcribe(args.folder, download_model=args.download_model))
    else:
        from quality import verify_exports

        report = verify_exports(args.folder)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["status"] != "passed":
            raise SystemExit(2)


if __name__ == "__main__":
    main()