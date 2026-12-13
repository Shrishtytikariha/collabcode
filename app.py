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
