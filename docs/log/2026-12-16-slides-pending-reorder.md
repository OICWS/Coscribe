# Check slide reorder against a pending edit across restart (#1264)

## Shipped

One panel moves the cover while another has a private title edit on the original revision. Exercise both requests through the web API and reopen the app on the same data. Check the order by slide ID and the exact text available for Download copy.

## Checked

The existing protections in #1442 and #1447 held on main. The move committed, the old save returned 409, and every workspace file kept its bytes and modification time through rejection and restart. The saved draft retained the old version and pending text. All 17 slide draft and arrangement web tests and the backend fast checks passed.

## Not verified

No browser download or desktop restart was exercised. The test reopens the web app and checks the text returned to the panel.

## Follow-ups

None.
