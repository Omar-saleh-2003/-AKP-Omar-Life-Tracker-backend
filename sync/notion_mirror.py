#!/usr/bin/env python3
"""Mirror the AKP Omar Life Tracker into the Notion database "عمر — التراكر".

Read-only on the tracker side: it calls the Apps Script endpoint's getAppData
function over HTTPS and never writes to the sheet, the script, or Drive.

One row per day, keyed by the date:
  * a day that is not in Notion yet gets a new row,
  * a day that is already there gets its values refreshed in place.
So running it every five minutes never duplicates a day, and the mirror keeps
following the tracker as the day goes on.

Usage:
    NOTION_TOKEN=... NOTION_DATABASE_ID=... python notion_mirror.py
    python notion_mirror.py --dry-run          # print what it would write

Environment:
    NOTION_TOKEN         Notion integration token (required unless --dry-run)
    NOTION_DATABASE_ID   id of the "عمر — التراكر" database (required unless --dry-run)
    TRACKER_ENDPOINT     override the tracker endpoint below
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

# The tracker's Google Apps Script web app. It is public (no auth) and the same
# URL is hardcoded in the published page. Change it here if the deployment moves.
DEFAULT_ENDPOINT = (
    "https://script.google.com/macros/s/"
    "AKfycbwKncTwu7ZDjMXHw1tqK_sywCuQ3cof3tdqwz1i-c427jckOruDNj6G1_6Ni3lXofN4/exec"
)

NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"

PRAYERS = ["Fajr", "Dhuhr", "Asr", "Maghrib", "Isha"]
PRAYER_STATUSES_COUNTED = ("On Time", "Late")  # same rule the app uses
try:  # Cairo local time, so journal entries land on the same day the app shows
    from zoneinfo import ZoneInfo

    DAY_TZ = ZoneInfo("Africa/Cairo")
except Exception:  # no tz database (rare): fall back to Egypt summer time
    DAY_TZ = timezone(timedelta(hours=3))

# Notion property names, exactly as they are in the database.
P_TITLE = "اليوم"
P_DATE = "التاريخ"
P_PRAYERS = "الصلوات من 5"
P_HABITS = "العادات المنجزة"
P_MOOD = "الحالة المزاجية"
P_PROUD = "فخور بـ"
P_SCORE = "نتيجة اليوم"


# --------------------------------------------------------------------------- #
# Tracker
# --------------------------------------------------------------------------- #
def fetch_state(endpoint: str) -> dict:
    """Call getAppData and return the state object the app itself uses."""
    body = json.dumps({"fn": "getAppData", "args": []}).encode("utf-8")
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "text/plain;charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload.get("success"):
        raise RuntimeError(f"tracker returned an error: {payload.get('error') or payload}")
    return payload["result"]["data"]


def journal_mood(journal: list[dict], iso_date: str) -> str | None:
    """Mood of the last journal entry written on that local day, if any."""
    latest = None
    for entry in journal:
        created = entry.get("createdAt")
        if not created or not entry.get("mood"):
            continue
        try:
            stamp = datetime.strptime(created[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if stamp.astimezone(DAY_TZ).date().isoformat() != iso_date:
            continue
        if latest is None or created > latest[0]:
            latest = (created, entry["mood"])
    return latest[1] if latest else None


def build_rows(data: dict) -> list[dict]:
    """One row per day, using the app's own scoring rules."""
    habits = [h for h in data.get("habits", []) if h.get("active")]
    total_habits = max(1, len(habits))
    tracking = data.get("tracking", {})
    prayers = data.get("prayers", {})
    reviews = data.get("reviews", {})
    journal = data.get("journal", [])

    journal_days = set()
    for entry in journal:
        created = entry.get("createdAt")
        if not created:
            continue
        try:
            stamp = datetime.strptime(created[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        journal_days.add(stamp.astimezone(DAY_TZ).date().isoformat())

    rows = []
    for iso_date in sorted(set(tracking) | set(prayers) | journal_days):
        day_tracking = tracking.get(iso_date, {})
        day_prayers = prayers.get(iso_date, {})

        prayers_seen = any(day_prayers.get(name) in PRAYER_STATUSES_COUNTED + ("Missed",) for name in PRAYERS)
        prayers_done = sum(1 for name in PRAYERS if day_prayers.get(name) in PRAYER_STATUSES_COUNTED)

        habits_seen = any(isinstance(day_tracking.get(h["id"], {}).get("completed"), bool) for h in habits)
        habits_done = sum(1 for h in habits if day_tracking.get(h["id"], {}).get("completed") is True)

        rates = []
        if prayers_seen:
            rates.append(prayers_done * 20)
        if habits_seen:
            rates.append(100 * habits_done / total_habits)
        score = round(sum(rates) / len(rates)) if rates else None

        rows.append(
            {
                "date": iso_date,
                "prayers": prayers_done if prayers_seen else None,
                "habits": habits_done if habits_seen else None,
                "mood": journal_mood(journal, iso_date),
                "proud": (reviews.get(iso_date) or {}).get("proud") or "",
                "score": score,
            }
        )
    return rows


# --------------------------------------------------------------------------- #
# Notion
# --------------------------------------------------------------------------- #
def notion_request(token: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        f"{NOTION_API}{path}",
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise RuntimeError(f"Notion {method} {path} failed: HTTP {error.code} {detail}") from error


def existing_rows(token: str, database_id: str) -> dict[str, str]:
    """date -> Notion page id, for every row already in the mirror."""
    found: dict[str, str] = {}
    cursor = None
    while True:
        body: dict = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        result = notion_request(token, "POST", f"/databases/{database_id}/query", body)
        for page in result.get("results", []):
            properties = page.get("properties", {})
            date = (properties.get(P_DATE, {}).get("date") or {}).get("start")
            if not date:
                title = properties.get(P_TITLE, {}).get("title") or []
                date = "".join(part.get("plain_text", "") for part in title)
            if date:
                found[date[:10]] = page["id"]
        if not result.get("has_more"):
            return found
        cursor = result.get("next_cursor")


def to_properties(row: dict) -> dict:
    properties: dict = {
        P_TITLE: {"title": [{"type": "text", "text": {"content": row["date"]}}]},
        P_DATE: {"date": {"start": row["date"]}},
        P_PROUD: {
            "rich_text": (
                [{"type": "text", "text": {"content": row["proud"]}}] if row["proud"] else []
            )
        },
        # null clears a value that a previous run wrote, so the row always matches the tracker
        P_PRAYERS: {"number": row["prayers"]},
        P_HABITS: {"number": row["habits"]},
        P_SCORE: {"number": row["score"]},
        P_MOOD: {"select": {"name": row["mood"]} if row["mood"] else None},
    }
    return properties


def sync(rows: list[dict], token: str, database_id: str) -> tuple[int, int]:
    known = existing_rows(token, database_id)
    created = updated = 0
    for row in rows:
        page_id = known.get(row["date"])
        properties = to_properties(row)
        if page_id:
            notion_request(token, "PATCH", f"/pages/{page_id}", {"properties": properties})
            updated += 1
        else:
            notion_request(
                token,
                "POST",
                "/pages",
                {"parent": {"database_id": database_id}, "properties": properties},
            )
            created += 1
    return created, updated


# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(description="Mirror the life tracker into Notion.")
    parser.add_argument("--dry-run", action="store_true", help="print the rows and exit")
    args = parser.parse_args()

    endpoint = os.environ.get("TRACKER_ENDPOINT") or DEFAULT_ENDPOINT
    rows = build_rows(fetch_state(endpoint))

    if args.dry_run:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0

    token = os.environ.get("NOTION_TOKEN")
    database_id = os.environ.get("NOTION_DATABASE_ID")
    if not token or not database_id:
        print("NOTION_TOKEN and NOTION_DATABASE_ID must be set", file=sys.stderr)
        return 2

    created, updated = sync(rows, token, database_id)
    print(f"days: {len(rows)}  created: {created}  updated: {updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
