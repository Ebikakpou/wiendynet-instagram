"""Pick the right Instagram API host and account ID for the token in use.

Instagram-login token (starts "IG")  -> graph.instagram.com, account found via /me
Unified/Facebook-login token ("EAA") -> graph.facebook.com, account ID from config.yaml
"""


def endpoint(token, cfg):
    ig = cfg["instagram"]
    v = ig["api_version"]
    if (token or "").startswith("IG"):
        return f"https://graph.instagram.com/{v}", None
    acct = str(ig.get("account_id") or "").strip()
    return f"https://graph.facebook.com/{v}", acct
