"""The one lock around PDFium."""

from __future__ import annotations

import threading

# PDFium is not thread-safe: two threads rendering or reading at once crash the whole process
# (a segmentation fault, which takes a server with it), and the app's Slides panel asks for every
# thumbnail at the same time, so every caller in a process holds this lock for as long as it has
# a PDFium document open.
PDFIUM_LOCK = threading.RLock()
