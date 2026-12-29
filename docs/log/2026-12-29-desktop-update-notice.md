# Desktop update notice (49-22, #2079 part 2)

Only an explicitly stable packaged Windows app with matching desktop and
frozen server identity uses the local server to read the project's public
release metadata, once per launch. The saved switch defaults on; disabled,
damaged config, offline, slow or broken metadata is silent. Unknown/legacy
and preview builds remain quiet without changing the saved switch. The old
unversioned beta tag and embedded 0.1.0 do not establish a release channel.
Only newer published stable releases may be offered.

The native notice is silent, once per shown version, and uses the existing
notification setting. It links to the project's release page only on click.
No download, install, restart, auto-publication or signing.

The request uses the active saved proxy, no account, local identifier,
app version, conversation, file name or provider key. Synthetic HTTP and
native notification stubs exercise the contract, including switching off
while a response is pending. See the security review pack.

Not verified: Windows native notification and actual public provider
request; no live check was made during development.
