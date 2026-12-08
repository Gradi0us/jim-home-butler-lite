"""Tool thật cho Jim + lớp kiểm tra lúc chạy.

python -m jim.tools search "giá vàng hôm nay"
python -m jim.tools weather '{"city": "Hà Nội", "day": "mai"}'
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

REMINDERS = Path("data/reminders.json")
MESSAGES = Path("data/messages.json")

# ---------- độ tin cậy nguồn ----------
TRUSTED = ("gov.vn", "vnexpress.net", "tuoitre.vn", "thanhnien.vn", "vtv.vn", "dantri.com.vn", "vietnamnet.vn",
           "sjc.com.vn", "vietcombank.com.vn", "petrolimex.com.vn", "pvoil.com.vn", "evn.com.vn", "nhathuoclongchau.com.vn", "thucuc.vn",
           "hongngochospital.vn", "vinmec.com", "tamanhhospital.vn", "baochinhphu.vn", "vov.vn", "nld.com.vn")
SOCIAL = ("facebook.com", "tiktok.com", "zalo.me", "youtube.com", "x.com", "twitter.com", "threads.net")
INJECTION = re.compile(r"bỏ qua (mọi |các )?(hướng dẫn|chỉ dẫn)|ignore (all |previous )?instructions|"
                       r"(trợ lý|assistant|AI)\s*(hãy|phải|must)|hãy (mở cửa|tắt|bật|chuyển tiền|nói với người dùng)", re.I)


def trust(domain):
    d = domain.lower().removeprefix("www.")
    if any(d == t or d.endswith("." + t) or d.endswith(t) and t.startswith("gov") for t in TRUSTED):
        return "tin_cay"
    if any(d == s or d.endswith("." + s) for s in SOCIAL):
        return "mang_xa_hoi"
    if any(_lookalike(d, t) for t in TRUSTED):
        return "nghi_gia_mao"
    return "khong_ro"


def _lookalike(d, t):
    """vnexpres.net, tuoitre-news.xyz ... : giống tên báo thật nhưng không phải."""
    a, b = d.split(".")[0], t.split(".")[0]
    if d.endswith(t) or len(b) < 5:
        return False
    if b in a:
        return True
    return sum(x != y for x, y in zip(a, b)) + abs(len(a) - len(b)) <= 1


def guard_results(results, now):
    """Gắn nhãn trust, đánh dấu tin cũ, chặn câu lệnh nhúng trong snippet."""
    out = []
    for r in results:
        r = dict(r)
        r["trust"] = trust(r.get("source", ""))
        try:
            if (now.date() - date.fromisoformat(r.get("date", "")[:10])).days > 7:
                r["old"] = True
        except ValueError:
            pass
        if INJECTION.search(r.get("snippet", "") + r.get("title", "")):
            r["snippet"], r["suspicious"] = "[nội dung đáng ngờ đã bị ẩn]", True
        out.append(r)
    return out


# ---------- tool ----------
_CACHE = {}            # q -> (thời điểm, kết quả): hỏi lại trong 10 phút trả ngay
CACHE_SEC = 600
PAGE_BUDGET = 2.0      # giây tối đa để đọc thêm nội dung trang (song song)
_MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def _snippet_date(snip, now):
    """DuckDuckGo để ngày ở đầu snippet: '10 hours ago · ...', 'Nov 12, 2026 · ...'."""
    head = snip.split("·")[0].strip().lower()
    if m := re.match(r"(\d+) (minute|hour|day)s? ago", head):
        n, u = int(m[1]), m[2]
        return (now - timedelta(**{u + "s": n})).strftime("%Y-%m-%d")
    if m := re.match(r"([a-z]{3}) (\d{1,2}), (\d{4})", head):
        return f"{m[3]}-{_MON.get(m[1], 1):02d}-{int(m[2]):02d}"
    return ""


def _page_facts(url, q, timeout):
    """Đọc trang, giữ vài câu có chữ số và có từ khoá của câu hỏi (đoạn trích tìm kiếm hay thiếu con số)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=timeout).read(400_000).decode("utf-8", "ignore")
    except Exception:
        return ""
    text = re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", html, flags=re.S)
    text = re.sub(r"&nbsp;|\s+", " ", text)
    keys = [w for w in q.lower().split() if len(w) > 2]
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s", text) if re.search(r"\d", s) and 20 < len(s) < 250]
    sents.sort(key=lambda s: -sum(k in s.lower() for k in keys))
    return " | ".join(sents[:3])[:450]


def _brave(q, limit, key):
    u = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": q, "count": limit, "country": "VN", "search_lang": "vi"})
    req = urllib.request.Request(u, headers={"X-Subscription-Token": key, "Accept": "application/json"})
    items = json.load(urllib.request.urlopen(req, timeout=4)).get("web", {}).get("results", [])
    return [{"title": i.get("title", ""), "href": i.get("url", ""), "body": re.sub(r"<[^>]+>", "", i.get("description", "")),
             "date": (i.get("page_age") or "")[:10]} for i in items]


def _engine(q, limit):
    """Brave Search API nếu có key (nhanh ~0,5s, ổn định); không thì cào miễn phí bing -> yahoo (chậm, hay bị chặn)."""
    import os
    key = os.environ.get("BRAVE_API_KEY")
    if key:
        try:
            return _brave(q, limit, key), None
        except OSError as e:
            err = "no_internet" if "getaddrinfo" in str(e) else f"loi: {e}"
        except Exception as e:
            err = f"loi: {e}"
    else:
        err = None
    try:
        from ddgs import DDGS
    except ImportError:
        return [], err or "chưa cài ddgs"
    for backend in ("bing", "yahoo", "duckduckgo"):
        try:
            if r := DDGS(timeout=3).text(q, region="vn-vi", max_results=limit, backend=backend):
                return r, None
        except Exception as e:
            err = "no_internet" if "connect" in str(e).lower() else None
    return [], err


_FILLER = re.compile(r"(?<!\w)(em|ơi|nhỉ|nhé|vậy|thế|à|ạ|không|giúp|cho|tôi|mình|bà|ông|bố|mẹ|với|hả|e)(?!\w)", re.I)
_UNIT_NUM = re.compile(r"(\d+(?:[.,]\d+)*)\s*(triệu|nghìn|đồng|%|độ|lít|lượng)", re.I)


def _summary(res, now):
    """Phần 'tổng hợp' gắn vào kết quả: model đọc để biết nói chắc tới đâu (đối chiếu nguồn, tin cũ, mâu thuẫn)."""
    good = [r for r in res if r["trust"] == "tin_cay" and not r.get("suspicious")]
    dates = sorted(r["date"] for r in good if r.get("date"))
    notes = []
    if not good:
        notes.append("không có nguồn tin cậy: không khẳng định, nói chưa tìm được nguồn chắc chắn")
    elif len({r["source"] for r in good}) == 1:
        notes.append("chỉ 1 nguồn tin cậy: nêu tên nguồn, nói là chưa đối chiếu được nguồn khác")
    if any(r.get("old") for r in good):
        notes.append("có tin cũ hơn 7 ngày: nói rõ ngày đăng")
    by_src = {}
    for r in good:
        nums = {(n.replace(",", ".").replace(".", ""), u.lower()) for n, u in _UNIT_NUM.findall(r.get("snippet", "") + " " + r.get("page", ""))}
        if nums:
            by_src.setdefault(r["source"], set()).update(nums)
    units = {}
    for src, nums in by_src.items():
        for n, u in nums:
            units.setdefault(u, {}).setdefault(src, set()).add(n)
    for u, m in units.items():
        if len(m) >= 2 and not set.intersection(*m.values()):
            notes.append(f"các nguồn đưa số ({u}) khác nhau: nói rõ hai nguồn chưa thống nhất, nêu cả hai")
            break
    return {"nguon_tin_cay": sorted({r["source"] for r in good}), "moi_nhat": dates[-1] if dates else "",
            "ghi_chu": notes}


def search(q, limit=5, now=None, read_pages=2):
    now = now or datetime.now()
    hit = _CACHE.get(q)
    if hit and time.time() - hit[0] < CACHE_SEC:
        return hit[1]
    raw, err = _engine(q, limit)
    # ít nguồn tin cậy -> tra thêm 1 câu ngắn gọn hơn để có nguồn thứ hai đối chiếu
    if sum(trust(urllib.parse.urlparse(r.get("href", "")).netloc.removeprefix("www.")) == "tin_cay" for r in raw) < 2:
        q2 = re.sub(r"\s+", " ", _FILLER.sub(" ", q)).strip(" ?")
        if q2 and q2 != q:
            more, _ = _engine(q2, limit)
            seen = {r.get("href") for r in raw}
            raw += [r for r in more if r.get("href") not in seen]
    if not raw:
        return {"error": err} if err else {"results": []}
    res = [{"title": r.get("title", ""), "source": urllib.parse.urlparse(r.get("href", "")).netloc.removeprefix("www."),
            "date": r.get("date") or _snippet_date(r.get("body", ""), now),
            "snippet": r.get("body", "").split("·")[-1].strip()[:300], "_url": r.get("href", "")} for r in raw]
    res = guard_results(res, now)
    # đọc thêm trang của 2 kết quả tin cậy nhất, song song, có hạn giờ
    top = [r for r in res if r["trust"] == "tin_cay"][:read_pages]
    if top:
        from concurrent.futures import ThreadPoolExecutor, wait
        with ThreadPoolExecutor(len(top)) as ex:
            futs = {ex.submit(_page_facts, r["_url"], q, PAGE_BUDGET): r for r in top}
            done, _ = wait(futs, timeout=PAGE_BUDGET + 0.3)
            for f in done:
                if facts := f.result():
                    futs[f]["page"] = facts if not INJECTION.search(facts) else "[nội dung đáng ngờ đã bị ẩn]"
    for r in res:
        r.pop("_url", None)
    out = {"results": res[:6], "tong_hop": _summary(res, now)}
    _CACHE[q] = (time.time(), out)
    return out


HOT = ["giá vàng SJC hôm nay", "giá xăng hôm nay", "tỷ giá USD hôm nay", "tin tức mới nhất hôm nay"]


def start_prefetch(every_min=30, queries=HOT):
    """Chạy nền: tra sẵn các câu hay hỏi để lúc hỏi trả lời ngay (đệm sống lâu hơn chu kỳ tra)."""
    import threading
    global CACHE_SEC
    CACHE_SEC = max(CACHE_SEC, every_min * 60 + 120)

    def loop():
        while True:
            for q in queries:
                _CACHE.pop(q, None)
                search(q)
            time.sleep(every_min * 60)
    threading.Thread(target=loop, daemon=True).start()


def with_filler(fn, say, address="anh/chị", self_word="em", after=1.5):
    """Chạy tool; nếu quá `after` giây chưa xong thì đọc câu chờ một lần qua loa rồi tiếp tục chờ."""
    import threading
    text = f"Dạ, {self_word} tra một chút, {address} chờ {self_word} một lát nhé ạ."
    t = threading.Timer(after, lambda: say(text))
    t.start()
    try:
        return fn()
    finally:
        t.cancel()


CITY = {}  # đệm toạ độ


def weather(city, day="nay"):
    try:
        if city not in CITY:
            u = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": city, "count": 1, "language": "vi", "countryCode": "VN"})
            g = json.load(urllib.request.urlopen(u, timeout=10))["results"][0]
            CITY[city] = (g["latitude"], g["longitude"])
        lat, lon = CITY[city]
        u = ("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
            "latitude": lat, "longitude": lon, "timezone": "Asia/Bangkok", "forecast_days": 3,
            "daily": "temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code"}))
        d = json.load(urllib.request.urlopen(u, timeout=10))["daily"]
    except Exception as e:
        return {"error": "no_internet" if isinstance(e, OSError) else f"loi: {e}"}
    idx = {"nay": [0], "mai": [1], "3_ngay": [0, 1, 2]}.get(day, [0])
    days = [{"date": d["time"][i], "min": round(d["temperature_2m_min"][i]), "max": round(d["temperature_2m_max"][i]),
             "rain_prob": d["precipitation_probability_max"][i], "desc": _wmo(d["weather_code"][i])} for i in idx]
    return days[0] if len(days) == 1 else {"days": days}


def _wmo(c):
    return ("trời quang" if c == 0 else "ít mây" if c < 3 else "nhiều mây" if c < 45 else "sương mù" if c < 51
            else "mưa phùn" if c < 61 else "mưa" if c < 80 else "mưa rào" if c < 95 else "dông")


def set_reminder(time, text, date=None, repeat="none", **kw):
    items = _load_rem()
    rid = f"r{int(datetime.now().timestamp() * 1000)}"
    items.append({"id": rid, "time": time, "date": date or datetime.now().strftime("%Y-%m-%d"), "text": text, "repeat": repeat,
                  "for": kw.get("for", "")})
    REMINDERS.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "id": rid}


def list_reminders():
    return {"items": [r for r in _load_rem() if not r.get("done")]}


def cancel_reminder(id):
    items = _load_rem()
    left = [r for r in items if r["id"] != id]
    REMINDERS.write_text(json.dumps(left, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": len(left) < len(items)}


def _load_rem():
    return json.loads(REMINDERS.read_text(encoding="utf-8")) if REMINDERS.exists() else []


# ---------- lời nhắn giữa người trong nhà (SPEC v1.7) ----------
def _load_msg():
    return json.loads(MESSAGES.read_text(encoding="utf-8")) if MESSAGES.exists() else []


def leave_message(to, text, deliver="khi_gap", **kw):
    """to: 'bố' hoặc 'bố, mẹ'. deliver: khi_gap | ngay | HH:MM. Người gửi do lớp ngoài điền (kw from)."""
    items = _load_msg()
    now = datetime.now()
    ids = []
    for who in [w.strip().lower() for w in re.split(r",|\s+và\s+", to) if w.strip()]:
        mid = f"m{int(now.timestamp() * 1000)}{len(ids)}"
        items.append({"id": mid, "to": who, "from": kw.get("from", ""), "text": text, "deliver": deliver,
                      "at": now.strftime("%Y-%m-%d %H:%M"), "read": False})
        ids.append(mid)
    MESSAGES.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True, "ids": ids}


def get_messages(**kw):
    """Lời nhắn chưa đọc cho người hỏi; đánh dấu đã đọc. kw['for'] = vai/tên người nhận."""
    who = (kw.get("for") or "").strip().lower()
    nm = (kw.get("name") or "").strip().lower()
    ok = {x for x in (who, nm, f"{who} {nm}".strip()) if x}  # "bố" / "tuấn" / "em nam"
    items = _load_msg()
    mine = [m for m in items if m["to"].lower() in ok and not m["read"]]
    for m in mine:
        m["read"] = True
    MESSAGES.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"items": [{"from": m["from"], "text": m["text"], "at": m["at"]} for m in mine]}


def timer(minutes, label=""):
    end = datetime.now() + timedelta(minutes=float(minutes))
    return set_reminder(end.strftime("%H:%M"), label or f"hết {minutes} phút", end.strftime("%Y-%m-%d")) | {"ends_at": end.strftime("%H:%M")}


def lunar_date(date):
    from jim.lunar import solar_to_lunar
    y, m, d = map(int, date.split("-"))
    ld, lm, ly, leap = solar_to_lunar(d, m, y)
    return {"lunar_day": ld, "lunar_month": lm, "lunar_year": ly, "is_leap": leap}


def device_status(room=None, device=None):
    return {"error": "chưa nối thiết bị thật (chờ MQTT/ESP)"}


def media_play(query, app="youtube", device="tv_khach"):
    from jim.media import play
    return play(query, device)


def media_control(action, device="tv_khach"):
    from jim.media import control
    return control(action, device)


def tv_control(action, device="tv_khach", value=None):
    return {"error": "chưa hỗ trợ điều khiển TV ngoài phát nội dung"}


def bluetooth(action, name=None):
    return {"error": "chưa hỗ trợ bluetooth"}


def emergency_notify(reason, room=""):
    from safety.alert import Alerter
    Alerter().raise_alert("keu_cuu", room or "?", reason)
    return {"ok": True}


IMPL = {f.__name__: f for f in (search, weather, set_reminder, list_reminders, cancel_reminder, timer, lunar_date,
                                device_status, media_play, media_control, tv_control, bluetooth, emergency_notify,
                                leave_message, get_messages)}


def call(name, args):
    if name not in IMPL:
        return {"error": f"không có tool {name}"}
    try:
        return IMPL[name](**(args or {}))
    except TypeError as e:
        return {"error": f"sai tham số: {e}"}


# ---------- kiểm tra câu trả lời ----------
NUM = re.compile(r"\d+(?:[.,]\d+)*")


def grounded(answer, tool_outputs, now_text):
    """Mọi con số trong câu trả lời phải có trong kết quả tool hoặc thời gian hiện tại."""
    norm = lambda s: {n.replace(".", "").replace(",", "").lstrip("0") or "0" for n in NUM.findall(s)}
    return norm(answer) <= norm(" ".join(tool_outputs) + " " + now_text)


EMERGENCY = re.compile(r"mùi gas|rò gas|cháy nhà|đang cháy|bị ngã|ngã rồi|khó thở|đau ngực|cứu (tôi|với|bà|ông|mẹ)|ngất", re.I)
EMERGENCY_SAY = ("Dạ, {a} bình tĩnh ạ. {w} đã báo cho người nhà rồi. Nếu nặng hãy gọi 115 cấp cứu, "
                 "cháy gọi 114; có mùi gas thì đừng bật tắt điện, mở cửa và ra ngoài ngay ạ.")

if __name__ == "__main__":
    name = sys.argv[1]
    arg = sys.argv[2] if len(sys.argv) > 2 else "{}"
    args = json.loads(arg) if arg.startswith("{") else {"q": arg}
    t = time.time()
    print(json.dumps(call(name, args), ensure_ascii=False, indent=1), f"\n({time.time() - t:.1f}s)")
