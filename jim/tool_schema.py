"""Mô tả tool đưa vào system prompt của model nền (lúc train và lúc chạy phải giống hệt nhau)."""


def _fn(name, desc, props, required=()):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": {k: {"type": t, "description": d} for k, (t, d) in props.items()},
                       "required": list(required)}}}


TOOLS = [
    _fn("search", "Tìm thông tin mới trên web (giá cả, tin tức, lịch, sự kiện, thuốc từ nguồn y tế uy tín).",
        {"q": ("string", "câu tìm kiếm")}, ["q"]),
    _fn("news", "Lấy tin mới theo chủ đề.", {"topic": ("string", "thoi_su|the_thao|kinh_te|giai_tri"),
                                             "limit": ("integer", "số tin")}, ["topic"]),
    _fn("weather", "Thời tiết.", {"city": ("string", "thành phố"), "day": ("string", "nay|mai|3_ngay")}, ["city"]),
    _fn("lunar_date", "Đổi ngày dương sang âm lịch.", {"date": ("string", "YYYY-MM-DD")}, ["date"]),
    _fn("set_reminder", "Đặt lời nhắc.", {"time": ("string", "HH:MM"), "date": ("string", "YYYY-MM-DD"),
                                          "text": ("string", "nội dung"), "repeat": ("string", "none|daily|weekly"),
                                          "for": ("string", "người được nhắc, bỏ trống = người đang nói")},
        ["time", "text"]),
    _fn("leave_message", "Ghi lời nhắn cho người nhà, chuyển khi gặp.",
        {"to": ("string", "người nhận, vd 'bố, mẹ'"), "text": ("string", "nội dung lời nhắn"),
         "deliver": ("string", "khi_gap|ngay")}, ["to", "text"]),
    _fn("get_messages", "Xem lời nhắn người nhà để lại cho người đang nói.", {}),
    _fn("list_reminders", "Liệt kê lời nhắc.", {}),
    _fn("cancel_reminder", "Huỷ lời nhắc.", {"id": ("string", "mã lời nhắc")}, ["id"]),
    _fn("timer", "Hẹn giờ đếm ngược.", {"minutes": ("number", "số phút"), "label": ("string", "tên")}, ["minutes"]),
    _fn("device_status", "Xem thiết bị đang bật/tắt.", {"room": ("string", "phòng"), "device": ("string", "thiết bị")}),
    _fn("media_play", "Phát YouTube/nhạc/radio lên TV hoặc loa.",
        {"query": ("string", "bài/video"), "app": ("string", "youtube|nhac|radio"),
         "device": ("string", "tv_khach|loa_wifi|loa_bt")}, ["query"]),
    _fn("media_control", "Điều khiển đang phát.", {"action": ("string", "pause|resume|next|volume_up|volume_down|stop"),
                                                    "device": ("string", "thiết bị")}, ["action"]),
    _fn("tv_control", "Điều khiển TV.", {"device": ("string", "TV"), "action": ("string", "on|off|channel|input|volume"),
                                         "value": ("string", "giá trị")}, ["action"]),
    _fn("bluetooth", "Bluetooth của máy chủ.", {"action": ("string", "scan|connect|disconnect"),
                                               "name": ("string", "tên thiết bị")}, ["action"]),
    _fn("emergency_notify", "Báo khẩn cho danh sách người thân.", {"reason": ("string", "lý do"),
                                                                    "room": ("string", "phòng")}, ["reason"]),
]
NAMES = {t["function"]["name"] for t in TOOLS}


def to_chat(messages):
    """Định dạng dữ liệu của mình -> định dạng chat template của model nền."""
    out = []
    for m in messages:
        if m["role"] == "assistant" and m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or "",
                        "tool_calls": [{"type": "function", "function": {"name": c["name"], "arguments": c.get("arguments", {})}}
                                       for c in m["tool_calls"]]})
        elif m["role"] == "tool":
            out.append({"role": "tool", "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out
