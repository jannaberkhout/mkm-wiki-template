#!/usr/bin/env python3
"""Helper for the record-agreements skill. Run from the repo root:

    uv run .agents/skills/record-agreements/record_agreements.py            # coverage per section
    uv run .agents/skills/record-agreements/record_agreements.py --open     # only what is still open
    uv run .agents/skills/record-agreements/record_agreements.py --json     # machine readable

Options:
    --questions PATH   question list (repeatable); default schema/agreements-questions.md
    --target PATH      agreements page; default: ../inbox/staging/ways-of-working/team-agreements.md,
                       else wiki/ways-of-working/team-agreements.md

A question list has `##` sections with `- ` lines, one question per line. The agreements
page records each question as `- **<question>** — *<status>* ...` with status `agreed`,
`open` or `not applicable`. The script does not judge what an agreement says; it only
counts. Stdlib only.
"""
import argparse
import json
import os
import re
import sys

DEFAULT_QUESTIONS = ["schema/agreements-questions.md"]
DEFAULT_TARGETS = ["../inbox/staging/ways-of-working/team-agreements.md",
                   "wiki/ways-of-working/team-agreements.md"]
SKIP_SECTIONS = {"Related"}
STATUSES = ("agreed", "open", "not applicable")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def body(text):
    m = re.match(r"^---\n.*?\n---\n?(.*)$", text, re.DOTALL)
    return m.group(1) if m else text


def questions_from(path):
    """{section: [question, ...]} from a question list."""
    out, section = {}, None
    for line in body(read(path)).splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            if section in SKIP_SECTIONS:
                section = None
            continue
        if section and line.startswith("- "):
            out.setdefault(section, []).append(line[2:].strip())
    return out


def recorded(path):
    """{question: status} from the agreements page."""
    found = {}
    if not path:
        return found
    for line in body(read(path)).splitlines():
        m = re.match(r"^- \*\*(.+?)\*\*\s+[—-]\s+\*(.+?)\*", line)
        if m:
            status = m.group(2).strip().lower()
            for s in STATUSES:
                if status.startswith(s):
                    found[m.group(1).strip()] = s
                    break
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", action="append")
    ap.add_argument("--target")
    ap.add_argument("--open", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir("wiki"):
        print("error: run from the repo root", file=sys.stderr)
        sys.exit(1)

    sources = {}
    for p in args.questions or DEFAULT_QUESTIONS:
        if os.path.isfile(p):
            sources[p] = questions_from(p)
        else:
            print(f"warning: question list not found: {p}", file=sys.stderr)
    if not sources:
        print("error: no question list found", file=sys.stderr)
        sys.exit(1)

    target = args.target or next((t for t in DEFAULT_TARGETS if os.path.exists(t)), None)
    done = recorded(target)

    report, all_keys = [], set()
    for path, sections in sources.items():
        for section, qs in sections.items():
            for q in qs:
                all_keys.add(q)
                report.append({"source": path, "section": section, "question": q,
                               "status": done.get(q, "missing")})
    stale = sorted(k for k in done if k not in all_keys)

    if args.json:
        print(json.dumps({"target": target, "items": report, "no_longer_in_source": stale},
                         ensure_ascii=False, indent=2))
        return

    print(f"Target page: {target or 'does not exist yet (wiki/ways-of-working/team-agreements.md)'}")
    for path in sources:
        print(f"Source: {path}")
    print()
    sections_seen = []
    for r in report:
        if r["section"] not in sections_seen:
            sections_seen.append(r["section"])
    for section in sections_seen:
        rows = [r for r in report if r["section"] == section]
        n_done = sum(r["status"] in ("agreed", "not applicable") for r in rows)
        print(f"{section}: {n_done}/{len(rows)} handled")
        for r in rows:
            if args.open and r["status"] in ("agreed", "not applicable"):
                continue
            print(f"  [{r['status']}] {r['question']}")
    if stale:
        print("\nOn the agreements page but no longer in the source (renamed or removed?):")
        for k in stale:
            print(f"  {k}")


if __name__ == "__main__":
    main()
