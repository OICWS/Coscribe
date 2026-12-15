# Start scripts from a CLI outside the repository (#1196)

## Shipped

Resolve the scratch root and Node package directory from the parent process before launching
a child in the workspace. The default state directory remains relative to the CLI. Foreground
and background scripts share these path helpers.

## Checked

From a temporary directory, the CLI used the default state path and a separate workspace.
Before the fix the child looked for guard_runner.py under the workspace and exited with code 2.
Afterwards the guarded interpreter wrote the requested file there and cleaned up its scratch
folder. A separate check verifies the Node module directory with relative state.

## Not verified

Windows AppContainer and the live model were not run locally. Windows uses the same path
builders and supplies the workspace as the child working directory.

## Follow-ups

None.
