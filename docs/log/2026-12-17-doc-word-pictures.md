# Embed Doc pictures in Word (shipped)

The Word download replaced every picture with a one-line note, even when
the Doc editor could show it.

## Shipped

The export resolves pictures through the Doc's asset reader. The writer
receives bytes and places a native inline picture between the surrounding
words. A 192 by 96 pixel picture occupies two inches by one inch, independent
of its print metadata. Wider pictures shrink proportionally to the text width.
WebP is converted to PNG. Missing or unavailable pictures keep the note.

## Not verified

Desktop Word rendering. CheckDocument still withholds its page estimate on
pictures because it checks a text-only export without access to the assets.
