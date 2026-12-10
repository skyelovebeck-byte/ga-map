"""Offline test: runs the updater scripts against a local stub of the Open States API."""
import json, os, shutil, subprocess, sys, tempfile, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

def bill(i, t):
    return {"identifier": i, "title": t, "openstates_url": "https://openstates.org/ga/bills/2027_28/" + i.replace(" ", ""),
      "actions": [{"description": "First Reading", "date": "2027-01-12", "order": 1, "classification": ["introduction"], "organization": {"classification": "lower"}},
                  {"description": "House Passed/Adopted", "date": "2027-02-20", "order": 5, "classification": ["passage"], "organization": {"classification": "lower"}}],
      "votes": [{"start_date": "2027-02-20", "organization": {"classification": "lower"}, "votes": [
          {"option": "yes", "voter_name": "Smith", "voter": {"id": "ocd-person/aaa"}},
          {"option": "no", "voter_name": "Jones", "voter": {"id": "ocd-person/bbb"}}]}]}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, obj=None):
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers()
        if obj is not None: self.wfile.write(json.dumps(obj).encode())
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if self.headers.get("X-API-KEY") != "k": return self.send(401, {})
        if u.path == "/jurisdictions":
            return self.send(200, {"results": [{"name": "Georgia", "legislative_sessions": [
                {"identifier": "2025_26", "name": "2025-2026", "classification": "primary", "start_date": "2025-01-13"},
                {"identifier": "2027_28", "name": "2027-2028", "classification": "primary", "start_date": "2027-01-11"}]}]})
        if u.path.startswith("/bills/ga/2027_28/"): return self.send(200, bill(urllib.parse.unquote(u.path.split("/")[-1]), "Tracked test bill"))
        if u.path.startswith("/bills/ga/"): return self.send(404, {})
        if u.path == "/bills": return self.send(200, {"results": [bill("HB 22", "Child vision screening"), bill("SB 9", "Foster care health")]})
        if u.path == "/people.geo":
            return self.send(200, {"results": [{"id": "ocd-person/aaa", "name": "Pat Smith", "party": "Democratic", "email": "p@x.ga",
                "jurisdiction": {"id": "ocd-jurisdiction/country:us/state:ga/government"}, "current_role": {"org_classification": "lower", "district": "88"}}]})
        self.send(404, {})

srv = HTTPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(); work = os.path.join(tmp, "repo")
shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns("tests", "cdmap.json", "patch_index.py"))
p = os.path.join(work, "data", "tracked_bills.json"); d = json.load(open(p))
d.append({"bill": "HB 22", "chamber": "state", "session": "2027_28", "session_label": "2027 session", "title": "x", "status": "x", "position": "Support", "summary": "", "url": "", "votes": {}})
json.dump(d, open(p, "w"), indent=2)
env = dict(os.environ, OPENSTATES_API_KEY="k", OPENSTATES_BASE=f"http://127.0.0.1:{port}", OPENSTATES_PAUSE="0")
r = subprocess.run([sys.executable, "scripts/update_bills.py"], cwd=work, env=env, capture_output=True, text=True, timeout=60)
print(r.stdout[-600:], r.stderr[-400:])
b = [x for x in json.load(open(p)) if x["bill"] == "HB 22"][0]
print("TRACKED:", b["stage"], "|", b["status"], "|", b["votes"], "|", b["votes_by_id"], "|", b["url"])
print("FEED:", len(json.load(open(os.path.join(work, "data/bill_feed.json")))), "items")
print("META:", json.load(open(os.path.join(work, "data/last_updated.json"))))
# legislators: limit to 3 ZIPs for speed
sp = os.path.join(work, "scripts/update_legislators.py"); s = open(sp).read()
open(sp, "w").write(s.replace("sorted(zip_table().items()):", "sorted(zip_table().items())[:3]:"))
r = subprocess.run([sys.executable, "scripts/update_legislators.py"], cwd=work, env=env, capture_output=True, text=True, timeout=60)
print(r.stdout.strip(), r.stderr[-300:])
print("LEGS:", json.load(open(os.path.join(work, "data/legislators_by_zip.json")))["zips"]["30002"])
# keep generated data for the browser test
shutil.copytree(os.path.join(work, "data"), os.path.join(ROOT, "tests", "fixture_data"), dirs_exist_ok=True)
