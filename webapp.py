
import os
import json
import time
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs

SESSION_KEY = os.environ["SESSION_KEY"]
LLAMA_API_KEY = os.environ["LLAMA_API_KEY"]

HISTORY = []
LOCK = threading.Lock()

SYSTEM_PROMPT = (
    "You are Hermes 4, a helpful and intelligent AI assistant. "
    "Answer clearly and accurately. Maintain conversation context."
)

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Hermes 4</title>
<style>
*{box-sizing:border-box}
body{
 margin:0;background:#080b14;color:#edf2ff;
 font-family:Arial,sans-serif;height:100vh;
 display:flex;flex-direction:column
}
header{
 padding:17px 20px;background:#101629;
 border-bottom:1px solid #26314b;
 display:flex;align-items:center;gap:12px
}
.logo{
 width:38px;height:38px;border-radius:12px;
 background:linear-gradient(135deg,#168cff,#873cff);
 display:grid;place-items:center;font-weight:bold
}
header h2{font-size:17px;margin:0}
header small{color:#8e9bb8}
#status{margin-left:auto;color:#58e6a3;font-size:12px}
#messages{
 flex:1;overflow-y:auto;padding:20px;
 display:flex;flex-direction:column;gap:15px
}
.msg{
 max-width:88%;padding:14px 16px;
 border-radius:15px;line-height:1.55;
 white-space:pre-wrap;overflow-wrap:anywhere
}
.user{
 align-self:flex-end;background:#173f72;
 border-bottom-right-radius:4px
}
.assistant{
 align-self:flex-start;background:#151e32;
 border:1px solid #27334e;
 border-bottom-left-radius:4px
}
#typing{color:#8c9ab7;padding:0 20px 10px}
footer{
 padding:14px;background:#101629;
 border-top:1px solid #26314b
}
form{display:flex;gap:10px;max-width:950px;margin:auto}
textarea{
 flex:1;resize:none;min-height:48px;max-height:140px;
 border:1px solid #34415e;border-radius:13px;
 background:#0b1120;color:white;padding:14px;
 font-size:15px;outline:none
}
button{
 border:0;border-radius:12px;padding:0 19px;
 color:white;background:linear-gradient(135deg,#168cff,#7445ee);
 font-weight:bold;cursor:pointer
}
button:disabled{opacity:.5}
.tools{display:flex;justify-content:space-between;
 max-width:950px;margin:9px auto 0;color:#8290ad;font-size:12px}
#reset{background:none;color:#aab8d5;padding:4px}
</style>
</head>
<body>
<header>
 <div class="logo">H</div>
 <div>
  <h2>Hermes 4 · 14B</h2>
  <small>CPU session · GitHub Actions</small>
 </div>
 <div id="status">● Online</div>
</header>

<main id="messages">
 <div class="msg assistant">
 Hello! I am Hermes 4. Your session is ready.
 How can I help you today?
 </div>
</main>

<div id="typing"></div>

<footer>
 <form id="form">
  <textarea id="input" placeholder="Message Hermes..." required></textarea>
  <button id="send">Send</button>
 </form>
 <div class="tools">
  <span>Hermes 4 · Temporary 60-minute session</span>
  <button id="reset" type="button">New conversation</button>
 </div>
</footer>

<script>
const messages=document.getElementById("messages");
const input=document.getElementById("input");
const send=document.getElementById("send");
const typing=document.getElementById("typing");

function addMessage(text,role){
 const el=document.createElement("div");
 el.className="msg "+role;
 el.textContent=text;
 messages.appendChild(el);
 messages.scrollTop=messages.scrollHeight;
}

document.getElementById("form").addEventListener("submit",async e=>{
 e.preventDefault();
 const text=input.value.trim();
 if(!text)return;

 addMessage(text,"user");
 input.value="";
 send.disabled=true;
 typing.textContent="Hermes is thinking...";

 try{
  const response=await fetch("/api/chat",{
   method:"POST",
   headers:{"Content-Type":"application/json"},
   body:JSON.stringify({message:text})
  });

  const data=await response.json();

  if(!response.ok)throw new Error(data.error||"Request failed");

  addMessage(data.reply,"assistant");

 }catch(err){
  addMessage("Error: "+err.message,"assistant");
 }

 typing.textContent="";
 send.disabled=false;
 input.focus();
});

document.getElementById("reset").addEventListener("click",async()=>{
 if(!confirm("Start a new conversation?"))return;
 const r=await fetch("/api/reset",{method:"POST"});
 if(r.ok){
  messages.innerHTML="";
  addMessage("New conversation started.","assistant");
 }
});

input.addEventListener("keydown",e=>{
 if(e.key==="Enter"&&!e.shiftKey){
  e.preventDefault();
  document.getElementById("form").requestSubmit();
 }
});
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):

    def log_message(self, *args):
        pass

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        item = cookie.get("hermes_session")
        return bool(item and item.value == SESSION_KEY)

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            return self.send_json(200, {"status": "ok"})

        if parsed.path == "/":
            params = parse_qs(parsed.query)
            key = params.get("key", [None])[0]

            if key == SESSION_KEY:
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header(
                    "Set-Cookie",
                    "hermes_session=" + SESSION_KEY +
                    "; HttpOnly; Secure; SameSite=Lax; Path=/"
                )
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if not self.authorized():
                return self.send_json(401, {
                    "error": "Open the session link provided by Pydroid."
                })

            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(404)

    def do_POST(self):
        if not self.authorized():
            return self.send_json(401, {"error": "Unauthorized"})

        if self.path == "/api/reset":
            with LOCK:
                HISTORY.clear()
            return self.send_json(200, {"status": "reset"})

        if self.path != "/api/chat":
            return self.send_error(404)

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 20000:
                return self.send_json(400, {"error": "Invalid message size"})

            data = json.loads(self.rfile.read(length))
            message = str(data.get("message", "")).strip()

            if not message:
                return self.send_json(400, {"error": "Empty message"})

            if len(message) > 8000:
                return self.send_json(400, {"error": "Message is too long"})

            with LOCK:
                HISTORY.append({
                    "role": "user",
                    "content": message
                })

                # Keep the system prompt and recent conversation.
                recent = HISTORY[-12:]

                payload = {
                    "model": "hermes-4",
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT}
                    ] + recent,
                    "temperature": 0.7,
                    "max_tokens": 400,
                    "stream": False
                }

                request = urllib.request.Request(
                    "http://127.0.0.1:8080/v1/chat/completions",
                    data=json.dumps(payload).encode(),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + LLAMA_API_KEY
                    },
                    method="POST"
                )

                try:
                    with urllib.request.urlopen(request, timeout=600) as r:
                        result = json.loads(r.read())

                    reply = result["choices"][0]["message"]["content"]

                except Exception:
                    HISTORY.pop()
                    raise

                HISTORY.append({
                    "role": "assistant",
                    "content": reply
                })

            return self.send_json(200, {"reply": reply})

        except Exception as e:
            return self.send_json(500, {"error": str(e)})


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("Hermes Web UI ready on port 8000")
    server.serve_forever()
