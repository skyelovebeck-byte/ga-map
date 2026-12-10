# Georgia Child Health Policy: Member Map

Static site (GitHub Pages) plus two scheduled GitHub Actions that keep bill and legislator data fresh.
**No API keys live in the page.** The key sits in GitHub Secrets and only the Actions use it.

## One-time setup (about 10 minutes)

1. **Replace the exposed Open States key.** The old key was in the public page code. Sign in at
   https://open.pluralpolicy.com/accounts/login/ , create a new key, and delete the old one.
2. **Add the key as a secret:** repo → Settings → Secrets and variables → Actions → *New repository secret*
   → name `OPENSTATES_API_KEY`, value = the new key.
3. **Allow the bot to commit:** Settings → Actions → General → Workflow permissions →
   *Read and write permissions* → Save.
4. **Copy these files into the repo** (keep the folder structure), then **delete** these old files from the repo root:
   `data_tracked_bills.json` and `votes format.json` (the page never read them; the real file is `data/tracked_bills.json`).
5. **Run both workflows once:** Actions tab → *Refresh legislators* → Run workflow (takes ~15 min), then
   *Refresh bills* → Run workflow. Check the logs for errors.

After that: bills refresh about every 3 hours, legislators every Monday.

## What updates automatically

| Item | Source | How often |
|---|---|---|
| Status, last action, roll-call votes for bills in `data/tracked_bills.json` | Open States | ~3 hours |
| "New and updated child-health bills" list (keyword matches, unreviewed) | Open States | ~3 hours |
| State legislators by ZIP | Open States `people.geo` | weekly |
| 2027 session banner | dates in `index.html` | n/a |

The page itself reloads this data every 10 minutes while open. Open States can lag the official record by a day,
so the page links to legis.ga.gov, GPB live streams, LegiScan (with RSS) and Congress.gov.

## Add a bill to track (do this as 2027 bills are filed)

Georgia bills **do not carry over** to the new 2027 General Assembly, so 2026 bills return with new numbers.
Add an entry to `data/tracked_bills.json`; the Action fills in everything else:

```json
{
  "bill": "HB 25",
  "chamber": "state",
  "session": "2027_28",
  "session_label": "2027 session",
  "title": "Short title",
  "status": "",
  "position": "Support",
  "summary": "One sentence.",
  "url": "",
  "votes": {}
}
```

`position` is yours to set ("Support", "Oppose", "Monitor" or blank). The `session` code `2027_28` is what Open States
is expected to use for the 2027–28 General Assembly; the log line "Current Georgia session in Open States" on the first run
shows the real code. Entries with `"refresh": false` are never touched (the 2022 and 2023 entries).

## What this does not cover

- **Federal bills/votes:** not automated (Congress.gov needs a separate key). `chamber: "federal"` entries still work if edited by hand.
- **Split ZIP codes:** districts are assigned by ZIP centroid. Confirm with the General Assembly's lookup tool before external use.
- **U.S. House members:** the page shows current members and switches to those elected Nov. 3, 2026 on Jan. 3, 2027.
  Results were unofficial when added; verify.
- **Open States free tier limits:** about 10 requests/minute and 500/day. The scripts pace themselves. If you add many
  bills, lengthen the workflow cron.

## Troubleshooting

- Workflow fails with `OPENSTATES_API_KEY is not set` → step 2 above.
- Workflow fails at "Commit changes" → step 3 above.
- Site doesn't show new data after a commit → check the Pages deployment in the Actions tab; wait a few minutes.
- GitHub pauses scheduled workflows after ~60 days with no repo activity → re-enable on the Actions tab.
- Test the scripts offline: `python tests/stub_test.py`.
