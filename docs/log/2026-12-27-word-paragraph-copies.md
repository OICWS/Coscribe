# Verified Word paragraph copies (shipped)

## Shipped

The Word engine binds a batch to a complete file revision, paragraph
numbers and exact original text. It writes a new file only after checking
the changed text, retained formatting, untouched parts and Word schema.
A stale file or an occupied destination stops publication.

The app uses the same paragraph search, run editing and saved-value checks.
Its existing Edit, MultiEdit and tracked-change tools keep their current
grants, tool schemas and commit behavior. The new copy interface is a
library call. The standalone wheel contains the run editor and validator.

The copy API checks the original and edited main document XML separately.
It identifies an existing format error before changing any text. The
registered app tools keep their existing policy for pre-existing faults.

## Verification

On 38 synthetic documents from the app's Word writer tests, the installed
wheel and app made 36 byte-identical pairs with matching receipts. Both
refused the other two targets because they had pending revisions. The new
copies passed the Microsoft Open XML SDK. Tests also inject changes in
selected text, a neighbour, formatting, an XML comment and another part.

## Not verified

Opening and saving the generated copies in desktop Microsoft Word on Windows.

## Follow-ups

Expose inspection and copy editing through the local MCP server and the
Word editing plugin.
