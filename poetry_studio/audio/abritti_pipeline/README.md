# Abritti audio pipeline

A local, CPU-only post-processing pipeline. It turns a raw Bengali TTS (or plain) poem recording into a warm, intimate Kolkata-style *abritti* recitation. Everything runs offline; nothing is uploaded.

## Setup (Windows 11, PowerShell)

```powershell
cd poetry_studio\audio\abritti_pipeline
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Dependencies: numpy, scipy, soundfile, soxr, librosa, pedalboard (Rubber Band time/pitch + effects), pyloudnorm (optional; without it the pipeline falls back to peak normalization). No GPU and no PyTorch.

## Usage

```powershell
# Basic (auto-detects input.wav / input.mp3 and poem.txt in the current folder or the workspace root)
.\.venv\Scripts\python.exe process_poem.py --input input.wav --poem poem.txt --output final_recitation.wav

# A/B comparison: also writes final_recitation_expressive.wav and final_recitation_clean.wav
.\.venv\Scripts\python.exe process_poem.py --input input.wav --poem poem.txt --output final_recitation.wav --export-comparison

# Background music bed with auto-ducking
.\.venv\Scripts\python.exe process_poem.py --input input.wav --poem poem.txt --ambient esraj.wav --output final_recitation.wav

# Stronger prosody, a different reproducible variation
.\.venv\Scripts\python.exe process_poem.py --input input.wav --poem poem.txt --expressiveness medium --seed 7

# No poem text: infer line/stanza breaks from the original pauses
.\.venv\Scripts\python.exe process_poem.py --input input.mp3 --no-poem
```

Run commands from this shared pipeline folder, or provide absolute paths for
inputs and outputs. Keep poem recordings and outputs in that poem's folder,
not in this shared tool directory.

`poem.txt` must be UTF-8. A single newline is a line break; a blank line is a stanza break. Include any spoken title or outro (for example `ধন্যবাদ... আমি পুরন্দর`) as its own stanza so the alignment matches what is actually spoken.

| Option | Default | Meaning |
|---|---|---|
| `--expressiveness` | `subtle` | `subtle`, `medium`, or `off` (no prosody changes) |
| `--seed` | `42` | Makes prosody, pause, and room-tone choices reproducible |
| `--tone` | `standard` | `standard` = the spec EQ chain; `soft` = darker, gentler voice (see below) |
| `--room-tone-db` | `-58` | Room-tone floor measured in the final pauses (-56 to -60) |
| `--lead-in-seconds` | `0.50` | Lead-in room tone before the poem |
| `--tail-seconds` | `1.20` | Room tone after the final phrase |
| `--stanza-pause-seconds` | natural range | Exact pause after each stanza when supplied |
| `--target-lufs` | `-16` | Integrated loudness target |
| `--peak-only` | off | Peak-normalize to `--peak-dbfs` instead of LUFS |
| `--peak-dbfs` | `-1.5` | True ceiling; never exceeded |
| `--top-db` | `35` | Silence threshold (dB below peak) for phrase detection |

## Pipeline stages

1. **`text_aligner.py`** detects speech phrases with `librosa.effects.split`. With a poem, it uses dynamic programming to match each pause to the line/stanza boundaries by cumulative text length and pause length. Each phrase gets one of four roles: mid-line, line end, stanza end, or final. Without a poem, it treats every pause of 0.22 s or more as a line break and finds stanza breaks by clustering the longer pauses.
2. **`prosody_humanizer.py`** applies formant-preserving Rubber Band time and pitch micro-variation per phrase.
   - Rate stays within 0.96–1.03×; stanza ends and the final line slow to 0.95–0.97×.
   - Pitch varies by ±0.15 (subtle) or ±0.35 (medium) semitones, as a smooth seeded walk rather than random jitter.
   - Stanza ends glide down -0.25 to -0.40 semitones.
   - Every phrase edge gets a 25 ms cosine fade.
3. **`pause_shaper.py`** rebuilds the timeline and fills the pauses with continuous pink room tone, calibrated so the final floor measures `--room-tone-db`.
   - Line breaks: 0.40–0.55 s.
   - Stanza breaks: 0.95–1.25 s.
   - Lead-in: 0.50 s; tail: 1.20 s.
   - Longer original pauses map to longer new ones.
   - The lead-in, tail, and stanza-break duration can be overridden per run; line and intra-line pauses remain natural.
4. **`master_voice.py`** runs the mastering chain:
   1. High-pass at 80 Hz.
   2. +2 dB at 180 Hz (Q 1.0).
   3. -2 dB at 3.5 kHz (Q 1.5).
   4. Low-pass at 11.5 kHz.
   5. Compressor: -18 dB, 2.2:1, 15/120 ms.
   6. Small-room reverb: room 0.14, damping 0.72, wet 0.07, dry 0.93.

   Loudness is then normalized to -16 LUFS. A gain-reduction-only lookahead limiter and a hard clip keep the peak at or below -1.5 dBFS.

   `--tone soft` swaps in a gentler chain:
   - +2.5 dB at 200 Hz;
   - -3.5 dB at 3.2 kHz;
   - -3 dB sibilance cut at 6.8 kHz;
   - -2 dB high shelf from 5 kHz;
   - low-pass at 9.5 kHz;
   - a slower, softer compressor (-20 dB, 2:1, 25/160 ms);
   - slightly darker reverb.
5. **`mix_ambient.py`** (only with `--ambient`) loops the music with crossfades or trims it to length, then fades it in over 2 s and out over 3 s.
   - Under speech, the music sits about 25 dB below the voice.
   - It swells by +3 dB in stanza pauses and the lead-in/tail, and by +1 dB in line pauses.
   - The result is re-levelled to the same loudness and ceiling.
6. **`process_poem.py`** is the CLI. It writes `<output>.wav` plus `<output>_report.json`, which contains the detected phrases and roles, pause plan, loudness, peak, limiter gain reduction, room-tone floor, and timings.

## Verification

```powershell
.\.venv\Scripts\python.exe verify_pipeline.py
```

The verification script uses `input.wav` if it exists; otherwise it generates a temporary synthetic speech-like poem with a known structure, plus an ambient pad. It runs `subtle` with `--export-comparison`, `medium`, `off` with `--no-poem`, and an ambient mix with `--peak-only`. For each run it checks:

- no runtime errors and no NaN values;
- peak at or below -1.5 dBFS, with no clipping;
- room-tone floor between -56 and -60 dBFS;
- the expected line and stanza structure;
- the comparison files exist.

Temporary files are removed afterwards. The script prints `VERIFICATION PASSED` on success.

This speech-humanization pipeline is not key-locked musical autotune. It uses subtle, formant-preserving pitch contours; `--tone soft` changes the voice colour and sibilance.

Automated checks are not a listening test. Always A/B the `_clean` and `_expressive` files by ear before using a result.
