# Read visible rich-text values in browser snapshots

ReadPage now includes rendered contenteditable textbox values under the same
80-character limit as other fields. The new read excludes masked editors and
editors marked for passwords or one-time codes. Filling and ref assignment are unchanged.

The office-form.html Chromium regression compares snapshots with rendered fields
before and after a batch fill and checks that reads preserve markup, focus and values.
No live model or external website was used.
