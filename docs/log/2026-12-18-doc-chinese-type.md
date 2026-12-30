# Chinese Doc headings and body share a sans-serif family (shipped)

Why: In the [dots sample](https://github.com/OICWS/Coscribe/issues/1533#issuecomment-7828158889), the numbers and the Han characters in the same heading used visibly different typefaces.

## Shipped

- The editor and reading view choose Microsoft YaHei, PingFang SC, then Noto Sans CJK SC for Chinese text and digits across the page. The PDF print copy inherits the choice. English keeps its existing defaults. Saved font preferences still win.
- Fresh Chinese Doc exports to Word name the same family for Western and East Asian text in the document defaults, title and headings. Word stores one face per script, so the exporter checks standard system font locations in order and requests YaHei if none is found.
- Regression tests cover the two sample headings, numbered body text, switching documents, saved preferences, Word styles and font order. The PDF previews show the same text before and after on Linux.

## Not verified

Native Windows and macOS rendering and substitution on a different reader's machine. A desktop test could inspect the printed PDF and the fonts shown by Word on those systems.

## Follow-ups

The overseer supplies the UI screenshots for #1341 item 0d.
