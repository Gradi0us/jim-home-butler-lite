"""Trang Jim trong mạng nhà: python -m jim.web  ->  http://<ip máy phụ>:8080   (setup: /setup)

- Chọn người đang nói -> Jim xưng hô theo vai, nhớ hội thoại theo người (jim/memory.py).
- Lời nhắc đến giờ hiện trên trang + đọc to (jim/remind.py).
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jim import family, memory, remind
from jim.family import ROLES

HEAD = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s</title><style>
body{font:16px system-ui;max-width:760px;margin:0 auto;padding:16px;background:#f6f5f2;color:#222}
a{color:#2b6cb0}nav{display:flex;gap:16px;margin-bottom:8px}
#log{display:flex;flex-direction:column;gap:10px;margin-bottom:90px}
.u{align-self:flex-end;background:#2b6cb0;color:#fff;padding:8px 12px;border-radius:12px;max-width:80%%}
.j{align-self:flex-start;background:#fff;padding:8px 12px;border-radius:12px;max-width:85%%;box-shadow:0 1px 2px #0002}
.r{align-self:center;background:#fff4d6;border:1px solid #e8c766;padding:10px 14px;border-radius:12px;font-weight:600}
.s{font:12px ui-monospace,monospace;color:#666;margin-top:6px;white-space:pre-wrap;word-break:break-word}
form.bar{position:fixed;bottom:0;left:0;right:0;background:#f6f5f2;padding:12px;display:flex;gap:8px;justify-content:center}
input,select,button{font-size:16px;padding:10px;border-radius:8px;border:1px solid #ccc}
input{flex:1;max-width:520px}button{background:#2b6cb0;color:#fff;border:0;cursor:pointer}
button.ghost{background:#fff;color:#2b6cb0;border:1px solid #2b6cb0}
.card{background:#fff;border-radius:12px;padding:12px;margin:10px 0;box-shadow:0 1px 2px #0002}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.ph{width:64px;height:64px;object-fit:cover;border-radius:8px}
</style><nav><a href="/">Hỏi Jim</a><a href="/setup">Thành viên</a></nav>"""

CHAT = HEAD % "Hỏi Jim" + """<div id="log"></div>
<form class="bar" id="f"><select id="who"></select><input id="q" placeholder="Hỏi Jim..." autofocus>
<button>Gửi</button><button type="button" class="ghost" id="clr" title="Xoá trí nhớ hội thoại của người này">Mới</button></form>
<script>
const log=document.getElementById('log'),q=document.getElementById('q'),who=document.getElementById('who');
function add(c,t){const d=document.createElement('div');d.className=c;d.textContent=t;log.appendChild(d);scrollTo(0,1e9);return d}
function speak(t){try{const u=new SpeechSynthesisUtterance(t);u.lang='vi-VN';speechSynthesis.speak(u)}catch(e){}}
fetch('/api/members').then(r=>r.json()).then(d=>{
  for(const m of d.members){who.add(new Option(m.name+' ('+m.role+')',m.id))}
  for(const r of d.roles){who.add(new Option('Ai đó: '+r,'role:'+r))}
  if(localStorage.who&&[...who.options].some(o=>o.value==localStorage.who))who.value=localStorage.who;
  who.onchange=()=>localStorage.who=who.value});
document.getElementById('clr').onclick=async()=>{await fetch('/api/forget',{method:'POST',body:JSON.stringify({who:who.value})});
  log.innerHTML='';add('r','Đã xoá trí nhớ hội thoại')};
document.getElementById('f').onsubmit=async e=>{e.preventDefault();const t=q.value.trim();if(!t)return;q.value='';
  add('u',t);const d=add('j','…');
  const r=await (await fetch('/ask',{method:'POST',body:JSON.stringify({text:t,who:who.value})})).json();
  d.textContent=r.reply;if(r.steps&&r.steps.length){const s=document.createElement('div');s.className='s';
  s.textContent=r.steps.map(x=>x.warn?'⚠ '+x.warn:'🔧 '+x.tool+' '+JSON.stringify(x.args)+(x.tool_s!=null?' ('+x.tool_s+'s)':'')+'\\n   → '+x.result).join('\\n');d.appendChild(s)}};
let since=Date.now()/1000;
setInterval(async()=>{const ev=await (await fetch('/events?since='+since)).json();
  for(const e of ev){since=Math.max(since,e.t);add('r','⏰ '+e.time+' — '+(e.for?'Nhắc '+e.for+': ':'')+e.text);
  speak('Jim nhắc: '+(e.for?e.for+' ơi, ':'')+e.text)}},10000);
</script></html>"""

SETUP = HEAD % "Thành viên" + """<h2>Thành viên gia đình</h2>
<div class="card row">Thành phố nhà: <input id="city" style="max-width:240px" placeholder="vd: Hà Nội"><button onclick="saveCity()">Lưu</button></div>
<div class="card row"><input id="nm" placeholder="Tên (vd: Hiếu)" style="max-width:200px"><select id="rl"></select>
<select id="kd"><option value="members">Người nhà</option><option value="guests">Khách quen</option></select>
<input id="nt" placeholder="Ghi chú (khách: vd hàng xóm)" style="max-width:220px"><button onclick="addOne()">Thêm</button></div>
<div id="list"></div>
<p class="s">Ảnh: chụp rõ mặt, vài ảnh nhiều góc. Khi có camera Ezviz sẽ thêm nút chụp từ camera (ngày + đêm).
Khách quen: Jim chỉ chào tên, không bao giờ tự mở cửa.</p>
<script>
const post=(u,b)=>fetch(u,{method:'POST',body:JSON.stringify(b)}).then(r=>r.json());
async function load(){const d=await (await fetch('/api/members')).json();
  document.getElementById('city').value=d.home_city||'';
  const rl=document.getElementById('rl');if(!rl.options.length)for(const r of d.roles)rl.add(new Option(r,r));
  const L=document.getElementById('list');L.innerHTML='';
  for(const [kind,title] of [['members','Người nhà'],['guests','Khách quen']]){
    const h=document.createElement('h3');h.textContent=title;L.appendChild(h);
    for(const m of d[kind]){const c=document.createElement('div');c.className='card';
      c.innerHTML='<div class="row"><b></b><span></span><span class="s"></span></div><div class="row ps"></div>'+
      '<div class="row"><input type="file" accept="image/*" multiple><button class="ghost">Xoá người này</button></div>';
      c.querySelector('b').textContent=m.name;c.querySelector('span').textContent=m.role;c.querySelector('.s').textContent=m.note||'';
      for(const p of m.photos){const i=document.createElement('img');i.className='ph';i.src='/photo/'+m.id+'/'+p;c.querySelector('.ps').appendChild(i)}
      c.querySelector('input').onchange=async e=>{for(const f of e.target.files){await post('/api/photo',{kind,id:m.id,data:await shrink(f)})}load()};
      c.querySelector('button').onclick=async()=>{if(confirm('Xoá '+m.name+'?')){await post('/api/member/delete',{kind,id:m.id});load()}};
      L.appendChild(c)}}}
function shrink(f){return new Promise(ok=>{const im=new Image();im.onload=()=>{const s=Math.min(1,1600/Math.max(im.width,im.height));
  const cv=document.createElement('canvas');cv.width=im.width*s;cv.height=im.height*s;cv.getContext('2d').drawImage(im,0,0,cv.width,cv.height);
  ok(cv.toDataURL('image/jpeg',0.92))};im.src=URL.createObjectURL(f)})}
async function addOne(){const n=document.getElementById('nm').value.trim();if(!n)return;
  await post('/api/member',{kind:document.getElementById('kd').value,name:n,role:document.getElementById('rl').value,note:document.getElementById('nt').value});
  document.getElementById('nm').value='';document.getElementById('nt').value='';load()}
async function saveCity(){await post('/api/city',{city:document.getElementById('city').value});load()}
load();
</script></html>"""

jim = None
lock = threading.Lock()


def resolve(who):
    """'role:bà' hoặc id thành viên -> (khoá trí nhớ, speaker, address)."""
    if who and who.startswith("role:"):
        r = who[5:]
        return "role-" + r, r.capitalize(), r, ""
    m = family.get(who) if who else None
    if m:
        return m["id"], m["role"].capitalize(), m["role"], m["name"]
    return "khach", None, None, ""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path, _, qs = self.path.partition("?")
        if path == "/":
            return self._send(CHAT.encode(), "text/html; charset=utf-8")
        if path == "/setup":
            return self._send(SETUP.encode(), "text/html; charset=utf-8")
        if path == "/api/members":
            return self._json(family.load() | {"roles": ROLES})
        if path == "/events":
            q = dict(x.split("=", 1) for x in qs.split("&") if "=" in x)
            return self._json(remind.events(float(q.get("since", 0))))
        m = re.fullmatch(r"/photo/([\w-]+)/(\d+\.jpg)", path)
        if m and (f := family.PHOTOS / m[1] / m[2]).exists():
            return self._send(f.read_bytes(), "image/jpeg")
        self.send_error(404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/ask":
            pid, speaker, address, name = resolve(d.get("who"))
            with lock:
                r = jim.ask(d["text"], speaker=speaker, address=address, history=memory.history(pid),
                            home_city=family.load().get("home_city", ""), name=name)
            memory.add(pid, d["text"], r["reply"])
            return self._json(r)
        if self.path == "/api/forget":
            memory.clear(resolve(d.get("who"))[0])
        elif self.path == "/api/member":
            return self._json(family.upsert(d["kind"], d["name"], d.get("role", ""), d.get("id"), d.get("note", "")))
        elif self.path == "/api/member/delete":
            family.remove(d["kind"], d["id"])
        elif self.path == "/api/photo":
            return self._json({"file": family.add_photo(d["kind"], d["id"], d["data"])})
        elif self.path == "/api/city":
            x = family.load()
            x["home_city"] = d.get("city", "").strip()
            family.save(x)
        else:
            return self.send_error(404)
        self._json({"ok": True})

    def _json(self, obj):
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _send(self, body, ctype):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    from jim.jim import Jim
    remind.start()
    import os
    jim = Jim(os.environ.get("JIM_BASE_MODEL", "models/base"), os.environ.get("JIM_ADAPTER", "adapter"))
    print("Mở http://<ip máy này>:8080  (thành viên: /setup)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
