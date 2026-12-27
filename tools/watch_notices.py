#!/usr/bin/env python3
"""Tell the owner, through Miyu, when the sports centre posts a new notice.

Runs twice a day from a systemd user timer (deploy/gym-notices.timer). The
source refuses overseas addresses, so this works only while the box's own
WireGuard tunnel (wg-quick@ntu) is up.

Notices live at /news/?K=N. The list page alone is not enough: 163, 168 and 169
were published yet missing from its first page. So a few numbers on either side
of the newest known one are read as well. An unused number answers 200 with an
empty title, and may be filled in later, which is why it is not remembered.

Only the title is forwarded. Most notices are a single image, so somebody has
to open the link anyway, and closures are still registered by hand.
"""
import argparse
import html
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_counts import fetch_html  # noqa: E402
from watch_feed import load_state, send  # noqa: E402

NEWS = "https://rent.pe.ntu.edu.tw/news/"
STATE = Path.home() / ".local" / "state" / "gym-watch" / "notices.json"
# Everything up to here was read by hand on 2026-12-27. If the state file is
# lost, later notices are announced again rather than skipped.
REVIEWED = 171
REACH = 5
FAILURES = 4   # two days of runs
CLOSURE = re.compile(r"[休閉]館|不開放|停止開放|暫停開放|停開|營業公告")


def notice_title(page):
    """The notice's title, or None for a number that is not in use."""
    found = re.search(r'<div class="Title">(.*?)</div>', page, re.S)
    if found:
        text = re.sub(r"<[^>]+>", "", found.group(1))
        return " ".join(html.unescape(text).split()) or None
    if re.search(r"<title>\s*- 國立臺灣大學", page):
        return None
    raise ValueError("unrecognised notice page")


def listed(page):
    numbers = {int(n) for n in re.findall(r'href="\?K=(\d+)" f="Subject"', page)}
    if not numbers:
        raise ValueError("no notices on the list page")
    return numbers


def find_new(seen, read, pause=lambda: None):
    """[(number, title)] of published notices that are not in `seen`."""
    newest = max(seen, default=REVIEWED)
    numbers = listed(read(NEWS)) | set(range(newest - REACH, newest + REACH + 1))
    result = []
    for number in sorted(n for n in numbers if n > REVIEWED and n not in seen):
        pause()
        title = notice_title(read(f"{NEWS}?K={number}"))
        if title:
            result.append((number, title))
    return result


def message(number, title):
    lines = [f"台大綜合體育館新公告：{title}", f"{NEWS}?K={number}"]
    if CLOSURE.search(title):
        lines.append("看起來和休館有關，記得登記到休館紀錄。")
    return "\n".join(lines)


def run(state, read, deliver, pause=lambda: None):
    """One check. State moves only for messages that were accepted."""
    seen = state.setdefault("seen", [])
    try:
        found = find_new(seen, read, pause)
    except (OSError, ValueError) as error:
        print(f"read failed: {type(error).__name__}: {error}")
        state["failures"] = state.get("failures", 0) + 1
        if state["failures"] >= FAILURES and not state.get("reported"):
            state["reported"] = deliver(
                "台大體育館公告：連續幾次讀不到公告頁，可能是這台機器的 VPN（wg-quick@ntu）"
                "斷線或到期，也可能是網站改版。")
        return
    state["failures"] = 0
    if state.get("reported") and deliver("台大體育館公告：公告頁又讀得到了。"):
        state["reported"] = False
    print(f"{len(found)} new")
    for number, title in found:
        if deliver(message(number, title)):
            seen.append(number)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true",
                        help="print messages; send nothing and save nothing")
    args = parser.parse_args()

    def deliver(text):
        if args.dry_run:
            print("would send:", text)
            return True
        ok = send(text)
        print("sent" if ok else "miyu-chat is not running, will retry")
        return ok

    state = load_state(STATE)
    run(state, fetch_html, deliver, lambda: time.sleep(1))
    if not args.dry_run:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
