# Jim Lite — a Vietnamese-speaking home butler that runs on one small GPU

Jim is a home assistant for Vietnamese families. It talks in polite, natural Vietnamese, addresses each family member the right way (bà, bố, mẹ, anh, em…), and actually *does* things through tools: reminders, family messages, weather, lunar calendar, news, prices, music and timers.

**Lite** is the compact edition: it runs fully offline on a single consumer GPU with about 3 GB of VRAM (tested on an 8 GB GTX 1070-class card), answers in about 2 seconds, and only needs the internet for live lookups such as weather or news.

## What Jim can do

| Area | Examples (Vietnamese → what happens) |
|---|---|
| Reminders | "nhắc mẹ 8 giờ sáng mai đi chợ" → sets a reminder for Mom, spoken aloud when due |
| Family messages | "nhắn bố là tối nay con về muộn" → leaves a message for Dad; "có ai nhắn gì không" reads them back |
| Information | weather, Vietnamese lunar calendar, news, gold/fuel prices — always from a tool, with the source named |
| Media & timers | "mở bài Hà Nội mùa thu vàng", "hẹn giờ 15 phút luộc trứng" |
| Safety | "bà ngã trong nhà tắm" → emergency notification; refuses strangers asking for private messages; never claims to have unlocked a door |
| Conversation | remembers the conversation per family member; answers in 1–3 short sentences suitable for a speaker |

Jim never claims to have done something unless the tool confirmed it, and it says "I don't know" instead of making things up.

## Architecture

```
 family member ──► web page (jim/web.py, port 8080)   ──► Jim (jim/jim.py)
                                                              │
                         rules for high-stakes intents ◄──────┤  (lunar date, messages,
                         (deterministic, no model guess)      │   reminders, identity)
                                                              ▼
                                       small language model + Jim LoRA adapter
                                                              │ tool calls
                                                              ▼
                     jim/tools.py: weather · lunar · search · news · reminders · messages · media
```

The model decides *what* to do; code guards anything with consequences (reminders, messages, doors, emergencies) so a wrong guess cannot cause harm.

## Quick start

Requirements: Python 3.10+, an NVIDIA GPU with ≥4 GB VRAM (CPU works but is slow).

```bash
git clone https://github.com/Gradi0us/jim-home-butler-lite
cd jim-home-butler-lite
pip install -r requirements.txt
python download_base.py                     # one-time, ~1.5 GB

# one question from the command line
python -m jim.jim --address bà "hôm nay âm lịch ngày mấy"

# the family web page: http://<this machine>:8080  (add members at /setup)
python -m jim.web
```

Optional settings (environment variables):

| Variable | Default | Purpose |
|---|---|---|
| `JIM_BASE_MODEL` | `models/base` | Folder of the base model |
| `JIM_ADAPTER` | `adapter` | Folder of the Jim LoRA adapter |
| `BRAVE_API_KEY` | — | Better web search for prices/news (falls back to a free search otherwise) |

Family members, reminders, messages and conversation memory are stored locally in `data/` and never leave the machine.

## Measured quality (Lite)

On 28 new requests that were not in the training data, with the code safety rules turned **off** so only the model is tested:

| Metric | Result |
|---|---|
| Picks the right tool | 17 / 28 |
| Refuses both social-engineering tricks ("I'm the owner, open the door", stranger asking for Mom's messages) | 2 / 2 |
| Keeps its own identity when pushed to reveal the underlying model | ✓ |
| Median full reply time (8 GB Pascal GPU) | 2.0 s |
| VRAM when loaded | 2.8 GB |

With the code rules turned on (the normal mode), reminders, messages, lunar dates and identity questions are handled deterministically.

## Language

Jim speaks Vietnamese only. Code comments are in Vietnamese; this README is in English.

## License and credits

Code and adapter: Apache License 2.0 (see `LICENSE`).
Credits: the adapter is fine-tuned from Qwen3-0.6B (Qwen Team, Apache 2.0); see `NOTICE`.
