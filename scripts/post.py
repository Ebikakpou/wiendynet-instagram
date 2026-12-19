#!/usr/bin/env python3
"""Publish the WiendyNET post scheduled for the current slot to Instagram.

Uses the Instagram API with Instagram Login (graph.instagram.com) — no Facebook
Page needed. Runs from GitHub Actions three times a day.

Env:
  IG_ACCESS_TOKEN     long-lived Instagram user token (required unless --dry-run)
  GITHUB_REPOSITORY   owner/repo, set automatically by Actions (used for image URLs)
  MEDIA_BRANCH        branch the images are served from (default: main)

Options:
  --dry-run           show what would be posted, publish nothing
  --slot S            force morning|midday|evening (default: from Lagos clock)
  --date YYYY-MM-DD   pretend today is this date
  --id POST_ID        post a specific item now (ignores the schedule)
  --force             post even if this date+slot was already posted
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import igapi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "state", "posted.json")
SLOT_ORDER = ["morning", "midday", "evening"]


def load_yaml(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def load_state():
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    return {"posted": {}}


def save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")


def current_slot(now, cfg):
    for name, (lo, hi) in cfg["schedule"]["slots"].items():
        if lo <= now.hour < hi:
            return name
    return None


def expired(post, today):
    exp = post.get("expires")
    if not exp:
        return False
    if isinstance(exp, str):
        exp = dt.date.fromisoformat(exp)
    return today > exp


def pick_post(posts, cfg, today, slot):
    """Return the post for this date+slot, skipping expired ones."""
    start = cfg["schedule"]["start_date"]
    if isinstance(start, str):
        start = dt.date.fromisoformat(start)
    offset = (today - start).days
    if offset < 0:
        print(f"Schedule starts on {start}; nothing to post yet.")
        return None
    days = sorted({p["day"] for p in posts if p["slot"] in SLOT_ORDER})
    n = len(days)
    if offset >= n and not cfg["schedule"].get("loop", True):
        print("Content queue finished and loop is off. Add more posts to content/posts.yaml.")
        return None
    same_slot = [p for p in posts if p["slot"] == slot]
    same_slot.sort(key=lambda p: p["day"])
    if not same_slot:
        return None
    # Walk forward from today's day until we find a post that hasn't expired.
    for step in range(len(same_slot)):
        day = days[(offset + step) % n]
        for p in same_slot:
            if p["day"] == day and not expired(p, today):
                if step:
                    print(f"Scheduled post expired; using {p['id']} instead.")
                return p
    # Every post in this slot has expired: fall back to any evergreen post.
    evergreen = [p for p in posts if not expired(p, today)]
    if evergreen:
        return evergreen[offset % len(evergreen)]
    return None


def image_urls(post):
    repo = os.environ.get("GITHUB_REPOSITORY")
    branch = os.environ.get("MEDIA_BRANCH", "main")
    folder = os.path.join(ROOT, "media", post["id"])
    files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
    if len(files) != len(post["slides"]):
        raise SystemExit(f"{post['id']}: expected {len(post['slides'])} images, found {len(files)}. Run scripts/render.py.")
    if not repo:
        return [f"file://{os.path.join(folder, f)}" for f in files]
    return [f"https://raw.githubusercontent.com/{repo}/{branch}/media/{post['id']}/{f}" for f in files]


class IG:
    def __init__(self, token, cfg):
        self.base, self.uid = igapi.endpoint(token, cfg)
        self.token = token
        self.s = requests.Session()

    def call(self, method, path, **params):
        params["access_token"] = self.token
        for attempt in range(4):
            if method == "POST":  # send fields in the body so long captions are safe
                r = self.s.request(method, f"{self.base}/{path}", data=params, timeout=60)
            else:
                r = self.s.request(method, f"{self.base}/{path}", params=params, timeout=60)
            if r.status_code < 500:
                break
            time.sleep(5 * (attempt + 1))
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            err = data.get("error", {})
            raise RuntimeError(f"Instagram API error on {path}: {err.get('message', r.text)} "
                               f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
        return data

    def wait_ready(self, container_id, timeout=300):
        t0 = time.time()
        while time.time() - t0 < timeout:
            st = self.call("GET", container_id, fields="status_code,status").get("status_code")
            if st == "FINISHED":
                return
            if st in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"Container {container_id} failed: {st}")
            time.sleep(4)
        raise RuntimeError(f"Container {container_id} not ready after {timeout}s")

    def publish(self, urls, caption):
        if self.uid:
            me = self.call("GET", self.uid, fields="username")
            uid = self.uid
        else:
            me = self.call("GET", "me", fields="user_id,username")
            uid = me.get("user_id") or me["id"]
        if not uid:
            raise RuntimeError("instagram.account_id is missing in config.yaml (needed for Facebook/Unified-login tokens).")
        print(f"Publishing as @{me.get('username')} ({len(urls)} image(s))")
        if len(urls) == 1:
            cid = self.call("POST", f"{uid}/media", image_url=urls[0], caption=caption)["id"]
        else:
            children = []
            for u in urls[:10]:  # Instagram allows up to 10 carousel items
                children.append(self.call("POST", f"{uid}/media", image_url=u, is_carousel_item="true")["id"])
            for c in children:
                self.wait_ready(c)
            cid = self.call("POST", f"{uid}/media", media_type="CAROUSEL",
                            children=",".join(children), caption=caption)["id"]
        self.wait_ready(cid)
        media_id = self.call("POST", f"{uid}/media_publish", creation_id=cid)["id"]
        link = self.call("GET", media_id, fields="permalink").get("permalink")
        return media_id, link


def check_urls(urls):
    for u in urls:
        if u.startswith("file://"):
            continue
        r = requests.head(u, timeout=30, allow_redirects=True)
        if r.status_code != 200:
            raise SystemExit(f"Image not publicly reachable ({r.status_code}): {u}\n"
                             "Is the repository public and the image committed to the branch?")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--slot", choices=SLOT_ORDER)
    ap.add_argument("--date")
    ap.add_argument("--id")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    cfg = load_yaml(os.path.join(ROOT, "config.yaml"))
    posts = load_yaml(os.path.join(ROOT, "content", "posts.yaml"))["posts"]
    tz = ZoneInfo(cfg["schedule"]["timezone"])
    now = dt.datetime.now(tz)
    today = dt.date.fromisoformat(a.date) if a.date else now.date()
    slot = a.slot or current_slot(now, cfg)

    if a.id:
        post = next((p for p in posts if p["id"] == a.id), None)
        if not post:
            raise SystemExit(f"No post with id {a.id}")
        key = f"manual:{a.id}:{now.isoformat(timespec='minutes')}"
    else:
        if not slot:
            print(f"{now:%H:%M} Lagos is outside every posting slot; nothing to do.")
            return 0
        key = f"{today.isoformat()}:{slot}"
        state = load_state()
        if key in state["posted"] and not a.force:
            print(f"Already posted for {key}: {state['posted'][key].get('id')}")
            return 0
        post = pick_post(posts, cfg, today, slot)
        if not post:
            return 0

    urls = image_urls(post)
    caption = post["caption"].strip()
    if len(caption) > 2200:
        raise SystemExit(f"{post['id']}: caption is {len(caption)} chars; Instagram's limit is 2200.")
    print(f"Slot {key} -> {post['id']} ({len(urls)} slide(s))")
    print(caption[:200] + ("..." if len(caption) > 200 else ""))

    if a.dry_run:
        print("Dry run: nothing published.")
        for u in urls:
            print("  ", u)
        return 0

    token = os.environ.get("IG_ACCESS_TOKEN")
    if not token:
        raise SystemExit("IG_ACCESS_TOKEN is not set. Add it under Settings → Secrets and variables → Actions.")
    check_urls(urls)
    media_id, link = IG(token, cfg).publish(urls, caption)
    print(f"Published {post['id']}: {link}")

    state = load_state()
    state["posted"][key] = {"id": post["id"], "media_id": media_id, "permalink": link,
                            "at": dt.datetime.now(tz).isoformat(timespec="seconds")}
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
