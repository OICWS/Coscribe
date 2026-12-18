# EditPdf preserves page labels and bookmarks after deletion (shipped)

Why: Sparse viewer labels shifted to other pages and the outline still referenced removed pages (#1609, bug 25).

What changed: On deletion, restart custom numbering ranges at the retained page's original counter. Drop deleted-target leaves and keep a parent with surviving children as a heading without a target. The original live destinations and view parameters remain intact. Printed numbering still follows renumber. The form guard runs first.

Checked: Direct EditPdf with the three-page navigation-controls.pdf and five-page Appendix examples, including both renumber settings, page-tree membership, source hashes, a closed group with named destinations, default numbering and retained internal and external links. Rechecked the mixed XFA refusal with the public blank 2026 W-4. No native viewer check. Links targeting removed pages are a separate issue.
