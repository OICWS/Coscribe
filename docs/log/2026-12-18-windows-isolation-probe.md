# Serialize first use of the Windows script profile (shipped)

Multiple workers can start with independent script environments and still ask Windows
to create the same AppContainer profile. A failed first probe then blocks every test
that uses its cached result.

## Shipped
- A Windows mutex coordinates creation and SID lookup per user profile and container
  name. A process with a cached SID takes no extra lock. A timeout refuses the launch.
- Probe revision 2 checks the machine again on first use after upgrading. The probe
  still checks folder access, deletion and network isolation before any script runs.
- The regression test starts four independent Windows processes against one new
  profile. A separate cache test checks that a current failure still blocks scripts.

## Not verified
- Concurrent interactive sessions under one Windows account on a shared desktop.
