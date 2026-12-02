---
name: share
description: Promote reviewed draft pages from staging to the wiki repo and push for curator review
---

# Skill: share

Promote reviewed draft pages from `../inbox/staging/` to the wiki repo and push them to a dated ingest branch for curator review. This is the explicit sharing decision: nothing reaches the wiki repo before this skill runs. `../inbox/` has no git. The only git operations in this skill are on this repo.

## When to use

Run this skill when the contributor has reviewed the staging pages in Obsidian and wants to share all or some of them with the team.

## Input

- **Contributor** — the contributor's name, for the branch name and the log. Ask for it if it cannot be inferred from context.

## Steps

### 0. Sync the wiki with main

Make sure the wiki is up to date so you don't overwrite curator changes.

```bash
git fetch origin
git merge origin/main
```

On merge conflicts: resolve them before continuing.

### 1. Discover staging files

List all files in `../inbox/staging/`:

```
The following draft pages are ready to share:

  - staging/projects/llm-wiki/index.md  →  wiki/projects/llm-wiki/index.md
  - staging/decisions/2026-07-29-llm-wiki-start-pilot.md  →  wiki/decisions/...
  - staging/ways-of-working/meeting-structure.md  →  wiki/ways-of-working/meeting-structure.md

Do you want to share all pages, or only specific ones?
(answer: "all" or give the file names)
```

Wait for the contributor's answer before continuing.

### 2. Copy approved pages to the wiki repo

For each approved staging page:

1. If `wiki/<path>` does not exist: copy `../inbox/staging/<path>` to it. Continue with step 3.
2. If `wiki/<path>` already exists: merge using the algorithm in step 2a. Never overwrite.
3. Remove the file from `../inbox/staging/`.

Do not change staging files that have not been approved.

### 2a. Merge into an existing wiki page

Compare the staging page (S) with the existing wiki page (W). W leads: text never disappears from W, and text from S never disappears silently.

1. **Split** S and W on `##` headings (sections). Text before the first `##` is the introduction and counts as a section. Compare headings normalized (lowercase, without punctuation and numbering).
2. **Per section of S:**
   - **Heading not in W:** add the whole section, at the place of its neighbour in S (after the section that preceded it in S), or at the end if there is none.
   - **Heading in W and the content is equal** (after normalizing whitespace): skip.
   - **Heading in W and S adds to it:** copy the paragraphs, items or rows that are in S but not in W into W, at the place where they are in S. S does not have to contain W: a staging page is often an excerpt, and what is only in W stays untouched. This only applies to items that contradict nothing in W; those go to the conflict block below. It also applies to tables: compare rows on the first column; a new key is a new row.
   - **Heading in W and S contradicts W** (same topic or key, different content, for example a different number, date, decision or status): merge both into a conflict block and leave W's text in place:

     ```
     > **Conflict:** two sources differ.
     > - Existing wiki text: <W text>
     > - New source (<sources path of S>): <S text>
     ```

     Set `status: conflict` in the frontmatter and report it in the summary (step 8).
   - **Section of W not in S:** leave untouched. Absence in S is not a deletion.
3. **Paragraphs without a clear contradiction** (same section, different wording of the same content): treat as an addition, not a conflict. When in doubt, choose the conflict block: a needless conflict costs the curator a minute, a silently lost fact costs more.
4. **Frontmatter:**
   - `sources`, `contributed-by`, `aliases`, `tags`: union of W and S, without duplicates, keeping W's order.
   - `date-created`: stays W's. `date-updated`: today's date.
   - `template-versie`: stays W's. A page is only on a newer template version once it has been migrated (see `schema/CHANGELOG.md`), not because text was added.
   - `status` and other state fields: stay W's, unless S records a decision (see step 3); then the follow-through there applies. If a state field differs and that is not because of a decision: conflict block at the top of the body plus `status: conflict`. Exception: if the field in S has the template's initial value (for example `draft`), that is a default rather than the source's position; keep W's value without a conflict.
   - All other fields: W's value, unless it is empty; then S's.
5. **Names:** names belong only in `contributed-by`. If S has a name in its body, do not copy it and report it in the summary.
6. **Check before you continue:** every paragraph of W is still in the result, and every paragraph of S is in it or in a conflict block. When in doubt, show `git diff wiki/<path>`: with a correct merge the diff contains only added lines, the updated frontmatter, and conflict blocks (which replace the disputed line, with the original text inside).

If a page puts more than half of W's sections in conflict as a whole, it is probably another source about another topic: stop for that page and ask the contributor whether it should become a new page.

### 3. Update wiki/index.md

For each shared project page with a new or changed `status`:
- Update the row in the projects table (latest decision, status), or add a row for a new project.

For each shared decision document without an updated project page in the same batch:
- Read the frontmatter (`project:`, `decision:`) and apply the same follow-through `ingest-note` would have: update the wiki project page (status, history, decisions) and the index row. This way a decision document that arrives outside the normal ingest flow is never silently dropped.

### 4. Add to wiki/log.md

Add a row directly below the header row in `wiki/log.md`:

```
| YYYY-MM-DD | share | <contributor> | <staging files> → <wiki pages> |
```

### 5. Look for conflict pages

Search all files under `wiki/` for `status: conflict` in the frontmatter. Include pages added in step 2.

If there are conflict pages, show them as a warning in the summary:

```
⚠️  Conflict pages found — curator action required:
  - wiki/projects/llm-wiki/index.md
```

### 6. Commit, push and create a merge request

No separate confirmation question here: the approval in step 1 (which pages to share) is the confirmation. Continue directly.

```bash
git fetch origin
if git rev-parse --verify origin/ingest/YYYY-MM-DD-<contributor> 2>/dev/null; then
  git checkout ingest/YYYY-MM-DD-<contributor>
  git merge origin/ingest/YYYY-MM-DD-<contributor>
else
  git checkout -b ingest/YYYY-MM-DD-<contributor>
fi
git add wiki/
git commit -m "share: <short description of what was shared>"
git push origin ingest/YYYY-MM-DD-<contributor>
```

Then create a merge request (or pull request) with the CLI of your git platform. Adjust this command to the repo's platform and keep the URL it returns:

```bash
# GitLab
glab mr create \
  --title "share: <short description of what was shared>" \
  --source-branch ingest/YYYY-MM-DD-<contributor> \
  --target-branch main \
  --label "needs-review"

# GitHub
gh pr create \
  --title "share: <short description of what was shared>" \
  --head ingest/YYYY-MM-DD-<contributor> \
  --base main \
  --label "needs-review"
```

### 7. Clean up staging

Only run this if creating the MR/PR in step 6 succeeded and returned a URL. If the push or the MR fails, skip this step: staging stays unchanged, so the contributor can run step 6 again.

Only clean up the traces of sharing, in `../inbox/staging/`:

```bash
find ../inbox/staging -name .DS_Store -delete
find ../inbox/staging -mindepth 1 -type d -empty -delete
```

- Do not delete files that were not shared: drafts the contributor did not approve in step 1 stay, even if they are in the same folder.
- Do not delete the `../inbox/staging/` folder itself.
- `find ... -empty -delete` first removes the deepest empty folders and then also the parents that have become empty.

### 8. Confirm to the contributor

```
Shared. The merge request has been created for the curator:

<URL>
```

If conflict pages were found, remind the curator to resolve them before merging.

## Edge cases

- **No staging files found:** tell the contributor and stop. There is nothing to share.
- **Content conflict with an existing wiki page:** see step 2a (conflict block, `status: conflict`, report it in the summary).
- **The CLI (`glab`/`gh`) returns an authentication error:** the contributor's session has expired or was never set up. Have the contributor log in themselves in their own terminal (never paste a token in the chat) and retry step 6.
