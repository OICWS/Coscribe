# Embed a file beside one vertically merged form label

A label and its answer cell may each span several rows beside a column of
individual entries. The table grid lists the same two cells once per row.
Embedding a file beside that label used to refuse the single destination as
ambiguous.

Count each pair of physical label and answer cells once. Two independent
labels remain ambiguous even when they share an answer; one merged label with
two different answers is still ambiguous too. Synthetic Word form checks
cover all those cases, the saved object's position, its attachment, surviving
form text and merge markers. No native Windows Word run.
