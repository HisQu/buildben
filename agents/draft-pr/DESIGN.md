# Design — PR-centric defaults for Buildben scaffolds

Buildben and generated repositories should use the same contribution workflow. Keep one shared checkout and draft PR per Pass and repository. Use the existing workflow in the installed agent guidance for proportionate preparation, approval, reviews, verification, integration, and cleanup.

## Repository files and PR records

- Use `agents/dev/` for maintained agent-owned workflows, `agents/draft-pr/` for active Design, Plan, and Tasks documents, and `agents/tmp/` for disposable experiments.
- Git-ignore scratch, the working Plan, and the working Tasks checklist. Keep the Design stageable for an explicit snapshot. Generated repositories start without active planning documents, and template copying preserves an existing checklist, Plan, and Design.
- Index durable workflow records in the Pass PR. Keep GitHub Issues and `BACKLOG.md` for issue scope and ordering. Retire tracked preparation files before final integration checks.
- Document the standard PR lifecycle labels in the existing repository setup. Preserve existing labels and create missing definitions. Include the same guidance for Buildben’s own repository.

## Validation

Use the existing scaffold suite to confirm generated paths, staging behavior, and preservation of active documents. Run the full local suite and record hosted CI separately under Buildben’s committed policy. The established installer and release workflows continue to govern those operations.
