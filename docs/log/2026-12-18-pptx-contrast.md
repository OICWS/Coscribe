# Check the paint behind slide text

CheckDocument follows paint order through the text box's own fill. On a mixed background it
checks a conservative single-line area and can flag an unreadable first word even when the
rest crosses a colour boundary. Unresolved contrast is marked unverified. Text overlap uses
the same geometry as before.
