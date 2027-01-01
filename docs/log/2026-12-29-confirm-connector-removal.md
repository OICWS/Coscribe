# Confirm connector removal in Plugins (shipped)

The row menu and connector details said **Disconnect**. The marketplace could even say **Cancel** during sign-in. Both actions immediately deleted the saved configuration, per-tool permissions and local sign-in data.

## Shipped

- **Remove connector** opens the same confirmation from the list, a plugin's connector page and the marketplace. It names the connector and shows the host for a remote service. **Cancel** has focus. Closing the dialog sends no request.
- If a refresh reveals a different address or local command under the same name, the old confirmation no longer applies. A pending removal blocks a second request. A failed one leaves **Created by you** intact and allows a retry.
- Confirming removes just that connection. Installed plugins stay in place. A separate action to pause a connection and keep its configuration would need different server behavior.
- In a local test with two MCP servers, cancelling preserved both servers and both tool settings. Removing one and adding it again restored the default approval setting. The other server kept its blocked tool.

## Screenshots

| View | Before | After |
| --- | --- | --- |
| English, light | [Menu](screenshots/connector-removal/base-en-light-menu.png) | [Menu](screenshots/connector-removal/after-en-light-menu.png) |
| Chinese, dark | [Menu](screenshots/connector-removal/base-zh-CN-dark-menu.png) | [Menu](screenshots/connector-removal/after-zh-CN-dark-menu.png) |

[Marketplace confirmation](screenshots/connector-removal/market-zh-CN-dark-confirm.png) · [390 px, light](screenshots/connector-removal/after-zh-CN-light-confirm.png) · [480 px, dark](screenshots/connector-removal/after-en-dark-confirm.png)

## Not verified

- Windows desktop and live provider sign-in. The browser checks used Linux Chromium, local MCP servers and simulated sign-in responses.

## Follow-ups

None for the confirmation flow.
