"""Builds the user documentation in site/docs/ from the Markdown in site/_docs/content/.

The pages are plain Markdown so that a session changing a feature can change its page in the
same pull request, and so the app's own model can read them; this script only adds the frame.

    python site/_docs/build.py            # writes site/docs/
    python site/_docs/build.py --check    # builds into a temporary folder; fails on a broken link

Each language is a folder: content/en/ is the reference, and every page must exist there.
A published language that lacks a page shows the English one with a notice.

Needs markdown-it-py (pinned in .github/workflows/pages.yml).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from markdown_it import MarkdownIt

HERE = Path(__file__).resolve().parent
CONTENT = HERE / "content"
SITE = HERE.parent
REPO_BLOB = "https://github.com/OICWS/coscribe/blob/main/site/_docs/content/"
REFERENCE = "en"
RETIRED_LOCALES = ("de", "es", "fr", "ja", "ko", "pt", "ru")
GUIDE_STEPS = {
    "get-started/install": ("download", "first-start", "choose-a-workspace"),
    "get-started/first-conversation": ("describe-a-task", "watch-it-work"),
}
OVERVIEW_GUIDES = {
    "get-started": ("install", "providers", "first-conversation"),
    "office": ("excel", "powerpoint", "word", "pdf"),
    "workflows": ("workflows", "scheduled-tasks"),
    "help": ("troubleshooting", "privacy-and-safety"),
}

# Drawn for these docs, in the spirit of the GitHub alert icons: info, bulb, flag, triangle.
_ICON = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>'
)
CALLOUT_ICONS = {
    "note": _ICON.format(
        '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.6v.1"/>'
    ),
    "tip": _ICON.format(
        '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2V16h5.2v-.2'
        'c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>'
    ),
    "important": _ICON.format(
        '<path d="M4 4.5h16v11H9.5L5 19.5v-4H4z"/><path d="M12 7.5v4M12 13.6v.1"/>'
    ),
    "warning": _ICON.format(
        '<path d="M12 3.5 21.5 20h-19z"/><path d="M12 10v4.5M12 16.9v.1"/>'
    ),
}
CHECK = (
    '<svg class="check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>'
)


@dataclass
class Page:
    lang: str
    slug: str  # "get-started/install", or "" for the docs home
    title: str
    description: str
    source: Path
    fallback: bool = False  # shown from English because this language lacks it
    group: str = ""
    body: str = ""
    body_md: str = ""
    toc: list[tuple[int, str, str]] = field(default_factory=list)
    text: str = ""


class BuildError(Exception):
    pass


def front_matter(raw: str, path: Path) -> tuple[dict[str, str], str]:
    # Only "key: value" lines: a YAML parser would be one more dependency for two fields.
    if not raw.startswith("---\n"):
        raise BuildError(f"{rel(path)}: starts without a --- front matter block")
    end = raw.index("\n---\n", 4)
    meta = {}
    for line in raw[4:end].splitlines():
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()
    if not meta.get("title"):
        raise BuildError(f"{rel(path)}: has no title")
    return meta, raw[end + 5 :]


def rel(path: Path) -> str:
    return path.relative_to(SITE).as_posix()


def slugify(text: str) -> str:
    # Headings in Chinese, Japanese or Korean keep their characters, so an anchor still says
    # what it points to.
    text = re.sub(r"[^\w\s-]", "", text.strip().lower())
    return re.sub(r"[\s_]+", "-", text).strip("-") or "section"


def page_path(lang: str, slug: str) -> Path:
    return CONTENT / lang / (f"{slug}.md" if slug else "index.md")


def load(groups: list[dict], lang: str) -> dict[str, Page]:
    slugs = ["", *(f"{g['id']}/{n}" for g in groups for n in g["pages"])]
    if len(set(slugs)) != len(slugs):
        raise BuildError("nav.toml lists a page twice")
    pages: dict[str, Page] = {}
    for slug in slugs:
        path = page_path(lang, slug)
        fallback = not path.exists()
        if fallback:
            if lang == REFERENCE:
                raise BuildError(
                    f"nav.toml names {slug or 'index'!r}, but {rel(path)} does not exist"
                )
            path = page_path(REFERENCE, slug)
        meta, body = front_matter(path.read_text(encoding="utf-8"), path)
        page = Page(
            lang, slug, meta["title"], meta.get("description", ""), path, fallback
        )
        page.body = page.body_md = body
        page.group = slug.partition("/")[0]
        pages[slug] = page
    listed = {page_path(lang, s) for s in slugs}
    for path in (CONTENT / lang).rglob("*.md"):
        if path not in listed:
            raise BuildError(f"{rel(path)} is not listed in nav.toml")
    return pages


def render(page: Page, pages: dict[str, Page], md: MarkdownIt, words: dict) -> None:
    tokens = md.parse(page.body)
    used: set[str] = set()
    steps = GUIDE_STEPS.get(page.slug, ())
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and tok.tag in ("h2", "h3"):
            inline = tokens[i + 1]
            explicit = re.search(r"\s*\{#([\w-]+)\}$", inline.content)
            if explicit:
                anchor = explicit.group(1)
                inline.content = inline.content[: explicit.start()]
                inline.children[-1].content = re.sub(
                    r"\s*\{#[\w-]+\}$", "", inline.children[-1].content
                )
            else:
                anchor = slugify(inline.content)
            base, n = anchor, 2
            while anchor in used:
                anchor, n = f"{base}-{n}", n + 1
            used.add(anchor)
            tok.attrSet("id", anchor)
            if tok.tag == "h2" and anchor in steps:
                tok.attrSet("data-step", str(steps.index(anchor) + 1))
            page.toc.append((int(tok.tag[1]), inline.content, anchor))
        if tok.type == "th_open":
            tok.attrSet("scope", "col")
        if tok.type == "blockquote_open":
            inline = next((t for t in tokens[i + 1 :] if t.type == "inline"), None)
            m = inline and re.match(r"\[!(\w+)\]\s*", inline.content)
            if m and m.group(1).lower() in CALLOUT_ICONS:
                kind = m.group(1).lower()
                tok.attrSet("class", f"callout callout-{kind}")
                inline.content = inline.content[m.end() :]
                first = inline.children[0]
                first.content = re.sub(r"^\[!\w+\]\s*", "", first.content)
                if (
                    not first.content
                    and len(inline.children) > 1
                    and inline.children[1].type == "softbreak"
                ):
                    del inline.children[:2]
        for t in [tok, *(tok.children or [])]:
            for attr in ("href", "src"):
                value = t.attrGet(attr)
                if value:
                    t.attrSet(attr, link_target(value, page, pages))
    body = md.renderer.render(tokens, md.options, {})
    body = re.sub(
        r'<blockquote class="callout callout-(\w+)">\n?',
        lambda m: (
            f'<blockquote class="callout callout-{m.group(1)}">'
            f'<p class="callout-title">{CALLOUT_ICONS[m.group(1)]}{esc(words[m.group(1)])}</p>'
        ),
        body,
    )
    # A wide table scrolls inside its own box instead of the page.
    page.body = body.replace("<table>", '<div class="table-wrap"><table>').replace(
        "</table>", "</table></div>"
    )
    page.text = re.sub(
        r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page.body))
    ).strip()
    # Wrap inline paths at folder boundaries on narrow screens. Index the
    # original text above so searches for complete paths still work.
    page.body = re.sub(
        r"(?<=<code>)[^<\n]+(?=</code>)",
        lambda m: re.sub(r"(?<=\w[/\\])(?=\S)", "<wbr>", m[0]),
        page.body,
    )


def link_target(value: str, page: Page, pages: dict[str, Page]) -> str:
    """Rewrites a link to another page's source ("../models/providers.md#keys", relative to
    this file) to the built page's URL.

    Authors link by source file so a link works the same on GitHub and on the site, and the
    build fails on one that points nowhere.
    """
    if re.match(r"^[a-z]+:|^#|^//", value):
        return value
    path, _, anchor = value.partition("#")
    target = (page.source.parent / path).resolve()
    if target.is_relative_to(CONTENT / "images"):
        if not target.exists():
            raise BuildError(
                f"{rel(page.source)}: shows {path!r}, which does not exist"
            )
        return assets(page.slug) + target.relative_to(CONTENT).as_posix()
    lang_dir = CONTENT / page.source.relative_to(CONTENT).parts[0]
    if not path.endswith(".md") or not target.is_relative_to(lang_dir):
        raise BuildError(
            f"{rel(page.source)}: link {value!r} is neither a page of its language nor a picture"
        )
    slug = target.relative_to(lang_dir).as_posix()[:-3]
    slug = "" if slug == "index" else slug
    if slug not in pages:
        raise BuildError(f"{rel(page.source)}: links to {value!r}, which is no page")
    return url(page.slug, slug) + (f"#{anchor}" if anchor else "")


def root(slug: str) -> str:
    """The relative path from a page to its language's folder, docs/<lang>/."""
    return "../" * (slug.count("/") + 1) if slug else ""


def assets(slug: str) -> str:
    """The relative path from a page to docs/, where the shared CSS, script and pictures are."""
    return root(slug) + "../"


def url(from_slug: str, to_slug: str) -> str:
    return root(from_slug) + (f"{to_slug}/" if to_slug else "./")


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def page_groups(
    groups: list[dict], pages: dict[str, Page], current: Page, words: dict
) -> str:
    sections = []
    for group in groups:
        gid = group["id"]
        slugs = [f"{gid}/{name}" for name in group["pages"]]
        if gid == "get-started":
            slugs.insert(0, "")
        links = []
        for slug in slugs:
            page = pages[slug]
            marker = ' aria-current="page"' if page is current else ""
            links.append(
                f'<li><a href="{url(current.slug, slug)}"{marker}>{esc(page.title)}</a></li>'
            )
        title = esc(words["groups"][gid]["title"])
        sections.append(
            f'<section class="page-group"><h2>{title}</h2><ul>{"".join(links)}</ul></section>'
        )
    return "".join(sections)


def outlines(page: Page, words: dict) -> tuple[str, str]:
    if len(page.toc) < 2:
        return "", ""
    items = "".join(
        f'<li class="toc-h{level}"><a href="#{anchor}">{esc(title)}</a></li>'
        for level, title, anchor in page.toc
    )
    label = esc(words["toc"])
    return (
        f'<nav class="toc" aria-label="{label}"><h2>{label}</h2><ul>{items}</ul></nav>',
        f'<details class="mobile-outline"><summary>{label}</summary><ul>{items}</ul></details>',
    )


def pager(order: list[Page], page: Page, words: dict) -> str:
    i = order.index(page)
    parts = []
    if i > 1:  # the docs home is not a step back from the first page
        p = order[i - 1]
        parts.append(
            f'<a class="pn prev" href="{url(page.slug, p.slug)}"><span>{esc(words["prev"])}</span>{esc(p.title)}</a>'
        )
    if 0 < i < len(order) - 1:
        p = order[i + 1]
        parts.append(
            f'<a class="pn next" href="{url(page.slug, p.slug)}"><span>{esc(words["next"])}</span>{esc(p.title)}</a>'
        )
    if not parts:
        return ""
    return (
        f'<nav class="pager" aria-label="{esc(words["pager"])}">{"".join(parts)}</nav>'
    )


def topic_menu(
    topics: list[list[dict]], pages: dict[str, Page], page: Page, words: dict
) -> str:
    out = []
    for groups in topics:
        gid = groups[0]["id"]
        label = esc(words["groups"][gid]["title"])
        active = any(group["id"] == (page.group or "get-started") for group in groups)
        marker = ' aria-current="true"' if active else ""
        out.append(
            '<details class="topic-menu">'
            f'<summary{marker}>{label}<i class="tri" aria-hidden="true"></i></summary>'
            f'<div class="topic-popup">{page_groups(groups, pages, page, words)}</div></details>'
        )
    return "".join(out)


def drawer_options(options: list[tuple[str, str, bool]]) -> str:
    return "".join(
        f"<option{' selected' if active else ''}>{esc(label)}</option>"
        for _, label, active in options
    )


def illustration(slug: str, current: str) -> str:
    group, _, name = slug.partition("/")
    if group in ("get-started", "office") and name in OVERVIEW_GUIDES[group]:
        symbol = name
    else:
        symbol = {
            "get-started": "first-conversation",
            "use": "first-conversation",
            "workspaces": "install",
            "office": "word",
            "workflows": "workflows",
            "help": "help",
        }.get(group, "settings")
    return (
        '<svg class="guide-icon" viewBox="0 0 120 90" aria-hidden="true">'
        f'<use href="{assets(current)}images/guides.svg#icon-{symbol}"/></svg>'
    )


def add_overview_guides(pages: dict[str, Page], words: dict) -> None:
    home = pages[""]
    sections = []
    markdown = []
    titles = {
        "get-started": "first_steps",
        "office": "file_tasks",
        "workflows": "repeat_tasks",
        "help": "help_heading",
    }
    extras = {
        "get-started": ("get-started/what-is-coscribe", "meet"),
        "office": ("office/artifacts", "find_work"),
    }
    for gid, slugs in OVERVIEW_GUIDES.items():
        label = words[titles[gid]]
        home.toc.append((2, label, gid))
        markdown.append(f"## {label}\n")
        links = []
        for number, slug in enumerate(slugs, 1):
            page = pages[f"{gid}/{slug}"]
            href = url("", page.slug)
            symbol = ""
            if gid == "get-started":
                symbol = (
                    f'<span class="step-number" aria-hidden="true">0{number}</span>'
                )
            if gid in ("get-started", "office"):
                symbol += illustration(page.slug, home.slug)
            links.append(
                f'<li><a href="{href}">{symbol}<strong>{esc(page.title)}</strong>'
                f"<span>{esc(page.description)}</span></a></li>"
            )
            markdown.append(f"- [{page.title}]({page.slug}.md): {page.description}")
        more = ""
        if gid in extras:
            extra, key = extras[gid]
            more = (
                f'<a class="all-link" href="{url("", extra)}">{esc(words[key])} ↗</a>'
            )
            markdown.append(f"- [{words[key]}]({extra}.md)")
        sections.append(
            f'<section class="shelf {gid}"><div class="shelf-inner">'
            f'<header><h2 id="{gid}">{esc(label)}</h2>{more}</header>'
            f'<ul class="overview-links">{"".join(links)}</ul></div></section>'
        )
        markdown.append("")
    home.body = "".join(sections) + home.body
    home.body_md = "\n".join(markdown) + "\n" + home.body_md


def translated_url(slug: str, lang: str) -> str:
    return assets(slug) + lang + "/" + (f"{slug}/" if slug else "")


def language_menu(langs: dict, current: str, slug: str) -> str:
    items = []
    for code, w in langs.items():
        name = esc(w["name"])
        here = code == current
        href = translated_url(slug, code)
        items.append(
            f'<a class="menu-item" role="menuitemradio" aria-checked="{str(here).lower()}" '
            f'href="{href}" hreflang="{w["html_lang"]}" lang="{w["html_lang"]}" data-lang="{code}">'
            f"{CHECK if here else '<span></span>'}<span><b>{name}</b></span><span></span></a>"
        )
    return "".join(items)


def build_language(
    out: Path,
    lang: str,
    langs: dict,
    groups: list[dict],
    topics: list[list[dict]],
    md: MarkdownIt,
    template: str,
) -> list[Page]:
    words = {**langs[REFERENCE], **langs[lang]}
    words["groups"] = {
        g["id"]: {
            **langs[REFERENCE]["groups"][g["id"]],
            **langs[lang].get("groups", {}).get(g["id"], {}),
        }
        for g in groups
    }
    pages = load(groups, lang)
    for page in pages.values():
        render(page, pages, md, words)
    add_overview_guides(pages, words)
    cover = (HERE / "cover.html").read_text(encoding="utf-8")
    order = list(pages.values())

    for page in order:
        is_home = not page.slug
        group_id = page.group or "get-started"
        active_topic = next(
            topic for topic in topics if any(group["id"] == group_id for group in topic)
        )
        sidebar = page_groups(active_topic, pages, page, words)
        topic_choices = []
        for topic in topics:
            first = topic[0]
            gid = first["id"]
            slug = "" if gid == "get-started" else f"{gid}/{first['pages'][0]}"
            topic_choices.append(
                (
                    url(page.slug, slug),
                    words["groups"][gid]["title"],
                    topic is active_topic,
                )
            )
        language_choices = [
            (translated_url(page.slug, code), info["name"], code == lang)
            for code, info in langs.items()
        ]
        source = page.source.relative_to(CONTENT).as_posix()
        md_name = f"{page.slug}.md" if page.slug else "index.md"
        notice = ""
        if page.fallback:
            notice = f'<p class="untranslated">{esc(words["untranslated"].format(lang=words["name"]))}</p>'
        outline, mobile_outline = outlines(page, words)
        values = {
            "illustration": illustration(page.slug, page.slug) if page.slug else "",
            "topics": topic_menu(topics, pages, page, words),
            "drawer_topics": drawer_options(topic_choices),
            "drawer_languages": drawer_options(language_choices),
            "drawer_navigation": json.dumps(
                {
                    "topics": [href for href, _, _ in topic_choices],
                    "languages": [
                        {"href": href, "code": code}
                        for code, (href, _, _) in zip(
                            langs, language_choices, strict=True
                        )
                    ],
                }
            ).replace("</", "<\\/"),
            "install_url": url(page.slug, "get-started/install"),
            "lang": langs[lang]["html_lang"],
            "lang_code": lang,
            "title": esc(
                page.title if is_home else f"{page.title} · {words['docs_title']}"
            ),
            "description": esc(page.description),
            "root": root(page.slug),
            "assets": assets(page.slug),
            "site": assets(page.slug) + "../",
            "sidebar": sidebar,
            "h1": esc(words["welcome"] if is_home else page.title),
            "section_label": esc(
                words["docs_title"] if is_home else words["groups"][group_id]["title"]
            ),
            "lead": f'<p class="lead">{esc(page.description)}</p>'
            if page.description and not is_home
            else "",
            "notice": notice,
            "markdown_url": root(page.slug) + md_name,
            "edit_url": REPO_BLOB + source,
            "body": page.body,
            "toc": outline,
            "mobile_outline": mobile_outline,
            "pager": pager(order, page, words),
            "page_class": "overview" if is_home else f"article {page.group}",
            "language_name": esc(words["name"]),
            "language_menu": language_menu(langs, lang, page.slug),
            # Inside <script> nothing is entity-decoded, so the JSON is only kept from closing it.
            "strings": json.dumps(
                {
                    k: words[k]
                    for k in (
                        "search_empty",
                        "copy_failed",
                        "anchor",
                        "copy_example",
                        "copied",
                        "select_text",
                    )
                },
                ensure_ascii=False,
            ).replace("</", "<\\/"),
        }
        values.update(
            {f"t_{k}": esc(v) for k, v in words.items() if isinstance(v, str)}
        )
        layout = template.replace("{{cover}}", cover if is_home else "")
        rendered = re.sub(r"\{\{(\w+)\}\}", lambda m, v=values: v[m.group(1)], layout)
        target = (
            out / lang / page.slug / "index.html"
            if page.slug
            else out / lang / "index.html"
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
        # The published Markdown carries its title, so a copy pasted into a chat stands alone.
        md_copy = out / lang / md_name
        md_copy.parent.mkdir(parents=True, exist_ok=True)
        md_copy.write_text(
            f"# {page.title}\n\n{page.description}\n\n{page.body_md.lstrip()}",
            encoding="utf-8",
        )

    index = [
        {
            "t": p.title,
            "g": words["groups"][p.group]["title"] if p.slug else "",
            "u": f"{lang}/{p.slug}/" if p.slug else f"{lang}/",
            "h": [t for _, t, _ in p.toc],
            "x": (p.description + " " + p.text)[:4000],
        }
        for p in order
    ]
    (out / lang / "search.json").write_text(
        json.dumps(index, ensure_ascii=False), encoding="utf-8"
    )
    llms = [f"# {words['docs_title']}", "", f"> {words['llms_summary']}", ""]
    for group in groups:
        llms.append(f"## {words['groups'][group['id']]['title']}")
        for name in group["pages"]:
            p = pages[f"{group['id']}/{name}"]
            llms.append(f"- [{p.title}]({p.slug}.md): {p.description}")
        llms.append("")
    (out / lang / "llms.txt").write_text("\n".join(llms), encoding="utf-8")
    return order


def redirect_legacy_locale(out: Path, code: str, pages: list[Page]) -> None:
    for page in pages:
        target = (
            root(page.slug)
            + f"../{REFERENCE}/"
            + (f"{page.slug}/" if page.slug else "")
        )
        dest = out / code / page.slug / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="robots" content="noindex">'
            f'<title>{esc(page.title)}</title><link rel="canonical" href="{esc(target)}">'
            f"<script>location.replace({json.dumps(target)} + location.search + location.hash)</script>"
            f'<p><a href="{esc(target)}">{esc(page.title)}</a></p></html>',
            encoding="utf-8",
        )


def build(out: Path) -> int:
    langs = tomllib.loads((HERE / "i18n.toml").read_text(encoding="utf-8"))
    nav = tomllib.loads((HERE / "nav.toml").read_text(encoding="utf-8"))
    groups = nav["group"]
    by_id = {group["id"]: group for group in groups}
    topic_ids = nav["topics"]
    if any(not ids for ids in topic_ids) or sorted(
        gid for ids in topic_ids for gid in ids
    ) != sorted(by_id):
        raise BuildError("nav.toml topics must contain each sidebar group exactly once")
    topics = [[by_id[gid] for gid in ids] for ids in topic_ids]
    for code in CONTENT.iterdir():
        if code.is_dir() and code.name != "images" and code.name not in langs:
            raise BuildError(f"content/{code.name}/ has no language in i18n.toml")
    missing = [k for k in langs[REFERENCE] if isinstance(langs[REFERENCE][k], str)]
    for code, w in langs.items():
        gaps = [k for k in missing if k not in w]
        if gaps:
            raise BuildError(f"i18n.toml: {code} lacks {', '.join(gaps)}")
    md = MarkdownIt(
        "commonmark", {"html": True, "linkify": False, "typographer": False}
    )
    md.enable(["table", "strikethrough"])
    template = (HERE / "template.html").read_text(encoding="utf-8")

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for asset in ("docs.css", "docs.js"):
        shutil.copy(HERE / asset, out / asset)
    if (CONTENT / "images").exists():
        shutil.copytree(CONTENT / "images", out / "images")
    reference_pages = build_language(
        out, REFERENCE, langs, groups, topics, md, template
    )
    count = len(reference_pages)
    for code in langs:
        if code != REFERENCE:
            count += len(build_language(out, code, langs, groups, topics, md, template))
    for code in RETIRED_LOCALES:
        if code not in langs:
            redirect_legacy_locale(out, code, reference_pages)
    redirect = (HERE / "redirect.html").read_text(encoding="utf-8")
    choices = {code: info["html_lang"] for code, info in langs.items()}
    (out / "index.html").write_text(
        redirect.replace("{{choices}}", json.dumps(choices)).replace(
            "{{links}}",
            "".join(
                f'<li><a href="{c}/" hreflang="{h}">{esc(langs[c]["name"])}</a></li>'
                for c, h in choices.items()
            ),
        ),
        encoding="utf-8",
    )
    shutil.copy(out / REFERENCE / "llms.txt", out / "llms.txt")
    (out / "llms.txt").write_text(
        (out / "llms.txt").read_text(encoding="utf-8").replace("](", f"]({REFERENCE}/"),
        encoding="utf-8",
    )
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="build into a temporary folder"
    )
    args = parser.parse_args()
    try:
        if args.check:
            with tempfile.TemporaryDirectory() as tmp:
                count = build(Path(tmp) / "docs")
        else:
            count = build(SITE / "docs")
    except BuildError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"built {count} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
