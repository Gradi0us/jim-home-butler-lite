"""Trí nhớ hội thoại theo người, lưu trên máy (data/memory/<id>.json).

Giữ tối đa MAX_TURNS lượt gần nhất và bỏ lượt cũ hơn MAX_AGE_H giờ, để hỏi tiếp
("ngày mai thứ mấy" -> lát sau "mai có hẹn gì không") vẫn hiểu, kể cả mở trang ở máy khác.
"""
import json
import time
from pathlib import Path

DIR = Path("data/memory")
MAX_TURNS = 8      # 8 lượt hỏi-đáp = 16 tin nhắn
MAX_AGE_H = 12


def _file(pid):
    return DIR / f"{pid or 'khach'}.json"


def history(pid):
    f = _file(pid)
    if not f.exists():
        return []
    items = json.loads(f.read_text(encoding="utf-8"))
    cut = time.time() - MAX_AGE_H * 3600
    items = [x for x in items if x["t"] >= cut][-MAX_TURNS * 2:]
    return [{"role": x["role"], "content": x["content"]} for x in items]


def add(pid, user_text, reply):
    DIR.mkdir(parents=True, exist_ok=True)
    f = _file(pid)
    items = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    now = time.time()
    items += [{"t": now, "role": "user", "content": user_text}, {"t": now, "role": "assistant", "content": reply}]
    f.write_text(json.dumps(items[-MAX_TURNS * 4:], ensure_ascii=False, indent=0), encoding="utf-8")


def clear(pid):
    _file(pid).unlink(missing_ok=True)
