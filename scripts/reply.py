#!/usr/bin/env python3
"""Auto-reply to keyword comments (e.g. "DEVOPS", "SEAT") on recent WiendyNET posts.

Only replies when a comment contains a keyword from config.yaml (auto_reply.keywords)
or from the post's own `replies:` block in content/posts.yaml. Each comment is answered
once, and each person at most once per post, so it never spams.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import igapi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTED = os.path.join(ROOT, "state", "posted.json")
REPLIED = os.path.join(ROOT, "state", "replied.json")


def load_yaml(p):
    with open(p, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_json(p, default):
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    return default


def next_cohort(cfg, today):
    for c in cfg["offer"]["cohorts"]:
        try:
            d = dt.datetime.strptime(c["date"], "%A, %d %B %Y").date()
        except ValueError:
            continue
        if d >= today:
            return f"{c['name'].replace(' starts', '')} starts {d:%-d %B %Y}"
    return "Our next cohort dates will be announced soon"


def fill(template, cfg, username, today):
    b, o = cfg["brand"], cfg["offer"]
    return template.strip().format(
        user=f"@{username}" if username else "there", website=b["website"], email=b["email"],
        phone=b["phones"][0], fee=o["fee"], plan=o["payment_plan"], next_cohort=next_cohort(cfg, today))


def match(text, rules):
    t = " " + re.sub(r"[^\w#+]+", " ", text.upper()) + " "
    for key, reply in rules.items():
        if f" {str(key).upper()} " in t:
            return reply
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--posts", type=int, default=12, help="how many recent posts to check")
    a = ap.parse_args()

    cfg = load_yaml(os.path.join(ROOT, "config.yaml"))
    ar = cfg.get("auto_reply", {})
    if not ar.get("enabled", False):
        print("auto_reply is disabled in config.yaml")
        return 0
    posts = {p["id"]: p for p in load_yaml(os.path.join(ROOT, "content", "posts.yaml"))["posts"]}
    posted = load_json(POSTED, {"posted": {}})["posted"]
    replied = load_json(REPLIED, {"comments": [], "users": []})
    done_comments, done_users = set(replied["comments"]), set(replied["users"])
    today = dt.datetime.now(ZoneInfo(cfg["schedule"]["timezone"])).date()

    token = os.environ.get("IG_ACCESS_TOKEN")
    if not token and not a.dry_run:
        raise SystemExit("IG_ACCESS_TOKEN is not set.")
    base, uid_cfg = igapi.endpoint(token, cfg)

    def call(method, path, **params):
        params["access_token"] = token
        if method == "POST":
            r = requests.request(method, f"{base}/{path}", data=params, timeout=60)
        else:
            r = requests.request(method, f"{base}/{path}", params=params, timeout=60)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            raise RuntimeError(f"{path}: {data.get('error', {}).get('message', r.text)}")
        return data

    if a.dry_run and not token:
        print("Dry run without a token: checking rules only.")
        for k in ar.get("keywords", {}):
            print(" keyword:", k)
        return 0

    me = call("GET", uid_cfg, fields="username") if uid_cfg else call("GET", "me", fields="user_id,username")
    my_name = (me.get("username") or "").lower()
    recent = sorted(posted.values(), key=lambda v: v.get("at", ""), reverse=True)[: a.posts]
    sent = 0
    for item in recent:
        mid, post = item["media_id"], posts.get(item["id"], {})
        rules = {**ar.get("keywords", {}), **(post.get("replies") or {})}
        try:
            comments = call("GET", f"{mid}/comments", fields="id,text,username", limit=50).get("data", [])
        except RuntimeError as e:
            print(f"skip {item['id']}: {e}")
            continue
        for c in comments:
            user = (c.get("username") or "").lower()
            ukey = f"{mid}:{user}"
            if c["id"] in done_comments or user == my_name or ukey in done_users:
                continue
            tmpl = match(c.get("text", ""), rules)
            if not tmpl:
                continue
            msg = fill(tmpl, cfg, c.get("username"), today)
            print(f"{item['id']} · @{user}: {c.get('text', '')[:60]!r} -> reply")
            if not a.dry_run:
                call("POST", f"{c['id']}/replies", message=msg)
                time.sleep(3)
            done_comments.add(c["id"])
            done_users.add(ukey)
            sent += 1
            if sent >= ar.get("max_per_run", 25):
                break

    if not a.dry_run:
        os.makedirs(os.path.dirname(REPLIED), exist_ok=True)
        with open(REPLIED, "w", encoding="utf-8") as fh:
            json.dump({"comments": sorted(done_comments)[-5000:], "users": sorted(done_users)[-5000:]}, fh, indent=1)
            fh.write("\n")
    print(f"done: {sent} repl{'y' if sent == 1 else 'ies'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
