#!/usr/bin/env python3
"""Hämtar sophämtningsschemat från Nacka vatten och avfall och lägger in det
i en egen Google-kalender (eller skriver en .ics-fil).

Användning:
  python3 sophamtning.py --dry-run            # visa vilka hämtningar som räknas fram
  python3 sophamtning.py --ics sophamtning.ics  # skriv en kalenderfil
  python3 sophamtning.py --sync               # synka till Google Kalender

Inställningar läses från config.json bredvid skriptet (se config.example.json).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

API_URL = "https://futureweb.nvoa.se/EDP/FutureWebBasic/SimpleWastePickup"
TZ = "Europe/Stockholm"
EVENT_SOURCE = "nvoa-sophamtning"

DEFAULTS = {
    "address": "Anarisvägen 14",
    "calendar_id": "",
    "service_account_file": "service-account.json",
    "start_time": "07:00",
    "end_time": "10:00",
    "horizon_days": 365,
}


# ---------------------------------------------------------------- hämtning

def _http(url: str, method: str = "GET") -> dict:
    req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None,
                                 headers={"User-Agent": "sophamtning-kalender/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_schedule(address: str) -> tuple[str, list[dict]]:
    q = urllib.parse.urlencode({"searchText": address})
    found = _http(f"{API_URL}/SearchAdress?{q}", method="POST")
    buildings = found.get("Buildings") or []
    if not found.get("Succeeded") or not buildings:
        raise SystemExit(f"Hittade ingen fastighet för adressen: {address}")
    building = buildings[0]
    q = urllib.parse.urlencode({"address": building})
    data = _http(f"{API_URL}/GetWastePickupSchedule?{q}")
    return building, data.get("RhServices") or []


# ---------------------------------------------------------------- tolkning

def _parse_next(value: str) -> date | None:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def expand_service(service: dict, today: date, horizon: date) -> list[date]:
    """Räknar fram hämtdatum för en tjänst.

    Tjänsten ger bara nästa hämtning. Utifrån frekvensen fylls fler datum i:
      * "Onsdag jämn/udda vecka" -> var 14:e dag från nästa hämtning
      * "Varje vecka" / "Onsdag varje vecka" -> var 7:e dag
    Övriga frekvenser (t.ex. glas "Vecka 6 Måndag") ger bara nästa hämtning,
    eftersom tjänstens veckonummer inte alltid stämmer med ISO-veckor.
    Nästa hämtning från tjänsten läggs in vid varje körning.
    """
    freq = (service.get("WastePickupFrequency") or "").lower()
    nxt = _parse_next(service.get("NextWastePickup") or "")
    dates: set[date] = set()
    if nxt and today <= nxt <= horizon:
        dates.add(nxt)

    step = None
    if "jämn vecka" in freq or "udda vecka" in freq or "varannan vecka" in freq:
        step = 14
    elif "varje vecka" in freq:
        step = 7

    if step and nxt:
        d = nxt + timedelta(days=step)
        while d <= horizon:
            dates.add(d)
            d += timedelta(days=step)
    return sorted(dates)


def build_events(services: list[dict], cfg: dict, today: date) -> list[dict]:
    horizon = today + timedelta(days=int(cfg["horizon_days"]))
    events = []
    for s in services:
        title = (s.get("WasteType") or "Sophämtning").strip()
        bin_type = ((s.get("BinType") or {}).get("ContainerType") or "").strip()
        freq = (s.get("WastePickupFrequency") or "").strip()
        for d in expand_service(s, today, horizon):
            key = f"{title}|{d.isoformat()}"
            events.append({
                # Googles händelse-id får bara innehålla 0-9 och a-v: hex fungerar.
                "id": "nvoa" + hashlib.sha1(key.encode()).hexdigest()[:24],
                "summary": f"Sophämtning: {title}",
                "description": f"{bin_type}\n{freq}".strip(),
                "date": d,
            })
    events.sort(key=lambda e: (e["date"], e["summary"]))
    return events


# ---------------------------------------------------------------- utdata

def write_ics(events: list[dict], cfg: dict, path: Path) -> None:
    st = cfg["start_time"].replace(":", "") + "00"
    et = cfg["end_time"].replace(":", "") + "00"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//sophamtning//nvoa//SV",
             "X-WR-CALNAME:Sophämtning", f"X-WR-TIMEZONE:{TZ}"]
    for e in events:
        d = e["date"].strftime("%Y%m%d")
        desc = e["description"].replace("\n", "\\n")
        lines += ["BEGIN:VEVENT", f"UID:{e['id']}@sophamtning", f"DTSTAMP:{stamp}",
                  f"DTSTART;TZID={TZ}:{d}T{st}", f"DTEND;TZID={TZ}:{d}T{et}",
                  f"SUMMARY:{e['summary']}", f"DESCRIPTION:{desc}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")


def _google_body(e: dict, cfg: dict) -> dict:
    d = e["date"].isoformat()
    return {
        "id": e["id"],
        "summary": e["summary"],
        "description": e["description"],
        "start": {"dateTime": f"{d}T{cfg['start_time']}:00", "timeZone": TZ},
        "end": {"dateTime": f"{d}T{cfg['end_time']}:00", "timeZone": TZ},
        "reminders": {"useDefault": False, "overrides": []},
        "transparency": "transparent",  # visas som ledig tid
        "status": "confirmed",
        "extendedProperties": {"private": {"source": EVENT_SOURCE}},
    }


def sync_google(events: list[dict], cfg: dict, base: Path, today: date) -> None:
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError
    except ImportError:
        raise SystemExit("Installera först: pip install -r requirements.txt")

    if not cfg["calendar_id"]:
        raise SystemExit("Sätt calendar_id i config.json (kalender-id för 'Sophämtning').")
    creds = service_account.Credentials.from_service_account_file(
        str(base / cfg["service_account_file"]),
        scopes=["https://www.googleapis.com/auth/calendar.events"])
    api = build("calendar", "v3", credentials=creds, cache_discovery=False).events()
    cal = cfg["calendar_id"]

    # Befintliga framtida händelser som skriptet har skapat
    existing, page = {}, None
    time_min = datetime.combine(today, datetime.min.time()).isoformat() + "Z"
    while True:
        res = api.list(calendarId=cal, timeMin=time_min, singleEvents=True,
                       privateExtendedProperty=f"source={EVENT_SOURCE}",
                       pageToken=page, maxResults=2500).execute()
        for item in res.get("items", []):
            existing[item["id"]] = item
        page = res.get("nextPageToken")
        if not page:
            break

    wanted = {e["id"]: e for e in events}
    added = updated = removed = 0
    for eid, e in wanted.items():
        body = _google_body(e, cfg)
        if eid in existing:
            cur = existing[eid]
            if (cur.get("summary") == body["summary"]
                    and cur.get("description", "") == body["description"]
                    and cur["start"].get("dateTime", "")[11:16] == cfg["start_time"]
                    and cur["end"].get("dateTime", "")[11:16] == cfg["end_time"]):
                continue
            api.update(calendarId=cal, eventId=eid, body=body).execute()
            updated += 1
            continue
        try:
            api.insert(calendarId=cal, body=body).execute()
        except HttpError as err:
            if err.resp.status != 409:  # 409 = id finns (t.ex. tidigare borttagen)
                raise
            api.update(calendarId=cal, eventId=eid, body=body).execute()
        added += 1

    for eid in existing.keys() - wanted.keys():
        api.delete(calendarId=cal, eventId=eid).execute()
        removed += 1

    print(f"Google Kalender: {added} nya, {updated} ändrade, {removed} borttagna, "
          f"{len(wanted)} kommande hämtningar totalt.")


# ---------------------------------------------------------------- main

def load_config(base: Path) -> dict:
    cfg = dict(DEFAULTS)
    path = base / "config.json"
    if path.exists():
        cfg.update(json.loads(path.read_text(encoding="utf-8")))
    return cfg


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="visa hämtningarna, ändra inget")
    p.add_argument("--ics", metavar="FIL", help="skriv en .ics-fil")
    p.add_argument("--sync", action="store_true", help="synka till Google Kalender")
    p.add_argument("--from-json", metavar="FIL", help="(test) läs tjänstens svar från fil")
    args = p.parse_args()
    if not (args.dry_run or args.ics or args.sync):
        p.error("ange --dry-run, --ics eller --sync")

    base = Path(__file__).resolve().parent
    cfg = load_config(base)
    today = date.today()

    if args.from_json:
        services = json.loads(Path(args.from_json).read_text(encoding="utf-8"))["RhServices"]
        building = "(från fil)"
    else:
        building, services = fetch_schedule(cfg["address"])

    events = build_events(services, cfg, today)
    if args.dry_run:
        print(f"Fastighet: {building}")
        for e in events:
            print(f"  {e['date']} {cfg['start_time']}-{cfg['end_time']}  {e['summary']}")
    if args.ics:
        write_ics(events, cfg, Path(args.ics))
        print(f"Skrev {len(events)} hämtningar till {args.ics}")
    if args.sync:
        sync_google(events, cfg, base, today)


if __name__ == "__main__":
    try:
        main()
    except urllib.error.URLError as err:
        sys.exit(f"Kunde inte nå Nacka vatten och avfalls tjänst: {err}")
