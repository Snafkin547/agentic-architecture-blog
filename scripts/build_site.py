#!/usr/bin/env python3
"""Zero-dependency Python Static Site Generator for GitHub Pages (Production Agentic AI Architecture)."""

import argparse
import datetime
import email.utils
import glob
import html
import json
import os
import re
import shutil
import xml.sax.saxutils as xmlutils

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS_DIR = os.path.join(ROOT, "posts")
IMAGES_DIR = os.path.join(ROOT, "images")
SITE_DIR = os.path.join(ROOT, "_site")

SITE_TITLE = "Production Agentic AI Architecture"
SITE_TAGLINE = "A 27-part engineering field guide to building reliable, fast, cost-efficient AI agents across 5 architectural layers."
AUTHOR_NAME = "Harunobu Ishii"
GITHUB_URL = "https://github.com/Snafkin547/agentic-architecture-blog"


def parse_post(path):
    raw = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        raise ValueError(f"Invalid frontmatter in {path}")
    fm_str, body = m.group(1), m.group(2).strip()
    meta = {}
    for line in fm_str.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v.startswith("[") and v.endswith("]"):
            meta[k] = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
        elif v in ("true", "false"):
            meta[k] = (v == "true")
        elif re.fullmatch(r"\d+", v):
            meta[k] = int(v)
        else:
            meta[k] = v.strip('"').strip("'")
    slug = os.path.splitext(os.path.basename(path))[0]
    meta["slug"] = slug
    meta["body"] = body
    words = len(re.findall(r"\S+", body))
    meta["read_min"] = max(2, round(words / 220))
    return meta


def render_inline(text, base_path):
    """Render inline Markdown safely (code spans, images, links, bold, italic)."""
    placeholders = []

    def stash(html_str):
        idx = len(placeholders)
        placeholders.append(html_str)
        return f"\x00PH{idx}\x00"

    # Inline code first so contents aren't touched
    text = re.sub(
        r"`([^`]+)`",
        lambda m: stash(f"<code>{html.escape(m.group(1))}</code>"),
        text,
    )
    # Inline images
    def repl_img(m):
        alt = html.escape(m.group(1))
        src = m.group(2).strip()
        if src.startswith("/"):
            src = f"{base_path}{src}"
        return stash(
            f'<figure class="diagram"><a href="{html.escape(src)}" target="_blank" rel="noopener">'
            f'<img src="{html.escape(src)}" alt="{alt}" loading="lazy"></a>'
            f'<figcaption>{alt}</figcaption></figure>'
        )
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", repl_img, text)

    # Links
    def repl_link(m):
        label = html.escape(m.group(1))
        href = html.escape(m.group(2).strip())
        ext = ' target="_blank" rel="noopener"' if href.startswith("http") else ""
        return stash(f'<a href="{href}"{ext}>{label}</a>')
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, text)

    # Escape remaining HTML
    text = html.escape(text)
    # Bold then italic
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+?)\*(?!\*)", r"<em>\1</em>", text)

    for idx, val in enumerate(placeholders):
        text = text.replace(f"\x00PH{idx}\x00", val)
    return text


def render_markdown(md, base_path):
    """Clean GFM-compatible block Markdown renderer using Python stdlib only."""
    lines = md.splitlines()
    out = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        # Blank line
        if not line.strip():
            i += 1
            continue

        # Fenced code block
        if line.strip().startswith("```"):
            lang = line.strip()[3:].strip()
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # consume closing fence
            cls = f' class="lang-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # Horizontal rule
        if re.fullmatch(r"\s*[-*_]{3,}\s*", line):
            out.append("<hr>")
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.+)$", line)
        if hm:
            lvl = len(hm.group(1))
            hid = re.sub(r"[^a-z0-9]+", "-", hm.group(2).lower()).strip("-")
            out.append(f'<h{lvl} id="{hid}">{render_inline(hm.group(2).strip(), base_path)}</h{lvl}>')
            i += 1
            continue

        # Standalone image line
        if re.match(r"^\s*!\[[^\]]*\]\([^)]+\)\s*$", line):
            out.append(render_inline(line.strip(), base_path))
            i += 1
            continue

        # Blockquote
        if line.lstrip().startswith(">"):
            bq = []
            while i < n and lines[i].lstrip().startswith(">"):
                bq.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = "<br>".join(render_inline(x, base_path) for x in bq if x.strip())
            out.append(f"<blockquote><p>{inner}</p></blockquote>")
            continue

        # GFM Table
        if "|" in line and i + 1 < n and re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", lines[i + 1]):
            def split_row(r):
                r = r.strip().strip("|")
                return [c.strip() for c in r.split("|")]
            headers = split_row(line)
            i += 2  # skip header + separator
            rows = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rows.append(split_row(lines[i]))
                i += 1
            th = "".join(f"<th>{render_inline(h, base_path)}</th>" for h in headers)
            body_rows = []
            for r in rows:
                tds = "".join(f"<td>{render_inline(c, base_path)}</td>" for c in r)
                body_rows.append(f"<tr>{tds}</tr>")
            out.append(
                f'<div class="table-wrap"><table><thead><tr>{th}</tr></thead>'
                f'<tbody>{"".join(body_rows)}</tbody></table></div>'
            )
            continue

        # Lists (with 1-level nesting support)
        if re.match(r"^\s*([-*]|\d+\.)\s+", line):
            is_ol = bool(re.match(r"^\s*\d+\.\s+", line))
            tag = "ol" if is_ol else "ul"
            items = []
            while i < n and re.match(r"^\s*([-*]|\d+\.)\s+", lines[i]):
                cur = lines[i]
                indent = len(cur) - len(cur.lstrip(" "))
                content = re.sub(r"^\s*([-*]|\d+\.)\s+", "", cur)
                if indent >= 2 and items:
                    items[-1][1].append(content)
                else:
                    items.append((content, []))
                i += 1
            li_html = []
            for main_txt, sub_list in items:
                sub_html = ""
                if sub_list:
                    sub_lis = "".join(f"<li>{render_inline(s, base_path)}</li>" for s in sub_list)
                    sub_html = f"<ul>{sub_lis}</ul>"
                li_html.append(f"<li>{render_inline(main_txt, base_path)}{sub_html}</li>")
            out.append(f"<{tag}>{''.join(li_html)}</{tag}>")
            continue

        # Paragraph
        para = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("```", "#", ">"))
            and not re.match(r"^\s*([-*]|\d+\.)\s+", lines[i])
            and not re.fullmatch(r"\s*[-*_]{3,}\s*", lines[i])
            and not re.match(r"^\s*!\[[^\]]*\]\([^)]+\)\s*$", lines[i])
        ):
            para.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(para), base_path)}</p>")

    return "\n".join(out)


CSS = """
:root {
  --bg: #ffffff;
  --surface: #f8f9fa;
  --border: #e5e7eb;
  --text: #1f2937;
  --muted: #5f6368;
  --accent: #1a73e8;
  --accent-dark: #174ea6;
  --accent-soft: #e8f0fe;
  --code-bg: #f1f3f4;
  --pre-bg: #1e2430;
  --pre-text: #e6edf3;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.72;
  font-size: 16px;
}
header.site-header {
  border-bottom: 1px solid var(--border);
  background: rgba(255,255,255,0.95);
  position: sticky;
  top: 0;
  z-index: 20;
  backdrop-filter: blur(8px);
}
.header-inner {
  max-width: 960px;
  margin: 0 auto;
  padding: 14px 20px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
}
.brand {
  font-weight: 700;
  color: var(--text);
  text-decoration: none;
  font-size: 1.02rem;
  letter-spacing: -0.01em;
}
.brand span { color: var(--accent); }
nav.top-nav a {
  color: var(--muted);
  text-decoration: none;
  font-size: 0.9rem;
  margin-left: 18px;
  font-weight: 500;
}
nav.top-nav a:hover { color: var(--accent); }
main {
  max-width: 860px;
  margin: 0 auto;
  padding: 36px 20px 80px;
}
.hero {
  background: linear-gradient(135deg, #f8fbff 0%, #eef4ff 100%);
  border: 1px solid #d2e3fc;
  border-radius: 16px;
  padding: 32px 28px;
  margin-bottom: 36px;
}
.hero h1 {
  margin: 0 0 10px;
  font-size: 1.95rem;
  line-height: 1.25;
  color: #111827;
  letter-spacing: -0.02em;
}
.hero p { margin: 0; color: var(--muted); font-size: 1.03rem; }
.stats {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 18px;
}
.pill {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 0.8rem;
  font-weight: 600;
  background: var(--accent-soft);
  color: var(--accent-dark);
}
.pill.gray { background: #eef0f3; color: #3c4043; }
.layer-group { margin-bottom: 34px; }
.layer-title {
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--accent-dark);
  border-bottom: 2px solid var(--accent-soft);
  padding-bottom: 6px;
  margin: 0 0 14px;
}
.card-grid { display: grid; gap: 14px; }
.post-card {
  display: block;
  text-decoration: none;
  color: inherit;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 18px 20px;
  background: #fff;
  transition: border-color 0.15s, box-shadow 0.15s, transform 0.15s;
}
.post-card:hover {
  border-color: var(--accent);
  box-shadow: 0 6px 20px rgba(26, 115, 232, 0.08);
  transform: translateY(-1px);
}
.post-card.upcoming {
  background: var(--surface);
  opacity: 0.78;
  cursor: default;
}
.post-card.upcoming:hover { border-color: var(--border); box-shadow: none; transform: none; }
.card-meta {
  font-size: 0.8rem;
  color: var(--muted);
  margin-bottom: 6px;
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
}
.post-card h3 {
  margin: 0 0 6px;
  font-size: 1.08rem;
  color: #111827;
  line-height: 1.38;
}
.post-card p { margin: 0; font-size: 0.92rem; color: var(--muted); }
article.post-body h1 {
  font-size: 1.95rem;
  line-height: 1.25;
  margin: 8px 0 12px;
  color: #111827;
  letter-spacing: -0.02em;
}
.article-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  color: var(--muted);
  font-size: 0.88rem;
  margin-bottom: 24px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--border);
}
article.post-body h2 {
  font-size: 1.36rem;
  margin: 36px 0 12px;
  color: var(--accent-dark);
  border-bottom: 1px solid var(--border);
  padding-bottom: 6px;
}
article.post-body h3 {
  font-size: 1.12rem;
  margin: 26px 0 8px;
  color: #111827;
}
article.post-body p { margin: 0 0 16px; }
article.post-body ul, article.post-body ol {
  margin: 0 0 18px;
  padding-left: 24px;
}
article.post-body li { margin-bottom: 10px; }
article.post-body li ul { margin-top: 8px; margin-bottom: 4px; }
article.post-body blockquote {
  margin: 18px 0 22px;
  padding: 14px 18px;
  background: var(--accent-soft);
  border-left: 4px solid var(--accent);
  border-radius: 0 10px 10px 0;
  color: #1e3a5f;
}
article.post-body blockquote p { margin: 0; }
article.post-body code {
  font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.87em;
  background: var(--code-bg);
  padding: 2px 6px;
  border-radius: 5px;
}
article.post-body pre {
  background: var(--pre-bg);
  color: var(--pre-text);
  padding: 16px 18px;
  border-radius: 10px;
  overflow-x: auto;
  margin: 18px 0 22px;
  line-height: 1.55;
}
article.post-body pre code { background: none; padding: 0; color: inherit; font-size: 0.86rem; }
figure.diagram {
  margin: 24px 0 28px;
  text-align: center;
}
figure.diagram img {
  max-width: 100%;
  height: auto;
  border-radius: 12px;
  border: 1px solid var(--border);
  box-shadow: 0 4px 18px rgba(0, 0, 0, 0.06);
}
figure.diagram figcaption {
  margin-top: 8px;
  font-size: 0.84rem;
  color: var(--muted);
}
.table-wrap { overflow-x: auto; margin: 18px 0 24px; }
table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
th, td { border: 1px solid var(--border); padding: 10px 12px; text-align: left; vertical-align: top; }
th { background: var(--surface); font-weight: 600; color: #111827; }
hr { border: none; border-top: 1px solid var(--border); margin: 32px 0; }
.pager {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  margin-top: 36px;
}
.pager a {
  display: block;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: 10px;
  text-decoration: none;
  color: var(--text);
  font-size: 0.9rem;
}
.pager a:hover { border-color: var(--accent); background: #fafcff; }
.pager .label { display: block; font-size: 0.76rem; color: var(--muted); margin-bottom: 4px; }
footer.site-footer {
  border-top: 1px solid var(--border);
  text-align: center;
  padding: 28px 20px;
  color: var(--muted);
  font-size: 0.86rem;
}
footer.site-footer a { color: var(--accent); text-decoration: none; }
@media (max-width: 640px) {
  .pager { grid-template-columns: 1fr; }
  .hero h1, article.post-body h1 { font-size: 1.55rem; }
}
"""


def page_shell(title, description, body_html, base_path, canonical_url):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)} | {html.escape(SITE_TITLE)}</title>
  <meta name="description" content="{html.escape(description)}">
  <link rel="canonical" href="{html.escape(canonical_url)}">
  <link rel="alternate" type="application/rss+xml" title="{html.escape(SITE_TITLE)}" href="{base_path}/feed.xml">
  <style>{CSS}</style>
</head>
<body>
  <header class="site-header">
    <div class="header-inner">
      <a class="brand" href="{base_path}/"><span>Agentic</span> Architecture Field Guide</a>
      <nav class="top-nav">
        <a href="{base_path}/">All Parts</a>
        <a href="{base_path}/feed.xml">RSS</a>
        <a href="{GITHUB_URL}" target="_blank" rel="noopener">GitHub</a>
      </nav>
    </div>
  </header>
  <main>{body_html}</main>
  <footer class="site-footer">
    {html.escape(SITE_TITLE)} · By {html.escape(AUTHOR_NAME)} · New parts every Monday &amp; Friday ·
    <a href="{base_path}/feed.xml">RSS Feed</a>
  </footer>
</body>
</html>
"""


def build(base_url):
    base_url = base_url.rstrip("/")
    from urllib.parse import urlparse
    base_path = urlparse(base_url).path.rstrip("/")

    posts = [parse_post(p) for p in sorted(glob.glob(os.path.join(POSTS_DIR, "*.md")))]
    posts.sort(key=lambda x: x.get("episode", 999))
    published = [p for p in posts if p.get("published") is True]
    upcoming = [p for p in posts if p.get("published") is not True]

    if os.path.exists(SITE_DIR):
        shutil.rmtree(SITE_DIR)
    os.makedirs(SITE_DIR, exist_ok=True)
    # Copy images
    if os.path.exists(IMAGES_DIR):
        shutil.copytree(IMAGES_DIR, os.path.join(SITE_DIR, "images"))
    # Prevent GitHub Jekyll interference
    open(os.path.join(SITE_DIR, ".nojekyll"), "w").close()

    # Build individual published post pages
    pub_by_ep = {p["episode"]: p for p in published}
    for p in published:
        ep = p["episode"]
        article_html = render_markdown(p["body"], base_path)
        tags_html = "".join(f'<span class="pill gray">#{html.escape(t)}</span>' for t in p.get("tags", []))
        prev_p = pub_by_ep.get(ep - 1)
        next_p = pub_by_ep.get(ep + 1)
        pager_items = []
        if prev_p:
            pager_items.append(
                f'<a href="{base_path}/posts/{prev_p["slug"]}/"><span class="label">← Previous</span>'
                f'<strong>{html.escape(prev_p["title"])}</strong></a>'
            )
        else:
            pager_items.append("<div></div>")
        if next_p:
            pager_items.append(
                f'<a href="{base_path}/posts/{next_p["slug"]}/"><span class="label">Next →</span>'
                f'<strong>{html.escape(next_p["title"])}</strong></a>'
            )
        else:
            pager_items.append("<div></div>")

        body_html = f"""
        <article class="post-body">
          <span class="pill">{html.escape(p.get("layer", ""))}</span>
          <h1>{html.escape(p["title"])}</h1>
          <div class="article-meta">
            <span>Published {html.escape(p.get("scheduled_date", ""))}</span>
            <span>·</span>
            <span>{p["read_min"]} min read</span>
            {tags_html}
          </div>
          {article_html}
          <div class="pager">{"".join(pager_items)}</div>
        </article>
        """
        canonical = f"{base_url}/posts/{p['slug']}/"
        out_dir = os.path.join(SITE_DIR, "posts", p["slug"])
        os.makedirs(out_dir, exist_ok=True)
        open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8").write(
            page_shell(p["title"], p.get("description", ""), body_html, base_path, canonical)
        )

    # Build homepage grouped by Layer
    layers_order = []
    for p in posts:
        ly = p.get("layer", "General")
        if ly not in layers_order:
            layers_order.append(ly)

    sections = []
    for ly in layers_order:
        ly_posts = [p for p in posts if p.get("layer") == ly]
        cards = []
        for p in ly_posts:
            if p.get("published"):
                cards.append(
                    f'<a class="post-card" href="{base_path}/posts/{p["slug"]}/">'
                    f'<div class="card-meta"><span class="pill">Live</span>'
                    f'<span>{html.escape(p.get("scheduled_date", ""))}</span>'
                    f'<span>· {p["read_min"]} min read</span></div>'
                    f'<h3>{html.escape(p["title"])}</h3>'
                    f'<p>{html.escape(p.get("description", ""))}</p></a>'
                )
            else:
                cards.append(
                    f'<div class="post-card upcoming">'
                    f'<div class="card-meta"><span class="pill gray">Scheduled {html.escape(p.get("scheduled_date", ""))}</span></div>'
                    f'<h3>{html.escape(p["title"])}</h3>'
                    f'<p>{html.escape(p.get("description", ""))}</p></div>'
                )
        sections.append(
            f'<section class="layer-group"><h2 class="layer-title">{html.escape(ly)}</h2>'
            f'<div class="card-grid">{"".join(cards)}</div></section>'
        )

    hero = f"""
    <section class="hero">
      <h1>{html.escape(SITE_TITLE)}</h1>
      <p>{html.escape(SITE_TAGLINE)}</p>
      <div class="stats">
        <span class="pill">{len(published)} / {len(posts)} Parts Published</span>
        <span class="pill gray">New Parts Every Monday &amp; Friday</span>
        <span class="pill gray">Cross-Posted to Dev.to</span>
      </div>
    </section>
    {"".join(sections)}
    """
    open(os.path.join(SITE_DIR, "index.html"), "w", encoding="utf-8").write(
        page_shell("Home", SITE_TAGLINE, hero, base_path, f"{base_url}/")
    )

    # Build RSS feed.xml (published articles only, newest first)
    rss_items = []
    for p in reversed(published):
        dt = datetime.datetime.strptime(p["scheduled_date"], "%Y-%m-%d").replace(
            hour=8, tzinfo=datetime.timezone.utc
        )
        link = f"{base_url}/posts/{p['slug']}/"
        rss_items.append(
            f"  <item>\n"
            f"    <title>{xmlutils.escape(p['title'])}</title>\n"
            f"    <link>{xmlutils.escape(link)}</link>\n"
            f"    <guid>{xmlutils.escape(link)}</guid>\n"
            f"    <pubDate>{email.utils.format_datetime(dt)}</pubDate>\n"
            f"    <description>{xmlutils.escape(p.get('description', ''))}</description>\n"
            f"  </item>"
        )
    rss_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0"><channel>\n'
        f"  <title>{xmlutils.escape(SITE_TITLE)}</title>\n"
        f"  <link>{xmlutils.escape(base_url + '/')}</link>\n"
        f"  <description>{xmlutils.escape(SITE_TAGLINE)}</description>\n"
        + "\n".join(rss_items)
        + "\n</channel></rss>\n"
    )
    open(os.path.join(SITE_DIR, "feed.xml"), "w", encoding="utf-8").write(rss_xml)

    # Build sitemap.xml
    urls = [f"{base_url}/"] + [f"{base_url}/posts/{p['slug']}/" for p in published]
    sm = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(f"  <url><loc>{xmlutils.escape(u)}</loc></url>" for u in urls)
        + "\n</urlset>\n"
    )
    open(os.path.join(SITE_DIR, "sitemap.xml"), "w", encoding="utf-8").write(sm)
    print(f"Built _site/: {len(published)} published pages, {len(upcoming)} upcoming listed, RSS + sitemap ready.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="https://snafkin547.github.io/agentic-architecture-blog")
    args = p.parse_args()
    build(args.base_url)


if __name__ == "__main__":
    main()
