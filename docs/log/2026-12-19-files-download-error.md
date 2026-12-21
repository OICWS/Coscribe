# Keep Files open when a download fails (shipped)

Following a download link replaced the app with the server's JSON error if the file had moved.

## Shipped

- Files checks the original download response before saving its bytes. A 404 leaves the file open and explains that it may have moved or been deleted.
- The Chromium test checks that the same tab and menu still work, no download starts on failure and successful downloads keep the filename and current contents.

## Not verified

Windows desktop downloads and very large files. Files now prepares a blob before starting the browser download.

## Follow-ups

None for bug 39 in #1609.
