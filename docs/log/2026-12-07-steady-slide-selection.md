# Keep the slide preview steady during selection (shipped)

A small pointer movement during a click could start a slide edit at fit zoom. The editor would switch renderers for the entire slide and could save an unintended move.

The editor now waits for four screen pixels of pointer travel before drawing or moving an object. Clicks within that distance keep the preview and format bar visible. The Playwright regression selects text, moves the pointer two pixels during the next click, and checks that the preview stays in place and the source stays SVG.
