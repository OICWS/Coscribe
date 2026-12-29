# The user docs

The pages at `<site>/docs/<language>/`: how to use coscribe, for the people who use it, not for
the people who build it. One Markdown file per page in `content/<language>/`, in the order
`nav.toml` gives. Its `topics` list groups the article sections used in the sidebar and the
mobile drawer. `build.py` adds the topic navigation, page sidebar, outline, search and language
menu, then writes `site/docs/`, which is not committed. `docs/` itself opens the reader's
language. The overview uses the titles and descriptions from its linked guides. Its search and
book illustration live in `cover.html`. The handbook and shared icons live in `content/images/`.

## Languages

The website publishes English (`content/en/`) and Simplified Chinese (`content/zh/`), as set in
`i18n.toml`. English is the reference. When a Chinese page is missing, its URL shows the English
article with a notice. Update both versions in the same pull request. Old article URLs for
retired languages redirect to the corresponding English page and preserve the heading link.
The Pages workflow builds on pull requests that touch `site/` and
publishes from `main`.

```bash
pip install "markdown-it-py==4.3.0"
python site/_docs/build.py          # then serve site/ (python -m http.server -d site)
python site/_docs/build.py --check  # what CI runs: fails on a broken link or an unlisted page
```

## When a change makes a page untrue

A change to something a person sees (a button, a setting, a mode, a command) changes its page in
the same pull request. Search `content/` for the label the UI shows.

## Writing a page

- Front matter: `title` and a one-line `description` (it is the lead under the title and the
  search snippet).
- Name the UI exactly as it reads in the app, in bold (**Settings › Providers**).
  In Chinese guides, use the labels shown in Simplified Chinese (**设置 › AI 服务商**).
  Check `office-agent/frontend/src/locales/zh-CN/` and the screen in context. Keep English
  only where the app still shows it, for example in the output of `/doctor`.
- Link another page by its file, relative to this one (`../get-started/providers.md#anchor`), so
  the link works on GitHub too. A `## Heading {#id}` sets an anchor by hand.
- Use a plain blockquote for a reusable example request. The page adds a copy button.
- Callouts: a quote starting with `[!NOTE]`, `[!TIP]`, `[!IMPORTANT]` or `[!WARNING]`.
- Pictures go in `content/images/`, shared by every language, and are linked relative to the page.
- Anchors that other pages link to are set by hand in every language (`## 权限模式 {#permission-modes}`),
  so one link works in all of them.
- The installation and first-conversation guides number the procedural headings through their
  stable anchors in `GUIDE_STEPS`. Keep reference sections and links to the next guide separate
  from those steps.
- Say only what the app does now; check it in the code or the running app, not in a log.
- Leave a space after bold UI labels that end in punctuation, such as **Change…**, so Markdown
  recognizes the closing marker.
