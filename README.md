# WiendyNET Instagram Autopilot

Posts to the WiendyNET Instagram account **3 times a day, automatically**, and replies to keyword comments. Instagram only; no Facebook Page needed.

| What | When (Lagos) | Workflow |
|---|---|---|
| Learn post (tips, carousels) | 8:00 am daily | `Post to Instagram` |
| Engage post (quizzes, polls) | 1:00 pm daily | `Post to Instagram` |
| Inspire / convert post (courses, cohorts) | 7:00 pm daily | `Post to Instagram` |
| Reply to comments like "DEVOPS", "SEAT", "FEE" | every hour | `Auto-reply to comments` |
| Renew the Instagram token (expires every 60 days) | every Monday | `Refresh Instagram token` |
| Redraw images when you edit content | on every edit | `Render post images` |

GitHub may start a scheduled run a few minutes late. That's normal.

---

## One-time setup (about 30 minutes)

### 1. Instagram account
1. Create the account (e.g. `@wiendynet`) and add the logo, bio and website link.
2. Go to **Settings → Account type and tools → Switch to professional account → Business**, and pick the category **Education**.

### 2. Put this repo on GitHub
Create a **public** repository called `wiendynet-instagram`. It has to be public because Instagram downloads the images from it. Then push these files:

```bash
cd wiendynet-instagram
git init && git add . && git commit -m "WiendyNET Instagram autopilot"
git branch -M main
git remote add origin https://github.com/<your-username>/wiendynet-instagram.git
git push -u origin main
```

Open the **Actions** tab once and click **Enable workflows** if GitHub asks.

### 3. Get an Instagram access token
Meta's developer site asks you to log in with a Facebook account; your personal one is fine. Nothing gets posted to Facebook and you don't need a Page.

1. Go to <https://developers.facebook.com/apps> → **Create app**.
2. For the use case, choose **Manage messaging & content on Instagram**. Finish creating the app.
3. In the app dashboard, open **Instagram → API setup with Instagram business login**.
4. Under **Generate access tokens**, click **Add account** and log in as the WiendyNET Instagram account. Approve the permissions (`instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_comments`).
5. Click **Generate token** and copy it.

The app can stay in *Development* mode. You're only posting to your own account, so it doesn't need App Review.

**If Meta only offers "Unified login" for your app** (newer apps), *Generate token* gives a token starting with `EAA`. That works too. The autopilot detects the type, uses `graph.facebook.com`, and reads the account ID from `instagram.account_id` in `config.yaml`. Make sure the Instagram account is added as an Instagram Tester (App roles → Roles) and that you have accepted the invite in Instagram.

### 4. Add the token to GitHub
Go to **Repo → Settings → Secrets and variables → Actions → New repository secret**:
- Name: `IG_ACCESS_TOKEN`
- Value: the token from step 3

**Check it:** after saving the secret, run **Actions → Check Instagram connection → Run workflow**. It prints PASS or FAIL for the account, publishing and comments, and never shows the token. The token must start with `IGAA` (an Instagram-login token). On Meta's consent screen the permissions appear as "Access profile and posts", "Upload media and create posts" and "Manage comments".

### 5. Let the token renew itself (only for tokens starting with `IGAA`; skip this if yours starts with `EAA`)
Create a GitHub token that lets the weekly job save the renewed Instagram token:
1. Go to **GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Under *Repository access*, choose **Only select repositories → wiendynet-instagram**.
3. Under *Permissions → Repository permissions*, set **Secrets** to **Read and write**.
4. Set the longest expiry offered. Put a reminder in your calendar to replace it before it expires; this is the only recurring task.
5. Add it as a repository secret named `GH_PAT`.

### 6. Choose the start date
In `config.yaml`, set `schedule.start_date` to the day you want Day 1 to go out, and check `brand.handle`. Commit and push.

### 7. Test it
- **Actions → Post to Instagram → Run workflow**, leave *Dry run* ticked. The log shows exactly which post and images would go out.
- To publish one post right away, untick *Dry run* and enter a post ID (e.g. `d01-n`).

That's it. From the start date on, everything runs by itself.

---

## How it works
- `content/posts.yaml` holds the content queue: 14 days × 3 posts, each with its slides and caption.
- `scripts/render.py` turns the slides into branded 1080×1350 JPEGs in `media/`.
- `scripts/post.py` works out today's post from the date and Lagos time and publishes it through the Instagram API (graph.instagram.com). It logs the result to `state/posted.json` and never posts the same slot twice.
- When the 14 days run out, the queue starts again from Day 1 (`loop: true`). Posts with an `expires:` date (the ones that mention the January/February 2027 cohorts) are skipped after that date and replaced with an evergreen post.
- `scripts/reply.py` only answers comments that contain a keyword (DEVOPS, CYBER, PYTHON, WEB, DATA, SEAT, FEE, PRICE). It replies to each person at most once per post. Edit the wording in `config.yaml → auto_reply`.

## If something breaks
GitHub emails you when a workflow fails. Common causes:
- **"Invalid OAuth access token" / token expired**: generate a new token (step 3) and update the `IG_ACCESS_TOKEN` secret.
- **"Image not publicly reachable"**: the repo must be public, and the images must be committed under `media/`.
- **Refresh job fails right after setup**: Instagram only refreshes tokens that are at least 24 hours old. It will work on the next Monday run.

## Photos and characters
- Team photos live in `assets/photos/` (`p1`–`p4`). A slide uses one with `photo: p1`, `layout: split | circle | overlay` and `focus: [x, y]` (where the face is, 0–1). Drop in more photos and point slides at them.
- Cartoon characters (`ada, tunde, ngozi, musa, amaka, emeka`) are drawn by `scripts/art.py`; use them with `art: ada` and `chips: [...]`.
- `sticker: "Enrol now"` adds an amber badge. 26 of the 42 posts lead with a face or character.
- The repo is public, so anything in `assets/photos/` is public too.

## Editing content
Edit `content/posts.yaml` (or `config.yaml` for fees, dates and contact details) on GitHub and commit. The `Render post images` workflow redraws the changed images automatically. In slide text, wrap words in `[[double brackets]]` to highlight them in sky blue. Captions can be up to 2,200 characters. Each post uses 5 targeted hashtags.

Local preview:
```bash
pip install -r requirements.txt
python scripts/render.py --only d01-m     # redraw one post
python scripts/post.py --dry-run --date 2026-12-14 --slot morning
```
# wiendynet-instagram
