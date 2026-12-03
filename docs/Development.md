# Development

Read [Contributing](../CONTRIBUTING.md) for the contribution workflow,
issue and backlog conventions, and changelog rules.

## Development setup

Follow the [checkout installation procedure](../README.md#install-from-a-cloned-repository)
and the platform instructions it links to before running project checks.

## Workflow and scaffold checks

Use `agents/draft-pr/` in the shared Pass checkout. The installed
`agent-workflow` skill defines preparation and integration. The draft PR
indexes the applicable Goal, Design, Plan, Tasks, and Pass report. Working
Goal, Plan, and Tasks files stay outside routine staging.

Use the label definitions in the [scaffold repository setup](../src/buildben/_templates_proj/_docs-Development.md#github-repository-setup)
for Buildben too. List existing labels and create missing definitions while
preserving existing labels. Apply only the current lifecycle label to a PR.

Run `pytest tests/test_init_proj.py` in the checkout environment to check a
generated repository and its preparation files. The full local `pytest` suite
applies before integration.

## Packaging and installers

Use the [Windows installer verification procedure](../README.md#windows-installer-verification-procedure)
or [Unix installer staging verification](../README.md#unix-installer-staging-verification)
for changes to installer behavior. Follow the platform constraints in those
procedures and the repository's [agent guidance](../AGENTS.md).

## Releases

The [maintainer release procedure](../README.md#maintainer-releases) covers
preparation, build and staging checks, and publication. Prepare release notes
using the [changelog rules](../CONTRIBUTING.md#changelog).
