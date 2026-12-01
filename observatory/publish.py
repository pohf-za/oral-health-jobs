"""X (Twitter) publication with approval gate, idempotency and audit trail.

Credentials are read ONLY from environment variables (GitHub Actions secrets):
  X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET   (OAuth 1.0a user context of the POHF account)
Endpoints can be overridden with X_MEDIA_UPLOAD_URL / X_MEDIA_METADATA_URL / X_TWEETS_URL if X changes them.
Verify endpoints against the current X API documentation when the developer app is first configured.
"""
from __future__ import annotations

import json
import os
import time

from .core import SETTINGS, connect, now, path_for
from .outputs import week_info

MEDIA_UPLOAD = os.getenv("X_MEDIA_UPLOAD_URL", "https://api.x.com/2/media/upload")
MEDIA_META = os.getenv("X_MEDIA_METADATA_URL", "https://api.x.com/2/media/metadata")
TWEETS = os.getenv("X_TWEETS_URL", "https://api.x.com/2/tweets")


def approve(by: str) -> str:
    if not by:
        return "Approval needs a name: python -m observatory approve --by 'Name, Executive Director'"
    wk, *_ = week_info()
    db = connect()
    row = db.execute("SELECT status FROM publications WHERE publication_id=?", (f"PUB-{wk}",)).fetchone()
    if not row:
        return f"No publication package for {wk}. Run 'build' first."
    if row[0] == "published":
        return f"{wk} is already published."
    db.execute("UPDATE publications SET status='approved', approved_by=?, approved_at=? WHERE publication_id=?",
               (by, now().isoformat(timespec="seconds"), f"PUB-{wk}"))
    db.execute("INSERT INTO audit_log VALUES (?,?,?,?,?,?,?)", (now().isoformat(), f"PUB-{wk}", "approved", "", "", by, by))
    db.commit()
    return f"{wk} approved by {by}."


def _session():
    from requests_oauthlib import OAuth1Session
    keys = [os.getenv(k) for k in ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_TOKEN_SECRET")]
    if not all(keys):
        raise RuntimeError("X credentials are not configured (GitHub secrets X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_TOKEN_SECRET).")
    return OAuth1Session(*keys)


def _upload(s, path, alt):
    with open(path, "rb") as fh:
        r = s.post(MEDIA_UPLOAD, files={"media": fh}, data={"media_category": "tweet_image"})
    r.raise_for_status()
    j = r.json()
    mid = (j.get("data") or {}).get("id") or j.get("media_id_string")
    if alt:
        s.post(MEDIA_META, json={"id": mid, "metadata": {"alt_text": {"text": alt[:1000]}}})
    return mid


def publish(dry_run: bool = False) -> dict:
    wk, label, _ = week_info()
    db = connect()
    row = db.execute("SELECT * FROM publications WHERE publication_id=?", (f"PUB-{wk}",)).fetchone()
    if not row:
        return {"status": "skipped", "reason": "no publication package built this week"}
    if row["status"] == "published":
        return {"status": "skipped", "reason": f"{wk} already published (duplicate prevention)", "urls": row["x_urls"]}
    mode = SETTINGS["publication"]["mode"]
    if mode == "A" and row["status"] != "approved":
        return {"status": "awaiting_approval", "reason": "Mode A: ED approval required (observatory approve --by NAME)"}
    if not SETTINGS["publication"]["x_enabled"] and not dry_run:
        return {"status": "not_enabled", "reason": "x_enabled is false in settings.yaml - assets are ready for manual posting"}
    posts = json.loads(row["posts_json"])
    media_dir = path_for("social_dir") / wk[:4] / wk
    if dry_run:
        return {"status": "dry_run", "posts": [{"chars": len(p["text"]), "images": p["media"]} for p in posts]}
    s = _session()
    urls, prev = [], None
    try:
        for p in posts:
            ids = [_upload(s, media_dir / f, a) for f, a in zip(p["media"], p["alt"])]
            body = {"text": p["text"]}
            if ids:
                body["media"] = {"media_ids": ids}
            if prev:
                body["reply"] = {"in_reply_to_tweet_id": prev}
            r = s.post(TWEETS, json=body)
            r.raise_for_status()
            prev = r.json()["data"]["id"]
            urls.append(f"https://x.com/i/web/status/{prev}")
            time.sleep(3)
        status = "published"
    except Exception as e:
        status = "failed"
        db.execute("UPDATE publications SET notes=? WHERE publication_id=?", (f"{type(e).__name__}: {e}"[:500], f"PUB-{wk}"))
    db.execute("UPDATE publications SET status=?, x_urls=? WHERE publication_id=?", (status, " ".join(urls), f"PUB-{wk}"))
    if urls:
        db.execute("UPDATE vacancies SET publication_status='published', x_post_url=? WHERE vacancy_status='active' "
                   "AND publication_status IN ('pending','approved')", (urls[0],))
    db.commit()
    return {"status": status, "urls": urls}
