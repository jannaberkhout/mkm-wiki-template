---
name: transcribe-audio
description: Transcribe audio/video recordings (including hour-long meetings) from ../inbox/raw/ and turn them, or an existing meeting transcript, into a cleaned transcript plus structured summary. Called by ingest-note when it finds audio or a transcript.
---

# Skill: transcribe-audio

Turn a recording or transcript in `../inbox/raw/` into one markdown file with a **summary** and a **cleaned transcript**, ready for `ingest-note`. Everything happens locally in `../inbox/`; nothing is written to the wiki.

## When

`ingest-note` calls this skill (step 2b) as soon as `raw/` contains:

- **Audio or video**: `.m4a`, `.mp3`, `.wav`, `.mp4`, `.webm`, `.ogg`, `.flac` → do steps 1–4.
- **A transcript without audio** (export from a meeting tool as `.docx`, `.vtt`, `.txt`, or a `.md` with `context: transcript` and no `## Summary`) → skip step 1, start at step 2.

It can also be used on its own when the contributor only wants a recording transcribed.

## Requirements

- **`uv`** for the script (stdlib only, no Python packages needed).
- **A speech-to-text API** that accepts a multipart file upload with `POST /audio/transcriptions` and returns JSON with `text` and, ideally, timestamped `segments`. **No provider is configured by default**: the curator chooses one (a provider the team has approved, or a self-hosted server) and sets it. Configure it in `.env` in the repo root (gitignored) or in the environment:

  | Variable | Meaning | Default |
  |---|---|---|
  | `TRANSCRIBE_API_KEY` | API key (required) | — |
  | `TRANSCRIBE_API_URL` | full URL of the transcription endpoint (required) | — |
  | `TRANSCRIBE_MODEL` | model name (required) | — |
  | `TRANSCRIBE_LANGUAGE` | ISO code (`nl`, `en`, …); empty lets the model detect it | empty |
  | `TRANSCRIBE_AUTH_HEADER` | header for the key; `Authorization` is sent as `Bearer <key>`, any other name (for example `X-API-KEY`) with the bare key | `Authorization` |
  | `TRANSCRIBE_CHUNK_SECONDS` | length of the chunks for long recordings; lower it if the API limits audio length | `590` |

  A recording is sent to that provider, so check that it fits the team's agreements on privacy before using it (see `record-agreements`).
- **`ffmpeg`**: a system program that `uv` cannot install. Needed for recordings longer than about 15 minutes (splitting) and for video (`.mp4`, `.webm`). Without `ffmpeg` only audio up to 25 MB works. Check with `ffmpeg -version`; install: macOS `brew install ffmpeg`, Windows `winget install ffmpeg` (then reopen the terminal), Linux `sudo apt install ffmpeg`.

Check `ffmpeg` at the start of step 1 if the recording is long or a video; if it is missing, have the contributor install it first instead of letting a run fail.

## Input

- **Contributor name** for `contributor:` in the frontmatter (see `ingest-note`).
- **Context** (ask briefly if it does not come from the conversation): title or topic, participants with role/organization, and terms or names that occur often. Speech-to-text does not recognize speakers and often misspells proper names and jargon; this context is what makes the cleanup reliable.

## Steps

### 1. Transcribe (script)

Run from the repo root.

```bash
uv run .agents/skills/transcribe-audio/transcribe.py --dry-run                       # what is there, how long, how many chunks
uv run .agents/skills/transcribe-audio/transcribe.py --contributor <name>
```

- Recordings longer than about 15 minutes are cut with `ffmpeg` into chunks of 10 minutes (5 seconds overlap), transcribed per chunk and merged into one continuous timeline. An hour of audio is a bit over 6 requests and takes a few minutes.
- Intermediate results per chunk are in `../inbox/.transcribe-cache/`. If a chunk fails (network, API), run the command again: it resumes at that chunk. The cache disappears after a successful run.
- Result: `../inbox/raw/YYYY-MM-DD-<name>.md` with `type: meeting`, `context: transcript`, `share: approved`, one paragraph per minute with `[mm:ss]` (`[h:mm:ss]` after the first hour). The script then moves the audio to `../inbox/processed/`.
- `SKIPPED (...)` in the output: pass it on in the final report. Without `ffmpeg` only audio up to 25 MB works (see Requirements).
- This transcript has **no speakers**. Do not invent them; see step 2.

### 2. Clean the transcript

Read the whole transcript. Typical speech-to-text errors: jargon and proper names, a varying spelling of the same person or organization, and random CAPITALS.

- Correct clear recognition errors: jargon, names of organizations and people (one spelling, based on the contributor's context), random CAPITALS, split sentences.
- **Never rephrase and never leave anything out.** If in doubt, leave the text and put `[?]` after it.
- Keep the `[mm:ss]` timestamps intact; the summary refers to them.
- Speakers: only add them if the context makes them unambiguous (for example a conversation between two known participants with a clear turn order). Otherwise do not label; a transcript from a meeting tool already has them.
- Edit the transcript in place with Edit. The file in `raw/` is your own copy (the script made it); the audio is kept in `processed/`.
- Note at the bottom of the file, under `## Corrections`, briefly which terms/names you fixed.

### 3. Write the summary

Follow the structure and tone of `examples/summary.md`. Add at the top of the body, before the transcript:

```
## 💡 Key takeaways        3–5 numbered points: who, what, why, decision
## ✅ Action items          who + what + deadline; only what was really promised
## 💬 Small talk           short, everything outside the content
## 📄 Summary              by theme (### per theme), bullets with `mm:ss` pointing to the transcript
```

Rules:

- Only what was said. Copy amounts, dates and numbers as mentioned; if something is missing, it is not there.
- Dates in full, relative ones ("Friday") converted to a date based on the meeting date.
- Every bullet in `Summary` gets a timestamp, so the contributor can check it.
- If there is nothing under a heading (no action items, no small talk), leave the heading out.
- This is the raw file on the contributor's own machine; names may appear here. When ingesting into the wiki, the rules of `ingest-note` apply (no names in the body).

### 4. Set the structure and report back

The raw file gets this order: frontmatter, `# <title>`, summary (step 3), `## Transcript`, `## Corrections`. The frontmatter stays as the script wrote it (do not invent new fields); participants appear only in the body of the raw file.

Tell the contributor: file name, duration, number of chunks, which corrections are doubtful (`[?]`), and that the file is ready for `ingest-note`. Ask for a short check of the summary before it is ingested.

## Handover to ingest-note

After this skill `ingest-note` continues from step 3 with the file. In doing so:

- Use Key takeaways, Action items and Summary as the source for the wiki page; **never** copy Small talk.
- Replace names with roles ("the client's product owner"); names only in `contributed-by:`.
- Timestamps may stay as references; `sources:` points to the raw file (`raw/YYYY-MM-DD-<name>.md`).

## Edge cases

- **Silence or unreadable audio**: the script reports it; a silent stretch inside a long recording is not an error.
- **Very long recording (> 3 hours)**: works, but suggest the contributor checks the transcript before the summary is written.
- **Transcript already exists**: the script never overwrites; choose another name or remove the old file with the contributor's explicit permission.
- **Two transcripts of the same meeting** (for example from a meeting tool and your own recording): treat the meeting tool's transcript as the main source (it has speakers), the other only to resolve doubts; report the overlap.
- **API errors**: a 4xx error (wrong key, file too large, unknown model) does not get better by retrying; check the settings in `.env`. A network error or 5xx is retried three times by the script.
