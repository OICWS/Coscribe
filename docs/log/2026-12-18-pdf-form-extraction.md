# Extract a fillable PDF and inspect a script render (shipped)

The two #1539 sessions used a blank form. EditPdf now accepts a page selection for a
separate copy. It reuses the deletion path for fields, widgets and navigation, keeps
printed numbers by default, and drops orphan objects when writing the extract. A
named destination or local link to an omitted page could keep its form data reachable.
The extract prunes these targets and clears remaining references to discarded pages. XFA
synchronization remains unsupported. A mixed form is refused before publication.

ViewImage can open a successful foreground Python or Node run's scratch render for the
same agent and workspace in the current turn. It uses the resolved path. General reads
and writes gain no access, and turn exit cleans up the retained directories.

Checked with text inputs, check boxes, a URL annotation and a reopened filled copy.
No Windows viewer or live model session was run.
