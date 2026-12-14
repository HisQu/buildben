# Agent-owned dev routines

A dev routine is a command that the repository keeps for a recurring job: a
`just` recipe, a package script or a script in this folder.

Keep Git-tracked procedures here when future agents are likely to reuse them.
Use `/tmp/` or the repository's established scratch location for one-off
experiments, debugging probes, and intermediate files. Keep official tooling
in its existing task runners and development directories.

Inspect existing dev routines first. Reuse or improve a suitable one before
adding another. Give maintained scripts descriptive names, document their
purpose, invocation, working directory, and prerequisites, and validate them
before relying on them. Preserve meaningful errors and exit codes. Keep
credentials, private host configuration, generated files, and temporary data
out of Git. Consolidate obsolete dev routines within the approved change scope.

## Example checks

- `example.sh` checks that key development files exist. It requires Bash.
- `example.py` reads project metadata from `pyproject.toml`. It requires uv
  and Python 3.12 or newer. Its PEP 723 metadata declares no dependencies.
  For offline use, make a compatible interpreter available before running uv.

Run these commands from the repository root:

```bash
bash agents/dev/example.sh
uv run --script agents/dev/example.py
```

## Propose promotion

If repeated use reveals a gap in official development tooling, follow
[the repository's issue and backlog workflow](../../CONTRIBUTING.md#issues-and-backlog).
Describe the gap, link the agent-owned dev routine, explain where it has helped,
and propose where the official implementation should live. An issue proposes
the change. Implementation follows the repository's approval process.
