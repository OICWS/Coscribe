# Review the standalone adapter's shared directory

The HTTP app and CLI now use the same token requirements. The adapter checks the
physical directory after resolving aliases and accepts ordinary filenames and
single-link documents for reads and local deck output. HTTP still registers only read tools.

## Not verified

No public server, registry or client credential was used. The Windows job checks
junctions, case and the spelling returned by the machine's short-name API.

## Follow-ups

The operator must control the shared tree. The checks do not isolate concurrent
changes to the filesystem by another process. Distribution remains on hold under #1275.
