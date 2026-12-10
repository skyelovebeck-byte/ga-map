#!/usr/bin/env python3
"""Refresh Georgia bill data from the Open States v3 API (stdlib only).

Writes:
  data/tracked_bills.json  - status / last action / votes refreshed for curated bills
  data/bill_feed.json      - auto-discovered child-health bills (keyword matches, unreviewed)
  data/last_updated.json   - timestamps shown on the page

Needs env var OPENSTATES_API_KEY (store it as a GitHub Actions secret, never in the page).
Free tier is ~10 requests/minute, so calls are paced.
"""
import json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

BASE = os.environ.get("OPENSTATES_BASE", "https://v3.openstates.org")
KEY = os.environ.get("OPENSTATES_API_KEY", "")
PAUSE = float(os.environ.get("OPENSTATES_PAUSE", "7"))   # seconds between calls
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")

KEYWORDS = [
    "child health", "pediatric", "children's health", "foster care", "immunization",
    "school nurse", "Medicaid children", "PeachCare", "child care", "pre-K",
    "maternal health", "adolescent", "student mental health", "autism",
    "newborn screening", "vision screening", "hearing screening", "juvenile",
]

def get(path, params=None, tries=4):
    q = urllib.parse.urlencode(params or {}, doseq=True)
    url = f"{BASE}{path}" + (f"?{q}" if q else "")
    for attempt in range(tries):
        time.sleep(PAUSE)
        req = urllib.request.Request(url, headers={"X-API-KEY": KEY, "User-Agent": "ga-map-updater"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(30 * (attempt + 1)); continue
            if e.code == 404:
                return None
            print(f"HTTP {e.code} for {url}", file=sys.stderr)
            if attempt == tries - 1: return None
        except Exception as e:
            print(f"Error for {url}: {e}", file=sys.stderr)
            if attempt == tries - 1: return None
    return None

def load(name, default):
    try:
        with open(os.path.join(DATA, name)) as f: return json.load(f)
    except Exception:
        return default

def save(name, obj):
    with open(os.path.join(DATA, name), "w") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False); f.write("\n")

def latest_session():
    """Most recent regular (primary) Georgia session known to Open States."""
    res = get("/jurisdictions", {"classification": "state", "include": "legislative_sessions", "per_page": 52})
    for j in (res or {}).get("results", []):
        if j.get("name") == "Georgia":
            sess = [s for s in j.get("legislative_sessions", []) if s.get("classification") == "primary"]
            sess.sort(key=lambda s: s.get("start_date") or "")
            if sess: return sess[-1]
    return None

STAGE = [("became-law", "Signed by Governor"), ("executive-signature", "Signed by Governor"),
         ("executive-veto", "Vetoed"), ("failure", "Failed"), ("withdrawal", "Withdrawn")]

def summarize(bill):
    actions = sorted(bill.get("actions") or [], key=lambda a: (a.get("date") or "", a.get("order") or 0))
    last = actions[-1] if actions else {}
    stage, passed = "Introduced", set()
    for a in actions:
        cls = a.get("classification") or []
        org = (a.get("organization") or {}).get("classification")
        for c, label in STAGE:
            if c in cls: stage = label
        if "passage" in cls and org in ("lower", "upper"): passed.add(org)
        elif "committee-passage" in cls and stage == "Introduced": stage = "Passed committee"
        elif "referral-committee" in cls and stage == "Introduced": stage = "In committee"
    if stage in ("Introduced", "In committee", "Passed committee") and passed:
        stage = "Passed both chambers" if len(passed) == 2 else ("Passed House" if "lower" in passed else "Passed Senate")
    return stage, last.get("description", ""), (last.get("date") or "")[:10]

def vote_maps(bill):
    """Latest floor vote per chamber -> {voter_name: option}, {person_id: option}."""
    latest = {}
    for v in bill.get("votes") or []:
        org = (v.get("organization") or {}).get("classification")
        if org not in ("lower", "upper"): continue
        if org not in latest or (v.get("start_date") or "") >= (latest[org].get("start_date") or ""):
            latest[org] = v
    by_name, by_id = {}, {}
    norm = {"yes": "yes", "no": "no", "excused": "excused", "absent": "excused", "not voting": "not voting"}
    for v in latest.values():
        for rec in v.get("votes") or []:
            opt = norm.get((rec.get("option") or "").lower(), (rec.get("option") or "").lower())
            if rec.get("voter_name"): by_name[rec["voter_name"]] = opt
            pid = (rec.get("voter") or {}).get("id")
            if pid: by_id[pid] = opt
    return by_name, by_id

def refresh_tracked(session_ids):
    tracked = load("tracked_bills.json", [])
    changed = 0
    for b in tracked:
        sess = b.get("session")
        if b.get("refresh") is False or not sess or b.get("chamber") != "state": continue
        data = get(f"/bills/ga/{urllib.parse.quote(sess)}/{urllib.parse.quote(b['bill'])}",
                   [("include", "actions"), ("include", "votes")])
        if not data: print(f"  not found: {b['bill']} ({sess})"); continue
        stage, last_desc, last_date = summarize(data)
        by_name, by_id = vote_maps(data)
        new = {"title": data.get("title", b.get("title")), "stage": stage, "last_action": last_desc,
               "last_action_date": last_date, "votes": by_name, "votes_by_id": by_id,
               "url": data.get("openstates_url") or b.get("url")}
        new["status"] = f"{stage} · {last_desc}" if last_desc else stage
        if any(b.get(k) != v for k, v in new.items()): changed += 1
        b.update(new)
        print(f"  refreshed {b['bill']}: {new['status'][:80]}")
    save("tracked_bills.json", tracked)
    return changed

def discover(session_id, since):
    feed = {(f["session"], f["bill"]): f for f in load("bill_feed.json", [])}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    tracked = {(b.get("session"), b.get("bill")) for b in load("tracked_bills.json", [])}
    new_ct = 0
    for kw in KEYWORDS:
        params = [("jurisdiction", "ga"), ("session", session_id), ("q", kw), ("sort", "updated_desc"),
                  ("include", "actions"), ("per_page", 20)]
        if since: params.append(("updated_since", since))
        res = get("/bills", params)
        for bill in (res or {}).get("results", []):
            key = (session_id, bill["identifier"])
            if key in tracked: continue
            stage, last_desc, last_date = summarize(bill)
            entry = feed.get(key) or {"first_seen": now, "matched": []}
            if not entry.get("session"): new_ct += 1
            entry.update({"session": session_id, "bill": bill["identifier"], "title": bill.get("title", ""),
                          "stage": stage, "last_action": last_desc, "last_action_date": last_date,
                          "url": bill.get("openstates_url", "")})
            if kw not in entry["matched"]: entry["matched"].append(kw)
            feed[key] = entry
    out = sorted(feed.values(), key=lambda f: (f.get("last_action_date") or ""), reverse=True)[:300]
    save("bill_feed.json", out)
    return new_ct, len(out)

def main():
    if not KEY:
        sys.exit("OPENSTATES_API_KEY is not set")
    sess = latest_session()
    if not sess:
        sys.exit("Could not determine the current Georgia session from Open States")
    sid = sess["identifier"]
    print(f"Current Georgia session in Open States: {sid} ({sess.get('name')})")
    meta = load("last_updated.json", {})
    since = None
    if meta.get("session") == sid and meta.get("checked_at"):
        since = (datetime.fromisoformat(meta["checked_at"].replace("Z", "+00:00")) - timedelta(days=1)).strftime("%Y-%m-%d")
    changed = refresh_tracked({sid})
    new_ct, total = discover(sid, since)
    save("last_updated.json", {"checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                               "session": sid, "session_name": sess.get("name"),
                               "tracked_changed": changed, "feed_total": total, "feed_new": new_ct})
    print(f"Done. tracked changed={changed}, feed new={new_ct}, feed total={total}")

if __name__ == "__main__":
    main()
