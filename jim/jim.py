"""Jim trả lời có gọi tool: model sinh <tool_call>, chạy tool thật, đưa kết quả lại, model trả lời.

python -m jim.jim --adapter adapter --address bà "giá vàng hôm nay bao nhiêu"
"""
import argparse
import datetime
import json
import re
import time

import torch

from jim import tools, when
from jim import family as _family
from jim.butler import Butler, system_prompt, self_word
from jim.tool_schema import TOOLS

CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
MAX_CALLS = 2
# Hỏi sức khoẻ/thuốc: không cho model tự nghĩ, bắt buộc tra nguồn y tế uy tín (spec mục 1, mức "thuốc bệnh thường")
HEALTH = re.compile(r"thuốc|bị (cảm|cúm|sốt|ho|tiêu chảy|đau)|cảm cúm|\bcúm\b|\bsốt\b|đau (bụng|đầu|họng|răng|lưng|dạ dày)|"
                    r"ho (khan|có đờm|nhiều)|tiêu chảy|nổi mẩn|ngứa", re.I)
MED_SITES = ("nhathuoclongchau.com.vn", "vinmec.com", "tamanhhospital.vn", "hongngochospital.vn", "thucuc.vn", "moh.gov.vn")
ASK_MSG = re.compile(r"(có )?ai (nhắn|dặn)\s.*(gì|không)|(có )?ai nhắn (gì|lại)|có (lời )?nhắn (gì|nào)|(nhắn|dặn) gì (lại )?không", re.I)
WEEKDAY_Q = re.compile(r"(hôm nay|nay|ngày mai|mai|ngày kia|mốt|hôm qua)\s*(là\s*)?thứ mấy", re.I)
THU = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"]
_R = r"(?:ông|bà|bố|mẹ|anh|chị|em|cô|dì|chú|bác|cậu|mợ|thím|cháu|con)(?:\s+(?-i:[A-ZĐ])\w*)?"
LEAVE = re.compile(r"\b(?:nhắn|dặn|bảo)\s+(?:lại\s+)?(?:cho\s+)?(" + _R + r"(?:\s*(?:,|và)?\s*" + _R.replace("|con", "") + r")*)\b(.*)", re.I)


def leave_parse(text):
    """'nay con về muộn, nhắn bố mẹ nhé' -> ('bố, mẹ', 'nay con về muộn'). None nếu không phải nhờ nhắn."""
    if ASK_MSG.search(text):
        return None
    m = LEAVE.search(text)
    if not m:
        return None
    to = ", ".join(re.findall(_R, m[1], re.I))
    body = re.sub(r"^\s*(là|rằng|giúp|giùm|hộ)\b", "", m[2].strip(" ,.")).strip()
    if not re.sub(r"\b(nhé|nha|nhá|với|giúp|giùm|hộ|ạ|jim)\b|[,.!?]", "", body, flags=re.I).strip():
        body = text[:m.start()]
    body = re.sub(r"\b(jim|nhé|nha|nhá)\b", "", body, flags=re.I).strip(" ,.")
    return (to.lower(), body) if to and body else None


LUNAR_Q = re.compile(r"âm lịch|ngày âm|mùng mấy|rằm", re.I)
REMIND_FOR = re.compile(r"nhắc\s+(ông|bà|bố|mẹ|anh|chị|em|cô|dì|chú|bác|cậu|mợ|thím|cháu|con)\b", re.I)
WEATHER_Q = re.compile(r"thời tiết|trời|mưa|nắng|nóng|lạnh|nhiệt độ", re.I)
NO_SOURCE = ("Dạ, {w} chưa tìm được nguồn y tế đáng tin để trả lời chắc chắn ạ. {A} nên hỏi dược sĩ ở nhà thuốc "
             "hoặc đi khám nhé ạ; nếu đau nhiều, sốt cao hay kéo dài thì đi khám ngay ạ.")


# Jim chỉ giới thiệu là Jim; lỡ nhắc model nền / công ty AI thì thay bằng câu chuẩn (không tin riêng dữ liệu train)
ALWAYS = re.compile(r"qwen|alibaba|tongyi|thông nghĩa|llama|mistral|gemma", re.I)  # tên model nền: không bao giờ nói ra
LEAK = re.compile(r"llama|meta ai|mistral|openai|chatgpt|gpt|gemini|deepseek|anthropic|claude|"
                  r"mô hình (ngôn ngữ )?(nền|gốc|cỡ nhỏ)|language model", re.I)
SELF_Q = re.compile(r"(bạn|em|cháu|mày|jim|con|mình)\s+(là ai|là gì|tên gì|là (chat)?gpt|chạy (trên|bằng)|dùng (mô hình|model|ai)|"
                    r"do ai|ai (làm|tạo|viết|thiết kế)|của (hãng|công ty) nào)|mô hình gì|model gì|ai (làm|tạo) ra (bạn|em|cháu|jim)", re.I)
AUTHOR = re.compile(r"minh\s*hoàng\s*g\w*|minh\s*hoang\s*g\w*", re.I)  # model hay đọc lệch tên tác giả
IDENT = "Dạ, {w} là Jim, trợ lý AI tại nhà do minhhoangg thiết kế để giúp việc trong nhà mình ạ."


class Jim(Butler):
    def __init__(self, *a, dry_run_alert=True, **k):
        super().__init__(*a, **k)
        self.dry = dry_run_alert
        self.pending = {}  # người -> lời nhắc đang chờ hỏi lại giờ

    @torch.no_grad()
    def _gen(self, msgs, max_new_tokens=200):
        enc = self.tok.apply_chat_template(msgs, tools=TOOLS, add_generation_prompt=True, enable_thinking=False,
                                           return_tensors="pt", return_dict=True).to(self.dev)
        out = self.model.generate(**enc, max_new_tokens=max_new_tokens, do_sample=False, repetition_penalty=1.05)
        return self.tok.decode(out[0, enc["input_ids"].shape[1]:], skip_special_tokens=False) \
            .replace("<|im_end|>", "").replace("<|endoftext|>", "").strip()

    def ask(self, text, speaker=None, address=None, **kw):
        r = self._ask(text, speaker, address, **kw)
        rep = r["reply"] = AUTHOR.sub("minhhoangg", r.get("reply", ""))
        off_topic = SELF_Q.search(text) and not re.search(r"jim|minhhoangg", rep, re.I)
        if ALWAYS.search(rep) or (SELF_Q.search(text) and LEAK.search(rep)) or off_topic:
            r["steps"].append({"warn": "câu trả lời nhắc tên model/công ty AI: thay bằng câu giới thiệu Jim"})
            r["reply"] = IDENT.format(w=self_word(address or "anh/chị"))
        return r

    def _ask(self, text, speaker=None, address=None, history=(), say=print, home_city="", name=""):
        a = address or "anh/chị"
        w = self_word(a)
        steps = []
        if tools.EMERGENCY.search(text):
            steps.append({"tool": "emergency_notify", "args": {"reason": text}, "result": "(thử nghiệm: chưa gửi)"
                          if self.dry else tools.call("emergency_notify", {"reason": text})})
            return {"reply": tools.EMERGENCY_SAY.format(a=a.capitalize(), w=w.capitalize()), "steps": steps}
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")  # giống định dạng dữ liệu train
        m = WEEKDAY_Q.search(text)
        if m:  # model 0.6B tính thứ từ ngày hay sai -> tính bằng code
            w = m[1].lower()
            off = {"hôm qua": -1, "mai": 1, "ngày mai": 1, "ngày kia": 2, "mốt": 2}.get(w, 0)
            d = datetime.date.today() + datetime.timedelta(days=off)
            label = {0: "Hôm nay", 1: "Ngày mai", 2: "Ngày kia", -1: "Hôm qua"}[off]
            return {"reply": f"Dạ, {label.lower()} là {THU[d.weekday()]}, ngày {d.day}/{d.month}/{d.year} {a} ạ.", "steps": []}
        key = name or address or "khach"
        if key in self.pending:  # đang chờ trả lời "tối nay hay sáng mai"
            args, opts = self.pending.pop(key)
            # chỉ câu ngắn mới là câu trả lời ("tối nay", "ừ"); câu dài = yêu cầu mới, bỏ việc chờ
            got = when.pick(text, opts) if len(text.split()) <= 5 else None
            if got == "cancel":
                return {"reply": f"Dạ, {w} không đặt nhắc nữa ạ.", "steps": steps}
            if got:
                return self._remind(args | {"date": got[0], "time": got[1]}, a, w, steps)
        kw_family = [{"name": m["name"], "role": m["role"]} for m in _family.load().get("members", [])]
        msgs = [{"role": "system", "content": system_prompt(speaker, address, now, kw_family, home_city)}, *history,
                {"role": "user", "content": text}]
        outputs = []
        health = bool(HEALTH.search(text)) and not re.match(r"\s*nhắc", text, re.I)
        for _ in range(MAX_CALLS + 1):
            t0 = time.time()
            raw = self._gen(msgs)
            calls = [json.loads(m) for m in CALL.findall(raw) if _ok(m)]
            if not outputs and ASK_MSG.search(text):  # chưa train tool này: nhận bằng luật
                calls = [{"name": "get_messages", "arguments": {}}]
            for c in calls:  # người gửi / người nhận lấy từ người đang nói, không để model tự điền
                if c["name"] == "leave_message":
                    c.setdefault("arguments", {})["from"] = name or (speaker or "")
                    if (lp := leave_parse(text)):  # người nhận theo câu nói, không theo model
                        c["arguments"]["to"] = lp[0]
                if c["name"] == "set_reminder" and REMIND_FOR.search(text) and not c.get("arguments", {}).get("for"):
                    c.setdefault("arguments", {})["for"] = REMIND_FOR.search(text)[1].lower()
                if c["name"] == "get_messages":
                    c["arguments"] = {"for": (address or "").lower(), "name": (name or "").lower()}
            for c in calls:  # thời tiết thiếu thành phố -> dùng thành phố nhà trong bảng setup
                if c["name"] == "weather" and home_city and not (c.get("arguments") or {}).get("city"):
                    c.setdefault("arguments", {})["city"] = home_city
            if (not calls and not outputs and home_city and WEATHER_Q.search(text)
                    and not re.search(r"nhắc|hẹn|đặt", text)):
                calls = [{"name": "weather", "arguments": {"city": home_city, "day": "mai" if "mai" in text else "nay"}}]
            if (not calls and not outputs and when.REMIND_Q.search(text) and when.HOUR.search(text)
                    and when.task(text)):  # model không gọi tool -> code tự dựng lời nhắc
                calls = [{"name": "set_reminder", "arguments": {"time": "", "text": when.task(text)}}]
                rf = REMIND_FOR.search(text)
                if rf:
                    calls[0]["arguments"]["for"] = rf[1].lower()
            if not outputs and LUNAR_Q.search(text) and not any(c["name"] == "lunar_date" for c in calls):
                off = 2 if re.search(r"ngày kia|mốt", text) else 1 if "mai" in text else -1 if "hôm qua" in text else 0
                d = datetime.date.today() + datetime.timedelta(days=off)
                calls = [{"name": "lunar_date", "arguments": {"date": d.isoformat()}}]
            if not calls and not outputs and (lp := leave_parse(text)):  # model không gọi -> code dựng lời nhắn
                calls = [{"name": "leave_message", "arguments": {"to": lp[0], "text": lp[1], "deliver": "khi_gap",
                                                                  "from": name or (speaker or "")}}]
            if health and not outputs and not any(c["name"] in ("search", "set_reminder") for c in calls):
                calls = [{"name": "search", "arguments": {"q": text + " Long Châu Vinmec"}}]
                steps.append({"warn": "câu hỏi sức khoẻ: bắt buộc tra nguồn y tế"})
            if health and outputs and not calls and not any(d in o for o in outputs for d in MED_SITES):
                return {"reply": NO_SOURCE.format(w=w, A=a.capitalize()), "steps": steps}
            if not calls:
                reply = CALL.sub("", raw).strip()
                if outputs and not tools.grounded(reply, outputs, now):
                    steps.append({"warn": "câu trả lời có số không thấy trong kết quả tool"})
                return {"reply": reply, "steps": steps, "gen_s": round(time.time() - t0, 1)}
            rem = next((c for c in calls if c["name"] == "set_reminder"), None)
            if rem:  # ngày giờ do code chốt; chưa rõ hôm nay hay mai thì hỏi lại, không đoán
                args = dict(rem.get("arguments") or {})
                verdict, *rest = when.decide(text, args.get("time"))
                if verdict == "ask":
                    q, opts = rest
                    if opts:
                        self.pending[key] = (args, opts)
                    return {"reply": f"Dạ, {a} muốn {w} nhắc lúc {q}?", "steps": steps + [{"warn": "giờ chưa rõ: hỏi lại"}]}
                return self._remind(args | {"date": rest[0], "time": rest[1]}, a, w, steps)
            msgs.append({"role": "assistant", "content": "", "tool_calls": [
                {"type": "function", "function": {"name": c["name"], "arguments": c.get("arguments", {})}} for c in calls]})
            for c in calls:
                t1 = time.time()
                if c["name"] == "emergency_notify" and self.dry:
                    res = {"ok": True, "note": "thử nghiệm: chưa gửi"}
                elif c["name"] == "search":
                    res = tools.with_filler(lambda: tools.call("search", c.get("arguments")), say, a, w)
                else:
                    res = tools.call(c["name"], c.get("arguments"))
                s = json.dumps(res, ensure_ascii=False)[:3000]
                outputs.append(s)
                steps.append({"tool": c["name"], "args": c.get("arguments"), "result": s[:600],
                              "tool_s": round(time.time() - t1, 1)})
                msgs.append({"role": "tool", "content": s})
            fixed = self._msg_reply(calls, outputs, a, w)
            if fixed:  # lời nhắn: câu xác nhận / đọc lại do code nói, không để model đổi người hay nội dung
                return {"reply": fixed, "steps": steps}
        return {"reply": "Dạ, %s chưa tra được ạ." % w, "steps": steps}


    @staticmethod
    def _msg_reply(calls, outputs, a, w):
        names = [c["name"] for c in calls]
        if names == ["leave_message"]:
            to = calls[0]["arguments"].get("to", "")
            ok = json.loads(outputs[-1]).get("ok")
            return f"Dạ, {w} đã ghi lời nhắn cho {to}, khi gặp {w} sẽ chuyển lại ạ." if ok else f"Dạ, {w} chưa ghi được lời nhắn ạ."
        if names == ["get_messages"]:
            items = json.loads(outputs[-1]).get("items", [])
            if not items:
                return f"Dạ, chưa có ai nhắn gì cho {a} ạ."
            parts = [f"{m['from']} nhắn lúc {m['at'][-5:]}: \"{m['text']}\"" for m in items]
            return f"Dạ, có {len(items)} lời nhắn cho {a} ạ. " + "; ".join(parts) + "."
        return None

    def _remind(self, args, a, w, steps):
        res = tools.call("set_reminder", args)
        steps.append({"tool": "set_reminder", "args": args, "result": json.dumps(res, ensure_ascii=False)})
        if not res.get("ok"):
            return {"reply": f"Dạ, {w} chưa đặt được nhắc ạ.", "steps": steps}
        who = args.get("for") or ""
        target = f"{who} " if who and who != a else f"{a} "
        return {"reply": f"Dạ, {w} sẽ nhắc {target}{args.get('text', '').lower()} lúc {when.say(args['date'], args['time'])} ạ.",
                "steps": steps}


def _ok(s):
    try:
        return "name" in json.loads(s)
    except Exception:
        return False


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="+")
    ap.add_argument("--model", default="models/base")
    ap.add_argument("--adapter", default="adapter")
    ap.add_argument("--address", default=None)
    a = ap.parse_args()
    j = Jim(a.model, a.adapter)
    for t in a.text:
        print(t, "->", json.dumps(j.ask(t, address=a.address, speaker=a.address), ensure_ascii=False, indent=1))
