# 0083: Task events can use a free port when the default is busy

Status: proposed for #1341 batch 28 item 7. Narrows 0040 for default port conflicts.

## Context

A task could receive no events if another program already owned 8790.
The error sent the user to a setting that no longer exists.

## Decision

Try 8790 on loopback first. When it is busy and the user left the port unset,
let the OS assign a free loopback port. The task reports its actual address.
An explicit port stays fixed even when the user chose 8790.

## Consequences

Senders must use the address shown on the task. The fallback lasts for the
listener's lifetime and can change after a restart. A sender that needs a
stable address can pin the port with `COSCRIBE_WEBHOOK_PORT`. The per-task
key, loopback binding and rules for origins remain as in 0040.

Retired wording: "A busy port is shown on the task."
