# Open Bypass settings from the permission menu (shipped)

Until Bypass is allowed, the permission menu lists Auto, Manual, Accept edits and Plan and ends with "Allow bypass permissions in Settings", which opens General settings at the Bypass switch. Once the switch is on, Bypass permissions is the fifth mode in the menu and the Settings row is gone.

The menu shows a Recommended badge on Auto when another mode is selected, the configured default, the selected mode and number-key shortcuts. The Settings row says what Bypass risks and links to the safety guidance. A unit test shows the menu cannot switch a conversation to Bypass while Settings has not allowed it, even when the last state message still said it was allowed; the browser test follows the switch from the menu to Settings and back.
