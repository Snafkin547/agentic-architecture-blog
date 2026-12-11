#!/usr/bin/env python3
"""Idempotently sync published English blog posts to Dev.to via Forem REST API.

Handles brand-new Dev.to account 300s rate-limit cooldowns gracefully,
deduplicates against existing articles via GET /api/articles/me/all,
and flushes devto_map.json incrementally after every published post.
"""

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
DEVTO_ME_API = "https://dev.to/api/articles/me/all?per_page=100"


def log(msg):
    print(msg, flush=True)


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


def devto_request(method, url, api_key, payload=None, max_wait=330):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "api-key": api_key,
        "Accept": "application/vnd.forem.api-v1+json",
        "User-Agent": "agentic-architecture-blog-sync/1.1",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    for attempt in range(4):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code == 429 and attempt < 3:
                # Parse Retry-After header or "try again in N seconds" from Forem JSON
                retry_hdr = e.headers.get("Retry-After") if e.headers else None
                m = re.search(r"try again in (\d+) seconds", err_body, re.I)
                if retry_hdr and retry_hdr.isdigit():
                    wait = int(retry_hdr) + 5
                elif m:
                    wait = int(m.group(1)) + 8
                else:
                    wait = 35 * (attempt + 1)
                if wait > max_wait:
                    raise RuntimeError(f"RATE_LIMIT_DEFER:{wait}:{err_body}")
                log(f"  Dev.to 429 rate limit ({err_body.strip()}); waiting {wait}s before retry {attempt+1}/3...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Dev.to API {method} {url} failed ({e.code}): {err_body}")


def save_map(devto_map):
    with open(MAP_FILE, "w", encoding="utf-8") as wf:
        json.dump(devto_map, wf, indent=2, sort_keys=True)
        wf.write("\n")


def hydrate_existing(devto_map, api_key, base_url):
    """Fetch existing Dev.to articles so we never create duplicates after partial runs."""
    try:
        items = devto_request("GET", DEVTO_ME_API, api_key, payload=None, max_wait=60)
    except Exception as e:
        log(f"  Warning: could not pre-list existing Dev.to articles ({e}); proceeding with devto_map.json")
        return {}
    by_canonical = {}
    by_title = {}
    for it in items:
        if it.get("canonical_url"):
            by_canonical[it["canonical_url"].rstrip("/")] = it
        if it.get("title"):
            by_title[it["title"].strip()] = it
    log(f"Found {len(items)} existing article(s) on Dev.to account.")
    return {"canonical": by_canonical, "title": by_title}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", default="https://snafkin547.github.io/agentic-architecture-blog")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--max-wait", type=int, default=330, help="Max seconds to sleep on Forem 429 cooldown")
    args = p.parse_args()

    api_key = os.environ.get("DEVTO_API_KEY", "").strip()
    if not api_key and not args.dry_run:
        log("DEVTO_API_KEY is not set; skipping Dev.to sync.")
        sys.exit(0)

    devto_map = json.load(open(MAP_FILE, encoding="utf-8")) if os.path.exists(MAP_FILE) else {}
    posts = [parse_post(f) for f in sorted(glob.glob(os.path.join(POSTS_DIR, "*.md")))]
    posts.sort(key=lambda x: x.get("episode", 999))
    published = [pt for pt in posts if pt.get("published") is True]

    remote_idx = {} if args.dry_run else hydrate_existing(devto_map, api_key, args.base_url)

    changed = 0
    deferred = 0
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
        if not existing and remote_idx:
            match = (
                remote_idx.get("canonical", {}).get(canonical.rstrip("/"))
                or remote_idx.get("title", {}).get(pt["title"].strip())
            )
            if match:
                existing = {"id": match["id"], "url": match.get("url", ""), "sha256": ""}
                devto_map[slug] = existing
                log(f"[RECOVERED] {slug} -> existing Dev.to ID {match['id']}")

        if existing and existing.get("sha256") == payload_hash:
            log(f"[SKIP] {slug} unchanged (Dev.to ID {existing['id']})")
            continue

        if args.dry_run:
            action = f"UPDATE #{existing['id']}" if existing else "CREATE"
            log(f"[DRY-RUN {action}] {slug} -> {canonical}")
            continue

        try:
            if existing and existing.get("id"):
                resp = devto_request("PUT", f"{DEVTO_API}/{existing['id']}", api_key, {"article": article_obj}, args.max_wait)
                log(f"[UPDATED] {slug} -> {resp.get('url')}")
            else:
                resp = devto_request("POST", DEVTO_API, api_key, {"article": article_obj}, args.max_wait)
                log(f"[CREATED] {slug} -> {resp.get('url')}")
            devto_map[slug] = {
                "id": resp["id"],
                "url": resp.get("url", ""),
                "sha256": payload_hash,
            }
            save_map(devto_map)
            changed += 1
            time.sleep(3)
        except RuntimeError as e:
            if str(e).startswith("RATE_LIMIT_DEFER:"):
                log(f"[DEFERRED] {slug}: {e}")
                deferred += 1
                break
            raise

    if changed and not args.dry_run:
        log(f"Synced {changed} article(s) to Dev.to and saved devto_map.json.")
    elif deferred:
        log(f"Deferred {deferred} article(s) due to Dev.to rate limit; will complete on next run.")
    else:
        log("All published articles are already up to date on Dev.to.")


if __name__ == "__main__":
    main()
