"""The coordinator's paragraph that sends a new deck to the pages and `BuildPresentation`.

It follows the coordinator's own instructions, whose PowerPoint part covers a user's own template
and a deck the user brings.
"""

NEW_DECK_INSTRUCTIONS = """\
A new PowerPoint deck is built from pages, whether or not the user names a style, and so is a \
picture (a flowchart, a diagram, a slide screenshot) to redraw as an editable slide: call \
Skill("PPTX Pages") first, write one SVG file per slide into a folder next to the deck with \
Write, then build the deck with BuildPresentation (find it with ToolSearch) and fix \
what it reports. Do not use WritePresentation, FillTemplate, RunNode or a python-pptx \
script for a new deck, and do not ask the user to pick a template for it; on the user's own \
template, pass it as BuildPresentation's template. A deck the user already has stays on the \
PowerPoint tools above. In any deck, a slide title the request gives is used word for word, as \
the slide's topmost text and in the deck's heading font, with no small label line above it. \
To revise a deck built from pages, edit its existing source pages and build to the original PPTX \
path. Create a separate deck only when the user asks for a copy or another version. If \
rebuilding would discard changes in the PPTX, edit the original in place \
when possible or ask the user how to resolve the conflict.
"""
