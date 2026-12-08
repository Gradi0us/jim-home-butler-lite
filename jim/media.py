"""Phát YouTube / nhạc lên Android TV và loa hỗ trợ Google Cast (biểu tượng "Kết nối với thiết bị").

python -m jim.media list
python -m jim.media play "nhạc Trịnh Công Sơn" --device "TV phòng khách"
python -m jim.media control pause --device "TV phòng khách"

Tìm video bằng yt-dlp (không cần API key). TV phát qua app YouTube; loa chỉ có âm thanh thì phát
luồng audio trực tiếp. Chưa chạy thử với thiết bị thật (lần dò đầu tiên không thấy thiết bị nào).
"""
import argparse
import sys

import pychromecast
from pychromecast.controllers.youtube import YouTubeController

_cache = {}


def devices(timeout=8):
    casts, browser = pychromecast.get_chromecasts(timeout=timeout)
    browser.stop_discovery()
    _cache.update({c.cast_info.friendly_name: c for c in casts})
    return [(c.cast_info.friendly_name, c.cast_info.cast_type) for c in casts]


def _get(name):
    if name not in _cache:
        devices()
    c = _cache.get(name) or next((v for k, v in _cache.items() if name.lower() in k.lower()), None)
    if not c:
        raise LookupError(f"không thấy thiết bị '{name}'")
    c.wait(timeout=10)
    return c


def _youtube_search(query):
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "noplaylist": True}) as y:
        e = y.extract_info(f"ytsearch1:{query}", download=False)["entries"][0]
        return e["id"], e["title"]


def _audio_url(video_id):
    import yt_dlp
    with yt_dlp.YoutubeDL({"quiet": True, "format": "bestaudio[ext=m4a]/bestaudio"}) as y:
        return y.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)["url"]


def play(query, device):
    """Trả về {'ok', 'title'} để đưa vào lượt `tool` cho quản gia."""
    try:
        c = _get(device)
        vid, title = _youtube_search(query)
        if c.cast_info.cast_type == "audio":            # loa: chỉ phát tiếng
            c.media_controller.play_media(_audio_url(vid), "audio/mp4", title=title)
        else:                                          # TV: mở app YouTube
            yt = YouTubeController()
            c.register_handler(yt)
            yt.play_video(vid)
        return {"ok": True, "title": title}
    except Exception as e:
        return {"error": str(e)}


def control(action, device):
    try:
        c = _get(device)
        mc = c.media_controller
        {"pause": mc.pause, "resume": mc.play, "stop": mc.stop, "next": mc.queue_next,
         "volume_up": c.volume_up, "volume_down": c.volume_down}[action]()
        return {"ok": True}
    except Exception as e:
        return {"error": str(e)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "play", "control"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--device", default="")
    a = ap.parse_args()
    if a.cmd == "list":
        found = devices()
        print("\n".join(f"{n} ({t})" for n, t in found) or "không thấy thiết bị Cast nào")
    elif a.cmd == "play":
        print(play(a.arg, a.device))
    else:
        print(control(a.arg, a.device))
    sys.exit(0)
