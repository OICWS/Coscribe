# COSCRIBE_APP_DATA_DIR keeps a copy fully apart from the installed one (shipped)

Why: a second copy of the desktop app, started on its own data for trials (the synthetic user
runs in #1313), still reached the installed copy's data in three places.

## Shipped
- `runtime/dotenv_file.py`: `app_data_dir()` follows `COSCRIBE_APP_DATA_DIR`, as the shell's
  `appDataDir()` already did, so a folder with no `.env` no longer falls back to the real
  `%APPDATA%\Coscribe\.env`.
- `runtime/secrets.py`: under the override, keychain entries go under the service
  `coscribe@<folder>` (`service_name()`), since refs such as `custom-provider:deepseek` are the
  same in every copy. Without the override nothing changes, so saved keys stay readable.
- Desktop shell: under the override, Electron's own data (`userData`: the browser panel's
  cookies and site permissions) moves to `<folder>\electron`, before the single-instance lock is
  taken, so the copy no longer hands its launch to an installed copy that is running.
- Tests run with `COSCRIBE_APP_DATA_DIR` in their own temporary folder (`tests/conftest.py`),
  which closes the `docs/plan.md` item about tests reading the machine's real `.env`.
- `scripts/smoke.mjs` checks that `userData` is inside the app-data folder.

## Not verified
- On a real Windows machine with the installed app running: that the second copy starts beside it
  and leaves `%APPDATA%\Coscribe` and Credential Manager's `coscribe` entries alone. The desktop
  smoke job on Windows runs the new `userData` check.
