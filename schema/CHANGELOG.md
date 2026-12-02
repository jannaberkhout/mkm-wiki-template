# Template changelog

Tracks which version of each template applies and what changed per version. Every template in `schema/` has `template-versie: <number>` in its frontmatter; pages made from it copy that number.

## Current versions

| Template | Version | Applies to |
|---|---|---|
| `project-template.md` | 1 | `wiki/projects/<slug>/index.md` |
| `decision-template.md` | 1 | `wiki/decisions/` |

`agreements-questions.md` is a question list, not a page template, and has no version.

Update this table when the team changes its types (see `setup-structure`): templates generated for new types start at version 1.

## Rules

- **Pages without `template-versie`** were made before versioning and count as version 1. They do not need to be changed as long as the template is at version 1.
- **When a template changes**, raise `template-versie` in the template and add a row below stating what changed and whether existing pages must be migrated. Adjust AGENTS.md or the skills if the change affects them.
  - **Migration needed:** a field was renamed, removed or made required, or the meaning of a value changed. `lint` (check S7) then reports pages on an older version, and they are updated at the next curation moment. Raise `template-versie` on the page when you do.
  - **Migration not needed:** only an optional field or section was added. Old pages stay valid; they get the new version when someone edits them anyway.
- **`share` and `template-versie`:** when merging into an existing page, the wiki page keeps its `template-versie` (see step 2a of the `share` skill). A page is only on the new version once it has been migrated, not because text was added.
- **Lint** (S7) compares `template-versie` of every page with that of its template and reports pages that are behind, with the reason from this changelog.

## Changes

| Date | Template | Version | Change | Migration |
|---|---|---|---|---|
| | all | 1 | Versioning introduced: field `template-versie` added to all templates. Existing pages without the field count as version 1. | not needed |
