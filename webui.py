#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可视化 Web UI：在浏览器里查看 PostgreSQL 对话历史（表格 + 用户筛选）。

启动后浏览器打开 http://127.0.0.1:<viewer_port>。
"""

import json
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import memory
from config import CONFIG

PORT = int(CONFIG["viewer_port"])


HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>聊天记录查看器</title>
<style>
  body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; margin: 20px; color: #222; }
  h2 { margin: 0 0 12px; }
  .toolbar { margin-bottom: 12px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  select, button { font-size: 14px; padding: 4px 10px; }
  table { border-collapse: collapse; width: 100%; font-size: 13px; }
  th, td { border: 1px solid #ddd; padding: 6px 10px; text-align: left; vertical-align: top; }
  th { background: #f5f5f5; position: sticky; top: 0; }
  td.content { white-space: pre-wrap; word-break: break-word; max-width: 560px; }
  td.id, td.session_id, td.seq, td.speaker, td.listener, td.time, td.batch { white-space: nowrap; }
  #summary { color: #666; font-size: 13px; }
</style>
</head>
<body>
<h2>聊天记录查看器</h2>
<div class="toolbar">
  <label>会话：<select id="userSelect"><option value="">全部</option></select></label>
  <button onclick="refresh()">刷新</button>
  <span id="summary"></span>
</div>
<table>
  <thead>
    <tr>
      <th>id</th><th>session_id</th><th>session_seq</th>
      <th>speaker_id</th><th>listener_id</th>
      <th>content</th><th>created_at</th><th>batch_id</th>
    </tr>
  </thead>
  <tbody id="tbody"></tbody>
</table>
<script>
async function loadUsers() {
  const resp = await fetch('/api/users');
  const users = await resp.json();
  const sel = document.getElementById('userSelect');
  const prev = sel.value;
  sel.innerHTML = '<option value="">全部</option>';
  for (const u of users) {
    const opt = document.createElement('option');
    opt.value = u.session_id;
    opt.textContent = u.session_id + '（' + u.count + ' 条）';
    sel.appendChild(opt);
  }
  sel.value = prev;
}
function esc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
async function refresh() {
  const uid = document.getElementById('userSelect').value;
  const url = uid ? '/api/messages?session_id=' + encodeURIComponent(uid) : '/api/messages';
  const resp = await fetch(url);
  const data = await resp.json();
  const tbody = document.getElementById('tbody');
  tbody.innerHTML = '';
  for (const m of data.messages) {
    const tr = document.createElement('tr');
    tr.innerHTML = '<td class="id">' + m.id + '</td>'
      + '<td class="session_id">' + esc(m.session_id) + '</td>'
      + '<td class="seq">' + m.session_seq + '</td>'
      + '<td class="speaker">' + esc(m.speaker_id) + '</td>'
      + '<td class="listener">' + esc(m.listener_id || '') + '</td>'
      + '<td class="content">' + esc(m.content) + '</td>'
      + '<td class="time">' + esc(m.created_at) + '</td>'
      + '<td class="batch">' + esc(m.batch_id || '') + '</td>';
    tbody.appendChild(tr);
  }
  document.getElementById('summary').textContent = '共 ' + data.messages.length + ' 条 · 更新于 ' + new Date().toLocaleTimeString();
}
document.getElementById('userSelect').addEventListener('change', refresh);
loadUsers();
refresh();
// SSE：服务端在数据变化时主动推送，收到就刷新（真·实时）
const es = new EventSource('/api/events');
es.onmessage = () => { loadUsers(); refresh(); };
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send(200, HTML, "text/html; charset=utf-8")
        elif parsed.path == "/api/users":
            users = [{"session_id": u, "count": c} for u, c in memory.list_sessions()]
            self._send(200, json.dumps(users, ensure_ascii=False), "application/json; charset=utf-8")
        elif parsed.path == "/api/messages":
            qs = parse_qs(parsed.query)
            uid = qs.get("session_id", [""])[0] or None
            rows = memory.query_messages(uid)
            self._send(200, json.dumps({"messages": rows}, ensure_ascii=False), "application/json; charset=utf-8")
        elif parsed.path == "/api/events":
            self._handle_sse()
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def _handle_sse(self):
        """SSE 长连接：数据版本号变化时推送 refresh 事件。"""
        self.protocol_version = "HTTP/1.1"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        last = memory.data_version
        try:
            # 连上先推一条，让客户端立刻刷新一次
            self.wfile.write(b"data: refresh\n\n")
            self.wfile.flush()
            while True:
                time.sleep(0.3)
                if memory.data_version != last:
                    last = memory.data_version
                    self.wfile.write(b"data: refresh\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass  # 客户端断开

    def log_message(self, *args):
        pass  # 关掉访问日志，避免刷屏


def start():
    """启动 Web UI 服务器（后台线程），返回 server 对象。"""
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def open_browser():
    """在默认浏览器打开 Web UI。"""
    webbrowser.open(f"http://127.0.0.1:{PORT}")
