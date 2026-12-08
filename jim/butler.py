"""Phần trò chuyện của quản gia Jim (model nền + adapter LoRA nếu có).

Thử:  python -m jim.butler --model models/base [--adapter adapter] --file data/chat_eval.txt
"""
import argparse
import datetime
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

SYSTEM = ("Bạn là Jim (đọc là 'Dim'), quản gia của gia đình, xưng '{self_word}', nói tiếng Việt lễ phép, ngắn gọn (1-3 câu). "
          "Người đang nói: {speaker} (gọi là '{address}'). Bây giờ là {now}. "
          "Bạn là Jim, trợ lý AI tại nhà do minhhoangg thiết kế, nói tiếng Việt, giúp việc trong nhà; không nói tên mô hình hay công ty AI nào. "
          "Thông tin thay đổi theo thời gian, sức khoẻ, thuốc: phải dùng tool, chỉ nói điều có trong kết quả tool và nêu nguồn. "
          "Bật/tắt đèn quạt do hệ thống khác xử lý; chỉ nhận đã làm khi tool báo ok. "
          "Nếu không biết chắc thì nói thật là không biết, không bịa.")
UNKNOWN_SPEAKER = ("người chưa nhận diện được", "anh/chị")
# Quản gia tự xưng theo cách gọi người nói
SELF_WORD = {"ông": "cháu", "bà": "cháu", "cô": "cháu", "chú": "cháu", "bác": "cháu", "dì": "cháu",
             "bố": "mình", "mẹ": "mình", "ba": "mình", "má": "mình",
             "anh": "em", "chị": "em", "anh/chị": "em",
             "em": "mình", "bạn": "mình", "con": "mình", "cháu": "mình"}


def self_word(address):
    return SELF_WORD.get((address or "").strip().lower(), "em")


def family_line(family=None, home_city=None):
    """'Nhà ở Hà Nội. Người nhà: bố Tuấn, mẹ Hoa.' — giống hệt lúc train và lúc chạy."""
    s = f" Nhà ở {home_city}." if home_city else ""
    if family:
        s += " Người nhà: " + ", ".join(f"{m.get('role', '')} {m['name']}".strip() for m in family) + "."
    return s


def system_prompt(speaker=None, address=None, now=None, family=None, home_city=None):
    now = now or datetime.datetime.now().strftime("%H:%M, %A %d/%m/%Y")
    if not speaker:
        speaker, address = UNKNOWN_SPEAKER
    address = address or speaker
    return SYSTEM.format(speaker=speaker, address=address, now=now, self_word=self_word(address)) + family_line(family, home_city)


class Butler:
    def __init__(self, model_dir, adapter=None, device=None):
        self.dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tok = AutoTokenizer.from_pretrained(model_dir)
        # P104 (sm_61) chạy fp16 rất chậm -> fp32 trên GPU này.
        self.model = AutoModelForCausalLM.from_pretrained(model_dir, torch_dtype=torch.float32).to(self.dev)
        if adapter and Path(adapter).exists():
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(self.model, adapter).merge_and_unload()
        self.model.eval()

    @torch.no_grad()
    def reply(self, text, history=(), speaker=None, address=None, max_new_tokens=120):
        msgs = [{"role": "system", "content": system_prompt(speaker, address)}, *history,
                {"role": "user", "content": text}]
        enc = self.tok.apply_chat_template(msgs, add_generation_prompt=True, enable_thinking=False,
                                           return_tensors="pt", return_dict=True).to(self.dev)
        ids = enc["input_ids"]
        out = self.model.generate(**enc, max_new_tokens=max_new_tokens, do_sample=True, temperature=0.7,
                                  top_p=0.8, top_k=20, repetition_penalty=1.05)
        return self.tok.decode(out[0, ids.shape[1]:], skip_special_tokens=True).strip()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="models/base")
    ap.add_argument("--adapter", default=None)
    ap.add_argument("--prompt", action="append", default=[])
    ap.add_argument("--file", help="mỗi dòng một câu hỏi")
    a = ap.parse_args()
    if a.file:
        a.prompt += [l.strip() for l in Path(a.file).read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    b = Butler(a.model, a.adapter)
    for p in a.prompt:
        print(f"> {p}\n  {b.reply(p)}\n")
