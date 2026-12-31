# Keep the welcome screen on first folder selection (Bug 417)

Why: a new conversation starts with a fallback folder. Treating the first
selection as a move added a system message to an empty conversation.

## Shipped
- The chat reducer applies the first explicit folder to an empty chat quietly.
  A move from an already selected folder or after a turn still adds a notice.

## Verification
- Reducer tests cover first setup, choosing an environment, switching back
  before sending a message, changing folders after a turn and reconnecting.

## Not verified
- Native desktop launch and the rendered welcome screen.
