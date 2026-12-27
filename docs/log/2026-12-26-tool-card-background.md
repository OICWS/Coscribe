# A background task's state shows on the line that started it (shipped)

Why: a script moved to the background read "Ran a command" while it still ran, and when it ended
during a long reply the conversation said so only after that reply, though the task list already
had it. This is step 5 of the general tool card (#1986, settled with the maintainer on 2026-12-25).

## Shipped
- The line of a script or command that went to the background says how it is doing: "Running in
  background", "Finished in background", or that it ended with an error, at its time limit, was
  stopped, or was cut off when Coscribe closed. It changes when the task does.
- While a reply is still going, a task that ended adds "waiting for AI to process": the model hears
  of it in a turn of its own after that reply, as before. The words go once it is told or reads it.
- Opened, the line shows what the task printed, and follows it while it runs. Before, it stopped at
  what was printed before the move.
- Several of them in one run read "2 background tasks (1 still running)", apart from the commands
  that ran to their end.
- When the finished tasks are cleared from the panel, also from its own window, the line says only that the script was moved
  or the command started.
- An opened document check no longer lists the names of the checks that ran ("package, slides").
  What could not be checked is still there.

Nothing on the server changes: the page reads the task list and log it had already.

## Not verified
- The Windows desktop app and a real model.

## Follow-ups
- A sub-agent in the background has the same delay: its line still says only that it was started.
