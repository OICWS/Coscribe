# Keep Cyrillic names legible when writing a PDF

In the default Helvetica path, WritePdf silently drew a Cyrillic recipient's name as black
squares. It now draws only the affected runs with an installed Arial, Liberation Sans or DejaVu
Sans face in the requested style. The face must cover the actual characters and permit subset
embedding. If none qualifies, writing stops before publication. No font files ship with Coscribe.
ASCII-only PDFs and the existing CJK-font path are unchanged.

Author check: an independent Poppler render and text extraction of the actual staged PDF show
“Мария Иванова” instead of squares. Font inspection confirmed the embedded subset, including
distinct regular, bold and italic faces. Tests also cover heading style, missing faces, embedding
flags, unchanged existing output on refusal, ordinary Latin text and Chinese text. The local
host did not allow the final process lock, so this check does not claim a native Windows save.
