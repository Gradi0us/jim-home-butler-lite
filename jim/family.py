"""Bảng setup thành viên + khách (data/members.json, ảnh ở data/members/<id>/). Không commit (gitignore)."""
import base64
import json
import re
import time
import unicodedata
from pathlib import Path

FILE = Path("data/members.json")
PHOTOS = Path("data/members")
ROLES = ["ông", "bà", "bố", "mẹ", "anh", "chị", "em", "cô", "dì", "chú", "bác", "cậu", "mợ", "thím", "cháu", "con"]


def load():
    if FILE.exists():
        return json.loads(FILE.read_text(encoding="utf-8"))
    return {"home_city": "", "members": [], "guests": []}


def save(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _slug(s):
    s = unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode().replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "nguoi"


def upsert(kind, name, role="", pid=None, note=""):
    """kind: members | guests. Trả về bản ghi."""
    d = load()
    lst = d[kind]
    rec = next((x for x in lst if x["id"] == pid), None) if pid else None
    if rec is None:
        rec = {"id": f"{_slug(name)}-{int(time.time()) % 100000}", "photos": []}
        lst.append(rec)
    rec.update({"name": name.strip(), "role": role.strip().lower(), "note": note.strip()})
    save(d)
    return rec


def remove(kind, pid):
    d = load()
    d[kind] = [x for x in d[kind] if x["id"] != pid]
    save(d)


def add_photo(kind, pid, data_url):
    d = load()
    rec = next(x for x in d[kind] if x["id"] == pid)
    raw = base64.b64decode(data_url.split(",", 1)[-1])
    folder = PHOTOS / pid
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{int(time.time() * 1000)}.jpg"
    f.write_bytes(raw)
    rec["photos"].append(f.name)
    save(d)
    return f.name


def get(pid):
    d = load()
    return next((x for x in d["members"] + d["guests"] if x["id"] == pid), None)


def find_by_role(word):
    """'bố' -> bản ghi thành viên có role/tên khớp (dùng cho lời nhắn, nhắc người khác)."""
    w = (word or "").strip().lower()
    for m in load()["members"]:
        if w and (m["role"] == w or m["name"].lower() == w):
            return m
    return None
