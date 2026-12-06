#!/usr/bin/env python3
"""Update the WakaTime section of README.md from the WakaTime API.

Aggregates the last 30 days (Asia/Tokyo, ending yesterday): total time,
operating systems, top editors, and AI vs human line changes.
Project names are never read, so they can never leak into the profile.

The API credential comes from the WAKATIME_API_KEY environment variable
(a GitHub Actions secret in the scheduled workflow). For local testing,
--input <file> reads a saved summaries response instead of fetching.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

START = "<!-- WAKATIME-START -->"
END = "<!-- WAKATIME-END -->"
README = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "README.md")


def fetch_summaries(api_key, start, end):
    url = (
        "https://api.wakatime.com/api/v1/users/current/summaries"
        f"?start={start}&end={end}&api_key={api_key}"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "profile-wakatime/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SystemExit(
                f"WakaTime API returned {exc.code}. The WAKATIME_API_KEY secret "
                "must be a personal OAuth token from https://wakatime.com/oauth "
                "(the classic API key is write-only and cannot read summaries)."
            )
        raise


def unwrap_days(payload):
    obj = payload
    if isinstance(obj, dict) and "status" in obj and "data" in obj:
        obj = obj["data"]
    days = obj.get("data") if isinstance(obj, dict) else None
    if not isinstance(days, list) or not days:
        raise ValueError("summaries payload has no day entries")
    return days


def aggregate(days, key, top=None):
    totals = {}
    for day in days:
        for item in day.get(key) or []:
            totals[item["name"]] = totals.get(item["name"], 0) + item.get("total_seconds", 0)
    rows = sorted(totals.items(), key=lambda kv: -kv[1])
    return rows[:top] if top else rows


def model_lines(days):
    totals = {}
    for day in days:
        changes = day.get("grand_total", {}).get("ai_model_line_changes") or {}
        for name, value in changes.items():
            if isinstance(value, dict):
                n = value.get("additions", 0)
            else:
                n = value
            totals[name] = totals.get(name, 0) + n
    return sorted(totals.items(), key=lambda kv: -kv[1])


def hours(seconds):
    return int(seconds / 3600 + 0.5)


def build_block(days):
    total_s = sum(d["grand_total"]["total_seconds"] for d in days)
    if total_s <= 0:
        raise ValueError("no WakaTime activity in the window; leaving README unchanged")
    os_rows = aggregate(days, "operating_systems")
    os_text = " / ".join(f"{name} {hours(s)}h" for name, s in os_rows)
    editors = aggregate(days, "editors", top=3)
    apps_text = ", ".join(f"{name} {hours(s)}h" for name, s in editors)
    ai_lines = sum(d["grand_total"].get("ai_additions", 0) for d in days)
    human_lines = sum(d["grand_total"].get("human_additions", 0) for d in days)
    models = [(n, v) for n, v in model_lines(days) if v > 0][:3]
    models_text = ", ".join(f"{n} {v:,}" for n, v in models)
    lines = [
        "WakaTime - last 30 days (measured)",
        "----------------------------------",
        f"Total: {hours(total_s)} hrs ({os_text})",
        f"Apps: {apps_text}",
    ]
    categories = dict(aggregate(days, "categories"))
    ai_coding_s = categories.get("AI Coding", 0)
    if ai_coding_s > 0:
        lines.append(f"AI Coding: {hours(ai_coding_s)} hrs (category)")
    lines += [
        f"AI lines: {ai_lines:,} ({models_text})",
        f"Human lines: {human_lines:,}",
    ]
    return "```\n" + "\n".join(lines) + "\n```"


def main(argv):
    if "--input" in argv:
        with open(argv[argv.index("--input") + 1], encoding="utf-8") as fh:
            payload = json.load(fh)
    else:
        api_key = os.environ.get("WAKATIME_API_KEY", "").strip()
        if not api_key:
            print("WAKATIME_API_KEY is not set; refusing to guess.", file=sys.stderr)
            return 1
        today = datetime.now(ZoneInfo("Asia/Tokyo")).date()
        end = today - timedelta(days=1)
        start = end - timedelta(days=29)
        payload = fetch_summaries(api_key, start.isoformat(), end.isoformat())
    days = unwrap_days(payload)
    block = build_block(days)

    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    if START not in text or END not in text:
        print("WakaTime markers not found in README.md", file=sys.stderr)
        return 1
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    new_text = head + START + "\n" + block + "\n" + END + tail
    if new_text == text:
        print("No change.")
        return 0
    with open(README, "w", encoding="utf-8") as fh:
        fh.write(new_text)
    print("README.md WakaTime section updated.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
