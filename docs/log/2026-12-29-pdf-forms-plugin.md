# Fill PDF forms in Claude Code and Codex (shipped)

The standalone [PDF plugin](../../plugins/pdf/README.md) offers one skill,
`pdf-forms`. Coscribe's existing tools still handle other PDF work.

## Shipped
- Copied the guide, eight scripts and Apache license from
  [Anthropic's PDF skill](https://github.com/anthropics/skills/tree/719bc4d770751e89b8937629f83a2f87bcdef070/skills/pdf).
  [Decision 0069](../decisions/0069-office-engines-are-packages-the-app-and-plugins-share.md)
  records the exception for copied scripts.
- Fixed string choices and fields shared across pages. Text on forms without
  interactive fields has a saved appearance. The preview uses pypdfium2.
- Both writers stop before saving encrypted or signed documents and text
  that needs an unsupported font, including Chinese. Read-only fields are
  identified and cannot be filled. W-9 and W-4 retain their XFA data and
  the original bytes covered by Adobe Reader usage rights.
- Installed from a clean checkout in fresh Claude Code 2.1.358 and Codex
  0.180.0 profiles. Both copies ran all eight commands. The PDF manifest
  targets Agent Plugins 1.0.0, the version this Codex release accepts.

## Not verified
- Windows and Adobe Acrobat. The checks ran on Linux with standard and
  XFA-enabled PDFium builds.
