#!/usr/bin/env python3
"""
feedgen.py — FieldNode synthetic data feed for the AI-Studio-built frontend.

Generates a static JSON dataset that a React/Leaflet app consumes from GitHub
Pages (or raw.githubusercontent.com — both send CORS *):

  data/fleet.json          — live edge: per-unit current status
  data/units/FN-001.json   — 48 h readings @ 5 min + 7-day daily totals
  data/signals.json        — last 30 signals (deduped)
  data/meta.json           — schema, generated_at, ttl

Run:  python3 feedgen.py
Deploy: push this folder to a GitHub repo, enable Pages (main / root),
schedule .github/workflows/feed-update.yml to regenerate every 15 min.

All data is SYNTHETIC. Farm coordinates are demo placeholders, not real farms.
"""

import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "1.0"
TTL_SECONDS = 900          # how often the feed refreshes (Actions cron = 15 min)
DETAIL_HOURS = 48          # fine-grained readings kept
STEP_MIN = 5
DAYS = 7                   # daily aggregates kept
QUIET_MIN = 360            # signal dedupe window

UNITS = [
    {"id": "FN-001", "name": "Pépinière Serghioue (démo)", "segment": "Nursery",
     "crop": "Tomates sous serre", "pump": "Électrique", "source": "Puits communal",
     "lat": 35.108, "lng": -2.428, "area_ha": 1.2,
     "base_flow": 9.0, "base_temp": 19, "installed": "2026-12-21"},
    {"id": "FN-002", "name": "Parcelle raisin Zaio (démo)", "segment": "Raisin de table",
     "crop": "Raisin", "pump": "Électrique (forage)", "source": "Forage",
     "lat": 34.262, "lng": -2.924, "area_ha": 3.0,
     "base_flow": 12.0, "base_temp": 21, "installed": "2026-12-21"},
    {"id": "FN-003", "name": "Agrumes Berkane (démo)", "segment": "Agrumes",
     "crop": "Clémentines", "pump": "Électrique", "source": "Périmètre irrigué",
     "lat": 34.092, "lng": -2.322, "area_ha": 5.5,
     "base_flow": 15.0, "base_temp": 23, "installed": "2026-12-21"},
    {"id": "FN-004", "name": "Coopérative Garet (démo)", "segment": "Mixte",
     "crop": "Céréales + maraîchage", "pump": "Diesel", "source": "Puits partagé",
     "lat": 33.950, "lng": -2.050, "area_ha": 8.0,
     "base_flow": 10.0, "base_temp": 22, "installed": "2026-12-21",
     "offline_since_h": 26},   # grey marker: dead GSM module story
]


def simulate(seed_base: int):
    """7 days @ 5 min; returns per-unit readings, daily totals, and a 'now' edge."""
    rng = random.Random(seed_base)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = now - timedelta(days=DAYS)
    units_out, daily_out, signals = {}, {}, []
    seed = rng.randrange(1 << 30)

    for u in UNITS:
        rng_u = random.Random(seed + hash(u["id"]) % 9999)
        rows = []
        daily = {}
        t = start
        while t <= now:
            h = t.hour
            pump_on = 6 <= h < 20
            flow = u["base_flow"] + rng_u.uniform(-0.4, 0.4) if pump_on else 0.0
            temp = u["base_temp"] + 4 * max(0.0, (h - 6) / 14) + rng_u.uniform(-1, 1)
            day = t.date().isoformat()

            # ---- recurring synthetic events (demo story) ----
            if u["id"] == "FN-001" and h == 4 and rng_u.random() < 0.35:      # frost nights
                temp = min(temp, 0.6 + rng_u.random())
            if u["id"] == "FN-002" and h == 8 and 10 <= t.minute <= 22 and t.date() == now.date():
                flow = 0.0                                                    # dry-run this morning
            if u["id"] == "FN-002" and h == 1 and t.minute <= 30 and t.date() == now.date():
                flow = 0.8                                                    # night leak
            if u["id"] == "FN-003" and h in (14, 15) and rng_u.random() < 0.3:
                temp = max(temp, 40.5 + rng_u.random() * 2)                   # heat spikes

            litres = flow * STEP_MIN
            daily[day] = daily.get(day, 0.0) + litres
            rows.append({"ts": t.isoformat(timespec="seconds"),
                         "flow_lpm": round(flow, 2), "temp_c": round(temp, 1),
                         "pump": "on" if pump_on else "off"})
            t += timedelta(minutes=STEP_MIN)

        # offline unit: stop the stream mid-way so the app shows a stale last_seen
        offline_h = u.get("offline_since_h")
        if offline_h:
            cutoff = now - timedelta(hours=offline_h)
            rows = [r for r in rows if datetime.fromisoformat(r["ts"]) <= cutoff]

        units_out[u["id"]] = rows
        daily_out[u["id"]] = {k: round(v) for k, v in sorted(daily.items()) if rows and k <= rows[-1]["ts"][:10]}
        signals += build_signals(u, rows)

    return units_out, daily_out, dedupe(signals), now


def build_signals(u, rows):
    sigs, dry, hist = [], 0, []
    for i in range(1, len(rows)):
        r, p = rows[i], rows[i - 1]
        if r["pump"] == "on" and r["flow_lpm"] <= 0:
            dry += 1
            if dry == 2:
                sigs.append(("dry_run", "critical", r["ts"], "0 L/min × 10 min, pompe ON",
                             "Couper relais (futur) + SMS",
                             "Pompe arrêtée: pas d'eau 10 min. Vérifiez l'arrivée d'eau.",
                             "Ma lma kayn 10 dqayq. Chof l'filtré w l'arrivée d'eau."))
        else:
            dry = 0
        if r["pump"] == "off" and r["flow_lpm"] > 0.5:
            sigs.append(("leak", "high", r["ts"], f"{r['flow_lpm']} L/min, pompe OFF",
                         "Fermer vanne (futur) + SMS",
                         "Fuite possible: écoulement pompe éteinte. Fermez la vanne.",
                         "Kayn lma daz w pompa tfyét. Sergi l'vanne."))
        if r["pump"] == "on":
            hist.append(r["flow_lpm"])
            if len(hist) >= 6:
                med = sorted(hist[-6:])[3]
                if 0 < r["flow_lpm"] < 0.5 * med:
                    sigs.append(("dry_run_risk", "medium", r["ts"],
                                 f"débit {r['flow_lpm']} vs médiane {med:.1f} L/min",
                                 "Pré-alerte: filtre / amorçage",
                                 "Débit faible: risque de panne pompe. Vérifiez le filtre.",
                                 "Débit na9s bezaf. Chof l'filtré 3afak."))
        if r["temp_c"] <= 2:
            sigs.append(("frost", "high", r["ts"], f"{r['temp_c']} °C",
                         "SMS + fenêtre anti-gel (futur)",
                         "Risque de gel: protégez les cultures cette nuit.",
                         "Lgel ghadi yji llila."))
        if r["temp_c"] >= 40:
            sigs.append(("heat", "medium", r["ts"], f"{r['temp_c']} °C",
                         "SMS conseil: irriguer le soir",
                         "Forte chaleur: décalez l'irrigation au soir.",
                         "S'khana kbira. S'qi f'3chiya."))
    return [{"unit_id": u["id"], "name": u["name"], "signal": k, "severity": sev,
             "ts": ts, "evidence": ev, "action": act, "sms_fr": fr, "sms_dar": dar}
            for (k, sev, ts, ev, act, fr, dar) in sigs]


def dedupe(sigs):
    last, out = {}, []
    for s in sorted(sigs, key=lambda x: (x["unit_id"], x["ts"])):
        k = (s["unit_id"], s["signal"])
        t = datetime.fromisoformat(s["ts"])
        if k in last and (t - last[k]).total_seconds() / 60 < QUIET_MIN:
            continue
        last[k] = t
        out.append(s)
    return sorted(out, key=lambda x: x["ts"], reverse=True)[:30]


def main():
    seed_base = int(datetime.now(timezone.utc).timestamp()) // TTL_SECONDS
    units, daily, signals, now = simulate(seed_base)
    out = Path(__file__).parent / "data"
    (out / "units").mkdir(parents=True, exist_ok=True)

    fleet = []
    today = now.date().isoformat()
    for u in UNITS:
        rows = units[u["id"]]
        last = rows[-1]
        last_ts = datetime.fromisoformat(last["ts"])
        age_min = (now - last_ts).total_seconds() / 60
        alerts24 = sum(1 for s in signals if s["unit_id"] == u["id"]
                       and s["severity"] in ("critical", "high")
                       and (now - datetime.fromisoformat(s["ts"])).total_seconds() < 86400)
        fleet.append({**{k: u[k] for k in ("id", "name", "segment", "crop", "pump",
                                           "source", "lat", "lng", "area_ha", "installed")},
                      "current": {"flow_lpm": last["flow_lpm"], "temp_c": last["temp_c"],
                                  "pump": last["pump"], "last_seen": last["ts"],
                                  "online": age_min <= 30},
                      "today_l": daily[u["id"]].get(today, 0),
                      "alerts_24h": alerts24})
        if u.get("offline_since_h"):
            fleet[-1]["current"]["online"] = False
            signals.append({"unit_id": u["id"], "name": u["name"], "signal": "offline",
                            "severity": "low", "ts": last["ts"],
                            "evidence": f"aucune donnée depuis {int(age_min/60)} h",
                            "action": "Vérifier alimentation / couverture GSM",
                            "sms_fr": "Capteur hors ligne: vérifiez l'alimentation et le réseau.",
                            "sms_dar": "L'capteur barra service. Chof l'courant w réseau."})
        (out / "units" / f"{u['id']}.json").write_text(json.dumps({
            "unit_id": u["id"], "name": u["name"],
            "daily_l": daily[u["id"]],
            "readings": rows[-DETAIL_HOURS * 60 // STEP_MIN:],
        }, ensure_ascii=False))

    (out / "fleet.json").write_text(json.dumps(
        {"units": fleet}, ensure_ascii=False, indent=1))
    (out / "signals.json").write_text(json.dumps(
        {"signals": signals}, ensure_ascii=False, indent=1))
    (out / "meta.json").write_text(json.dumps({
        "schema": SCHEMA, "generated_at": now.isoformat(timespec="seconds"),
        "ttl_seconds": TTL_SECONDS, "units": len(UNITS),
        "note": "SYNTHETIC demo data — coordinates and farms are placeholders.",
    }, indent=1))

    kinds = Counter(s["signal"] for s in signals)
    print(f"feed @ {now.isoformat()}  units={len(UNITS)}  signals={len(signals)}  {dict(kinds)}")


if __name__ == "__main__":
    main()
