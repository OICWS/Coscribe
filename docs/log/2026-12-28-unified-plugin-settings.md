# Manage installed plugins and connectors together (shipped)

## Shipped

- In Settings, open Plugins. Filter the same list by Connectors or Skills.
  Find and add more plugins opens the marketplace. The installed preview,
  search, filters and Add menu use the same module.
- Inspect the contents and files of a package. A connector declaration leads
  to its separately configured service. An exact address match opens the
  catalog page. For other services, the custom form shows the declared name
  and URL or the command and arguments for confirmation. It reads those
  values on demand and leaves headers and environment variables blank.
  Adding a package never configures a service, signs in, starts a process
  or grants access. Packages with only unsupported components cannot be installed.
- Browser shows its existing tools and links to workspace site permissions.
  Settings and the desktop panel share the preference for opening links.
- Keep every same-named skill addressable by its qualified name. File and
  switch operations check the selected source. Short names work while unique.
  Preserve existing switch values, including old disabled names. Typing a
  short prefix in the slash menu finds each enabled qualified command.
  Disabling a skill hides its command and prevents invocation in open chats.
- Recognise Agent Plugins 1.1.0 before the legacy root, Claude and Codex
  manifest rules. Decision 0058 documents the boundary for declarations.

## Verification

- Before the change a second onboarding skill disappeared. Check the chosen
  copy through discovery, slash commands, invocation, switches, file reads,
  export and removal. Reject stale source selections. Test a connector-only
  package and one with no supported content.
- Upload a plugin with two onboarding skills in different folders. Open and
  read both, toggle one and verify the other keeps its command and identity.
  Also check equal folder names under two declared skill roots.
- Check the Notion and Linear catalog matches with different declaration
  names. Reject a stale source or file path. Verify a local argument with a
  space stays intact after confirmation. Disable an unambiguous skill in
  an open chat and check both spellings are refused before a model call.
- Run the web app with two local MCP providers and a mixed package. Exercise
  the connector flow, credentials in a disposable keychain, tool permissions,
  and preview, install and remove the Legal skills. Delay the package request
  to check that its row waits for the declarations.
- Upload a second brief in the local fixture. Check both qualified names,
  remove just the upload and verify the first source is intact. Round-trip
  a bundled plugin through ZIP export and upload. Each copy keeps its files,
  command and switch. The local copy cannot enable the built-in tool.
- [English and Chinese captures](screenshots/2095-c) include both themes and
  narrow windows. The update notice uses a simulated revision change. The
  retry view uses an injected HTTP 503. The installed services use test data.
- Run the desktop browser tests with their Electron doubles.

## Not verified

- Windows desktop with a real user profile.
- external account sign-in and live vendor tools.

## Follow-ups

- [#2095 D](https://github.com/OICWS/Coscribe/issues/2095#issuecomment-8136549891)
  covers the portable manifests after #2092.
