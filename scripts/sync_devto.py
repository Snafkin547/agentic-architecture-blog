#!/usr/bin/env python3
"""Idempotently sync published English blog posts to Dev.to via Forem REST API."""

import argparse
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS_DIR = os.path.join(ROOT, "posts")
MAP_FILE = os.path.join(ROOT, "devto_map.json")
DEVTO_API = "https://dev.to/api/articles"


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
    meta["slug"] = os.path.splitext(os.path.basename(path))[0]
    meta["body"] = body
    return meta


def rewrite_images(body, base_url):
    base_url = base_url.rstrip("/")
    return re.sub(
        r"!\[([^\]]*)\]\((/images/[^)]+)\)",
        lambda m: f"![{m.group(1)}]({base_url}{m.group(2)})",
        body,
    )


def devto_request(method, url, api_key, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/vnd.forem.api-v1+json",
            "User-Agent": "agentic-architecture-blog-sync/1.0",
        },
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code == 429 and attempt < 3:
                wait = 10 * (attempt + 1)
                print(f"  Rate limited (429), sleeping {wait}s...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Dev.to API {method} {url} failed ({e.code}): {err_body}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="https://snafkin547.github.io/agentic-architecture-blog")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    api_key = os.environ.get("DEVTO_API_KEY", "").strip()
    if not api_key and not args.dry_run:
        print("DEVTO_API_KEY is not set; skipping Dev.to sync. Add repository secret DEVTO_API_KEY to enable cross-posting.")
        sys.exit(0)

    devto_map = json.load(open(MAP_FILE, encoding="utf-8")) if os.path.exists(MAP_FILE) else {}
    posts = [parse_post(f) for f in sorted(glob.glob(os.path.join(POSTS_DIR, "*.md")))]
    posts.sort(key=lambda x: x.get("episode", 999))
    published = [pt for pt in posts if pt.get("published") is True]

    changed = 0
    for pt in published:
        slug = pt["slug"]
        body_md = rewrite_images(pt["body"], args.base_url)
        canonical = f"{args.base_url.rstrip('/')}/posts/{slug}/"
        article_obj = {
            "title": pt["title"],
            "published": True,
            "body_markdown": body_md,
            "tags": pt.get("tags", [])[:4],
            "series": pt.get("series", "Production Agentic AI Architecture"),
            "description": pt.get("description", ""),
            "canonical_url": canonical,
        }
        payload_hash = hashlib.sha256(json.dumps(article_obj, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        existing = devto_map.get(slug)
        if existing and existing.get("sha256") == payload_hash:
            print(f"[SKIP] {slug} unchanged (Dev.to ID {existing['id']})")
            continue

        if args.dry_run:
            action = f"UPDATE #{existing['id']}" if existing else "CREATE"
            print(f"[DRY-RUN {action}] {slug} -> {canonical}")
            continue

        if existing and existing.get("id"):
            resp = devto_request("PUT", f"{DEVTO_API}/{existing['id']}", api_key, {"article": article_obj})
            print(f"[UPDATED] {slug} -> {resp.get('url')}")
        else:
            resp = devto_request("POST", DEVTO_API, api_key, {"article": article_obj})
            print(f"[CREATED] {slug} -> {resp.get('url')}")

        devto_map[slug] = {
            "id": resp["id"],
            "url": resp.get("url", ""),
            "sha256": payload_hash,
        }
        changed += 1
        time.sleep(2.5)  # polite pacing under Forem rate limits

    if changed and not args.dry_run:
        with open(MAP_FILE, "w", encoding="utf-8") as wf:
            json.dump(devto_map, wf, indent=2, sort_keys=True)
            wf.write("\n")
        print(f"Synced {changed} article(s) to Dev.to and updated devto_map.json.")
    elif not changed:
        print("All published articles are already up to date on Dev.to.")


if __name__ == "__main__":
    main()
