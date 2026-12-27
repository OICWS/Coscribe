# Codex's result reaches the review check of a pull request opened with a label (shipped)

Why: `independent-review` stayed red on #1893 after Codex's clean review. Opening a pull request and
labelling it starts two `PR text` runs in the same second. Since #1887 one cancels the other, and
`Codex review rerun` picked the cancelled one and stopped.

## Shipped
- `Codex review rerun` skips cancelled runs and takes the highest run number, not the list's first.

## Not verified
- The workflow on GitHub: it runs only from `main`'s copy.
