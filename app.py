
import os
import time

from flask import Flask, request, render_template_string
from flask_socketio import SocketIO, emit, join_room

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "collabcode-demo-change-this"
)

socketio = SocketIO(
    app,
    cors_allowed_origins="*",
    async_mode="threading"
)

users = {}
messages = []
versions = []

shared_code = {
    "code": "# Welcome to CollabCode!\n"
            "# Start coding together here.\n\n"
            "print('Hello, team!')",
    "language": "python"
}

# Keep your existing HTML interface here.
# Paste the complete HTML string from your original app.py
# between the triple quotes below.

HTML = r"""
<!DOCTYPE html>
<html>
<head>
<title>CollabCode - Live Editor</title>
<script src="https://cdn.socket.io/4.7.5/socket.io.min.js"></script>
<script src="https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js"></script>
<style>
*{box-sizing:border-box}
body{margin:0;background:#101522;color:#e8edf7;font-family:Arial}
header{padding:17px 25px;background:#171f30;display:flex;justify-content:space-between}
h2{margin:0;color:#79aaff}
main{display:grid;grid-template-columns:1fr 280px;gap:15px;padding:18px}
.panel{background:#192337;border-radius:12px;padding:15px}
textarea{width:100%;height:430px;background:#0c1220;color:#d9e5ff;
border:1px solid #35445e;border-radius:8px;padding:15px;
font-family:Consolas,monospace;font-size:15px;resize:vertical}
input,button{padding:10px;border-radius:7px;border:0;margin-top:7px}
input{width:100%;background:#0c1220;color:white}
button{background:#5288ee;color:white;cursor:pointer}
#chat{height:220px;overflow:auto;background:#0c1220;padding:10px;border-radius:8px}
.small{color:#aab7ca;font-size:13px}
#users{line-height:2}
@media(max-width:700px){main{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
<h2> CollabCode</h2>
<span id="status">Connecting...</span>
</header>
<main>
<section class="panel">
<h3>Collaborative Code Editor</h3>
<div class="small">Room: <b id="roomLabel">general</b></div>
<textarea id="editor" spellcheck="false"></textarea>

<br>

<button onclick="runCode()">▶ Run Code</button>
<button onclick="saveVersion()">Save Version</button>

<h3>Output</h3>
<pre id="output" style="
background:#0c1220;
color:#79e6a1;
padding:15px;
border-radius:8px;
min-height:80px;
white-space:pre-wrap;
"></pre>
<button onclick="showVersions()">Version History</button>
<h3>Version History</h3>
<div id="versions" class="small"></div>
</section>
<aside>
<div class="panel">
<h3> Online Members</h3>
<div id="users"></div>
</div>
<br>
<div class="panel">
<h3> Team Chat</h3>
<div id="chat"></div>
<input id="message" placeholder="Type a message...">
<button onclick="sendMessage()">Send</button>
</div>
<br>
<div class="panel">
<h3> Code Review</h3>
<input id="review" placeholder="Write a review comment">
<button onclick="sendReview()">Add Comment</button>
<div id="reviews"></div>
</div>
</aside>
</main>
<script>
const socket = io();
const editor = document.getElementById("editor");
const params = new URLSearchParams(location.search);
const room = params.get("room") || "general";
const name = params.get("name") || prompt("Enter your name") || "Guest";
document.getElementById("roomLabel").textContent = room;

let typingTimer;
let applyingRemote = false;

socket.on("connect",()=>{
 document.getElementById("status").textContent=" Connected";
 socket.emit("join",{name,room});
});

socket.on("initial_code",data=>{
 applyingRemote=true;
 editor.value=data.code;
 applyingRemote=false;
});

editor.addEventListener("input",()=>{
 if(!applyingRemote){
  clearTimeout(typingTimer);
  typingTimer=setTimeout(()=>{
   socket.emit("code_change",{code:editor.value,room});
  },150);
 }
});

socket.on("code_change",data=>{
 applyingRemote=true;
 const start=editor.selectionStart;
 const end=editor.selectionEnd;
 editor.value=data.code;
 editor.setSelectionRange(Math.min(start,editor.value.length),
                          Math.min(end,editor.value.length));
 applyingRemote=false;
});

socket.on("members",list=>{
 document.getElementById("users").innerHTML=
 list.map(x=>"🟢 "+escapeHTML(x)).join("<br>");
});

function escapeHTML(s){
 return String(s).replace(/[&<>"']/g,c=>({
 "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
 }[c]));
}
let pyodide = null;

async function runCode() {
    const output = document.getElementById("output");
    const code = editor.value;

    output.textContent = "Running...";

    try {
        if (!pyodide) {
            pyodide = await loadPyodide();
        }

        let result = "";

        pyodide.setStdout({
            batched: (text) => {
                result += text + "\n";
            }
        });

        pyodide.setStderr({
            batched: (text) => {
                result += text + "\n";
            }
        });

        await pyodide.runPythonAsync(code);

        output.textContent = result || "Program executed successfully.";

    } catch (error) {
        output.textContent = "Error: " + error.message;
    }
}
function sendMessage(){
 const el=document.getElementById("message");
 if(el.value.trim()){
  socket.emit("chat_message",{message:el.value,room});
  el.value="";
 }
}

document.getElementById("message").addEventListener("keydown",e=>{
 if(e.key==="Enter")sendMessage();
});

socket.on("chat_message",data=>{
 const box=document.getElementById("chat");
 box.innerHTML+="<p><b>"+escapeHTML(data.name)+
 ":</b> "+escapeHTML(data.message)+"</p>";
 box.scrollTop=box.scrollHeight;
});

function saveVersion(){
 socket.emit("save_version",{room});
}

function showVersions(){
 socket.emit("get_versions",{room});
}

socket.on("versions",list=>{
 document.getElementById("versions").innerHTML=list.map(
 (v,i)=>"<p>Version "+(i+1)+" — "+escapeHTML(v.time)+
 " <button onclick='restoreVersion("+i+")'>Restore</button></p>"
 ).join("");
});

function restoreVersion(i){
 socket.emit("restore_version",{room,index:i});
}

function sendReview(){
 const el=document.getElementById("review");
 if(el.value.trim()){
  socket.emit("review_comment",{room,comment:el.value});
  el.value="";
 }
}

socket.on("review_comment",data=>{
 document.getElementById("reviews").innerHTML+="<p>💡 <b>"+
 escapeHTML(data.name)+":</b> "+escapeHTML(data.comment)+"</p>";
});
</script>
</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


def update_members(room):
    names = [
        u["name"] for u in users.values()
        if u["room"] == room
    ]
    socketio.emit("members", names, to=room)


@socketio.on("join")
def join(data):
    room = str(data.get("room", "general"))[:50]
    name = str(data.get("name", "Guest"))[:30]

    join_room(room)

    users[request.sid] = {
        "name": name,
        "room": room
    }

    emit("initial_code", shared_code, to=request.sid)
    update_members(room)


@socketio.on("code_change")
def code_change(data):
    shared_code["code"] = str(data.get("code", ""))
    socketio.emit(
        "code_change",
        {"code": shared_code["code"]},
        to=data.get("room"),
        include_self=False
    )


@socketio.on("chat_message")
def chat_message(data):
    user = users.get(request.sid, {"name": "Guest"})

    socketio.emit("chat_message", {
        "name": user["name"],
        "message": str(data.get("message", ""))[:500]
    }, to=data.get("room"))


@socketio.on("save_version")
def save_version(data):
    room = data.get("room", "general")

    versions.append({
        "code": shared_code["code"],
        "room": room,
        "time": time.strftime("%H:%M:%S")
    })

    emit("versions", [
        {"time": v["time"]}
        for v in versions if v["room"] == room
    ])


@socketio.on("get_versions")
def get_versions(data):
    room = data.get("room", "general")

    result = [
        {"time": v["time"]}
        for v in versions if v["room"] == room
    ]

    emit("versions", result)


@socketio.on("restore_version")
def restore_version(data):
    room = data.get("room", "general")
    room_versions = [
        v for v in versions if v["room"] == room
    ]

    index = data.get("index", -1)

    if isinstance(index, int) and 0 <= index < len(room_versions):
        shared_code["code"] = room_versions[index]["code"]

        socketio.emit(
            "code_change",
            {"code": shared_code["code"]},
            to=room
        )


@socketio.on("review_comment")
def review_comment(data):
    user = users.get(request.sid, {"name": "Guest"})

    socketio.emit("review_comment", {
        "name": user["name"],
        "comment": str(data.get("comment", ""))[:500]
    }, to=data.get("room"))


@socketio.on("disconnect")
def disconnect():
    user = users.pop(request.sid, None)

    if user:
        update_members(user["room"])


if __name__ == "__main__":
    socketio.run(
        app,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000)),
        allow_unsafe_werkzeug=True
    )
