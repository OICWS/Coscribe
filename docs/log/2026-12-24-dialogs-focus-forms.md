# Keys, drops and forms act on what is in front (shipped)

Why: item T8 of batch 46 in #1341. Keys and drops reached the page behind a dialog, Enter sent a
word the input method had not finished, and forms saved or ran with something other than what they
showed. 14 of its 18 bugs are here; 195, 218, 332 and 340 are the project's.

## Shipped
- **In front only.** The pasted-text preview is the browser's own modal dialog, as the PDF preview
  was; both use `components/ModalDialog.tsx`. A file dropped on any open dialog is not attached to
  the message behind it. Escape in an image's text annotation gives up those words only.
- **Focus.** Tab out of an open `SelectMenu` goes on from its button. While presenting, Space and
  Enter press the button in focus, and the keys work on after full screen starts or ends.
- **Unfinished words.** Enter and Escape are left to the input method in a board's text, a Doc's
  comment and question boxes, an image's text and a conversation's name.
- **The visible place.** A picture dropped on a Doc goes where it was dropped, never over the
  selected words.
- **Forms.** Run now scrolls its fields and keeps its buttons in reach, shows the option a default
  stands for, and lets an optional yes or no be blank. A rename starts from the whole name and saves
  nothing when it was left as it was.
- `/fork` and Run now no longer move a person who left and came back before the answer.

## Not verified
- A real Windows input method. Composition was simulated by its key events.
- The desktop app on Windows.

## Follow-ups
- Other boxes where Enter sends still don't wait for the input method (list in `docs/plan.md`).
