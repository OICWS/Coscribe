# ReviewWork respects the reviewer's image support (shipped)

Bug 412 in #2065 showed that a text-only reviewer received preview images. A review
with no findings could then tell the caller to deliver a file whose layout was unchecked.

## Shipped

- ReviewWork checks the model's existing image capability before reading preview bytes.
  Reviewers that can see images still receive the authorized batch of previews.
- If requested previews cannot be shown, the report lists layout under `not_checked`
  and withholds the instruction to deliver. A prose reply keeps its text and states
  the limitation. Reviews without a preview request keep their existing behavior.

## Not verified

- Scripted models and synthetic previews exercised the review tool. No live provider
  request or provider rejection was tested.
