# Checkpoint cleanup finishes before the chat store closes (shipped)

A chat or scheduled wake can finish while background cleanup still needs
the checkpoint database. Closing the database first could interrupt that work.

## Shipped
- The chat store stops accepting new cleanup work during shutdown and waits
  for active cleanup to finish before it closes SQLite.
- The web server cancels startup cleanup and waits for it to exit even if
  the scheduler reports an error. The rules for keeping checkpoints and
  recovering pending approvals are unchanged.

## Not verified
- Native Windows file sharing during shutdown.
