import asyncio
import base64
import json
import math
import shutil
import subprocess
import tempfile
import unicodedata
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from quality import project_file, read_project, verify_exports
from studio import asset_path, end_card_duration, load_profile


def command(arguments, cwd=None):
    result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", *arguments], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr[-6000:])


def timecode(seconds, ass=False):
    scale = 100 if ass else 1000
    ticks = round(seconds * scale)
    hours, ticks = divmod(ticks, 3600 * scale)
    minutes, ticks = divmod(ticks, 60 * scale)
    seconds, fraction = divmod(ticks, scale)
    return f"{hours}:{minutes:02}:{seconds:02}.{fraction:02}" if ass else f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"


def caption_text(text, limit):
    rows = []
    row = ""
    for word in text.split():
        candidate = f"{row} {word}".strip()
        if row and len(candidate) > limit:
            rows.append(row)
            row = word
        else:
            row = candidate
    if row:
        rows.append(row)
    return r"\N".join(rows).replace("{", "(").replace("}", ")")


def styled_caption_text(text, english_family, bengali_family):
    rows = []
    for row in text.split(r"\N"):
        scripts = []
        for character in row:
            category = unicodedata.category(character)
            if "\u0980" <= character <= "\u09ff":
                scripts.append("bengali")
            elif character.isalnum() or category.startswith("M"):
                scripts.append("english")
            else:
                scripts.append("neutral")
        for index, character in enumerate(row):
            if scripts[index] == "neutral":
                previous = next((scripts[pos] for pos in range(index - 1, -1, -1)
                                 if scripts[pos] != "neutral"), None)
                following = next((scripts[pos] for pos in range(index + 1, len(row))
                                  if scripts[pos] != "neutral"), None)
                scripts[index] = previous or following or "english"
        parts = []
        start = 0
        while start < len(row):
            script = scripts[start]
            end = start + 1
            while end < len(row) and scripts[end] == script:
                end += 1
            family = bengali_family if script == "bengali" else english_family
            parts.append(f"{{\\fn{family}}}{row[start:end]}")
            start = end
        rows.append("".join(parts))
    return r"\N".join(rows)


def captions(project, profile, platform, path):
    width = platform["width"]
    events = []
    speed = profile["speed"]
    lead = project.get("lead_in_seconds", 0)
    signature_fonts = profile["closing"]["signature_fonts"]
    english_family = project.get("render_override", {}).get("font", {}).get(
        "family", signature_fonts["english"]["family"]
    )
    bengali_family = signature_fonts["bengali"]["family"]
    for line in project["lines"]:
        events.append((lead + line["source_start"] / speed, lead + line["source_end"] / speed, line["text"]))
    for intro in project.get("intro_scenes", []):
        if intro.get("text"):
            events.append((lead + intro["source_start"] / speed, lead + intro["source_end"] / speed, intro["text"]))
    if project.get("outro"):
        outro = project["outro"]
        outro_text = project.get("outro_text", profile["closing"]["text"])
        events.append((lead + outro["source_start"] / speed, lead + outro["source_end"] / speed, outro_text))
    header = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {platform['height']}\nWrapStyle: 0\n"
        "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV\n"
        f"Style: Default,{english_family},{platform['caption_size']},&H00FFF4DC,&H80202020,&H900E1B23,3,1,0,2,60,60,0\n"
        "[Events]\nFormat: Layer,Start,End,Style,Text\n"
    )
    text = header + "\n".join(
        f"Dialogue: 0,{timecode(start, True)},{timecode(end, True)},Default,"
        f"{{\\an2\\pos({width // 2},{platform['caption_bottom']})}}"
        f"{styled_caption_text(caption_text(content, platform['caption_max_chars']), english_family, bengali_family)}"
        for start, end, content in events
    )
    path.write_text(text, encoding="utf-8-sig")
    return "\n\n".join(f"{index}\n{timecode(start)} --> {timecode(end)}\n{content}" for index, (start, end, content) in enumerate(events, 1)) + "\n"


def write_music(duration, path, rate):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(rate)
        chords = [(146.83, 174.61, 220.0), (116.54, 146.83, 174.61), (130.81, 164.81, 196.0), (110.0, 146.83, 174.61)]
        for section in range(math.ceil(duration / 8)):
            length = min(8.0, duration - section * 8)
            time = np.arange(round(length * rate)) / rate
            envelope = np.minimum(1, time / 1.5) * np.minimum(1, (length - time) / 1.5)
            signal = sum(np.sin(2 * np.pi * frequency * time) for frequency in chords[section % 4]) * envelope * 0.018
            signal *= np.minimum(1, (duration - section * 8 - time) / 2)
            stereo = np.stack((signal, signal * 0.96), axis=1)
            output.writeframes(np.clip(stereo * 32767, -32768, 32767).astype("<i2").tobytes())


async def raster_watermark(path, profile):
    from playwright.async_api import async_playwright

    encoded = base64.b64encode(asset_path(profile["watermark"]).read_bytes()).decode("ascii")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = await browser.new_page(viewport={"width": 170, "height": 162})
            await page.set_content(f'<style>html,body{{margin:0;background:transparent}}</style><img width="170" height="162" src="data:image/svg+xml;base64,{encoded}">')
            await page.locator("img").evaluate("image => image.decode()")
            await page.screenshot(path=str(path), omit_background=True)
        finally:
            await browser.close()


def build(folder, review_draft=False):
    folder = Path(folder).resolve()
    project, profile = read_project(folder)
    overrides = project.get("render_override", {})
    speed = overrides.get("narration_speed", profile["speed"])
    audio = profile["audio"]
    if "music_lufs" in overrides:
        audio = {**audio, "music_lufs": overrides["music_lufs"]}
    if speed != profile["speed"] or audio is not profile["audio"]:
        profile = {**profile, "speed": speed, "audio": audio}
    lead = project.get("lead_in_seconds", 0)
    poem_end = lead + project["source_duration"] / speed
    if project.get("reviews", {}).get("alignment") is not True and not review_draft:
        raise ValueError("Review source line timings and retakes before building.")
    source = project_file(folder, project["narration"])
    with tempfile.TemporaryDirectory() as temp_dir:
        temp = Path(temp_dir)
        fonts = temp / "fonts"
        fonts.mkdir()
        signature_fonts = profile["closing"]["signature_fonts"]
        english_font = overrides.get("font", signature_fonts["english"])
        english_font_path = (
            project_file(folder, english_font["file"])
            if "font" in overrides
            else asset_path(english_font["file"])
        )
        shutil.copy2(english_font_path, fonts / Path(english_font["file"]).name)
        bengali_font = signature_fonts["bengali"]
        shutil.copy2(asset_path(bengali_font["file"]), fonts / Path(bengali_font["file"]).name)
        asyncio.run(raster_watermark(temp / "watermark.png", profile))
        voice = temp / "voice.wav"
        command(["-y", "-i", str(source), "-af",
                 f"atrim=end={project['source_duration']},asetpts=PTS-STARTPTS,atempo={speed},highpass=f=65,loudnorm=I={audio['voice_lufs']}:TP={audio['true_peak_db']}:LRA=11,adelay={round(lead * 1000)}:all=1",
                 "-ar", str(audio["sample_rate"]), "-ac", "2", str(voice)])
        scenes = []
        for intro in project.get("intro_scenes", []):
            start = lead + intro["source_start"] / speed
            scenes.append((start, intro))
        title_start = lead + project.get("title_start_source", 0) / speed
        scenes.append((title_start, {
            "image": "title.png",
            "image_portrait": project.get("title_portrait", "title.png"),
        }))
        for scene in project["stanzas"]:
            start = lead + next(line["source_start"] for line in project["lines"] if line["stanza"] == scene["id"]) / speed
            scenes.append((start, scene))
        if project.get("outro"):
            outro = project["outro"]
            scenes.append((lead + outro["source_start"] / speed, {
                "image": "closing.png",
                "image_portrait": outro.get("image_portrait", "closing.png"),
            }))
        closing = project.get("visual_closing")
        action_start = poem_end
        if closing:
            scenes.append((poem_end, {
                "image": closing["image"],
                "image_portrait": closing.get("image_portrait", closing["image"]),
            }))
            action_start += closing["seconds"]
        scenes = [(start, image) for index, (start, image) in enumerate(scenes) if index + 1 == len(scenes) or scenes[index + 1][0] > start]
        for name, platform in profile["platforms"].items():
            platform_scenes = []
            for start, scene in scenes:
                if isinstance(scene, dict):
                    relative = scene.get("image_portrait") if name == "reels" else scene.get("image")
                    relative = relative or scene["image"]
                    image = project_file(folder, relative)
                else:
                    image = scene
                platform_scenes.append((start, image))
            fps = profile["video"]["fps"]
            total = action_start + end_card_duration(platform)
            end_card = asset_path(platform["end_card"])
            end_card_tune = asset_path(profile["closing"]["end_card_tune"])
            timeline = [*platform_scenes, (action_start, end_card)]
            clips = []
            for index, (start, image) in enumerate(timeline):
                end = timeline[index + 1][0] if index + 1 < len(timeline) else total
                count = round(end * fps) - round(start * fps)
                if count <= 0:
                    raise ValueError("Scene duration is shorter than one frame.")
                output = temp / f"{name}_{index}.mp4"
                width, height = platform["width"], platform["height"]
                if index == len(timeline) - 1:
                    visual = f"[0:v]scale={width}:{height},setsar=1[v]"
                else:
                    visual = (
                        "[0:v]split[bg0][fg0];"
                        f"[bg0]scale={width}:{height}:force_original_aspect_ratio=increase,"
                        f"crop={width}:{height},boxblur=24:2,eq=brightness=0.04:contrast=0.94:saturation=0.82[bg];"
                        f"[fg0]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
                        "[bg][fg]overlay=(W-w)/2:(H-h)/2[art];"
                        "[1:v]format=rgba,colorchannelmixer=aa=0.72[logo];"
                        "[art][logo]overlay=18:14,setsar=1[v]"
                    )
                arguments = ["-y", "-loop", "1", "-framerate", str(fps), "-i", str(image)]
                if index != len(timeline) - 1:
                    arguments += ["-i", str(temp / "watermark.png")]
                command([*arguments, "-filter_complex", visual, "-map", "[v]", "-frames:v", str(count),
                         "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(output)])
                clips.append(output)
            (temp / "clips.txt").write_text("".join(f"file '{clip.name}'\n" for clip in clips), encoding="ascii")
            command(["-y", "-f", "concat", "-safe", "0", "-i", "clips.txt", "-c", "copy", "picture.mp4"], cwd=temp)
            srt = captions(project, profile, platform, temp / "captions.ass")
            (folder / f"{project['slug']}.srt").write_text(srt, encoding="utf-8-sig")
            music = project_file(folder, project["music"]) if project.get("music") else temp / "music.wav"
            if not project.get("music"):
                write_music(total, music, audio["sample_rate"])
            video_settings = profile["video"]
            mix = (
                f"[0:v]ass=filename='captions.ass':fontsdir='fonts'[v];"
                f"[1:a]apad,atrim=duration={total}[poem];"
                f"[3:a]loudnorm=I={profile['closing']['end_card_tune_lufs']}:TP=-6:LRA=7,"
                f"afade=t=in:st=0:d=1.25,afade=t=out:st={max(0, end_card_duration(platform) - platform['end_card_hold_seconds'] - 1)}:d=1,"
                f"adelay={round(action_start * 1000)}:all=1,aresample=async=1:first_pts=0,"
                f"apad,atrim=duration={total}[card_tune];"
                f"[2:a]loudnorm=I={audio['music_lufs']}:TP=-6:LRA=7,"
                f"afade=t=out:st={max(0, action_start - 1.5)}:d=1.5[music];"
                "[poem][music]amix=inputs=2:duration=first:normalize=0[base];"
                "[base][card_tune]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.96[a]"
            )
            result = temp / f"final_{name}.mp4"
            command(["-y", "-i", "picture.mp4", "-i", str(voice), "-stream_loop", "-1", "-i", str(music),
                     "-i", str(end_card_tune),
                     "-filter_complex", mix, "-map", "[v]", "-map", "[a]", "-t", str(round(total * fps) / fps),
                     "-c:v", video_settings["codec"], "-preset", video_settings["preset"], "-crf", str(video_settings["crf"]),
                     "-pix_fmt", video_settings["pixel_format"], "-r", str(fps), "-c:a", "aac", "-b:a", audio["bitrate"],
                     "-ar", str(audio["sample_rate"]), "-movflags", "+faststart", str(result)], cwd=temp)
            shutil.copy2(result, folder / f"{project['slug']}_{name}.mp4")
    return verify_exports(folder)