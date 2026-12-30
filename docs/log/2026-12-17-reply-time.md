# Keep a reply's time across reloads (shipped)

Reloading a conversation left Copy alone in the reply footer. The tab that
watched the reply finish was the only place that knew when it finished.

## Shipped

The model adapter stamps completed text in the AI message's response metadata
and strips that field from the copy passed to the model on later requests.
History carries the optional UTC time as `sent_at`. The chat reducer maps it
to the existing `doneAt` field for the footer and hover details.
Old messages with no recorded time still show Copy alone.

## Not verified

No live provider calls. The tests compare the request bytes produced locally
by the OpenAI and Anthropic adapters.
