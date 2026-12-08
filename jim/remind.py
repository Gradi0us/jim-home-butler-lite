"""Bộ hẹn giờ: quét data/reminders.json mỗi 20 s, lời nhắc đến giờ -> đẩy vào hàng sự kiện.

Trang web hỏi /events để hiện + đọc to. Lời nhắc lặp (daily/weekly) được dời sang lần sau,
lời nhắc một lần được đánh dấu done.
"""
import json
import threading
import time
from datetime import datetime, timedelta

from jim import tools

_events = []          # [{"id", "t", "text", "for"}]
_lock = threading.Lock()


def _due(r, now):
    try:
        at = datetime.strptime(f'{r["date"]} {r["time"]}', "%Y-%m-%d %H:%M")
    except (KeyError, ValueError):
        return False
    return not r.get("done") and at <= now


def check(now=None):
    now = now or datetime.now()
    items = tools._load_rem()
    fired = []
    for r in items:
        if not _due(r, now):
            continue
        fired.append(r)
        step = {"daily": 1, "weekly": 7}.get(r.get("repeat"))
        if step:
            d = datetime.strptime(r["date"], "%Y-%m-%d")
            while datetime.strptime(f'{d:%Y-%m-%d} {r["time"]}', "%Y-%m-%d %H:%M") <= now:
                d += timedelta(days=step)
            r["date"] = d.strftime("%Y-%m-%d")
        else:
            r["done"] = True
    if fired:
        tools.REMINDERS.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        with _lock:
            for r in fired:
                _events.append({"id": f'{r["id"]}-{int(time.time())}', "t": time.time(), "text": r["text"],
                                "time": r["time"], "for": r.get("for", "")})
            del _events[:-50]
    return fired


def events(since=0):
    with _lock:
        return [e for e in _events if e["t"] > since]


def start(every_s=20):
    def loop():
        while True:
            try:
                check()
            except Exception as e:  # không để luồng chết vì 1 bản ghi hỏng
                print("remind:", e, flush=True)
            time.sleep(every_s)
    threading.Thread(target=loop, daemon=True).start()
