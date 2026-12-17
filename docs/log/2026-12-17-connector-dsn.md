# Cover connector TCP credentials and password arguments (shipped)

A connector could echo a scheme-less MySQL DSN or a password from a short
command-line option without the redactor recognising it.

## Shipped

The connector registers the user and password together for a TCP DSN, plus the
password separately. It also registers a password after `-p` or `-P` and applies
the existing opaque token test under neutral flags. Host and database names,
ordinary options and port numbers stay readable in the regression cases.

## Not verified

No live connector was needed. The tests use synthetic settings.

## Follow-ups

Short standalone passwords remain ambiguous. The existing eight-character
minimum avoids hiding ordinary words across unrelated output.
