# Open plugin files from the component list (partly shipped)

An installed package and its marketplace listing used different layouts. The separate Skills tab was another place to find the same skill, and a display name alone could not identify its file.

## Shipped

- Both views use **Overview** and **Files**. The overview groups the declared components and puts the available publisher, access, source, version and license information alongside them. Narrow windows put those facts below the list.
- Groups show five rows before **Show all**. Several rows can stay open at once. A link opens the corresponding file and reveals its location in the tree. The overview keeps its expanded rows while the user reads the file.
- Installed skills retain their individual settings. A skill with the same name as another uses the package and source identifiers to match its file. Older listings without a path get a link only for an unambiguous match. An absent file cannot redirect the reader to a different one.
- The arrow on a connector in an installed package shows available details. The name still opens the existing setup or management page. A catalog match shows public information. Live tools need a server match and a connected service. Expanding a row does not establish a connection or grant access.
- Commands and agents remain inactive. Hook details, browser tools, permissions and prompts are unchanged.

## Screenshots

Chromium used a local server with an isolated directory. Studio notes is a sample folder with a connector declaration, six skills, a command and an agent. Its connector matches public catalog metadata. The Legal listing and files came from the pinned catalog. The before images include the file viewer update.

| View | Before | After |
| --- | --- | --- |
| Installed plugin, English | [Overview](screenshots/plugin-overview/before-light.png) | [Overview](screenshots/plugin-overview/after-light.png) |
| Marketplace, Chinese, dark | [Legal](screenshots/plugin-overview/before-dark.png) | [Legal](screenshots/plugin-overview/after-dark.png) |
| Narrow settings, English, dark | [Overview](screenshots/plugin-overview/before-narrow.png) | [Overview](screenshots/plugin-overview/after-narrow.png) |

[Connector and skills](screenshots/plugin-overview/expanded.png) · [More components](screenshots/plugin-overview/groups.png) · [Selected file](screenshots/plugin-overview/target.png) · [Marketplace files](screenshots/plugin-overview/marketplace.png)

## Not verified

- Windows desktop and native file dialogs.
- External account sign-in and live tool discovery. Connection states and namesakes were covered with local test data.

## Follow-ups

The overview omits publisher endorsements and scan claims. A package declaration can lack details until setup.
