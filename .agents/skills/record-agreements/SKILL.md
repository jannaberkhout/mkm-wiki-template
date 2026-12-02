---
name: record-agreements
description: Walk the team through its working agreements and record what has been decided on the ways-of-working page wiki/ways-of-working/team-agreements.md (via staging and share)
---

# Skill: record-agreements

Record the agreements the team makes about how it works. The source is a list of questions (by default `schema/agreements-questions.md`, with `##` sections and one question per `- ` line). The result is one page, `wiki/ways-of-working/team-agreements.md`, with for each question the agreement or the status "open". The skill writes to staging (`../inbox/staging/ways-of-working/team-agreements.md`); sharing goes through `share`.

The question list is a starting point. The team adapts it (add, rename, remove questions) before or while using this skill. You can also pass other question lists, for example one for a recurring meeting (`--questions`).

## Principles

- **Only record what has been agreed.** The question list contains questions, not agreements. Take an answer over only when the contributor confirms the team has decided it, and ask when and where (meeting, decision, source).
- **Never invent or fill in.** A question without a confirmed answer stays `open`. You may suggest an answer, but only write it down after confirmation.
- **Names only in the frontmatter.** The body has roles (curator, substitute, project lead), not people. That also goes for who made a decision.
- **The question list stays the source for the questions.** Put the question verbatim in the page; the script uses that text to see what is already recorded. If a question changes in the source, the script reports the old text as "no longer in the source".
- **No automatic changes to skills or `AGENTS.md`.** An agreement can contradict a skill or `AGENTS.md` (for example the default for anonymizing, or whether meeting notes need approval). Record that as a consequence (step 5) and let the curator decide; never change `AGENTS.md` without approval.

## Input

Ask if not given:
1. **Contributor** — for `contributed-by`.
2. **Which topics** — all open points, or one section. Default: everything open or missing.
3. **Source of the agreements** — notes or minutes in `../inbox/raw/` or `../inbox/processed/` that contain the decision. If there are any, take the proposed answers from them first and let the contributor confirm them; do not ask everything again.

## Steps

### 1. Determine the state

```bash
uv run .agents/skills/record-agreements/record_agreements.py
```

The script reads the questions and compares them with the agreements page (staging takes precedence over `wiki/`). It shows per section how many points are handled and which are `open` or still `missing`. `--open` shows only what still has to be done, `--json` gives machine-readable output, `--questions PATH` uses another question list and `--target PATH` another page. The script only counts; whether an agreement is right in substance is for the contributor.

Show the state to the contributor and let them choose where to start. If the page exists in `wiki/` and not in staging, copy it to staging first as a starting point (so `share` step 2a merges the changes).

### 2. Go through the points

Per section, per question:

1. Show the question. If ingested sources already contain proposals or decisions that belong to it, show them with the source name.
2. Ask: **agreed**, **open** or **not applicable**.
3. If agreed: record the answer in your own words, as short and concrete as the agreement is. Ask for the date of the decision and the source. If a question has several parts (for example "who and for how long"), include them all.
4. If open: note what is still needed (who decides, when), if anything.
5. If not applicable: note briefly why.

Work in blocks per section and show a short summary after each section for confirmation. Do not skip questions silently: every question ends in one of the three statuses.

**Duplicate questions** (across lists): record the answer once, where it fits best, and refer to it from the other question ("see above").

**Recurring meetings:** per meeting ask for the concrete agreement: day, time, length, who, deadline, and what happens if something is not ready.

### 3. Write or update the page

Path in staging: `../inbox/staging/ways-of-working/team-agreements.md`. Use a `##` heading per section with the same name as in the source, and below it one line per question:

```
- **<question verbatim>** — *agreed <YYYY-MM-DD>:* <agreement>. Source: <short description>.
- **<question verbatim>** — *open:* <what is still needed, or empty>.
- **<question verbatim>** — *not applicable:* <reason>.
```

Frontmatter (no new fields):

```yaml
---
title: Team agreements
aliases: [working agreements]
tags: [ways-of-working, agreements]
status: draft
contributed-by: [<contributor>]
generated-by: <model>, <date>
date-created: <date>
date-updated: <date>
sources:
  - <paths relative to ../inbox/ of the notes used>
---
```

If the page already exists: change only the lines of the questions that were handled. Change an earlier agreement only if the contributor says the team has revised it; then do not discard the old answer but mention it: `*agreed <new date>:* <new agreement>. Earlier (<old date>): <old agreement>.` That way no decision disappears silently.

### 4. Check with the script

Run the script again. It should now show every question as `agreed`, `open` or `not applicable`, and nothing as `missing`. If something appears under "no longer in the source", resolve it (update the question text, or remove the line after the contributor agrees).

### 5. Consequences for skills and `AGENTS.md`

Go through the newly agreed items and look for any that contradict what skills or `AGENTS.md` currently do. Read the skills in `.agents/skills/` and `AGENTS.md` for this; typical areas are anonymizing, approval for recordings and meeting notes, who may merge and who is curator, which AI models may be used for which material, and the rhythm of `lint`.

Put the consequences found as a list in the summary (step 6). Do not change the skills or `AGENTS.md` yourself.

### 6. Summary

```
Agreements recorded in staging/ways-of-working/team-agreements.md

Agreed: <n>   Open: <n>   Not applicable: <n>

Consequences for skills or AGENTS.md (for the curator):
- <agreement> → <skill or AGENTS.md> no longer fits

When you are ready to share, say: "run the share skill".
```

Write nothing to `wiki/` and nothing to `wiki/log.md` yourself: `share` does that.

## Edge cases

- **The page exists in both staging and wiki:** staging takes precedence; record new changes there. Sharing with `share` merges with the wiki version (step 2a).
- **The contributor does not know an answer:** set `open` and note who can know or when it will be discussed. Do not fill it in yourself.
- **Opinions and agreements mixed:** ask explicitly "was this decided, or is it one person's wish?". Only what the team decided is recorded as agreed.
- **Two sources contradict each other:** see `AGENTS.md`: record both in a `> **Conflict:**` block and set `status: conflict`.
- **An agreement involves someone's name or personal data:** write the role, not the name.
- **A question is outside the list:** if the contributor wants to record an agreement that is not in the source, add it under `## Other` with its own question text and mention in the summary that the question list may need to be extended.
- **Orphan page:** `lint` (S2) reports the page until something links to it. Add a line to the Contents of `wiki/ways-of-working/README.md`.
