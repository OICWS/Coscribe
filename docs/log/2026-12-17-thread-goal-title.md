# Use the first request for a conversation title (#1341 item 7)

A side model sometimes answers a request with its next step or a refusal.
Both the early naming call and its retry now take only the first user message.
When the model opens with “I’ll” or “I can’t”, the same title cleanup and
sidebar length limit apply to a short excerpt of that message instead.

## Checked

Both reported openings produced misleading titles on main. The web tests now
observe the user goal in the title event and the saved thread preview.
The existing Q3 title and side-model fallback tests also pass.

## Not verified

Live provider responses and other languages' narration patterns.
