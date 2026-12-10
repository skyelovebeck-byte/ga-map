#!/usr/bin/env python3
"""Build data/legislators_by_zip.json from Open States people.geo (stdlib only).

Reads ZIP centroids from the ZIP table embedded in index.html, so there is one source of truth.
Free tier is ~10 requests/minute: ~110 ZIPs takes about 13 minutes. Run weekly, not hourly.
Needs env var OPENSTATES_API_KEY (GitHub Actions secret).
"""
import json, os, re, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone

BASE = os.environ.get("OPENSTATES_BASE", "https://v3.openstates.org")
KEY = os.environ.get("OPENSTATES_API_KEY", "")
PAUSE = float(os.environ.get("OPENSTATES_PAUSE", "7"))
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

def zip_table():
    html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    return {z: (float(la), float(lo)) for z, la, lo, _a, _cd in
            re.findall(r'"(\d{5})":\[([\d.\-]+),([\d.\-]+),"([^"]*)",(\d+)\]', html)}

def people_geo(lat, lng, tries=4):
    url = f"{BASE}/people.geo?" + urllib.parse.urlencode({"lat": lat, "lng": lng})
    for attempt in range(tries):
        time.sleep(PAUSE)
        req = urllib.request.Request(url, headers={"X-API-KEY": KEY, "User-Agent": "ga-map-updater"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429: time.sleep(30 * (attempt + 1)); continue
            print(f"HTTP {e.code} for {lat},{lng}", file=sys.stderr)
        except Exception as e:
            print(f"Error for {lat},{lng}: {e}", file=sys.stderr)
    return None

def main():
    if not KEY: sys.exit("OPENSTATES_API_KEY is not set")
    path = os.path.join(ROOT, "data", "legislators_by_zip.json")
    try: old = json.load(open(path)).get("zips", {})
    except Exception: old = {}
    zips, fails = {}, 0
    for z, (lat, lng) in sorted(zip_table().items()):
        res = people_geo(lat, lng)
        if res is None:
            fails += 1
            if z in old: zips[z] = old[z]          # keep last good data
            continue
        people = []
        for p in res.get("results", []):
            role = p.get("current_role") or {}
            if "state:ga" not in ((p.get("jurisdiction") or {}).get("id", "state:ga")): continue
            people.append({"id": p.get("id"), "name": p.get("name"), "party": (p.get("party") or "")[:1],
                           "chamber": "Senate" if role.get("org_classification") == "upper" else "House",
                           "district": role.get("district"), "email": p.get("email") or ""})
        zips[z] = people
    with open(path, "w") as f:
        json.dump({"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "zips": zips},
                  f, indent=1, ensure_ascii=False); f.write("\n")
    print(f"Wrote {len(zips)} ZIPs ({fails} lookups failed)")

if __name__ == "__main__":
    main()
