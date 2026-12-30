# Keep saved Doc history and discussions when metadata cannot be read

Opening a Doc used to treat an unreadable version index as empty and prune real
snapshots. Both recording a version and planning a save now check the index
against existing snapshots before deciding which versions to retire. A missing
or empty index still initializes a new history when no snapshots exist. This
does not guess the order of damaged history or rebuild missing records. A
verified pre-publication interruption can initialize its original version when
the remaining snapshots match the receipt. Only previously indexed versions
retired by a successful update are pruned; unindexed files are left alone.

Reading comments remains tolerant. Changing them no longer writes an empty
discussion over unreadable or unrecognized data. Valid UTF-8 with a BOM is
decoded normally. The previous test that expected malformed comments to be
replaced now checks that the read stays tolerant while writes leave bytes intact.

Tracks Bugs 161 and 201 in #1609. These are separate storage paths.
