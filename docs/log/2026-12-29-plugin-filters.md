# Filter installed plugins and marketplace sources (shipped)

The three-line button in Plugins sorted by name. People looking for their own work or a catalog source had to scan the list. A mixed plugin could lose its active status under Skills when the connected service was filtered out.

## Shipped

- **Created by you** lists standalone skills the server identifies as local. Both `/create-skill` and **Create with Coscribe** write these skills to disk. Editing the file or restarting Coscribe keeps the skill in the list.
- Only manual connectors and uploads selected with **Mark as mine** need marks. Coscribe records the connector name or the upload’s type and folder ID. Editing an upload keeps its mark. Removing it clears the mark, so a new upload in the same folder starts unmarked.
- The desktop app stores `coscribe.createdPlugins` in its UI preferences across launches, including when the port changes. The web app uses local storage for the current browser profile and origin.
- The marketplace offers **Verified** for pinned repositories and checked service addresses in the Coscribe directory and **Community** for sources the user added. Verification does not endorse the publisher or guarantee the plugin’s safety. Access still needs separate approval.
- Type and search narrow the selected filter together. Select it again or clear its chip to reset it. The search field offers alphabetical sorting.
- A mixed plugin uses all live connections for status. **Finish setup** opens a service page or the plugin's list of services, leaving the choice to connect to the user. Included skills fold below other plugins and appear in search.

## Not verified

- Real account sign-in. Tests used local fixtures.

## Follow-ups

None for this filter change.
