#!/usr/bin/env python3
"""Validate English blog frontmatter, Dev.to 4-tag rules, images, and confidentiality scrub."""

import datetime
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS_DIR = os.path.join(ROOT, "posts")
MAX_IMG_BYTES = 3 * 1024 * 1024

FORBIDDEN = [
    (r"\bAIG\b", "Customer name: AIG"),
    (r"aig-sonpo", "Customer project: aig-sonpo"),
    (r"\bMISUMI\b", "Customer name: MISUMI"),
    (r"\bMonotaRO\b", "Customer name: MonotaRO"),
    (r"\bDeloitte\b", "Customer name: Deloitte"),
    (r"\bMIXI\b", "Customer name: MIXI"),
    (r"76547133", "Support case ID"),
    (r"Case\s*#\d+", "Support case ID"),
    (r"\bgo/[a-zA-Z0-9_-]+", "Internal go/ link"),
    (r"\bb/\d{6,}", "Internal Buganizer b/ link"),
    (r"\bcl/\d{6,}", "Internal CL link"),
    (r"corp\.google\.com", "Internal corp URL"),
    (r"docs\.google\.com", "Internal Google Doc/Slide URL"),
    (r"drive\.google\.com", "Internal Drive URL"),
    (r"docs-images-rt", "Stale Google Docs image URL"),
    (r"gdocs-sync:", "Stale gdocs-sync tag"),
    (r"substack\.com/app-link", "Personal Substack tracking link"),
    (r"^\s*Add this\s*$", "Personal reminder text"),
    (r"ishiiharunobu", "Personal LDAP"),
    (r":::message", "Zenn-only :::message syntax in English blog"),
]


def main():
    files = sorted(glob.glob(os.path.join(POSTS_DIR, "*.md")))
    if not files:
        print("ERROR: No posts found")
        sys.exit(1)

    errors, warnings = [], []
    used_imgs = set()

    for path in files:
        fn = os.path.basename(path)
        raw = open(path, encoding="utf-8").read()
        m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
        if not m:
            errors.append(f"{fn}: missing YAML frontmatter")
            continue
        fm, body = m.group(1), m.group(2)

        for req in ("title", "description", "series", "episode", "layer", "tags", "published", "scheduled_date"):
            if not re.search(rf"^{req}:", fm, re.M):
                errors.append(f"{fn}: missing '{req}' in frontmatter")

        tm = re.search(r"^tags:\s*\[(.*)\]$", fm, re.M)
        if tm:
            tags = [x.strip().strip('"').strip("'") for x in tm.group(1).split(",") if x.strip()]
            if not (1 <= len(tags) <= 4):
                errors.append(f"{fn}: Dev.to requires 1..4 tags, got {len(tags)}")
            for tg in tags:
                if not re.fullmatch(r"[a-z0-9]+", tg):
                    errors.append(f"{fn}: invalid Dev.to tag '{tg}' (must be lowercase alphanumeric)")

        dm = re.search(r'^scheduled_date:\s*"?(\d{4}-\d{2}-\d{2})"?$', fm, re.M)
        if dm:
            dt = datetime.date.fromisoformat(dm.group(1))
            if dt.weekday() not in (0, 4):
                errors.append(f"{fn}: scheduled_date {dm.group(1)} is not Mon/Fri")

        # Images
        for img_url in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", body):
            if not img_url.startswith("/images/"):
                errors.append(f"{fn}: image '{img_url}' must start with /images/")
                continue
            local = os.path.join(ROOT, img_url.lstrip("/"))
            if not os.path.exists(local):
                errors.append(f"{fn}: missing image {local}")
            else:
                if os.path.getsize(local) > MAX_IMG_BYTES:
                    errors.append(f"{fn}: image {img_url} > 3MB")
                used_imgs.add(os.path.abspath(local))

        # Relative links
        for rel in re.findall(r"\]\((\./[^)]+|agentic-arch-[^)]+)\)", body):
            errors.append(f"{fn}: broken relative link '{rel}'")

        # Unbalanced code fences
        if len(re.findall(r"^```", body, re.M)) % 2 != 0:
            errors.append(f"{fn}: unbalanced code fences")

        # Confidentiality scrub
        for pat, desc in FORBIDDEN:
            if re.search(pat, raw, re.I | re.M):
                errors.append(f"{fn}: FORBIDDEN match ({desc})")

        if len(body.strip()) < 900:
            warnings.append(f"{fn}: short body ({len(body.strip())} chars)")

    all_imgs = {os.path.abspath(p) for p in glob.glob(os.path.join(ROOT, "images", "**", "*.*"), recursive=True)}
    for o in sorted(all_imgs - used_imgs):
        warnings.append(f"Unused image: {os.path.relpath(o, ROOT)}")

    print(f"Validated {len(files)} English posts and {len(used_imgs)} referenced images.")
    for w in warnings:
        print(f"  [WARN] {w}")
    if errors:
        for e in errors:
            print(f"  [FAIL] {e}")
        sys.exit(1)
    print("ALL CHECKS PASSED (0 errors)!")


if __name__ == "__main__":
    main()
