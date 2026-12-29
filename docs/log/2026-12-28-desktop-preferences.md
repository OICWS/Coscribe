# Desktop preferences across restarts (49-21)

The desktop server still chooses a fresh loopback port on launch. The Electron profile now stores an explicit list of presentation preferences independently of that origin. The browser continues using local storage. Pin changes in desktop windows update the current set by item rather than overwriting another window's selection. No permission modes, account data, conversation state or other arbitrary local storage are copied.

The desktop smoke test selects the Artifacts list view, shuts down, holds the old port, and checks the layout after relaunch. The storage regression covers defaults, reopen, malformed state, excluded keys and disjoint pin changes.

Windows: manually change each choice in #2074 part 1, quit, reopen and record the build. No user's computer was used for development.
