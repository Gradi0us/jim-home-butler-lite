"""Chốt ngày giờ lời nhắc bằng code, không tin model (model 0.6B hay lẫn hôm nay / mai, sáng / tối).

decide(text, args_time, now) -> ("ok", "YYYY-MM-DD", "HH:MM") hoặc ("ask", câu hỏi lại, [lựa chọn])

- Có từ chỉ buổi (sáng/trưa/chiều/tối/đêm) hoặc ngày (mai, hôm nay, thứ Hai, 7/12...) -> theo đó.
- Không có gì: giờ đó hôm nay còn tới và trong 12 tiếng -> hôm nay.
  Đã qua -> hỏi lại "10 giờ tối nay hay 10 giờ sáng mai".
- Thời điểm đã qua mà người nói vẫn nói rõ "hôm nay" -> hỏi lại, không lặng lẽ dời sang mai.
"""
import re
from datetime import datetime, timedelta

PERIOD = re.compile(r"\b(sáng|trưa|chiều|tối|đêm|khuya)\b", re.I)
TOMORROW = re.compile(r"\b(ngày mai|sáng mai|trưa mai|chiều mai|tối mai|mai)\b", re.I)
AFTER = re.compile(r"\b(ngày kia|ngày mốt|mốt)\b", re.I)
TODAY = re.compile(r"\b(hôm nay|sáng nay|trưa nay|chiều nay|tối nay|đêm nay|nay|lát nữa|xíu nữa|tí nữa|chút nữa)\b", re.I)
WEEKDAY = re.compile(r"\b(thứ (hai|ba|tư|năm|sáu|bảy|2|3|4|5|6|7)|chủ nhật)\b", re.I)
DMY = re.compile(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\b")
HOUR = re.compile(r"\b(\d{1,2})\s*(?:giờ|h|g)\s*(rưỡi|(\d{1,2}))?", re.I)
WD = {"hai": 0, "2": 0, "ba": 1, "3": 1, "tư": 2, "4": 2, "năm": 3, "5": 3, "sáu": 4, "6": 4, "bảy": 5, "7": 5}


def _hm(text, args_time):
    m = HOUR.search(text)
    if m:
        return int(m[1]) % 24, 30 if m[2] == "rưỡi" else int(m[3] or 0)
    try:
        h, mi = (int(x) for x in (args_time or "").split(":"))
        return h, mi
    except ValueError:
        return None


def _apply_period(h, period):
    p = (period or "").lower()
    if p in ("chiều", "tối") and h < 12:
        return h + 12
    if p in ("đêm", "khuya"):
        return h + 12 if 6 <= h < 12 else (0 if h == 12 else h)
    if p == "trưa" and h < 6:
        return h + 12
    if p == "sáng" and h == 12:
        return 0
    return h


def _say(h, mi):
    part = "sáng" if h < 11 else "trưa" if h < 13 else "chiều" if h < 18 else "tối" if h < 23 else "đêm"
    h12 = h if h <= 12 else h - 12
    return f"{h12} giờ" + (f" {mi}" if mi else "") + f" {part}"


def decide(text, args_time, now=None):
    now = now or datetime.now()
    hm = _hm(text, args_time)
    if hm is None:
        return "ask", "mấy giờ ạ", []
    h, mi = hm
    pm = PERIOD.search(text)
    if pm:
        h = _apply_period(h, pm[1])
    day = None
    if AFTER.search(text):
        day = now.date() + timedelta(days=2)
    elif TOMORROW.search(text):
        day = now.date() + timedelta(days=1)
    elif (w := WEEKDAY.search(text)):
        target = 6 if w[1].lower() == "chủ nhật" else WD[w[2].lower()]
        day = now.date() + timedelta(days=(target - now.weekday()) % 7 or 7)
    elif (d := DMY.search(text)):
        day = datetime(int(d[3] or now.year), int(d[2]), int(d[1])).date()
    explicit_today = bool(TODAY.search(text))

    if day:
        return "ok", day.strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}"
    at = datetime.combine(now.date(), datetime.min.time()).replace(hour=h, minute=mi)
    if at > now and (pm or at - now <= timedelta(hours=12)):
        return "ok", at.strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}"
    if not pm and h < 12:  # giờ sáng đã qua: có thể là tối nay (h+12) hoặc sáng mai
        pm_at = at + timedelta(hours=12)
        if pm_at > now:
            return "ask", f"{_say(h + 12, mi)} nay hay {_say(h, mi)} mai ạ", [
                (pm_at.strftime("%Y-%m-%d"), f"{h + 12:02d}:{mi:02d}"),
                ((at + timedelta(days=1)).strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}")]
    if pm and not explicit_today:  # "6 giờ sáng" nói lúc chiều -> sáng mai (câu xác nhận nói rõ "mai")
        nxt = at + timedelta(days=1)
        return "ok", nxt.strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}"
    if explicit_today or pm:
        return "ask", f"{_say(h, mi)} hôm nay đã qua rồi, {_say(h, mi)} mai được không ạ", [
            ((at + timedelta(days=1)).strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}")]
    return "ask", f"{_say(h, mi)} mai phải không ạ", [((at + timedelta(days=1)).strftime("%Y-%m-%d"), f"{h:02d}:{mi:02d}")]


CHOICE_PM = re.compile(r"\b(tối|chiều|đêm|nay|hôm nay)\b", re.I)
CHOICE_AM = re.compile(r"\b(sáng|mai)\b", re.I)
YES = re.compile(r"^\s*(ừ|ừm|vâng|dạ|đúng|được|ok|phải|có)\b", re.I)
NO = re.compile(r"^\s*(không|thôi|huỷ|hủy|bỏ)\b", re.I)


def pick(answer, options):
    """Câu trả lời ngắn cho câu hỏi lại -> (date, time) | 'cancel' | None (không hiểu)."""
    if NO.search(answer):
        return "cancel"
    if len(options) == 1 and YES.search(answer):
        return options[0]
    if len(options) == 2:
        a, b = CHOICE_PM.search(answer), CHOICE_AM.search(answer)
        if a and not b:
            return options[0]
        if b and not a:
            return options[1]
    return None


def say(date, time, now=None):
    now = now or datetime.now()
    h, mi = (int(x) for x in time.split(":"))
    d = datetime.strptime(date, "%Y-%m-%d").date()
    rel = {0: "hôm nay", 1: "mai", 2: "ngày kia"}.get((d - now.date()).days, f"ngày {d.day}/{d.month}")
    return f"{_say(h, mi)} {rel}"


REMIND_Q = re.compile(r"\bnhắc\b", re.I)
_STRIP = [r"\bjim\b", r"\b(xíu|lát|tí|chút)( nữa)?\b", r"\bnhắc\s+(ông|bà|bố|mẹ|anh|chị|em|cô|dì|chú|bác|cậu|mợ|thím|cháu|con)?\b",
          r"\bnhắc\b", r"\b(lúc|vào|tầm|khoảng)\b", r"\b\d{1,2}\s*(giờ|h|g)\s*(rưỡi|\d{1,2}( phút)?)?\b",
          r"\b(sáng|trưa|chiều|tối|đêm|khuya)\b", r"\b(hôm nay|ngày mai|ngày kia|mai|mốt|nay)\b",
          r"\b(nhé|nha|nhá|giúp|giùm|ạ|nhỉ)\b", r"[,.!?]"]


def task(text):
    """'Jim xíu nhắc bố 10 giờ nấu cơm nhé' -> 'nấu cơm' (dùng khi model không gọi set_reminder)."""
    t = text
    for p in _STRIP:
        t = re.sub(p, " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()
