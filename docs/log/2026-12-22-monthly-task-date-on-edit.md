# Keep the saved monthly rule when its date was not edited

An existing monthly task may have a day but no start date. In a short month,
opening an every-31st task could roll its date picker to the first of the next
month, and an unrelated save then changed its recurrence. Use an actual date
with the intended day for display. Omit untouched monthly date fields from
the update so the server keeps both the recurrence and its optional start date.
A new task or a chosen different date still sets those fields.
