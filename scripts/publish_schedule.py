#!/usr/bin/env python3
"""Manage English blog Mon/Fri publishing schedule."""

import argparse
import datetime
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS_DIR = os.path.join(ROOT, "posts")
DAY_MAP = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
WD_NAME = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def parse_fm(path):
    raw = open(path, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        raise ValueError(f"Bad frontmatter: {path}")
    return m.group(1), m.group(2)


def get_f(fm, key):
    m = re.search(rf"^{key}:\s*(.+)$", fm, re.M)
    return m.group(1).strip().strip('"').strip("'") if m else ""


def set_f(fm, key, val):
    if re.search(rf"^{key}:", fm, re.M):
        return re.sub(rf"^{key}:.*$", f"{key}: {val}", fm, count=1, flags=re.M)
    return fm.rstrip() + f"\n{key}: {val}"


def list_posts():
    return sorted(glob.glob(os.path.join(POSTS_DIR, "*.md")))


def cmd_status(_args):
    files = list_posts()
    print(f"{'#':>2} | {'Pub':5} | {'Date (UTC)':16} | {'Slug':41} | Title")
    print("-" * 130)
    live = 0
    for idx, f in enumerate(files, 1):
        fm, _ = parse_fm(f)
        pub = get_f(fm, "published")
        dt_s = get_f(fm, "scheduled_date")
        title = get_f(fm, "title")
        slug = os.path.splitext(os.path.basename(f))[0]
        wd = WD_NAME[datetime.date.fromisoformat(dt_s).weekday()] if dt_s else "?"
        if pub == "true":
            live += 1
        print(f"{idx:02d} | {pub:5} | {dt_s} ({wd}) | {slug:41} | {title}")
    print("-" * 130)
    print(f"Total: {len(files)} posts ({live} published, {len(files) - live} scheduled draft)")


def cmd_publish_due(args):
    today_utc = datetime.datetime.now(datetime.timezone.utc).date()
    files = list_posts()
    enabled = []
    for f in files:
        if len(enabled) >= args.max_count:
            break
        fm, body = parse_fm(f)
        if get_f(fm, "published") != "false":
            continue
        dt_s = get_f(fm, "scheduled_date")
        if not dt_s:
            continue
        if datetime.date.fromisoformat(dt_s) <= today_utc:
            new_fm = set_f(fm, "published", "true")
            with open(f, "w", encoding="utf-8") as wf:
                wf.write(f"---\n{new_fm}\n---\n{body}")
            enabled.append((os.path.basename(f), dt_s))
    if enabled:
        for fn, d in enabled:
            print(f"Enabled for publishing: {fn} (scheduled_date={d})")
    else:
        print(f"No draft posts due on or before {today_utc.isoformat()} UTC.")


def cmd_toggle(args, val):
    files = list_posts()
    targets = files if args.all else []
    if args.range:
        lo, hi = map(int, args.range.split("-"))
        targets = [f for i, f in enumerate(files, 1) if lo <= i <= hi]
    if not targets:
        print("Pass --all or --range 1-5", file=sys.stderr)
        sys.exit(1)
    for f in targets:
        fm, body = parse_fm(f)
        new_fm = set_f(fm, "published", "true" if val else "false")
        with open(f, "w", encoding="utf-8") as wf:
            wf.write(f"---\n{new_fm}\n---\n{body}")
    print(f"Set published={val} on {len(targets)} post(s).")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    pd = sub.add_parser("publish-due")
    pd.add_argument("--max-count", type=int, default=1)
    for name in ("enable", "disable"):
        sp = sub.add_parser(name)
        sp.add_argument("--all", action="store_true")
        sp.add_argument("--range")
    args = p.parse_args()
    if args.cmd == "status":
        cmd_status(args)
    elif args.cmd == "publish-due":
        cmd_publish_due(args)
    elif args.cmd == "enable":
        cmd_toggle(args, True)
    elif args.cmd == "disable":
        cmd_toggle(args, False)


if __name__ == "__main__":
    main()
