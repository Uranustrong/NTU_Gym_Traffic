#!/usr/bin/env python3
"""Watch the public feed and tell the owner, through Miyu, when it goes wrong.

Runs every 10 minutes from a systemd user timer (deploy/gym-watch.timer) on the
box that also runs miyu-chat. It needs no credentials: it reads the same
public.gym_live() the page reads, with the publishable key taken from the page.

Why values are checked and not only freshness: from 2026-12-08 to 2026-12-14
the source served 36 and 13 for almost a thousand readings in a row while every
collection run stayed green. Nothing noticed.

Each problem sends one message when it starts and one when it ends. A check
answers True (wrong), False (proved fine) or None (cannot tell, e.g. closed or
too few readings today). None keeps the previous state, so an overnight closure
never reads as a recovery.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fetch_counts import TAIPEI, is_open_time, now_taipei, opening_hour  # noqa: E402

PAGE = "https://uranustrong.github.io/NTU_Gym_Traffic/"
ACTIONS = "https://github.com/Uranustrong/NTU_Gym_Traffic/actions/workflows/collect.yml"
OUTBOX = Path.home() / "projects" / "partner" / "data" / "outbox"
STATE = Path.home() / ".local" / "state" / "gym-watch" / "state.json"

STALE_AFTER = timedelta(minutes=20)
# Both venues unchanged for an hour does not happen in normal operation. A
# single venue does sit still that long (the pool at 0 late in the evening), so
# when a closure leaves only one venue to judge, ask for three hours.
STUCK_AFTER = timedelta(hours=1)
STUCK_AFTER_ONE_VENUE = timedelta(hours=3)
API_FAILURES = 3
QUIET_UNTIL, QUIET_FROM = 8, 23   # Taipei hours; anything still wrong is sent at 08:00

# Update these when the credential is rotated.
EXPIRIES = {
    "GitHub token（Supabase 用來觸發收集）": date(2027, 3, 21),
    "Proton VPN 設定（PROTON_WG_CONF）": date(2027, 12, 8),
}
REMIND_DAYS = (14, 3)

START = {
    "api": "公開 API 連續幾次讀不到，網頁可能也看不到新資料。",
    "stale": "開館時間內超過 20 分鐘沒有新資料，收集可能停了。",
    "frozen": "人數很久沒有變動，來源可能卡住了。",
    "zero": "開館時間內人數一直是 0。可能是還沒登記的休館，也可能是計數器壞了。",
}
END = {
    "api": "公開 API 恢復了。",
    "stale": "又有新資料了。",
    "frozen": "人數又開始變動了。",
    "zero": "又有人數了。",
}


def fetch(url, data=None, headers=None):
    request = urllib.request.Request(
        url, data=data, headers={"User-Agent": "gym-watch/1.0", **(headers or {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def read_config():
    page = fetch(PAGE)
    return {"url": re.search(r"https://[a-z0-9]+\.supabase\.co", page).group(0),
            "key": re.search(r"sb_publishable_[\w-]+", page).group(0)}


def read_live(config):
    return json.loads(fetch(
        config["url"] + "/rest/v1/rpc/gym_live", b'{"p_days": 1}',
        {"apikey": config["key"], "Content-Type": "application/json"}))


def parse_time(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(TAIPEI)


def series(live):
    """{venue: [(time, count), ...]} in time order."""
    result = {}
    for venue, frame in live["panel3"].items():
        fields = {f["name"]: f["values"] for f in frame["fields"]}
        result[venue] = sorted(
            (datetime.fromtimestamp(t / 1000, TAIPEI), n)
            for t, n in zip(fields["time"], fields["value"]))
    return result


def check(live, now):
    """Judge one payload. Returns ({problem: True/False/None}, detail text)."""
    verdict = {"stale": None, "frozen": None, "zero": None}
    if not is_open_time(now):
        return verdict, ""
    opened = now.replace(hour=opening_hour(now), minute=0, second=0, microsecond=0)
    newest = parse_time(live["dataAsOf"]) if live.get("dataAsOf") else None
    # Measured from opening time, so last night's final reading is not "stale".
    if now - max(newest or opened, opened) > STALE_AFTER:
        verdict["stale"] = True
        return verdict, f"最後一筆：{newest:%m/%d %H:%M}" if newest else ""
    if newest is None or newest < opened:
        return verdict, ""
    verdict["stale"] = False

    closed = [(c["venue"], parse_time(c["from"]), parse_time(c["to"]))
              for c in live.get("windowClosures") or []]
    today = {}
    for venue, rows in series(live).items():
        if any(v == venue and a <= now < b for v, a, b in closed):
            continue
        # A closure that ended today (monthly maintenance, 17:00) is not evidence.
        rows = [(t, n) for t, n in rows if opened <= t <= now
                and not any(v == venue and a <= t < b for v, a, b in closed)]
        if rows:
            today[venue] = rows
    if not today:
        return verdict, ""

    # The feed is stuck only if every open venue is. Judge the one that moved last.
    starts, moved = [], False
    for rows in today.values():
        i = len(rows) - 1
        while i > 0 and rows[i - 1][1] == rows[-1][1]:
            i -= 1
        starts.append(rows[i][0])
        moved = moved or i > 0
    since = max(starts)
    last = max(rows[-1][0] for rows in today.values())
    limit = STUCK_AFTER if len(today) > 1 else STUCK_AFTER_ONE_VENUE
    empty = all(rows[-1][1] == 0 for rows in today.values())
    detail = f"{since:%H:%M} 起：" + "、".join(f"{v} {r[-1][1]}" for v, r in today.items())
    if last - since >= limit:
        verdict["zero"], verdict["frozen"] = empty, not empty
        return verdict, detail
    if moved:
        verdict["frozen"] = False
    if any(n for rows in today.values() for _, n in rows[-3:]):
        verdict["zero"] = False
    return verdict, detail


def miyu_running():
    try:
        result = subprocess.run(["systemctl", "--user", "is-active", "miyu-chat"],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "active"


def send(text):
    """Queue a message in Miyu's outbox. False means nobody will deliver it."""
    if not OUTBOX.parent.is_dir() or not miyu_running():
        return False
    OUTBOX.mkdir(mode=0o700, exist_ok=True)
    name = f"gym-{time.time_ns()}"
    tmp = OUTBOX / f"{name}.tmp"   # chat.py only picks up *.json
    tmp.write_text(json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.rename(OUTBOX / f"{name}.json")
    return True


def update(state, verdict, detail, now, deliver):
    """Send what changed. State only moves once a message was accepted, so
    anything held by quiet hours or a stopped Miyu is retried next run."""
    if not QUIET_UNTIL <= now.hour < QUIET_FROM:
        return
    active = state.setdefault("active", {})
    for problem, wrong in verdict.items():
        if wrong and problem not in active:
            link = ACTIONS if problem == "stale" else PAGE
            lines = ["健身房人數紀錄：" + START[problem], detail, link]
            if deliver("\n".join(line for line in lines if line)):
                active[problem] = now.isoformat()
        elif wrong is False and problem in active:
            begun = datetime.fromisoformat(active[problem])
            if deliver(f"健身房人數紀錄：{END[problem]}（{begun:%m/%d %H:%M} 通知的問題）"):
                del active[problem]
    reminded = state.setdefault("reminded", [])
    for name, expires in EXPIRIES.items():
        left = (expires - now.date()).days
        due = [d for d in REMIND_DAYS if left <= d]
        key = f"{name} {expires} {min(due)}" if due else None
        if key and key not in reminded:
            when = f"{left} 天後（{expires}）到期" if left >= 0 else f"已在 {expires} 到期"
            if deliver(f"健身房人數紀錄：{name}{when}，記得更新。"):
                reminded.append(key)


def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="print messages; send nothing and save nothing")
    parser.add_argument("--test-message", action="store_true",
                        help="send one test message through Miyu and exit")
    args = parser.parse_args()
    if args.test_message:
        ok = send("健身房人數紀錄：測試通知。之後資料中斷或數字卡住，會傳到這裡。")
        print("queued" if ok else "miyu-chat is not running")
        return 0 if ok else 1

    state, now = load_state(STATE), now_taipei()
    try:
        state["config"] = state.get("config") or read_config()
        live = read_live(state["config"])
        state["failures"] = 0
        verdict, detail = check(live, now)
        verdict["api"] = False
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as error:
        print(f"read failed: {type(error).__name__}: {error}")
        state["failures"] = state.get("failures", 0) + 1
        state.pop("config", None)   # the key may have been rotated
        verdict, detail = {"api": True if state["failures"] >= API_FAILURES else None}, ""
    print(json.dumps(verdict), detail)

    def deliver(text):
        if args.dry_run:
            print("would send:", text)
            return True
        ok = send(text)
        print("sent" if ok else "miyu-chat is not running, will retry")
        return ok

    update(state, verdict, detail, now, deliver)
    if not args.dry_run:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
