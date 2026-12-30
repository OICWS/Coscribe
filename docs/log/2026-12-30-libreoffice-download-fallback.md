# Keep the pinned LibreOffice download available (shipped)

Why: Bug 433: the official archive returned HTTP 500 in both nightly Windows jobs and in an
independent lightweight request. The prior Windows checks passed, and the pinned installer and
download test had not changed.

## Shipped
- Keep the canonical archive first. Only the currently pinned 26.8.1.1 Windows MSI can use the
  temporary official development server, on the last of the existing three attempts after two
  primary transport failures. No alternate source after an integrity, disk or authorization
  failure, or when the caller supplies a URL.
- Verified the alternate source by streaming all 374,870,016 bytes without installing them: SHA-256
  `c6298b10cfa1748bcbedad94c62ce771e240e5021bfd6d7a967cd571b04b5312` equals the existing pin.
  No version, size, hash, timeout, extraction or conversion check changed.
- Synthetic download controls exercise the public installer and partial-file cleanup without a
  real MSI or provider call.

## Not verified
- Windows: real MSI extraction and conversion through the alternate source; normal Windows CI
  must still verify both.

## Follow-ups
- Remove the temporary development-server source at the next stable pin update (decision 0026).
  It is not a permanent distribution mirror.
