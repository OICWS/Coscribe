# Let the input method handle composition in the slash menu

The composer now leaves Enter, Tab, arrows, and Escape to the input method
while composition is active, even when the slash-command menu is open.
Previously the menu could replace the draft or move its selection before
the input method finished. Outside composition, selecting and sending
a command still takes the same actions.

The regression uses the real Composer with simulated composition events
and covers both slash suggestions and ordinary Chinese input. It does not
replace a native Windows IME check. Dismissal during a delayed command
refresh is a separate issue.
