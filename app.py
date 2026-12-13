"""
CollabCode - real-time collaborative code editor.

Run locally:
    pip install -r requirements.txt
    python app.py

Then open http://localhost:10000 in multiple browser tabs.
"""

import os
import re
import time
from collections import defaultdict, deque
from difflib import SequenceMatcher
from threading import Lock

from flask import Flask, render_template_string, request
from flask_socketio import SocketIO, emit, join_room

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-in-production")

socketio = SocketIO(
    app,
    cors_allowed_origins=os.environ.get("CORS_ALLOWED_ORIGINS", "*"),
    async_mode="threading",
)

MAX_CODE_LENGTH = 100_000
MAX_MESSAGE_LENGTH = 500
MAX_NAME_LENGTH = 30
MAX_ROOM_LENGTH = 50
MAX_HISTORY = 50
MAX_ACTIVITY = 30

# Each room has independent code and version history.
room_state = defaultdict(lambda: {
    "code": "# Welcome to CollabCode!\n# Start coding together here.\n\nprint('Hello, team!')",
    "language": "python",
})
room_versions = defaultdict(lambda: deque(maxlen=MAX_HISTORY))
connected_users = {}
state_lock = Lock()


HTML = r"""
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CollabCode — Live Editor</title>
  <script src="https://cdn.socket.io/4.7.5/socket.io.min.js"></script>
  <script src="https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js"></script>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b1020; --panel: #151e31; --panel-2: #0e1628;
      --border: #293752; --text: #e8eefb; --muted: #9aa9c2;
      --accent: #79aaff; --green: #79e6a1; --red: #ff8585;
    }
    * { box-sizing: border-box; }
    body { margin: 0; background: var(--bg); color: var(--text);
      font: 15px/1.5 Inter, system-ui, -apple-system, Segoe UI, sans-serif; }
    header { display:flex; justify-content:space-between; align-items:center;
      gap:16px; padding:16px 24px; background:#121b2d; border-bottom:1px solid var(--border); }
    h1 { margin:0; color:var(--accent); font-size:21px; }
    h2 { margin:0 0 12px; font-size:17px; }
    h3 { margin:18px 0 9px; font-size:15px; }
    .muted, .hint { color:var(--muted); font-size:13px; }
    #status { font-size:13px; color:var(--green); }
    main { display:grid; grid-template-columns:minmax(0, 1fr) 310px;
      gap:16px; padding:18px; max-width:1600px; margin:auto; }
    .panel { min-width:0; background:var(--panel); border:1px solid var(--border);
      border-radius:13px; padding:16px; margin-bottom:14px; }
    .roomline { display:flex; justify-content:space-between; gap:12px; margin-bottom:10px; }
    textarea, input { width:100%; border:1px solid var(--border); border-radius:8px;
      background:var(--panel-2); color:var(--text); padding:11px 12px; outline:none; }
    textarea:focus, input:focus { border-color:var(--accent); }
    #editor { min-height:440px; resize:vertical; font:14px/1.55 ui-monospace, SFMono-Regular, Consolas, monospace; tab-size:4; }
    button { border:0; border-radius:8px; padding:9px 13px; margin:7px 6px 0 0;
      color:#081326; background:var(--accent); font-weight:650; cursor:pointer; }
    button.secondary { background:#34445f; color:var(--text); }
    button:disabled { opacity:.55; cursor:not-allowed; }
    .toolbar { display:flex; flex-wrap:wrap; gap:4px; }
    #output { min-height:76px; max-height:220px; overflow:auto; white-space:pre-wrap;
      overflow-wrap:anywhere; background:var(--panel-2); color:var(--green);
      border:1px solid var(--border); border-radius:8px; padding:12px; }
    #chat, #reviews, #versions, #activity { max-height:260px; overflow:auto; }
    .entry, .activity-item { padding:9px 10px; margin:8px 0; background:var(--panel-2);
      border:1px solid var(--border); border-radius:8px; overflow-wrap:anywhere; }
    .entry strong, .activity-item strong { color:var(--accent); }
    .activity-item { border-left:3px solid var(--accent); }
    .entry small, .activity-item small { display:block; color:var(--muted); margin-top:3px; }
    #users { margin:0; padding-left:20px; }
    .inline-form { display:flex; gap:7px; }
    .inline-form input { min-width:0; }
    .inline-form button { flex-shrink:0; margin-top:0; }
    @media (max-width:850px) { main { grid-template-columns:1fr; } }
    @media (max-width:520px) { header { padding:13px 16px; } main { padding:12px; }
      .panel { padding:12px; } #editor { min-height:350px; } }
  </style>
</head>
<body>
<header>
  <h1>CollabCode</h1>
  <span id="status">Connecting…</span>
</header>

<main>
  <section class="panel">
    <div class="roomline">
      <div><h2>Collaborative code editor</h2><div class="muted">Room: <b id="roomLabel">general</b></div></div>
      <span class="hint" id="languageLabel">Python</span>
    </div>
    <textarea id="editor" spellcheck="false" aria-label="Code editor"></textarea>
    <div class="toolbar">
      <button id="runButton" type="button">▶ Run Python</button>
      <button id="saveButton" class="secondary" type="button">Save version</button>
      <button id="historyButton" class="secondary" type="button">Refresh history</button>
    </div>

    <h3>Output</h3>
    <pre id="output" aria-live="polite">Your program output will appear here.</pre>

    <h3>Version history</h3>
    <div id="versions" class="muted">No versions loaded.</div>
  </section>

  <aside>
    <section class="panel">
      <h2>Online members</h2>
      <ul id="users" class="muted"><li>Waiting for members…</li></ul>
    </section>

    <section class="panel">
      <h2>Live activity</h2>
      <div id="activity" class="muted">Waiting for team activity…</div>
    </section>

    <section class="panel">
      <h2>Team chat</h2>
      <div id="chat" class="muted"></div>
      <div class="inline-form">
        <input id="message" maxlength="500" placeholder="Type a message…" aria-label="Chat message">
        <button id="sendButton" type="button">Send</button>
      </div>
    </section>

    <section class="panel">
      <h2>Code review</h2>
      <div class="inline-form">
        <input id="review" maxlength="500" placeholder="Write a review comment…" aria-label="Review comment">
        <button id="reviewButton" type="button">Add</button>
      </div>
      <div id="reviews" class="muted"></div>
    </section>
  </aside>
</main>

<script>
(() => {
  "use strict";

  const socket = io();
  const editor = document.getElementById("editor");
  const params = new URLSearchParams(window.location.search);
  const room = (params.get("room") || "general").slice(0, 50);
  const requestedName = params.get("name");
  const name = (requestedName || window.prompt("Enter your name") || "Guest").trim().slice(0, 30) || "Guest";

  const status = document.getElementById("status");
  const output = document.getElementById("output");
  const chatBox = document.getElementById("chat");
  const versionsBox = document.getElementById("versions");
  const activityBox = document.getElementById("activity");
  const reviewsBox = document.getElementById("reviews");

  document.getElementById("roomLabel").textContent = room;
  let typingTimer = null;
  let applyingRemote = false;
  let pyodide = null;
  let versionsCache = [];

  function addEntry(container, author, message, timestamp) {
    const item = document.createElement("div");
    item.className = "entry";
    const heading = document.createElement("strong");
    heading.textContent = author + ": ";
    const body = document.createElement("span");
    body.textContent = message;
    item.append(heading, body);
    if (timestamp) {
      const time = document.createElement("small");
      time.textContent = timestamp;
      item.appendChild(time);
    }
    container.appendChild(item);
    container.scrollTop = container.scrollHeight;
  }

  socket.on("connect", () => {
    status.textContent = "Connected";
    socket.emit("join", { name, room });
  });

  socket.on("disconnect", () => {
    status.textContent = "Disconnected — reconnecting…";
  });

  socket.on("connect_error", () => {
    status.textContent = "Connection error";
  });

  socket.on("initial_code", (data) => {
    applyingRemote = true;
    editor.value = data.code || "";
    applyingRemote = false;
  });

  editor.addEventListener("input", () => {
    if (applyingRemote || !socket.connected) return;
    clearTimeout(typingTimer);
    typingTimer = setTimeout(() => {
      socket.emit("code_change", { code: editor.value });
    }, 180);
  });

  socket.on("code_change", (data) => {
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    applyingRemote = true;
    editor.value = data.code || "";
    editor.setSelectionRange(Math.min(start, editor.value.length), Math.min(end, editor.value.length));
    applyingRemote = false;
  });

  socket.on("members", (members) => {
    const list = document.getElementById("users");
    list.replaceChildren();
    if (!members.length) {
      const item = document.createElement("li");
      item.textContent = "No one else is online.";
      list.appendChild(item);
      return;
    }
    members.forEach((member) => {
      const item = document.createElement("li");
      item.textContent = "🟢 " + member;
      list.appendChild(item);
    });
  });

  socket.on("activity", (data) => {
    if (activityBox.classList.contains("muted")) {
      activityBox.textContent = "";
      activityBox.classList.remove("muted");
    }
    const card = document.createElement("div");
    card.className = "activity-item";
    const title = document.createElement("strong");
    title.textContent = "👤 " + data.name;
    const description = document.createElement("div");
    description.textContent = data.action + (data.lines.length ? " · Line(s): " + data.lines.join(", ") : "");
    const time = document.createElement("small");
    time.textContent = data.time;
    card.append(title, description, time);
    activityBox.prepend(card);
    while (activityBox.children.length > 30) activityBox.lastElementChild.remove();
  });

  function sendMessage() {
    const input = document.getElementById("message");
    const message = input.value.trim();
    if (!message) return;
    socket.emit("chat_message", { message });
    input.value = "";
  }

  document.getElementById("sendButton").addEventListener("click", sendMessage);
  document.getElementById("message").addEventListener("keydown", (event) => {
    if (event.key === "Enter") sendMessage();
  });

  socket.on("chat_message", (data) => {
    if (chatBox.classList.contains("muted")) {
      chatBox.textContent = "";
      chatBox.classList.remove("muted");
    }
    addEntry(chatBox, data.name, data.message, data.time);
  });

  function loadVersions() {
    socket.emit("get_versions");
  }

  document.getElementById("saveButton").addEventListener("click", () => socket.emit("save_version"));
  document.getElementById("historyButton").addEventListener("click", loadVersions);

  socket.on("versions", (list) => {
    versionsCache = list;
    versionsBox.replaceChildren();
    if (!list.length) {
      versionsBox.textContent = "No saved versions yet.";
      versionsBox.classList.add("muted");
      return;
    }
    versionsBox.classList.remove("muted");
    list.forEach((version, index) => {
      const row = document.createElement("div");
      row.className = "entry";
      const label = document.createElement("span");
      label.textContent = "Version " + (index + 1) + " — " + version.time + " ";
      const restore = document.createElement("button");
      restore.className = "secondary";
      restore.textContent = "Restore";
      restore.addEventListener("click", () => socket.emit("restore_version", { index }));
      row.append(label, restore);
      versionsBox.appendChild(row);
    });
  });

  document.getElementById("reviewButton").addEventListener("click", () => {
    const input = document.getElementById("review");
    const comment = input.value.trim();
    if (!comment) return;
    socket.emit("review_comment", { comment });
    input.value = "";
  });

  socket.on("review_comment", (data) => {
    if (reviewsBox.classList.contains("muted")) {
      reviewsBox.textContent = "";
      reviewsBox.classList.remove("muted");
    }
    addEntry(reviewsBox, data.name, data.comment, data.time);
  });

  async function runCode() {
    const button = document.getElementById("runButton");
    button.disabled = true;
    output.textContent = "Loading Python runtime…";
    try {
      if (!pyodide) pyodide = await loadPyodide();
      let captured = "";
      pyodide.setStdout({ batched: (text) => { captured += text + "\n"; } });
      pyodide.setStderr({ batched: (text) => { captured += text + "\n"; } });
      await pyodide.runPythonAsync(editor.value);
      output.textContent = captured || "Program executed successfully (no output).";
    } catch (error) {
      output.textContent = "Error: " + error.message;
    } finally {
      button.disabled = false;
    }
  }
  document.getElementById("runButton").addEventListener("click", runCode);

  socket.on("server_error", (data) => {
    output.textContent = data.message || "The server rejected that action.";
  });
  socket.on("version_saved", () => loadVersions());

  socket.on("connect", loadVersions);
})();
</script>
</body>
</html>
"""


def clean_text(value, limit, fallback=""):
    """Convert untrusted input to bounded plain text."""
    text = str(value if value is not None else "").strip()
    return text[:limit] or fallback


def get_room_state(room):
    """Return a room's state. Call while holding state_lock when mutating."""
    return room_state[room]


def update_members(room):
    members = [
        user["name"] for user in connected_users.values()
        if user["room"] == room
    ]
    socketio.emit("members", members, to=room)


@app.route("/")
def home():
    return render_template_string(HTML)


@socketio.on("join")
def handle_join(data):
    data = data if isinstance(data, dict) else {}
    room = clean_text(data.get("room"), MAX_ROOM_LENGTH, "general")
    name = clean_text(data.get("name"), MAX_NAME_LENGTH, "Guest")

    join_room(room)
    with state_lock:
        connected_users[request.sid] = {"name": name, "room": room}
        current_code = get_room_state(room)["code"]

    emit("initial_code", {"code": current_code}, to=request.sid)
    update_members(room)


@socketio.on("code_change")
def handle_code_change(data):
    data = data if isinstance(data, dict) else {}
    user = connected_users.get(request.sid)
    if not user:
        emit("server_error", {"message": "Join a room before editing."})
        return

    new_code = str(data.get("code", ""))
    if len(new_code) > MAX_CODE_LENGTH:
        emit("server_error", {"message": f"Code is limited to {MAX_CODE_LENGTH:,} characters."})
        return

    room = user["room"]
    with state_lock:
        state = get_room_state(room)
        old_code = state["code"]
        if old_code == new_code:
            return

        matcher = SequenceMatcher(None, old_code.splitlines(), new_code.splitlines(), autojunk=False)
        changed_lines = []
        action = "updated code"
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag == "insert":
                action = "added code"
                changed_lines.extend(range(j1 + 1, j2 + 1))
            elif tag == "delete":
                action = "removed code"
                changed_lines.append(i1 + 1)
            elif tag == "replace":
                action = "modified code"
                changed_lines.extend(range(j1 + 1, j2 + 1))

        state["code"] = new_code

    socketio.emit("code_change", {"code": new_code}, to=room, include_self=False)
    socketio.emit("activity", {
        "name": user["name"],
        "action": action,
        "lines": changed_lines[:10],
        "time": time.strftime("%H:%M:%S"),
    }, to=room)


@socketio.on("chat_message")
def handle_chat_message(data):
    user = connected_users.get(request.sid)
    if not user:
        return
    data = data if isinstance(data, dict) else {}
    message = clean_text(data.get("message"), MAX_MESSAGE_LENGTH)
    if not message:
        return
    socketio.emit("chat_message", {
        "name": user["name"],
        "message": message,
        "time": time.strftime("%H:%M:%S"),
    }, to=user["room"])


@socketio.on("save_version")
def handle_save_version(_data=None):
    user = connected_users.get(request.sid)
    if not user:
        return
    room = user["room"]
    with state_lock:
        code = get_room_state(room)["code"]
        history = room_versions[room]
        history.append({"code": code, "time": time.strftime("%H:%M:%S")})
        result = [{"time": version["time"]} for version in history]
    emit("versions", result)
    emit("version_saved")


@socketio.on("get_versions")
def handle_get_versions(_data=None):
    user = connected_users.get(request.sid)
    if not user:
        return
    with state_lock:
        result = [{"time": version["time"]} for version in room_versions[user["room"]]]
    emit("versions", result)


@socketio.on("restore_version")
def handle_restore_version(data):
    user = connected_users.get(request.sid)
    if not user:
        return
    data = data if isinstance(data, dict) else {}
    index = data.get("index")
    room = user["room"]

    with state_lock:
        history = room_versions[room]
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(history):
            emit("server_error", {"message": "That saved version does not exist."})
            return
        restored_code = history[index]["code"]
        get_room_state(room)["code"] = restored_code

    socketio.emit("code_change", {"code": restored_code}, to=room)
    socketio.emit("activity", {
        "name": user["name"],
        "action": "restored a saved version",
        "lines": [],
        "time": time.strftime("%H:%M:%S"),
    }, to=room)


@socketio.on("review_comment")
def handle_review_comment(data):
    user = connected_users.get(request.sid)
    if not user:
        return
    data = data if isinstance(data, dict) else {}
    comment = clean_text(data.get("comment"), MAX_MESSAGE_LENGTH)
    if not comment:
        return
    socketio.emit("review_comment", {
        "name": user["name"],
        "comment": comment,
        "time": time.strftime("%H:%M:%S"),
    }, to=user["room"])


@socketio.on("disconnect")
def handle_disconnect():
    with state_lock:
        user = connected_users.pop(request.sid, None)
    if user:
        update_members(user["room"])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    socketio.run(
        app,
        host="0.0.0.0",
        port=port,
        debug=os.environ.get("FLASK_DEBUG", "").lower() == "true",
        allow_unsafe_werkzeug=True,
    )
