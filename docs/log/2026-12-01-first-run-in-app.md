# The app opens with no model; the first provider is added in Settings (shipped)

Why: on a fresh desktop install the separate first-run setup page could not be clicked (the
splash page makes the whole window a drag region, and on Windows the setup page, which declares
none of its own, kept it), and it offered three providers with a typed model name while
Settings > Providers offers nineteen, a key link and the model list.

## Shipped
- `Settings.default_model` may be empty; `coscribe-web` starts the real app with no provider, and
  the separate setup app (`web/setup_app.py`) and its two-server hand-over in `_run_web_server`
  are gone.
- A conversation opened without a model gets a stand-in (`resolve_chat_model("")`); the chat
  socket answers a message with "Add a model to start" instead of running a turn, and once a
  provider exists the conversation switches to the default before the turn.
- The first provider added in Settings > Providers becomes `COSCRIBE_DEFAULT_MODEL` (in `.env`
  and live).
- A card above the message box ("Add a model to start", `NoModelCard.tsx`) opens Settings >
  Providers; while it shows, Enter keeps the draft instead of sending.
- A Getting started checklist (`frontend/src/components/onboarding/`, a new feature folder): a
  row at the foot of the sidebar's conversation list ("2/4") that expands into four steps, each ticking itself from the
  server: add a model, choose a work folder, try a first task (puts a ready request for a short
  deck in a new conversation's message box), connect an app (optional). The down arrow collapses it;
  Hide in its "..." menu removes it, remembered in the browser.
- `/doctor` says "No model is set up yet" and points at Providers; the CLI exits with what to set.
- Checked live on Linux: no key, the card, DeepSeek added through the Providers page, the open
  conversation answers on DeepSeek; the checklist goes from 1 to 3 of 4 as the steps are done.

## Not verified
- The desktop app on Windows: the window with no provider, and that it can be clicked and dragged.

## Follow-ups
- The first task's request is fixed English text; sample files for a Word or Excel task.
