# Purandar Poetry Studio

## Start Here

1. Open the `purandar` folder itself in VS Code, not just a poem subfolder.
2. Open Chat and its Agent picker beside the prompt.
3. Select **Poetry Video Producer**.
4. Attach or paste the complete Bengali poem and narration, then send a request like:

> Produce `notun_kobita` from the attached poem and narration. Use the shared profile, one relevant scene per stanza, and export both platform videos with quality checks.

The agent file is `.github/agents/poetry-video-producer.agent.md`. If it is missing from the picker, make sure the opened workspace root is `purandar`, run **Developer: Reload Window** from the Command Palette, and check the Agent picker again. Select the custom agent explicitly; ordinary Copilot Chat will not automatically follow this complete workflow.

The agent prepares timing and poem-specific artwork, runs the producer, and reviews the outputs. It runs in your VS Code session, not as an unattended cloud service. It may ask for clarification when a recording's retakes or words cannot be aligned reliably.

Every YouTube production also includes a companion YouTube Short by default, unless you explicitly opt out. The agent chooses a complete excerpt, normally 45-60 seconds including its full-poem invitation and fixed portrait end card with shared instrumental outro tune, preserving the approved narration speed. Shorter poems stay naturally short. Supply the full poem's YouTube URL when available; otherwise the URL is marked pending, not invented.

## Shared Constants

`profile.json` is the single source of truth for:

- The profile's 0.80x value is available for explicitly requested speed changes; preserve a supplied recording's original speed unless the user asks otherwise. Record any requested change as `render_override.narration_speed` in that poem's manifest. Keep the shared profile unchanged. Subtitles use Galada for Bengali and Dancing Script for English, with the configured caption sizes and positions.
- Shared logo/watermark and fixed CTA cards featuring the approved edited photo in a gold-rimmed circle at one side, with balanced navy/gold styling, clear text and social identities, reusable in every poem and derivative.
- Social branding on every card: channel name `Purandar / পুরন্দর` (exact Bengali spelling); Instagram and YouTube ID `@iamthepurandar`; Facebook name `Purandar / পুরন্দর`.
- 1280x720 YouTube and 1080x1920 Instagram/Facebook portrait, 24 fps, H.264/AAC, fast-start MP4.
- Audible music below the voice, a separate recorded Bengali thank-you when present, and one shared instrumental tune on the final social card. The CTA is written on the card; do not speak or synthesize it.
- Thumbnail dimensions and brand reference. Each new poem still needs its own title, hook, and imagery.
- `metadata.default_video_hashtags` and `metadata.default_video_tags` are the default hashtag and tag sets to include in every video's upload metadata. Keep both sets intact and add poem-specific relevant hashtags/tags when appropriate.

For scene artwork, prioritize beautiful, polished, eye-soothing imagery; strong visuals are a key video hook. Use photorealistic cinematic stills by default, with lifelike adult characters, natural proportions and expressions, realistic textures, and carefully composed Bengali settings. Keep devotional depictions gracious, respectful, and fully clothed. Follow a different direction when the user explicitly requests it. Make original poem-specific compositions, keep recurring characters consistent within a poem, and do not copy text, watermarks, or social-media overlays from references.

The common CTA artwork lives in `assets/`: `youtube_end_card.png` (1280x720), `reels_end_card.png` (1080x1920), and `youtube_short_end_card.png` (1080x1920). All use `closing.social_cta.image`, currently `assets/purandar_profile_circle_source.jpg`, in a gold-rimmed circle and show the exact Bengali spelling `পুরন্দর`, shaped by Edge's Bengali font renderer. For the signature name, tagline, and video subtitles, use the shared **Dancing Script** English and **Galada** Bengali fonts from `closing.signature_fonts`; mixed-language subtitle lines switch fonts by script. Keep CTA copy and social handles in readable text. This pairing is common to every poem and platform. `assets/end_card_tune.wav` is a six-second crop (44.5s–50.5s) from `assets/nastelbom-cinematic-soundtrack-501710.mp3`, shared across platforms; the configured visual hold follows it, and no voice or TTS plays on the card. Verify music-use rights before publishing. Both signature fonts include their SIL Open Font License files in `assets/`. Old TTS WAV files remain archived but are not used by the shared renderer. YouTube videos and Shorts show the Subscribe text; Reels show the Instagram/Facebook Follow text. The Short card is selected by `platforms.youtube.portrait_end_card`. Every card displays all three account identities. Reuse these common files in every poem and requested variant; regenerate only if the user asks to change the shared card. `make_social_cards.py` reproduces the artwork without modifying the original photograph.

The written YouTube message asks viewers to like, comment, share, and subscribe to Purandar. The Reels message uses “follow” for Instagram/Facebook. All platform cards use the common gentle instrumental tune and configured short visual hold; do not add spoken CTA audio. A Bengali thank-you spoken in the poem's original recording remains untouched and precedes the final common card.

When Kali Ma appears or the user provides Kali references, favor a gracious, beautiful depiction with expressive eyes, traditional dark features, ornate gold crown and jewelry, and fully draped attire. Treat references as style guidance, not a source to copy.

`assets/` contains copies of the approved reference assets; the existing published poem was not moved or modified. Keep the font's OFL license with it. The supplied logo is the existing project recreation of the pasted reference, not a newly recovered original image.

`library/README.md` documents the shared audio pipeline and a labelled local
reference archive of generated Snehomoyee assets. It distinguishes reusable
production tools from poem-specific examples; use the approved assets in
`assets/` and this workflow for future poems.

## Commands

Run from the workspace root with Python 3.12 and the packages in `requirements.txt`:

```powershell
python poetry_studio/studio.py check-profile
python poetry_studio/studio.py init notun_kobita --title "নতুন কবিতা" --poem incoming_poem.txt --audio incoming_voice.aac
python poetry_studio/studio.py transcribe notun_kobita
python poetry_studio/studio.py build notun_kobita
python poetry_studio/studio.py validate notun_kobita
python -m unittest discover -s poetry_studio -p "test_*.py" -v
```

The **Test Poetry Studio** VS Code task also runs the real short-video smoke test in a temporary folder. It never writes into an existing poem project.

Microsoft Edge is used headlessly for the shared watermark, through Playwright. The common end-card tune is generated locally and contains no speech; archived TTS files are not used in current exports. Model downloads for local transcription do not require uploading your recording.

`init` copies inputs, refuses existing folders and unsafe slugs, and creates a draft manifest. A draft cannot build until its line timings, artwork, and reviewed alignment are supplied. `build` creates both full videos with the fixed shared social card and its common instrumental tune, plus an automated quality report; it does not transcribe, invent artwork, or create the companion YouTube Short by itself. The agent creates and checks the Short separately after the full exports.

For explicitly requested English projects, `render_override.font` may specify a
project-local `family`, `file`, and `license`; the shared font remains unchanged.
Set the manifest's `language` to `en` for English local transcription; omitted
languages retain Bengali (`bn`). Transcription caches are language-specific.
For a recorded Bengali outro, optional `outro_text` supplies poem-specific
subtitle wording without changing the shared profile. A silent
`visual_closing` may specify `image`, `text`, and positive `seconds`. Its image
must contain the requested text; it follows the narration (including any
recorded outro) before the platform action card and adds no speech or
subtitles. To inspect unapproved alignment, use
`build <folder> --review-draft`. This explicit review render preserves false
review flags and reports `review_required`; it is not publication approval.

`transcribe` keeps audio local, uses the already cached `large-v3-turbo` model, normalizes only a temporary ASR copy, and saves each chunk. If necessary, `--download-model` permits downloading the model; it does not upload audio. Transcription is fallible timing evidence and must be checked against the exact poem before populating the manifest.

## Manifest

The poem body in `poem.txt` must match the caption text, in order, ignoring only whitespace. Store the title separately. Source times refer to the supplied narration file before any explicitly requested speed transform. Preserve the supplied speed by default. `source_duration` is the measured end of the desired recording, excluding only confirmed trailing silence. The producer adds no arbitrary narration tail.

```json
{
  "version": 1,
  "slug": "notun_kobita",
  "title": "নতুন কবিতা",
  "author": "পুরন্দর",
  "profile": "../poetry_studio/profile.json",
  "poem": "poem.txt",
  "narration": "notun_kobita_voiceover.aac",
  "source_duration": 14.0,
  "lead_in_seconds": 1.0,
  "lines": [
    {"text": "প্রথম স্তবকের পঙ্‌ক্তি।", "source_start": 1.0, "source_end": 5.0, "stanza": 1},
    {"text": "দ্বিতীয় স্তবকের পঙ্‌ক্তি।", "source_start": 6.0, "source_end": 11.0, "stanza": 2}
  ],
  "stanzas": [
    {"id": 1, "image": "visuals/stanza_01.png"},
    {"id": 2, "image": "visuals/stanza_02.png"}
  ],
  "outro": {"source_start": 11.5, "source_end": 14.0},
  "reviews": {"alignment": true, "visuals": false, "audio": false}
}
```

Always provide `title.png` and `youtube_thumbnail.jpg`. If there is a matching recorded outro, provide `closing.png`; otherwise set `outro` to `null`. Use optional `music` for a project-local licensed track. Keep licenses/attributions in the poem folder. The built-in music is procedurally generated and normalized separately from speech.

## Deliverables And Review

Each poem folder contains originals, the exact text, manifest, storyboard, scene assets, alignment evidence, and these organized final deliveries:

```text
reels/
  <slug>_reels.mp4
youtube/
  <slug>_youtube.mp4
  youtube_thumbnail.jpg
  community_post.txt
youtube_short/
  <slug>_youtube_short.mp4
  upload_description.txt
  quality_report.json
```

The current shared renderer and validator still use `<slug>_youtube.mp4`, `<slug>_reels.mp4`, `youtube_thumbnail.jpg`, `<slug>.srt`, and `quality_report.json` at the poem root. Keep those working files in place. After validation, the agent copies finalized full exports and the thumbnail into the delivery folders and verifies byte-for-byte equality. Final responses link to the organized copies; copy failures are reported explicitly. Existing deliveries are not silently overwritten, and published poems are not reorganized unless explicitly requested.

When continuing an existing poem, inspect its current project and apply new user feedback to every affected export. The user may request extra, distinct versions—such as multiple Reels or Shorts split into parts, per-version thumbnails, or a separate `final_publish/` folder—in addition to the complete platform videos. These are poem-specific requests, not defaults; preserve existing deliveries unless replacement is explicitly requested, and validate every new or rebuilt version. The shared `build` command makes only the full YouTube and Reels videos, so requested multi-part variants need their own render and checks. Keep project-specific timing, speed, imagery, and ending choices out of the shared profile and other poems.

Upload just the chosen MP4; poem voice, music, watermark, subtitles, and the shared photo CTA card are embedded. The written social CTA is not spoken. Use the JPEG as the separate YouTube thumbnail.

Each poem also receives bilingual Bengali/English upload metadata with truthful, relevant titles, descriptions, tags and hashtags, social IDs, and a copyright notice for the user's original work. `youtube/community_post.txt` supplies a bilingual new-poem announcement, full-poem invitation, Instagram and YouTube IDs, and like/comment/share/subscribe request. Attach the current poem's `youtube/youtube_thumbnail.jpg` when posting manually. The announcement is for use after publication; replace its pending full-video URL before posting. Keep posting instructions separate from the copyable text, never invent a URL or imply that a draft has already been published, and do not claim rights in third-party assets.

The Short includes a full-poem CTA, your supplied video URL when available, and a bilingual title/description with hashtags in `youtube_short/upload_description.txt`. After uploading it, select the full poem in **YouTube Studio > Content > the Short > Related video** and save. This creates a clickable link in the Shorts player; plain description/comment URLs are not clickable. Related video requires advanced feature access and a public or unlisted video on your channel. Uploading and linking remain manual.

The derivative `youtube_short/quality_report.json` records its own duration, format, excerpt boundaries, decoding/frame checks, caption and end-card checks, and honest manual review status. Full-video validation does not validate the Short.

Automated validation checks text/timing coverage, scene inputs, thumbnail, output dimensions/fps/duration, decodable audio, nonblank stanza samples, the correct final social card and common tune duration. The expected video duration includes the instrumental end-card tune and configured hold, not spoken CTA. It cannot prove artistic quality, speech accuracy, perfect alignment, caption readability, rights ownership, or platform acceptance. Those need explicit review. `validate` exits 2 for `review_required`, nonzero for failure, and 0 only when automated checks pass AND alignment/visual/audio reviews are recorded as complete.

Platform limits and monetization policies may change; do not claim a format guarantees reach, acceptance, or monetization. Never shorten the full poem without approval merely to meet an upload-duration limit. The default companion Short is a separate excerpt, not a replacement for the complete video.

The original `khali_chokhe_shopno` scripts and exports remain a legacy reference. New poems use this shared workflow; no re-render or migration of the published poem was performed.