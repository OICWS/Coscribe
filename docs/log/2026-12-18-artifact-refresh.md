# Keep running HTML previews through unrelated turns (shipped)

In #1609 a read or a write to another file replaced the open page and lost its selection.

## Shipped

- The scoped Design route can return the digest of the page with its referenced inputs embedded. Conversation activity checks that digest. Only changed pages get new frames.
- Artboards use their own revisions. Rechecking an unchanged canvas keeps its boards and save queue mounted. Dashboard Refresh still reloads on request.
- Web tests check the Pick button and navigations on Design, Dashboard and Home. They also replace a page, a dataset and a linked part. The route test covers a linked picture and an undeclared dataset.

## Not verified

Native desktop embedding and large canvases under load.
