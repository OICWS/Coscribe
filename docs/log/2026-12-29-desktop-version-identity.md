# Desktop bundle version identity (49-22, #2079 part 1)

The existing manual Windows build can stage an explicitly chosen version in
its temporary checkout before building. A blank input retains the checked-in
identity for ordinary builds. The desktop package, lockfile and bundled
server version must agree; optional update channel defaults to unknown, and
only an explicit non-prerelease selected build may be marked stable. The
desktop manifest/frozen server markers must agree. The standalone Python
package remains a separate release. The workflow still produces test artifacts and does not publish.

The local settings endpoint reads the running server version; the packaged
startup smoke compares the real desktop app and server with the selected
version and update channel. Synthetic tests stage two versions and reject
mismatched identities or inconsistent inputs.

Windows: the native packaged builds still need their normal hosted smoke.
No real release, installer publication, update installation or signing is part
of this change.
