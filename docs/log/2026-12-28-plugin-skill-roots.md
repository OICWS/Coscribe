# Keep marketplace skill selections through installation (shipped)

Adding one plugin from a shared repository root used to bring in its siblings.
Discover also counted examples nested inside skills that the loader never registered.

## Shipped
- Discover and the folder loader resolve the same skill paths. A root marketplace
  selection limits the package. Claude manifest paths extend the default folder.
- Check the marketplace and manifest against the pinned tree. Keep root selections
  in a separate paths file so custom directories survive an export without
  exporting provenance or editing the downloaded manifest. Old indexes resolve at their original commit.
- Count installed source skills by their path and provider even when their display
  name differs. Leave existing files and switches in place.
- Copy both marketplace indexes and the plugin fixtures to the mutation test checkout.

## Not verified
- Windows desktop with a live marketplace. Regression cases use offline Git tree fixtures.

## Follow-ups
- [#2095 C](https://github.com/OICWS/Coscribe/issues/2095#issuecomment-8136549891)
  covers names shared by several plugins.
