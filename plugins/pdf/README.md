# PDF forms

This plugin adds one skill, `pdf-forms`. It fills interactive fields or
places answers on a form with no fields. Other PDF tasks stay with the host.

## Install from a checkout

Use Python 3.11 or later in a virtual environment. From the repository root,
run `python -m pip install -r plugins/pdf/skills/pdf-forms/requirements.txt`.
Start the client in that environment so its Python can import the packages.

**Claude Code**

```sh
claude plugin marketplace add /path/to/Coscribe
claude plugin install pdf@coscribe
```

**Codex**

```sh
codex plugin marketplace add /path/to/Coscribe
codex plugin add pdf@coscribe
```

Ask the client to fill a form, give the answers and name a fresh output file.
Check the result before sharing it.

The scripts refuse encrypted and signed PDFs because rewriting them could
remove protection or invalidate a signature. An empty signature box is fine.
They stop before writing answers outside the Windows-1252 (WinAnsi)
character set, including Chinese. They cannot embed the additional glyphs
needed for a reliable appearance in another viewer.

## Source

The form scripts and guide come from [Anthropic's PDF skill](https://github.com/anthropics/skills/tree/719bc4d770751e89b8937629f83a2f87bcdef070/skills/pdf)
under the [Apache License 2.0](skills/pdf-forms/LICENSE.txt).
Modified upstream files carry a Coscribe notice.
