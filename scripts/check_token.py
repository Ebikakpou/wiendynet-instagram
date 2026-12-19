#!/usr/bin/env python3
"""Check that IG_ACCESS_TOKEN works for posting and replying. Never prints the token."""
import os
import sys

import requests
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import igapi  # noqa: E402


def get(url, **params):
    try:
        r = requests.get(url, params=params, timeout=30)
        data = r.json() if r.content else {}
    except Exception as e:
        return None, {"message": str(e)}
    if r.status_code >= 400 or "error" in data:
        return None, data.get("error", {"message": r.text[:200]})
    return data, None


def main():
    raw = os.environ.get("IG_ACCESS_TOKEN", "")
    token = raw.strip()
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml"), encoding="utf-8"))
    if not token:
        print("FAIL  IG_ACCESS_TOKEN secret is empty or missing.")
        return 1
    if token != raw:
        print("WARN  The secret has extra spaces/newlines. They were ignored, but re-save it cleanly.")
    base, acct = igapi.endpoint(token, cfg)
    unified = not token.startswith("IG")
    print(f"Token type: {'Unified/Facebook login (EAA), using graph.facebook.com' if unified else 'Instagram login (IGAA), using graph.instagram.com'}, length {len(token)}")

    if unified:
        info, err = get("https://graph.facebook.com/debug_token", input_token=token, access_token=token)
        if info:
            d = info.get("data", {})
            exp = d.get("expires_at", 0)
            print(f"INFO  Token kind: {d.get('type')}, valid: {d.get('is_valid')}, "
                  f"{'never expires' if not exp else 'expires at unix time ' + str(exp)}")
            print(f"INFO  Scopes: {', '.join(d.get('scopes', [])) or '(none listed)'}")
            need = {"instagram_basic", "instagram_content_publish", "instagram_manage_comments"}
            missing = need - set(d.get("scopes", []))
            if d.get("scopes") and missing:
                print(f"FAIL  Missing permissions: {', '.join(sorted(missing))}")
        else:
            print(f"INFO  Could not inspect token ({(err or {}).get('message')}); continuing with live tests.")
        if not acct:
            print("FAIL  instagram.account_id is empty in config.yaml.")
            return 1
        uid = acct
        me, err = get(f"{base}/{uid}", fields="username,name,media_count", access_token=token)
    else:
        me, err = get(f"{base}/me", fields="user_id,username,account_type,media_count", access_token=token)
        uid = (me or {}).get("user_id") or (me or {}).get("id")

    if err:
        print(f"FAIL  Cannot read the Instagram account: {err.get('message')} (code {err.get('code')}, subcode {err.get('error_subcode')})")
        if unified and err.get("code") == 100:
            print("      Hint: in Business Settings > Users > System users, make sure the Instagram account is "
                  "assigned to the app's system user with full control, then generate the token again.")
        return 1
    print(f"PASS  Account readable: @{me.get('username')}, {me.get('media_count')} posts, id {uid}")
    want = cfg["brand"]["handle"].lstrip("@")
    if me.get("username") and me["username"].lower() != want.lower():
        print(f"WARN  config.yaml handle is @{want} but the account is @{me['username']}. Change brand.handle.")

    lim, err = get(f"{base}/{uid}/content_publishing_limit", fields="quota_usage,config", access_token=token)
    ok = not err
    if err:
        print(f"FAIL  Publishing check failed: {err.get('message')}")
    else:
        q = (lim.get("data") or [{}])[0]
        print(f"PASS  Publishing permission works (used {q.get('quota_usage')} of "
              f"{(q.get('config') or {}).get('quota_total', 100)} posts in 24h)")

    media, err = get(f"{base}/{uid}/media", fields="id", limit=1, access_token=token)
    if err or not media.get("data"):
        print("INFO  No posts yet, so the comments permission can't be tested until the first post is live.")
    else:
        _, err = get(f"{base}/{media['data'][0]['id']}/comments", fields="id", limit=1, access_token=token)
        print("PASS  Comments permission works" if not err else f"FAIL  Comments permission failed: {err.get('message')}")
    print("\nAll good: you can run the first real post." if ok else "\nFix the FAIL lines above, then re-run.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
