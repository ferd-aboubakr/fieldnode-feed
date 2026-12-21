# Feed deployment — GitHub-hosted synthetic data for the AI Studio app

The frontend (built in Google AI Studio) has no backend. It reads static JSON from this folder once it's on GitHub. A scheduled Action regenerates the data every 15 minutes, so the app shows **live-updating fake data**.

## One-time deploy (10 minutes)

1. Create a public repo, e.g. `github.com/<you>/fieldnode-feed` (empty, no README).
2. Copy everything from `fieldnode-demo/feed/` into the repo root:
   ```
   fieldnode-feed/
   ├── feedgen.py
   ├── serve_feed.py          (optional, local testing only)
   ├── .github/workflows/feed-update.yml
   └── (data/ is generated)
   ```
3. Push, then enable Pages: **Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: main, folder: / (root)**. Save.
4. Your feed base URL is:
   ```
   https://<you>.github.io/fieldnode-feed/data
   ```
5. Enable Actions if not already (repo **Actions tab → enable workflows**). The first scheduled run commits fresh data; you can also trigger it manually (**feed-update → Run workflow**).

## Verify

```bash
curl -s https://<you>.github.io/fieldnode-feed/data/meta.json
curl -s https://<you>.github.io/fieldnode-feed/data/fleet.json | head -40
```

Both must return JSON (GitHub Pages sends `Access-Control-Allow-Origin: *`, so the app can read it from any origin).

## Contract the app consumes

| File | Shape |
|---|---|
| `data/meta.json` | `{schema, generated_at, ttl_seconds, units, note}` |
| `data/fleet.json` | `{units:[{id,name,segment,crop,pump,source,lat,lng,area_ha,installed,current:{flow_lpm,temp_c,pump,last_seen,online},today_l,alerts_24h}]}` |
| `data/units/FN-00X.json` | `{unit_id,name,daily_l:{"2026-12-15":1234,...},readings:[{ts,flow_lpm,temp_c,pump}]}` (last 48 h @ 5 min) |
| `data/signals.json` | `{signals:[{unit_id,name,signal,severity,ts,evidence,action,sms_fr,sms_dar}]}` (last 30, deduped) |

`signal` ∈ `dry_run · dry_run_risk · leak · frost · heat · offline`; `severity` ∈ `critical · high · medium · low`.

## Swapping fake → real later

The app's data layer should be one small client module (`feedClient.ts`) with `getFleet()`, `getUnit(id)`, `getSignals()`. When the real ingest API exists (FastAPI `POST /api/readings`), only that module changes — views stay untouched. Keep the shapes above as the canonical contract.

## Honest-data rules

- Everything in this feed is **synthetic**; `meta.note` says so, and the app must display a "demo data" badge.
- Farm names/coordinates are placeholders for three demo zones (greenhouse / grapes / citrus) — replace with real farms only after farmer consent.
- No savings or yield figures anywhere — the feed carries only measurements and signals.
