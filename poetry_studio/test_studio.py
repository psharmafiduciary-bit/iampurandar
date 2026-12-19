import json
import os
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import studio
from studio import end_card_duration
from quality import project_file, read_project
from render import captions


def fixture(folder):
    profile = studio.check_profile()
    text = "প্রথম পঙ্‌ক্তি।\n\nদ্বিতীয় পঙ্‌ক্তি।"
    (folder / "poem.txt").write_text(text, encoding="utf-8")
    with wave.open(str(folder / "voice.wav"), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(bytes(16000 * 2 * 2))
    for index, name in enumerate(("title.png", "one.png", "two.png", "youtube_thumbnail.jpg")):
        image = Image.new("RGB", (1280, 720), (30 + index * 30, 80, 110))
        draw = ImageDraw.Draw(image)
        draw.rectangle((100, 100, 580 + index * 80, 500), fill=(220, 180, 90))
        image.save(folder / name)
    project = {
        "slug": "test_poem", "title": "পরীক্ষা", "profile": "../poetry_studio/profile.json",
        "poem": "poem.txt", "narration": "voice.wav", "source_duration": 2.0,
        "lead_in_seconds": 0.2,
        "lines": [
            {"text": "প্রথম পঙ্‌ক্তি।", "source_start": 0.2, "source_end": 0.8, "stanza": 1},
            {"text": "দ্বিতীয় পঙ্‌ক্তি।", "source_start": 1.0, "source_end": 1.8, "stanza": 2},
        ],
        "stanzas": [{"id": 1, "image": "one.png"}, {"id": 2, "image": "two.png"}],
        "outro": None, "reviews": {"alignment": True, "visuals": False, "audio": False},
    }
    save(folder, project)
    return project, profile


def save(folder, project):
    (folder / "project.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")


class StudioTests(unittest.TestCase):
    def test_shared_profile(self):
        profile = studio.check_profile()
        self.assertEqual(profile["speed"], 0.8)
        self.assertEqual(profile["font"]["family"], "Noto Serif Bengali")
        self.assertEqual(profile["social"]["accounts"]["instagram"]["id"], "iamthepurandar")
        self.assertEqual(profile["social"]["accounts"]["youtube"]["id"], "iamthepurandar")
        self.assertEqual(profile["social"]["display_name"], "Purandar / পুরন্দর")
        self.assertEqual(profile["social"]["accounts"]["facebook"]["display_name"], "Purandar / পুরন্দর")
        self.assertEqual(profile["author_bengali"], "পুরন্দর")
        self.assertEqual(profile["social"]["display_name"], "Purandar / পুরন্দর")
        self.assertEqual(profile["closing"]["social_cta"]["audio"], "instrumental_music_only")
        self.assertEqual(profile["closing"]["end_card_tune"], "assets/end_card_tune.wav")
        self.assertEqual(profile["closing"]["end_card_tune_source_start_seconds"], 44.5)
        self.assertEqual(profile["closing"]["end_card_tune_duration_seconds"], 6)
        self.assertEqual(profile["closing"]["signature_fonts"]["english"]["family"], "Dancing Script")
        self.assertEqual(profile["closing"]["signature_fonts"]["bengali"]["family"], "Galada")
        self.assertEqual(end_card_duration(profile["platforms"]["youtube"]), 7.5)
        self.assertEqual(end_card_duration(profile["platforms"]["reels"]), 7.5)
        self.assertNotIn("end_card_audio", profile["platforms"]["youtube"])

    def test_subtitle_font_follows_script(self):
        profile = studio.check_profile()
        project = {
            "lines": [{"text": "বাংলা English", "source_start": 0.0, "source_end": 1.0}],
            "outro": None,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "captions.ass"
            captions(project, profile, profile["platforms"]["youtube"], path)
            ass = path.read_text(encoding="utf-8-sig")
        self.assertIn("Style: Default,Dancing Script,", ass)
        self.assertIn(r"{\fnGalada}বাংলা ", ass)
        self.assertIn(r"{\fnDancing Script}English", ass)

    def test_project_specific_outro_text_is_used_for_subtitles(self):
        profile = studio.check_profile()
        project = {
            "lines": [{"text": "বাংলা", "source_start": 0.0, "source_end": 1.0}],
            "outro": {"source_start": 1.2, "source_end": 1.8},
            "outro_text": "ধন্যবাদ...\nআমি পুরন্দর",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "captions.ass"
            srt = captions(project, profile, profile["platforms"]["youtube"], path)
            ass = path.read_text(encoding="utf-8-sig")
        self.assertIn("ধন্যবাদ...\nআমি পুরন্দর", srt)
        self.assertIn("ধন্যবাদ...", ass)
        self.assertNotIn(profile["closing"]["text"], srt)

    def test_spoken_intro_scene_text_is_subtitled(self):
        profile = studio.check_profile()
        project = {
            "lines": [],
            "intro_scenes": [{
                "source_start": 0.0,
                "source_end": 3.0,
                "text": "শহরের কোলাহল ছেড়ে গ্রামের স্টেশনে নামতেই।",
            }],
            "outro": None,
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "captions.ass"
            srt = captions(project, profile, profile["platforms"]["youtube"], path)
        self.assertIn("00:00:00,000 --> 00:00:03,750", srt)
        self.assertIn("শহরের কোলাহল ছেড়ে গ্রামের স্টেশনে নামতেই।", srt)

    def test_workspace_agent_frontmatter(self):
        import yaml

        path = studio.WORKSPACE / ".github" / "agents" / "poetry-video-producer.agent.md"
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        metadata = yaml.safe_load(text.split("---", 2)[1])
        self.assertEqual(metadata["name"], "Poetry Video Producer")
        self.assertTrue(metadata["user-invocable"])
        self.assertIn("execute", metadata["tools"])
        self.assertIn("Bengali", metadata["description"])

    def test_circular_photo_preserves_background_outside_round_frame(self):
        from make_social_cards import circular_photo

        image = Image.new("RGB", (240, 240), (10, 20, 30))
        photo = Image.new("RGB", (160, 200), (210, 80, 60))
        circular_photo(image, photo, 70, 70, 100)
        self.assertEqual(image.getpixel((70, 70)), (10, 20, 30))
        self.assertEqual(image.getpixel((120, 120)), (210, 80, 60))

    def test_landscape_asset_is_rejected_as_portrait_subscribe_card(self):
        profile = studio.load_profile()
        profile["platforms"]["youtube"]["portrait_end_card"] = profile["platforms"]["youtube"]["end_card"]
        with patch.object(studio, "load_profile", return_value=profile):
            with self.assertRaisesRegex(ValueError, "Portrait end card dimensions"):
                studio.check_profile()

    def test_transcription_is_local_and_resumable(self):
        from transcribe import transcribe

        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            fixture(folder)
            word = types.SimpleNamespace(start=0.1, end=0.6, word=" পরীক্ষা")
            segment = types.SimpleNamespace(words=[word])
            with patch("faster_whisper.WhisperModel") as model:
                model.return_value.transcribe.return_value = (iter([segment]), None)
                path = transcribe(folder)
                model.assert_called_once_with("large-v3-turbo", device="cpu", compute_type="int8", local_files_only=True)
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["status"], "complete")
                self.assertEqual(len(saved["segments"]), 1)
                transcribe(folder)
                self.assertEqual(model.call_count, 1)
                self.assertEqual(model.return_value.transcribe.call_args.kwargs["language"], "bn")
                project = json.loads((folder / "project.json").read_text(encoding="utf-8"))
                project["language"] = "en"
                save(folder, project)
                model.return_value.transcribe.return_value = (iter([segment]), None)
                transcribe(folder)
                self.assertEqual(model.call_count, 2)
                self.assertEqual(model.return_value.transcribe.call_args.kwargs["language"], "en")
                self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["language"], "en")

    def test_safe_paths(self):
        for slug in ("../escape", "two words", "poetry_studio", "C:\\bad"):
            with self.assertRaises(ValueError):
                studio.poem_path(slug)
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaises(ValueError):
                project_file(Path(temp_dir), "../escape.png")

    def test_init_preserves_inputs_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            text = "আমার কবিতা।\n"
            (root / "input.txt").write_text(text, encoding="utf-8")
            (root / "input.aac").write_bytes(b"original test audio")
            with patch.object(studio, "WORKSPACE", root):
                folder = studio.init_poem("new_poem", "কবিতা", root / "input.txt", root / "input.aac")
                self.assertEqual((folder / "poem.txt").read_text(encoding="utf-8"), text)
                self.assertEqual((folder / "new_poem_voiceover.aac").read_bytes(), b"original test audio")
                self.assertEqual(json.loads((folder / "project.json").read_text(encoding="utf-8"))["reviews"]["audio"], False)
                with self.assertRaises(FileExistsError):
                    studio.init_poem("new_poem", "কবিতা", root / "input.txt", root / "input.aac")

    def test_manifest_validation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            project, _ = fixture(folder)
            self.assertEqual(read_project(folder)[0]["slug"], "test_poem")
            project["lines"][1]["source_start"] = 0.3
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "timing"):
                read_project(folder)

    def test_missing_text_or_scene_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            project, _ = fixture(folder)
            project["lines"][0]["text"] = "অন্য কথা।"
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "every word"):
                read_project(folder)
            project, _ = fixture(folder)
            project["stanzas"].pop()
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "stanza"):
                read_project(folder)

    def test_project_font_and_silent_closing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            project, shared = fixture(folder)
            (folder / "font.ttf").write_bytes(studio.asset_path(shared["font"]["file"]).read_bytes())
            (folder / "license.txt").write_text("Test font license", encoding="utf-8")
            font = {"family": shared["font"]["family"], "file": "font.ttf", "license": "license.txt"}
            project["render_override"] = {"font": font, "narration_speed": 0.95}
            project["visual_closing"] = {"image": "one.png", "text": "Thank You", "seconds": 4}
            save(folder, project)
            loaded, profile = read_project(folder)
            self.assertEqual(profile["font"], font)
            self.assertEqual(shared["speed"], 0.8)
            project["visual_closing"]["seconds"] = -1
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "seconds"):
                read_project(folder)
            project["visual_closing"]["seconds"] = 4
            project["outro"] = {"source_start": 1.8, "source_end": 2.0}
            project["outro_text"] = "ধন্যবাদ...\nআমি পুরন্দর"
            (folder / "closing.png").write_bytes((folder / "one.png").read_bytes())
            save(folder, project)
            loaded, _ = read_project(folder)
            self.assertEqual(loaded["outro_text"], "ধন্যবাদ...\nআমি পুরন্দর")
            project["outro"] = None
            project.pop("outro_text")
            project["render_override"]["font"]["file"] = "../outside.ttf"
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "inside"):
                read_project(folder)

    @unittest.skipUnless(os.environ.get("STUDIO_RENDER_TEST") == "1", "Set STUDIO_RENDER_TEST=1 for the short real-video smoke test")
    def test_real_render_and_review_gate(self):
        from quality import verify_exports
        from render import build

        with tempfile.TemporaryDirectory() as temp_dir:
            folder = Path(temp_dir)
            project, _ = fixture(folder)
            report = build(folder)
            self.assertEqual(report["status"], "review_required")
            self.assertEqual(set(report["manual_review_required"]), {"audio", "visuals"})
            for name in ("youtube", "reels"):
                self.assertTrue((folder / f"test_poem_{name}.mp4").is_file())
            self.assertIn("প্রথম পঙ্‌ক্তি।", (folder / "test_poem.srt").read_text(encoding="utf-8-sig"))
            project["reviews"] = {"alignment": True, "visuals": True, "audio": True}
            save(folder, project)
            self.assertEqual(verify_exports(folder)["status"], "passed")
            project["reviews"]["alignment"] = False
            project["visual_closing"] = {"image": "one.png", "text": "Thank You", "seconds": 0.5}
            project["render_override"] = {"narration_speed": 0.95, "font": {
                "family": "Noto Serif Bengali", "file": "caption.ttf", "license": "font-license.txt",
            }}
            (folder / "caption.ttf").write_bytes(studio.asset_path("assets/NotoSerifBengali.ttf").read_bytes())
            (folder / "font-license.txt").write_text("Test license", encoding="utf-8")
            save(folder, project)
            with self.assertRaisesRegex(ValueError, "Review"):
                build(folder)
            draft = build(folder, review_draft=True)
            self.assertEqual(draft["status"], "review_required")
            self.assertIn("alignment", draft["manual_review_required"])
            self.assertAlmostEqual(
                draft["automated_checks"]["youtube"]["duration"],
                0.2 + 2 / 0.95 + 0.5 + end_card_duration(studio.check_profile()["platforms"]["youtube"]),
                delta=0.25,
            )


if __name__ == "__main__":
    unittest.main()