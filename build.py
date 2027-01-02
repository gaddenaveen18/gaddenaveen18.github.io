"""
Builds the website into the _site folder.

You normally never run this yourself: GitHub runs it automatically every
time you add or change a file (see .github/workflows/deploy.yml).

To preview on your own computer (optional):
    pip install -r requirements.txt
    python build.py --serve        then open http://127.0.0.1:8000

Content lives in plain text files:
    posts/        one Markdown file per post   (2026-11-03-my-title.md)
    frameworks/   one Markdown file per framework
    books/        one Markdown file per book (cover and PDF go in static/books/)
    pages/        other pages (about.md)
    site.json     your name, links and settings
"""

from __future__ import annotations

import html
import json
import math
import re
import hashlib
import shutil
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"


# ------------------------------------------------------------- content files

@dataclass
class Item:
    kind: str                 # "post", "framework", "book" or "page"
    slug: str
    title: str
    body_html: str
    meta: dict
    date: date | None = None
    tags: list[str] = field(default_factory=list)
    excerpt: str = ""

    @property
    def url(self) -> str:
        if self.kind == "post":
            return f"/posts/{self.slug}/"
        if self.kind == "framework":
            return f"/frameworks/{self.slug}/"
        if self.kind == "book":
            return f"/books/{self.slug}/"
        return f"/{self.slug}/"


class ContentError(Exception):
    pass


def parse_front_matter(text: str, path: Path) -> tuple[dict, str]:
    """Read the 'key: value' block between --- lines at the top of a file."""
    text = text.lstrip("\ufeff")
    if not text.startswith("---"):
        return {}, text
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        raise ContentError(f"{path.name}: the --- block at the top isn't closed with another --- line.")
    meta = {}
    for line in parts[0].splitlines()[1:]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            raise ContentError(f"{path.name}: this line in the --- block needs a colon: {line!r}")
        key, value = line.split(":", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        meta[key.strip().lower()] = value
    return meta, parts[1].lstrip("\n")


def render_markdown(body: str) -> str:
    # nl2br keeps LinkedIn-style single line breaks; sane_lists keeps numbered lists tidy
    return markdown.markdown(body, extensions=["nl2br", "sane_lists", "smarty"], output_format="html5")


def plain_excerpt(body_html: str, limit: int = 220) -> str:
    text = re.sub(r"<[^>]+>", " ", body_html)
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:") + "\u2026"


def slugify(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower(), flags=re.UNICODE)
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    s = re.sub(r"[^a-z0-9-]", "", s)  # keep URLs plain ASCII
    return s[:70].strip("-") or "post"


FILENAME_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)$")


def load_folder(folder: Path, kind: str, today: date | None = None, now: datetime | None = None) -> list[Item]:
    """Read every .md file in a folder. Posts dated after `today` stay hidden
    until their day comes (scheduled posts)."""
    items = []
    if not folder.exists():
        return items
    for path in sorted(folder.glob("*.md")):
        if path.name.startswith(("_", ".")):
            continue  # files starting with _ are templates/drafts
        meta, body = parse_front_matter(path.read_text(encoding="utf-8"), path)
        if meta.get("draft", "").lower() in {"true", "yes"}:
            continue
        stem = path.stem
        item_date = None
        m = FILENAME_DATE.match(stem)
        if m:
            stem = m.group(2)
            item_date = date.fromisoformat(m.group(1))
        if meta.get("date"):
            try:
                item_date = date.fromisoformat(meta["date"][:10])
            except ValueError:
                raise ContentError(f"{path.name}: date must look like 2026-11-03")
        if kind == "post" and not item_date:
            raise ContentError(f"{path.name}: posts need a date, either in the file name (2026-11-03-title.md) or as 'date:'")
        if today and item_date and kind in ("post", "framework", "book") and item_date > today:
            continue  # scheduled for later
        if now and meta.get("publish_at"):
            try:
                publish_at = datetime.fromisoformat(meta["publish_at"].strip())
            except ValueError:
                raise ContentError(f"{path.name}: publish_at must look like 2026-11-13 21:00")
            if now.replace(tzinfo=None) < publish_at:
                continue  # scheduled for a later time today (your time zone)
        title = meta.get("title") or stem.replace("-", " ").capitalize()
        body_html = render_markdown(body)
        tags = [t.strip().lstrip("#") for t in meta.get("tags", "").split(",") if t.strip()]
        items.append(Item(kind, meta.get("slug") or slugify(stem), title, body_html, meta,
                          item_date, tags, meta.get("summary") or plain_excerpt(body_html)))
    slugs = [i.slug for i in items]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        raise ContentError(f"Two {kind}s would share the same address: {', '.join(sorted(dupes))}. Rename one file.")
    return items


# ------------------------------------------------------------- building

def format_date(d: date | None) -> str:
    return f"{d.day} {d.strftime('%B %Y')}" if d else ""


def site_today(cfg: dict) -> date:
    """Today's date in your time zone, so scheduled posts appear on the right day."""
    try:
        return datetime.now(ZoneInfo(cfg.get("timezone") or "UTC")).date()
    except Exception:
        return datetime.now(timezone.utc).date()


def site_now(cfg: dict) -> datetime:
    """The current time in your time zone, for items with a publish_at time."""
    try:
        return datetime.now(ZoneInfo(cfg.get("timezone") or "UTC"))
    except Exception:
        return datetime.now(timezone.utc)


def current_offer(cfg: dict, today: date) -> dict | None:
    """The limited-time notice in site.json ("audio_offer"), until its last day has passed."""
    offer = cfg.get("audio_offer")
    return offer if offer and today <= date.fromisoformat(offer["through"]) else None


def home_music(cfg: dict, today: date) -> dict | None:
    """The featured song, shown on the homepage too until its "home_through" day has passed."""
    song = cfg.get("music_poetry", {}).get("featured") or {}
    return song if song.get("audio") and song.get("home_through") and today <= date.fromisoformat(song["home_through"]) else None


def build(out: Path = OUT, today: date | None = None) -> dict:
    cfg = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    now = None if today else site_now(cfg)
    today = today or now.date()
    base = cfg.get("base_path", "").rstrip("/")
    site_url = (f"https://{cfg['custom_domain']}" if cfg.get("custom_domain") else cfg.get("url", "")).rstrip("/") + base

    posts = sorted(load_folder(ROOT / "posts", "post", today), key=lambda p: (p.date, p.slug), reverse=True)
    frameworks = sort_newest(load_folder(ROOT / "frameworks", "framework", today, now))
    books = sorted(load_folder(ROOT / "books", "book", today), key=lambda b: int(b.meta.get("volume", "0") or 0))
    audiobook_catalog = json.loads((ROOT / "audiobooks.json").read_text(encoding="utf-8"))
    if audiobook_catalog.get("hidden"):
        audiobook_catalog = {}  # page held: set "hidden": false in audiobooks.json to show it again
    pages = load_folder(ROOT / "pages", "page")
    series_list = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((ROOT / "series").glob("*.json"))] if (ROOT / "series").exists() else []
    order = [n.lower() for n in cfg.get("series_order", [])]  # the owner's chosen order; unlisted series go last
    series_list.sort(key=lambda x: (order.index(x.get("name", "").lower()) if x.get("name", "").lower() in order else len(order), x.get("slug", "")))
    series_label = cfg.get("series_label", "")

    for i, p in enumerate(posts):
        p.meta["newer"] = posts[i - 1] if i > 0 else None
        p.meta["older"] = posts[i + 1] if i + 1 < len(posts) else None
    by_title = {p.title.lower(): p for p in posts}
    for f in frameworks + books:
        src = f.meta.get("source_post", "").lower()
        f.meta["source"] = by_title.get(src)
    for f in frameworks:  # each post links to the frameworks it introduced
        if f.meta.get("source"):
            f.meta["source"].meta.setdefault("frameworks", []).append(f)
    by_slug = {p.slug: p for p in posts}
    for s_ in series_list:  # each post links to the series it is a part of
        for part in s_.get("parts", []):
            if part.get("post") in by_slug:
                by_slug[part["post"]].meta["in_series"] = {"slug": s_["slug"], "label": s_["label"], "name": s_["name"], "part": part["n"]}
    writing_start = [{"post": by_slug[sh["slug"]], "note": sh.get("note", "")} for sh in cfg.get("writing_start_here", []) if sh.get("slug") in by_slug]
    by_book_source = {b.meta.get("source_post", "").lower(): b for b in books if b.meta.get("source_post")}
    for p in posts:
        p.meta["book"] = by_book_source.get(p.title.lower())
    for b in books:
        b.meta["key_ideas"] = [k.strip() for k in b.meta.get("key_ideas", "").split("|") if k.strip()]

    topic_colors = cfg.get("topics", {})
    by_slug = {s["slug"]: s for s in series_list}
    for f in frameworks:  # a framework drawn from a book links to it, and the book links back
        if f.meta.get("book"):
            if f.meta["book"] not in by_slug:
                raise ContentError(f"{f.slug}: there is no book called {f.meta['book']} in series/")
            f.meta["from_book"] = by_slug[f.meta["book"]]
            by_slug[f.meta["book"]]["framework"] = f
    for i, f in enumerate(frameworks):
        f.meta["next"] = frameworks[(i + 1) % len(frameworks)] if len(frameworks) > 1 else None
        shape_framework(f)
    fw_topics = [t for t in topic_colors if any(f.meta.get("topic") == t for f in frameworks)]
    fw_topics += sorted({f.meta["topic"] for f in frameworks if f.meta.get("topic")} - set(fw_topics))
    make_thumbs = thumbs_available()
    for i in posts + frameworks:
        if i.meta.get("image"):
            i.meta["thumb"] = ("thumbs/" + i.meta["image"]) if make_thumbs else i.meta["image"]

    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html", "xml"]),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["date"] = format_date
    env.filters["slug"] = slugify
    # changes whenever the styles or scripts change, so browsers never pair a new page with old styles
    asset_version = hashlib.sha1(b"".join(f.read_bytes() for f in sorted((ROOT / "static").glob("*s/*.*s*")))).hexdigest()[:8]
    env.globals.update(asset_version=asset_version, cos=math.cos, sin=math.sin, topic_colors=topic_colors)
    env.globals.update(site=cfg, base=base, site_url=site_url, series_label=series_label,
                       nav_frameworks=bool(frameworks) or bool(cfg.get("frameworks_coming_soon")), nav_books=bool(books) or bool(cfg.get("books_coming_soon")), nav_audiobooks=bool(audiobook_catalog.get("series")) or bool(cfg.get("audiobooks_coming_soon")), nav_series=bool(series_list), nav_topics=fw_topics, year=datetime.now().year,
                       offer=current_offer(cfg, today), home_music=home_music(cfg, today))

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    def write(rel: str, template: str, **ctx):
        target = out / rel.strip("/") / "index.html" if not rel.endswith((".html", ".xml", ".txt")) else out / rel.strip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(env.get_template(template).render(path=rel, **ctx), encoding="utf-8")

    book_sections = (["audiobooks", "start"] + (["poetry", "music"] if cfg.get("music_poetry") else [])) if series_list else []
    about_sections = bool(cfg.get("about_bio") and cfg.get("journey_image"))

    write("/", "home.html", posts=posts, frameworks=frameworks, books=books, series_list=series_list,
          writing_start=writing_start)
    # One short page for ideas, with writing and frameworks as sub-pages
    write("/ideas/", "ideas.html", posts=posts, frameworks=frameworks, topics=fw_topics,
          writing_start=writing_start, page_size=cfg.get("cards_per_page", 12))
    write("/ideas/writing/", "ideas_writing.html", posts=posts)
    write("/ideas/frameworks/", "ideas_frameworks.html", frameworks=frameworks, topics=fw_topics)
    write("/posts/", "redirect.html", to="/ideas/writing/", to_title="Writing")
    write("/frameworks/", "redirect.html", to="/ideas/frameworks/", to_title="Frameworks")
    write("/subscribe/", "subscribe.html")
    for p in posts:
        write(p.url, "post.html", item=p)
    for f in frameworks:
        write(f.url, "framework.html", item=f)
    if series_list:
        write("/books/", "series_index.html", series_list=series_list)
        for s in series_list:
            write(f"/books-audio/{s['slug']}/", "series.html", s=s, series_list=series_list)
            live = [x for x in series_list if not x.get("no_page")]
            next_book = live[(live.index(s) + 1) % len(live)] if s in live and len(live) > 1 else None
            parts = s.get("parts", [])  # the summary: one short page per part, each leading to the next
            if parts:
                write(f"/books-audio/{s['slug']}/read/", "series_part.html", s=s, p=None, nxt=None, end=False)
                for i, p in enumerate(parts):
                    write(f"/books-audio/{s['slug']}/read/{p['n']}/", "series_part.html", s=s, p=p, end=False,
                          nxt=parts[i + 1] if i + 1 < len(parts) else None)
                write(f"/books-audio/{s['slug']}/read/end/", "series_part.html", s=s, p=None, nxt=None, end=True, next_book=next_book)
        for name in book_sections:
            write(f"/books/{name}/", f"books_{name.replace('audiobooks', 'audio')}.html", series_list=[s for s in series_list if not s.get("no_page")])
        # the old list addresses lead to /books/; each series keeps its own /books-audio/ address
        write("/books-audio/", "redirect.html", to="/books/", to_title="Books")
        write("/audiobooks/", "redirect.html", to="/books/audiobooks/", to_title="Audiobooks")
    elif books:
        write("/books/", "books.html", books=books)
    elif cfg.get("books_coming_soon"):
        write("/books/", "coming_soon.html", heading="Books", note=cfg["books_coming_soon"])
    if series_list:
        pass  # handled above: /audiobooks/ redirects to /books/
    elif audiobook_catalog.get("series"):
        write("/audiobooks/", "audiobooks.html", audiobook_catalog=audiobook_catalog)
    elif cfg.get("audiobooks_coming_soon"):
        write("/audiobooks/", "coming_soon.html", heading="Audiobooks", note=cfg["audiobooks_coming_soon"])
    for b in books:
        write(b.url, "book.html", item=b)
    for pg in pages:
        if pg.slug == "music-poetry" and "music" in book_sections:
            write(pg.url, "redirect.html", to="/books/music/", to_title="Music")
            continue
        write(pg.url, "page.html", item=pg)
        if pg.slug == "about" and about_sections:
            write("/about/journey/", "about_journey.html")
            write("/about/why-i-write/", "about_why.html", item=pg)
    write("/search/", "search.html")
    index = [{"kind": kind, "title": i.title, "url": base + i.url, "topic": i.meta.get("topic", ""), "summary": i.excerpt}
             for kind, group in (("Framework", frameworks), ("Book", books), ("Post", posts)) for i in group]
    index += [{"kind": "Series", "title": s['name'], "url": f"{base}/books-audio/{s['slug']}/", "topic": "", "summary": s["blurb"]} for s in series_list]
    (out / "search.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    write("404.html", "404.html")
    write("sitemap.xml", "sitemap.xml", urls=["/", "/ideas/", "/ideas/writing/", "/ideas/frameworks/", "/subscribe/"] + (["/about/journey/", "/about/why-i-write/"] if about_sections else []) + [f"/books/{n}/" for n in book_sections]
          + [f"/books-audio/{s['slug']}/read/{r}" for s in series_list if s.get("parts") for r in ["", *(f"{p['n']}/" for p in s["parts"]), "end/"]]
          + (["/books/"] + [f"/books-audio/{s['slug']}/" for s in series_list] if series_list else []) + (["/books/"] if not series_list and (books or cfg.get("books_coming_soon")) else []) + (["/audiobooks/"] if not series_list and (audiobook_catalog.get("series") or cfg.get("audiobooks_coming_soon")) else []) + [i.url for i in posts + frameworks + books + pages if not (i.slug == "music-poetry" and book_sections)],
          lastmod={i.url: i.date.isoformat() for i in posts + frameworks + books if i.date})
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n", encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    if cfg.get("custom_domain"):
        (out / "CNAME").write_text(cfg["custom_domain"].strip() + "\n", encoding="utf-8")
    shutil.copytree(ROOT / "static", out / "assets")
    for name in ("favicon.ico", "apple-touch-icon.png"):  # browsers and search engines look for these at the site root
        if (ROOT / "static" / name).is_file():
            shutil.copy2(ROOT / "static" / name, out / name)
    remove_unpublished_files(out / "assets", posts + frameworks + books)
    if make_thumbs:
        write_thumbs([i.meta["image"] for i in posts + frameworks if i.meta.get("image")], out / "assets" / "thumbs")
    scheduled = sorted(p.name[:10] for p in (ROOT / "posts").glob("[0-9]*.md") if p.name[:10] > today.isoformat())
    missing = [i.meta["image"] for i in posts + frameworks
               if i.meta.get("image") and not (ROOT / "static" / i.meta["image"]).is_file()]
    if missing:
        raise ContentError(f"Image not found in static/: {', '.join(missing)}")
    for b in load_folder(ROOT / "books", "book"):  # check files for scheduled books too
        for key in ("cover", "pdf", "audio"):
            if b.meta.get(key) and not (ROOT / "static" / b.meta[key]).is_file():
                raise ContentError(f"books: '{key}' file not found in static/: {b.meta[key]}")
    for s_ in series_list:  # a book page's question clip must point at real files
        for key in ("video", "poster"):
            ref = (s_.get("question_clip") or {}).get(key)
            if ref and not (ROOT / "static" / ref.removeprefix("/assets/")).is_file():
                raise ContentError(f"{s_.get('slug')}: question_clip {key} not found in static/: {ref}")
    return {"posts": len(posts), "frameworks": len(frameworks), "books": len(books), "pages": len(pages), "scheduled": scheduled}


def sort_newest(items):
    """Newest first. Items that share a date follow their 'order:' number (1 first), then title."""
    def key(i):
        try:
            order = int(i.meta.get("order") or 999)
        except ValueError:
            raise ContentError(f"{i.slug}: order must be a whole number like 3")
        return (-(i.date or date.min).toordinal(), order, i.title.lower())
    return sorted(items, key=key)


def shape_framework(f):
    """Lift the opening tagline, drop the in-text copy of the hero image, and box the
    key principle and team questions, so every framework page gets the same layout."""
    body = f.body_html
    m = re.match(r"\s*<p><strong>(.+?)</strong></p>\s*", body, re.S)
    if m:
        f.meta["tagline"] = Markup(m.group(1))
        body = body[m.end():]
    if f.meta.get("image"):
        img = re.escape(f.meta["image"])
        body = re.sub(r"<p>\s*<a href=\"[^\"]*" + img + r"\">\s*<img[^>]*>\s*</a>\s*</p>\s*", "", body)
    body = re.sub(r"<h2>The key principle</h2>\s*(.+?)(?=<h2>|$)",
                  r'<aside class="key-box"><p class="key-label">The key principle</p>\1</aside>', body, flags=re.S)
    def team(m):
        inner = m.group(2).replace("<ul>", "<ol>").replace("</ul>", "</ol>")
        return f'<section class="try-box"><h2>{m.group(1)}</h2>{inner}</section>'
    body = re.sub(r"<h2>(Try it (?:with your team|yourself))</h2>(.+?)(?=<h2>|$)", team, body, flags=re.S)
    # the steps open one at a time, so the page starts with the picture and the idea
    body = re.sub(r'<section class="try-box"><h2>(.+?)</h2>(.+?)</section>', r'<details class="fold"><summary>\1</summary><div class="try-box">\2</div></details>', body, flags=re.S)
    body = re.sub(r'<h2>(.+?)</h2>(.+?)(?=<h2>|<aside class="key-box">|<details|$)', r'<details class="fold"><summary>\1</summary>\2</details>', body, flags=re.S)
    f.body_html = body


def thumbs_available() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def write_thumbs(images, out: Path, width: int = 760) -> None:
    """Small copies of each picture for cards, so list pages stay fast as they grow."""
    from PIL import Image
    for rel in set(images):
        src, dst = ROOT / "static" / rel, out / rel
        if not src.is_file():
            continue  # reported as a missing image below
        dst.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            if im.width > width:
                im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
            if dst.suffix.lower() in (".jpg", ".jpeg"):
                im.convert("RGB").save(dst, "JPEG", quality=82, optimize=True)
            else:
                im.save(dst)


ASSET_KEYS = ("image", "cover", "pdf", "audio")


def remove_unpublished_files(assets: Path, published) -> None:
    """Files that belong only to held, draft or not-yet-scheduled items stay out of the
    published site, so nobody can reach them by direct link before they launch."""
    keep = {i.meta[k] for i in published for k in ASSET_KEYS if i.meta.get(k)}
    for folder in ("posts", "frameworks", "books"):
        for path in (ROOT / folder).glob("*.md"):
            meta, _ = parse_front_matter(path.read_text(encoding="utf-8"), path)
            for k in ASSET_KEYS:
                rel = meta.get(k)
                if rel and rel not in keep:
                    (assets / rel).unlink(missing_ok=True)


def serve(port: int = 8000) -> None:
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
    print(f"Preview at http://127.0.0.1:{port}  (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("127.0.0.1", port), handler).serve_forever()


if __name__ == "__main__":
    try:
        counts = build()
    except ContentError as exc:
        print(f"\nBuild stopped: {exc}\n")
        sys.exit(1)
    print(f"Built {counts['posts']} posts, {counts['frameworks']} frameworks, {counts['books']} books, {counts['pages']} pages into _site/")
    if counts["scheduled"]:
        print(f"Scheduled for later (hidden until their date): {', '.join(counts['scheduled'])}")
    if "--serve" in sys.argv:
        serve()
