# Backlog

GitHub Issues hold durable work. This file orders planned Passes and keeps
Deferred work at the end. Follow the [issues and backlog rules](CONTRIBUTING.md#issues-and-backlog).


<br>

---

<br>

## Table Of Contents

1. [Backlog](#backlog)
   1. [Table Of Contents](#table-of-contents)
2. [Planned Pass 1 — Release payload cache filtering](#planned-pass-1--release-payload-cache-filtering)
   1. [P2 / E2 \[Tooling\] - *Exclude interpreter caches from release payloads*](#issue-8)
3. [Deferred](#deferred)
   1. [P3 / E2 \[Tooling\] - *Native installation proof remains pending*](#issue-9)

<br>

---

<br>



# Planned Pass 1 — Release payload cache filtering

<a id="issue-8"></a>

## P2 / E2 [Tooling] - *Exclude interpreter caches from release payloads*

- **Problem:** Local installer restaging can include Python cache files that
  are absent from the published payload.
- **Expected outcome:** Staged installer payloads omit interpreter caches
  regardless of prior local execution.
- **Issue:** https://github.com/HisQu/buildben/issues/8

<br>

# Deferred

<a id="issue-9"></a>

## P3 / E2 [Tooling] - *Native installation proof remains pending*

- **Problem:** Linux checks leave native Windows and macOS installer behavior
  unproved.
- **Expected outcome:** Verify the maintained installer routes on native
  Windows and macOS.
- **Issue:** https://github.com/HisQu/buildben/issues/9
- **Revisit when:** Suitable native environments and authorization are
  available.
