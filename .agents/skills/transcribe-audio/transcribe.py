#!/usr/bin/env python3
"""Transcribe audio/video files in ../inbox/raw/ to markdown. See SKILL.md.

    uv run .agents/skills/transcribe-audio/transcribe.py --contributor jan
    uv run .agents/skills/transcribe-audio/transcribe.py --dry-run

For every audio file in ../inbox/raw/ this writes a transcript
../inbox/raw/YYYY-MM-DD-<name>.md (type: meeting, share: approved) and, once that
succeeded, moves the audio to ../inbox/processed/. Files that fail stay in raw/
and are reported as SKIPPED. Nothing is ever deleted and an existing transcript
is never overwritten.

Long recordings (a meeting of an hour or more) are cut with ffmpeg into chunks of
CHUNK_SECONDS with a small overlap. Each chunk is transcribed on its own (and cached
in ../inbox/.transcribe-cache/ so a failed run resumes where it stopped); the
timestamps are stitched back together into one continuous timeline. ffmpeg is a
system program (not installable through uv): macOS `brew install ffmpeg`, Windows
`winget install ffmpeg`. Without it only audio files below MAX_BYTES can be
transcribed, and video (.mp4/.webm) not at all.

Provider: any speech-to-text API that accepts a multipart file upload with
`POST /audio/transcriptions` and returns JSON with `text` and, ideally, timestamped
`segments`. Configure it in `.env` in the repo root or in the
environment; see the table in SKILL.md:

    TRANSCRIBE_API_KEY      required
    TRANSCRIBE_API_URL      required: full URL of the transcription endpoint
    TRANSCRIBE_MODEL        required: model name
    TRANSCRIBE_LANGUAGE     ISO code such as nl or en; empty = let the model detect it
    TRANSCRIBE_AUTH_HEADER  default Authorization (sent as `Bearer <key>`); any other
                            header name (for example X-API-KEY) is sent with the bare key
    TRANSCRIBE_CHUNK_SECONDS  default 590; lower it if the API limits the audio length

Stdlib only.
"""
import argparse
import json
import mimetypes
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime

INBOX = os.path.join("..", "inbox")
RAW = os.path.join(INBOX, "raw")
PROCESSED = os.path.join(INBOX, "processed")

# Most APIs cap an upload at about 25 MB; stay safely below.
MAX_BYTES = 25 * 1024 * 1024
TIMEOUT = 600
RETRIES = 3
# Audio, plus video containers (Teams recordings are .mp4): ffmpeg extracts the audio track.
EXTENSIONS = (".m4a", ".mp3", ".wav", ".mp4", ".webm", ".ogg", ".flac")
CHUNK_SECONDS = 590   # chunks of ~10 minutes (chunk + overlap must stay under an API limit of 600 s) ...
OVERLAP_SECONDS = 5   # ... that start 5 s early, so no word is cut at a boundary
CACHE = os.path.join(INBOX, ".transcribe-cache")


def load_config(env_path=".env"):
    """Provider settings from the environment, falling back to .env. Tolerates
    `KEY =value`, quotes and `export`."""
    cfg = {
        "key": "",
        "url": "",
        "model": "",
        "language": "",
        "auth_header": "Authorization",
        "chunk_seconds": CHUNK_SECONDS,
    }
    names = {
        "TRANSCRIBE_API_KEY": "key", "TRANSCRIBE_API_URL": "url", "TRANSCRIBE_MODEL": "model",
        "TRANSCRIBE_LANGUAGE": "language", "TRANSCRIBE_AUTH_HEADER": "auth_header",
        "TRANSCRIBE_CHUNK_SECONDS": "chunk_seconds",
    }
    try:
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\s*(?:export\s+)?(TRANSCRIBE_[A-Z_]+)\s*=\s*(.*?)\s*$", line)
                if m and m.group(1) in names:
                    cfg[names[m.group(1)]] = m.group(2).strip("\"'")
    except FileNotFoundError:
        pass
    for env, field in names.items():  # the real environment wins over .env
        if os.environ.get(env, "").strip():
            cfg[field] = os.environ[env].strip()
    try:
        cfg["chunk_seconds"] = int(cfg["chunk_seconds"])
    except ValueError:
        cfg["chunk_seconds"] = CHUNK_SECONDS
    return cfg


def sanitize_filename(name):
    """No characters that are illegal on Windows (see ingest-note, file name sanitization)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", "-", name.strip())
    name = re.sub(r"-{2,}", "-", name).strip("-. ")
    return name[:80] or "recording"


def mp4_duration(path):
    """Duration in seconds from the mvhd atom of an m4a, or None. Pure stdlib."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            data = f.read(min(size, 4 * 1024 * 1024))
            i = data.find(b"mvhd")
            if i < 0 and size > len(data):  # moov atom at the end of the file
                f.seek(-min(size, 4 * 1024 * 1024), os.SEEK_END)
                data = f.read()
                i = data.find(b"mvhd")
        if i < 0:
            return None
        if data[i + 4] == 1:
            timescale, duration = struct.unpack(">IQ", data[i + 24:i + 36])
        else:
            timescale, duration = struct.unpack(">II", data[i + 16:i + 24])
        return duration / timescale if timescale else None
    except Exception:
        return None


def media_duration(path):
    """Duration in seconds: ffprobe if available, else the mp4 header, else None."""
    if shutil.which("ffprobe"):
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path], capture_output=True, text=True)
        try:
            return float(r.stdout.strip())
        except ValueError:
            pass
    if path.lower().endswith((".m4a", ".mp4")):
        return mp4_duration(path)
    return None


def fmt_duration(sec):
    if sec is None:
        return "?"
    h, rem = divmod(int(round(sec)), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_size(n):
    return f"{n / 1024 / 1024:.1f} MB"


def recording_date(path):
    """Date from a `YYYYMMDD HHMMSS...` filename (Voice Memos default), else the file's mtime."""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})[ _-]?(\d{2})(\d{2})(\d{2})", os.path.basename(path))
    if m:
        try:
            return datetime(*map(int, m.groups()))
        except ValueError:
            pass
    return datetime.fromtimestamp(os.path.getmtime(path))


def discover():
    """Audio files in raw/, oldest first."""
    if not os.path.isdir(RAW):
        sys.exit(f"Inbox not found: {RAW} (run this script from the repo root)")
    items = []
    for name in os.listdir(RAW):
        path = os.path.join(RAW, name)
        if name.lower().endswith(EXTENSIONS) and os.path.isfile(path):
            date = recording_date(path)
            stem = os.path.splitext(name)[0]
            if re.match(r"^\d{8}[ _-]?\d{6}", stem):  # default Voice Memos name: no real title
                stem = f"Voice memo {date.strftime('%H%M')}"
            items.append({
                "name": name,
                "path": path,
                "stem": stem,
                "date": date,
                "size": os.path.getsize(path),
                "duration": media_duration(path),
            })
    items.sort(key=lambda r: r["date"])
    return items


def multipart(fields, file_field, path):
    boundary = uuid.uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in fields.items()
    ]
    ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        data = f.read()
    parts.append(
        (f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
         f'filename="{os.path.basename(path)}"\r\nContent-Type: {ctype}\r\n\r\n').encode()
        + data + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def call_api(path, cfg):
    """Parsed JSON response. Raises RuntimeError with a readable reason."""
    fields = {"model": cfg["model"], "response_format": "verbose_json"}
    if cfg["language"]:
        fields["language"] = cfg["language"]
    body, ctype = multipart(fields, "file", path)
    auth = (f"Bearer {cfg['key']}" if cfg["auth_header"].lower() == "authorization" else cfg["key"])
    last = None
    for attempt in range(1, RETRIES + 1):
        req = urllib.request.Request(
            cfg["url"], data=body, method="POST",
            headers={cfg["auth_header"]: auth, "Content-Type": ctype},
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            # Some providers report failures inside a 200 response body.
            if isinstance(data, dict) and data.get("error"):
                raise RuntimeError(f"API error: {data['error']}")
            if isinstance(data, dict) and not (data.get("text") or "").strip() and not data.get("segments"):
                raise RuntimeError("API returned no text (silence or unreadable audio?)")
            return data
        except RuntimeError:
            raise  # not transient: do not retry
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200].replace("\n", " ")
            last = f"HTTP {e.code}: {detail}"
            if e.code != 429 and e.code < 500:
                break  # 4xx (413, 401, 403, ...) will not get better by retrying
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            last = f"{type(e).__name__}: {e}"
        if attempt < RETRIES:
            time.sleep(2 ** attempt)
    raise RuntimeError(last)


def convert_to_wav(path, tmpdir):
    """16 kHz mono WAV copy via ffmpeg or (macOS) afconvert, or None if neither works."""
    out = os.path.join(tmpdir, "audio.wav")
    cmds = []
    if shutil.which("ffmpeg"):
        cmds.append(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ar", "16000", "-ac", "1", out])
    if shutil.which("afconvert"):
        cmds.append(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", path, out])
    for cmd in cmds:
        if subprocess.run(cmd, capture_output=True).returncode == 0 and os.path.exists(out):
            return out
    return None


def transcribe_with_fallback(path, cfg):
    """call_api on the original; if the API rejects the file, retry once on a WAV conversion."""
    try:
        return call_api(path, cfg)
    except RuntimeError as first:
        with tempfile.TemporaryDirectory() as tmp:
            wav = convert_to_wav(path, tmp)
            if not wav or os.path.getsize(wav) > MAX_BYTES:
                raise first
            print("  original rejected, retrying with WAV conversion ...", flush=True)
            return call_api(wav, cfg)


def ffmpeg_hint():
    """Install command for ffmpeg on this platform."""
    if sys.platform == "darwin":
        return "brew install ffmpeg"
    if sys.platform.startswith("win"):
        return "winget install ffmpeg"
    return "sudo apt install ffmpeg"


def needs_chunking(item):
    """Long (or too big) audio is chunked. Short, small files go in one request as before."""
    return item["size"] > MAX_BYTES or (item["duration"] or 0) > CHUNK_SECONDS * 1.5


def cut_chunk(path, start, length, out):
    """Mono 16 kHz 32 kbps mp3 of [start, start+length): ~2.4 MB per 10 minutes."""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(max(start, 0)), "-t", str(length),
           "-i", path, "-vn", "-ar", "16000", "-ac", "1", "-b:a", "32k", out]
    if subprocess.run(cmd, capture_output=True).returncode != 0 or not os.path.exists(out):
        raise RuntimeError("ffmpeg could not cut a chunk from the audio")
    return out


def transcribe_chunked(item, cfg):
    """Response-like dict {"segments": [...]} on one continuous timeline.

    Chunk i covers [i*CHUNK - OVERLAP, (i+1)*CHUNK]. Segments of chunk i that start before
    i*CHUNK are dropped (the previous chunk already has them), so the overlap never duplicates text.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError(f"file too large ({fmt_size(item['size'])}) and ffmpeg is missing to split it "
                           f"(install with: {ffmpeg_hint()})")
    total = item["duration"]
    if not total:
        raise RuntimeError("duration unknown, cannot split")
    n = int(-(-total // CHUNK_SECONDS))
    cache = os.path.join(CACHE, sanitize_filename(os.path.splitext(item["name"])[0]) + f"-{item['size']}")
    os.makedirs(cache, exist_ok=True)
    segments = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n):
            nominal = i * CHUNK_SECONDS
            offset = max(nominal - OVERLAP_SECONDS, 0)
            cfile = os.path.join(cache, f"chunk-{i:03d}.json")
            if os.path.exists(cfile):
                with open(cfile, encoding="utf-8") as f:
                    resp = json.load(f)
                print(f"  chunk {i + 1}/{n}: from cache", flush=True)
            else:
                print(f"  chunk {i + 1}/{n} ({fmt_duration(offset)}-{fmt_duration(min(nominal + CHUNK_SECONDS, total))}) ...", flush=True)
                audio = cut_chunk(item["path"], offset, CHUNK_SECONDS + (nominal - offset),
                                  os.path.join(tmp, f"chunk-{i:03d}.mp3"))
                try:
                    resp = call_api(audio, cfg)
                except RuntimeError as e:
                    if "no text" in str(e):  # a silent stretch is not a failure
                        resp = {"segments": []}
                    else:
                        raise RuntimeError(f"chunk {i + 1}/{n} failed: {e} (running again resumes from this chunk)")
                with open(cfile, "w", encoding="utf-8") as f:
                    json.dump(resp, f)
            for s in resp.get("segments") or []:
                start = (s.get("start") or 0) + offset
                if i > 0 and start < nominal:
                    continue
                segments.append({"start": start, "end": (s.get("end") or 0) + offset, "text": s.get("text")})
            if not resp.get("segments") and (resp.get("text") or "").strip():  # no segments: whole chunk as one
                segments.append({"start": nominal, "end": nominal + CHUNK_SECONDS, "text": resp["text"]})
    if not segments:
        raise RuntimeError("API returned no text (silence or unreadable audio?)")
    return {"segments": segments}


def transcribe_item(item, cfg):
    if needs_chunking(item):
        resp = transcribe_chunked(item, cfg)
    else:
        resp = transcribe_with_fallback(item["path"], cfg)
    return resp


def build_text(resp, para_seconds=60):
    """Paragraphs with a [mm:ss] timestamp, built from segments; plain text if there are none."""
    segs = resp.get("segments") or []
    if not segs:
        return (resp.get("text") or "").strip()
    paras, cur, start = [], [], None
    for s in segs:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        if start is None:
            start = s.get("start") or 0
        cur.append(text)
        if (s.get("end") or 0) - start >= para_seconds:
            paras.append((start, " ".join(cur)))
            cur, start = [], None
    if cur:
        paras.append((start or 0, " ".join(cur)))
    out = []
    for st, text in paras:
        st = int(st)
        stamp = (f"{st // 3600}:{st % 3600 // 60:02d}:{st % 60:02d}" if st >= 3600
                 else f"{st // 60:02d}:{st % 60:02d}")
        out.append(f"[{stamp}] {text}")
    return "\n\n".join(out)


def transcript_path(item):
    return os.path.join(RAW, f"{item['date'].strftime('%Y-%m-%d')}-{sanitize_filename(item['stem'])}.md")


def write_transcript(item, resp, contributor):
    fm = (
        "---\n"
        f"date: {item['date'].strftime('%Y-%m-%d')}\n"
        "type: meeting\n"
        "context: transcript\n"
        f"original-file: {item['name']}\n"
        f"contributor: {contributor}\n"
        "share: approved\n"
        "---\n\n"
        f"# {item['stem']}\n\n"
    )
    out = transcript_path(item)
    with open(out, "x", encoding="utf-8") as f:  # "x": never overwrite an existing file
        f.write(fm + build_text(resp) + "\n")
    return out


def archive(item):
    """Move the audio to processed/ (sanitized name, never overwrites). Returns the new path."""
    os.makedirs(PROCESSED, exist_ok=True)
    stem, ext = os.path.splitext(item["name"])
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", stem).strip(" .") or "recording"
    dest = os.path.join(PROCESSED, clean + ext)
    n = 2
    while os.path.exists(dest):
        dest = os.path.join(PROCESSED, f"{clean}-{n}{ext}")
        n += 1
    shutil.move(item["path"], dest)
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--contributor", help="name for `contributor:` in the frontmatter (required, except with --dry-run)")
    p.add_argument("--dry-run", action="store_true", help="only show which audio was found")
    args = p.parse_args()

    global CHUNK_SECONDS
    cfg = load_config()
    CHUNK_SECONDS = cfg["chunk_seconds"]
    items = discover()
    if not items:
        print("No audio files (" + ", ".join(EXTENSIONS) + ") in ../inbox/raw/.")
        return
    if args.dry_run:
        for it in items:
            n = int(-(-(it["duration"] or 0) // CHUNK_SECONDS))
            warn = f"  [will be transcribed in {n} chunks]" if needs_chunking(it) else ""
            print(f"{it['date'].strftime('%Y-%m-%d %H:%M')}  {fmt_duration(it['duration']):>8}  "
                  f"{fmt_size(it['size']):>8}  {it['name']}{warn}")
        return
    if not args.contributor:
        sys.exit("--contributor is required.")
    missing = [n for n, f in (("TRANSCRIBE_API_KEY", "key"), ("TRANSCRIBE_API_URL", "url"),
                              ("TRANSCRIBE_MODEL", "model")) if not cfg[f]]
    if missing:
        sys.exit(f"Not configured: {', '.join(missing)}. No provider is set by default; "
                 "put them in .env in the repo root (see SKILL.md).")

    for it in items:
        if os.path.exists(transcript_path(it)):
            print(f"SKIPPED  {it['name']}  ({os.path.basename(transcript_path(it))} already exists)")
            continue
        print(f"Transcribing: {it['name']} ({fmt_duration(it['duration'])}) ...", flush=True)
        try:
            out = write_transcript(it, transcribe_item(it, cfg), args.contributor)
        except RuntimeError as e:
            print(f"SKIPPED  {it['name']}  (transcription failed — {e})")
            continue
        dest = archive(it)
        shutil.rmtree(os.path.join(CACHE, sanitize_filename(os.path.splitext(it["name"])[0]) + f"-{it['size']}"),
                      ignore_errors=True)
        print(f"OK       {it['name']}  ->  {out}  (audio: {dest})")


if __name__ == "__main__":
    main()
