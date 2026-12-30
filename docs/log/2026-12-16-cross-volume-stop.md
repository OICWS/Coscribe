# A Doc move across volumes that stops after publication is checked on Windows (shipped)

Why: #1481 checks a locked destination across two volumes, but not a process that ends during
the move (#1381, part 4).

## Shipped
- `tests/test_windows_real.py`: a child process moves a Doc and its side folder to another
  volume and ends (`os._exit`, no cleanup) when the move starts retiring the source. On reopen
  both Docs are whole byte for byte, and moving again is refused because the destination already
  holds the copy. Runs in `windows-more-checks.yml`, which now also runs when
  `tools/document_files.py` changes.

## Not verified
- Nothing tells the person about the duplicate at startup; only a repeated move reports it.
