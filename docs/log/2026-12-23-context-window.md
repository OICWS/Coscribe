# Context window and automatic compaction

The composer ring now opens even before the first message in the full conversation view.
The panel distinguishes estimates from a reported total. It counts tools bound to the
request separately from deferred tools, lists memory references without storing another
copy of their contents, and separates free space from the point when older messages
will be summarized. A conversation can choose an earlier limit or return to automatic
compaction. The model's safety limit still applies.

Free space follows the normal row spacing when the request includes no memory files.
When memory details are available, an extra 8 px separates them from free space.

## Not verified
- Token accounting from paid providers and Windows display scaling.
