# Poetry Production Workspace

To start a new poem job, open the `purandar` folder as the VS Code workspace, open Chat's Agent picker, and select **Poetry Video Producer**. Attach or paste the complete Bengali poem and voiceover, then ask for YouTube and Reels versions. If the agent is not listed, confirm the workspace root is `purandar`, run **Developer: Reload Window**, then reopen the picker.

For Bengali poem/video requests, first read `poetry_studio/profile.json`, `poetry_studio/README.md`, and the workflow in `.github/agents/poetry-video-producer.agent.md`.

Use the shared `poetry_studio/studio.py` commands for new poems. Keep each poem's original text, narration, artwork, exports, and quality report in its own named folder. Do not copy poem-specific timing, retake cuts, titles, or visuals from `khali_chokhe_shopno` into another poem.

For every poem, organize final deliveries into separate `reels/`, `youtube/` (full video and thumbnail), and `youtube_short/` subfolders. Preserve root-level working files required by the existing renderer and validator; copy validated full exports into the delivery folders and verify byte-for-byte equality. Link to those organized deliveries. Do not migrate published files or overwrite existing deliveries without an explicit request.

Whenever a YouTube poem video is requested or produced, also create a companion portrait YouTube Short unless the user explicitly opts out. Follow the agent's companion Short workflow: a complete excerpt, unchanged approved narration speed, YouTube Subscribe card, full-poem call to action, bilingual upload description, and separate derivative quality report in the poem's `youtube_short/` folder. Use only the current poem's supplied full-video URL; if unavailable, mark it pending. Explain the manual YouTube Studio Related video setup for a clickable link.

The approved 0.80x narration speed, Bengali font, watermark, end cards, caption placement, and platform profiles live in `poetry_studio/profile.json`. Do not change them without user approval. Thumbnail branding is shared; thumbnail titles, hooks, and imagery must match each new poem.

Never alter a published poem's files while producing another one. Keep recordings local unless uploading them is explicitly authorized. Distinguish automated media checks from actual listening/visual review; save incomplete review status honestly instead of claiming synchronization or quality that was not verified. Do not publish videos automatically.