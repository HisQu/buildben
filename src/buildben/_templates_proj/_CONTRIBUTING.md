# Contributing to `{my_project}`

These conventions apply to human contributors and coding agents. Start here for
the normal contribution workflow; use [Development](docs/Development.md) for
in-depth procedures and maintenance guides.

<br>

---

### Table of Contents

1. [Before starting](#before-starting)
2. [Quick start](#quick-start)
3. [Working conventions](#working-conventions)
   1. [Issues and backlog](#issues-and-backlog)
   2. [Changelog](#changelog)
4. [Documentation and generated files](#documentation-and-generated-files)
   1. [README maintenance](#readme-maintenance)
   2. [Generated files](#generated-files)
5. [Before submitting](#before-submitting)

---

<br>

# Before starting

Check [existing issues](https://github.com/<github_username>/<my_project>/issues)
and [BACKLOG.md](BACKLOG.md) before starting overlapping work. Discuss substantial
behavior or design changes before implementing them. Read the relevant component
in [Explanations](docs/Explanations.md) and inspect nearby source and
`git status --short`. Keep unrelated changes untouched, and explain the intended
change before editing several files. Coding agents must also follow [AGENTS.md](AGENTS.md).
Claude Code uses the shared `.claude/settings.json`; keep personal overrides in
the ignored `.claude/settings.local.json`. Codex remains a supported fallback
through `.codex/config.toml`.

---

<br>

# Quick start

Follow the [development setup](docs/Development.md#set-up-development) for your
platform. Run the [project checks](docs/Development.md#run-checks) before
submitting a change.

---

<br>

# Working conventions

- Keep each change focused. Follow the [repository layout](docs/Development.md#repository-routing)
  and ask before creating a top-level directory when an existing location fits.
- Check `{my_project}.config`, `{my_project}.utils`, `apprc`, and `apprc.cli`
  before adding helpers. Reuse existing implementations; place broadly reusable
  behavior in the appropriate shared module.
- App configuration belongs in `{my_project}.config.sections`. Keep fields in
  focused `rc.Config` classes with `rc.field(...)` declarations, assemble them
  in `config.bundle`, and declare the shared `APP_RC` in `config.app`. Import
  declarations and classes directly from their modules. Mount the shared
  `config` group and capability groups declared by `APP_RC` together through
  `rc.cli.mount_app_cli`; use `state.resolved` for runtime values. Keep
  `RuntimeIndependentCommand` for commands that must work without resolved
  runtime state, such as `appdata paths` and `appdata clean`:
  `runtime_independent_commands={"appdata": rc.cli.RuntimeIndependentCommand(action_prefixes={("paths",), ("clean",)}, skip_empty=True)}`.
- CLI behavior belongs in `{my_project}.cli.app`; keep `{my_project}.main` as a
  thin public entry point wrapper. Add minimal `__main__` demo code only when it
  improves discoverability or manual testing.
- Use stdlib `logging` for application-owned logs. Start AppRC integration with
  `import apprc as rc`.
- Import local utility helpers with `import {my_project}.utils as ut` and use
  explicit `ut.` prefixes. Keep package initializers limited to imports and
  module docstrings. For utility facades, use clean batch re-exports with
  file-level `# ruff: noqa: F401`, not redundant `symbol as symbol` aliases.
- Use exact attributes on known domain types. Model genuinely dynamic boundaries
  explicitly instead of probing strict objects defensively. Tests should use
  dedicated helpers rather than weaken production contracts to `Any`.
- Use Sphinx-style docstrings to specify public behavior. Avoid speculative
  abstractions and preserve public contracts unless the change explicitly
  includes their migration.

## Issues and backlog

### Issue authoring

Read the target repository's [Work item form](.github/ISSUE_TEMPLATE/work-item.yml) before
publishing. For CLI, API, and BugHunter submissions, use its field labels as
Markdown headings in order. Supply concrete evidence and preserve useful
technical details and prior decisions below the required fields.

```markdown
### Problem

[What happens today, under what circumstances, and why does it matter?]

### Expected outcome

[What observable behavior, result, or decision would resolve this issue?]

### Evidence

[Give a concrete example, reproduction, observation, or source link.]
```

Fold Context into Problem and Observed while into Evidence. Keep Area and
Suggested next step where useful. Use **Blocked on** for the specific change
and link that block delivery. Use **Revisit when** for a deferred item's
observable trigger.

### Dependency triage

Use `Deferred` for repository-owned work deliberately postponed. Use
`waiting-on-upstream` for a committed integration blocked by a specific
dependency change. Keep that issue open with the blocker link and condition
for resuming. Keep it outside planned Passes and the ready view. During each
dependency upgrade, review both [Waiting on upstream](https://github.com/<github_username>/<my_project>/issues?q=is%3Aissue%20is%3Aopen%20label%3Awaiting-on-upstream) and the
dependency-upgrade checklist. Record what cleared and what still blocks progress.

For a capability to watch, record the problem, expected outcome, evidence,
reopening condition, issue link, and last-check date and dependency revision in
the upgrade checklist. Verify the record and add its link to the original
issue before closing the issue as not planned.

[Ready](https://github.com/<github_username>/<my_project>/issues?q=is%3Aissue%20is%3Aopen%20label%3Aaccepted%20-label%3ADeferred%20-label%3Awaiting-on-upstream%20-label%3A%22needs%20info%22) · [Waiting on upstream](https://github.com/<github_username>/<my_project>/issues?q=is%3Aissue%20is%3Aopen%20label%3Awaiting-on-upstream)

### Backlog entry

```markdown
<a id="issue-NUMBER"></a>

## PRIORITY / EFFORT [TYPE] - _Short problem title_

- **Problem:** [What happens today and why it matters.]
- **Expected outcome:** [What would change, or what question would the investigation answer?]
- **Issue:** https://github.com/<github_username>/<my_project>/issues/NUMBER
```

Use one or two plain sentences for each of the first two fields. Put full
evidence and implementation discussion in the issue. For Deferred entries,
append `- **Revisit when:**` with an observable event, threshold, or decision.
Preserve existing headings, classifications, Pass order, and published anchors.

> [!CAUTION]
> These records can be published: Never record secrets, absolute paths, credentials, private host data, or speculative security claims. Use repository-relative source paths and full GitHub issue URLs. 


> [!IMPORTANT]
> 
> ## Rules
> 1) Preserve BACKLOG.md's header and TOC.
> 1) Order planned Passes and entries by intended execution. Use priorities, dependencies, shared work, checks, and effort to group entries. Keep Deferred last.
> 1) Do not suggest issues for paths that are under `## Ignore`
> 1) Create or update an issue for real, actionable, out-of-scope work. Add a concise linked backlog entry when selected. Reorder, batch, reconcile, or remove entries when useful.
> 1) Search open and closed issues and the backlog for the same work. Keep two-way links between related issues using their full URLs. Preserve relevant closed history.
> 1) For a complete fix, use a closing issue reference in the PR to main and remove the backlog entry in the same change. Use an ordinary reference for a partial fix and keep unresolved scope open. Add a CHANGELOG.md entry only when the change has a notable user- or contributor-facing effect.
> 1) **Types:**
>       - **Bug**: Confirmed defect.
>       - **Feature**: New functionality.
>       - **Bug risk**: Potential defect with concrete evidence, not yet confirmed.
>       - **Code smell**: Implementation, architectural, maintainability or clarity issue that is not currently a defect.
>       - **Docs drift**: Documentation is stale, incomplete, or inconsistent.
>       - **Tooling**: Issue with build, test, lint, type-check, and general slowdown of developer workflow.
>       - **Security**: Evidence-backed security risk. Use Question for uncertainty.
>       - **Question**: Design, behavior, or ownership uncertainty needing investigation & maybe decision.
> 
> 1) **Priorities:**
>       - **P1**: Should be handled ASAP.
>       - **P2**: Should be handled before next release or milestone.
>       - **P3**: Useful cleanup for a later focused pass.
> 1) **Effort:** **E1** needs several Passes. **E2** needs one Pass of its own. **E3** is small and clear and joins a related Pass. The [pantry's glossary](https://github.com/markur4/ltcook-pantry/blob/main/docs/Explanations.md#issues-and-pull-requests) says how to choose.
> 1) Use the [backlog entry format](#backlog-entry).

`accepted` marks focused work. `needs info` marks a concrete information gap
and is cleared when the missing information is supplied. `Deferred` marks work
deliberately retained for later. These labels are independent. BACKLOG.md sets
the schedule. Keep incoming reports out of the queue until selected.

If a Task is blocked, record the blocker on its issue and update the order as
needed. Independent Tasks within an authorized Pass may continue. A planned
Pass heading does not authorize starting it. Scheduling reopened issues
requires a fresh decision.

Use `agents/draft-pr/` for the working Goal, Design, Plan, and Task records.
Use `GOAL.md` for explicit Goal pursuit.
Index the applicable Goal, managed Design, approved Plan, Tasks, and Pass report in the draft PR.
Apply the installed `agent-workflow` skill for preparation and integration.
The Design can be staged explicitly to open the draft PR. Publish the working
Goal, Plan, and Tasks through managed PR records and retire tracked planning documents before final
verification. Keep reusable procedures in `agents/dev/` and experiments in
`agents/tmp/`.

Several Tasks may serve one issue. Preserve durable follow-up in the appropriate
issue and linked backlog entry. Before retiring local documents, preserve their
content and transfer pending GitHub operations, evidence, and outcomes through
the existing unfinished-work handoff. Continue independent authorized work
when publication is pending.

## Changelog

> [!IMPORTANT]
> ## Rules
> 1. Follow [Keep a Changelog 2.0.0](https://keepachangelog.com/en/2.0.0/) and [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).
> 2. Keep stable sections and the current cumulative section for each in-progress target. Git tags preserve earlier preview snapshots.
> 3. Use `## [X.Y.Z] - YYYY-MM-DD (b1)` or `## [X.Y.Z] - YYYY-MM-DD (rc1)` for a preview. Update the date and stage in the same heading as the target progresses. For stable, use `## [X.Y.Z] - YYYY-MM-DD`. Append `[YANKED]` only for a yanked release. Keep all six categories under [Unreleased] and omit empty categories from released sections.
> 4. Include only curated changes with a notable effect on users or contributors. Exclude routine internal refactors, test-only work, and other changes without a user- or contributor-facing effect; resolving an issue alone does not require an entry.
> 5. File entries under their actual category. Start every breaking entry with `**Breaking:** 💥` under that category, identify affected users, and include migration guidance when possible.
> 6. Use the emoji mapping informed by [Gitmoji](https://github.com/carloscuesta/gitmoji) and [conventional-changelog-emoji](https://github.com/favoloso/conventional-changelog-emoji): ✨ Added, 🛠️ Changed, 🗑️ Deprecated, 🔥 Removed, 🐛 Fixed, and 🔒 Security.
> 7. Keep one cumulative section per target version. Describe the changes that ship since the previous stable release, including earlier preview changes still present in the current build. Each GitHub Release gets a snapshot of that section. Keep only the latest published beta download.
> 8. Use 🐛 Fixed only for defects in previously released behavior; describe new features under ✨ Added.
> 9. List [Unreleased] and stable major/minor `X.Y.0` releases in the TOC. Place version reference definitions immediately after the TOC. [Unreleased] compares the latest existing release tag with HEAD. For cumulative sections, compare the previous stable tag with the current tagged build. Use only existing tags.
>
> Local presentation exceptions: retain the project header, contribution guide link, TOC, and `<br>` / `---` layout; use emoji-prefixed category headings and the inline 💥 breaking marker; keep all six category headings under [Unreleased] even when empty; list only [Unreleased] and stable `X.Y.0` releases in the TOC; place reference definitions immediately after the TOC instead of at the bottom.

---

<br>

### Classification

GitHub issue labels own Priority, Effort, and Type. At triage, assign exactly
one label in each of the following categories. Incoming reports can await
classification, including issues that already have `accepted`. Keep issue titles
concise and put evidence in the issue body.

| Category | Labels |
| --- | --- |
| Priority | `priority/P1`, `priority/P2`, `priority/P3` |
| Effort | `effort/E1`, `effort/E2`, `effort/E3` |
| Type | `type/bug`, `type/bug-risk`, `type/feature`, `type/code-smell`, `type/docs-drift`, `type/tooling`, `type/security`, `type/question` |

When reclassifying, read the current labels, add the intended classification,
and remove only the superseded labels in those categories. Confirm the result
and preserve unrelated labels. Use the confirmed values in the backlog heading
and TOC. Keep the entry anchored at `#issue-<number>` and retain published
anchors when changing headings would break existing links. Backlog placement
determines scheduling. Record incomplete writes in the active TODO and carry
them into the existing unfinished-work handoff if still pending.

# Documentation and generated files

Update documentation when a change affects setup, commands, public APIs,
environment variables, saved formats, or user-visible workflows. Follow the
[changelog rules](#changelog) for notable changes.

Follow the [documentation rules](docs/README.md#documentation-rules) and use the
[authoring guide](docs/Development.md#documentation-authoring) to carry them out.
Maintain affected incoming and outgoing links in the same change as their targets.

## README maintenance

The existing README is the project's chosen document design, not disposable
scaffold boilerplate. Adapt it in place; never replace it with a generic README
or regenerate it from scratch. Preserve CONTRIBUTING's established design too.

- Read the complete document before editing. Preserve section order, heading
  hierarchy and capitalization, HTML layout, badges, spacing elements, and useful
  existing content.
- Replace placeholders and starter descriptions with project-specific content.
  Correct stale facts, commands, and links within the existing design.
- Fit new information into existing sections unless they are unsuitable. Never
  remove useful content merely for brevity, style normalization, or your preferred
  format.
- Substantial restructuring requires a concrete project need and explicit user
  approval before editing. Explain what the current structure prevents and
  propose the smallest necessary change. Personal preference, generic best
  practices, and "cleaner formatting" are not sufficient reasons.
- Routine navigation maintenance is expected: add, remove, or update relevant
  entries and destinations when documents change. This is not a redesign and
  does not require redesign approval. Preserve the established audience groups,
  nesting, and presentation described in [README navigation](docs/README.md#readme-navigation).

## Generated files

When an asset has a source builder, edit that source and regenerate the output
rather than hand-editing generated files. Follow the [static figure guide](docs/Development.md#static-figure-rules)
for assets in `assets/` and `docs/assets/`, including Graphigs styling and captions.

---

<br>

# Before submitting

Review the diff for unrelated changes, duplicate helpers, naming drift, and
unnecessary abstractions. Run the relevant checks and report commands, observed
results, and any failed or omitted verification; do not imply unperformed checks
passed.

A pull request should explain the problem, intended behavior, verification, and
compatibility implications. Include affected documentation and changelog updates,
and migration instructions for breaking changes. Follow the
[unfinished-work guidance](#issues-and-backlog) before closing the Pass. Coding agents must respect the user's commit and publication
permissions; a contribution guide does not grant release authorization.
