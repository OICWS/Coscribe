# Distinguish adjacent chat chart tick labels

A narrow range around twelve million (or around 0.00012) could render five
identical scientific-notation labels at different heights. Keep the existing
compact formatting unless different tick values collide, then increase display
precision. The plotted values, tick positions, units and table stay unchanged.
