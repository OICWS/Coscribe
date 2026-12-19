# Read PowerPoint scatter points by series

PowerPoint Read now pairs each series' saved X and Y coordinates by point index.
A dash marks a blank, so a missing Y leaves later pairs in place. Unsupported
chart data is marked explicitly. The regression uses a two-slide deck with a
column chart as the control and checks the file hash after each Read.
