# 0111: Look upstream before building a general capability

Status: accepted (2027-01-01, maintainer). Builds on 0010, which did this for Office files.

## Context
Coscribe already stands on LangGraph, Codex's command sandbox (0022), the model SDKs, MCP and Keyring.
Much of what sits above them was written here first and compared with mature projects later, or never
on the same tasks. The maintainer judged that too much time went into rebuilding general parts.
What needs Coscribe's own effort is reliable Office editing, its verification and the experience of
ordinary users.

## Decision
- For a general capability (search, orchestration, context, a sandbox, browser control and the like)
  the order is: find upstream projects, read their code and licence, compare on a small scale, and
  only then decide to write our own.
- Reusing as is, adapting, and improving on the design are equally acceptable. Measured results decide:
  quality, reliability, speed, cost and upkeep.
- Something new needs a reason to be written here. Something that works is not replaced without
  evidence, and a proven gain is not refused because ours already exists.
- What is reused is pinned to a version and called through a thin interface of ours, so that it can be
  replaced. Licences and copied code follow 0010.
- Whoever starts such work first writes down what was checked upstream and why it is or isn't used.
  Fixes and small changes are exempt.

The steps are in `docs/workflow.md`, "Decisions".

## Consequences
- Such work starts with a short study. The study has to stay small, or it becomes the repeated work
  it is meant to prevent.
- This changes no earlier choice by itself. Replacing one takes its own evidence and its own record.
