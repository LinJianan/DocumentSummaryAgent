from __future__ import annotations

from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import tempfile
from typing import cast
from typing_extensions import override
import webbrowser

from src.agent import DocumentAgent
from src.config import load_settings
from src.conversation import Conversation
from src.models import ParsedDocument


HOST = "127.0.0.1"
PORT = 8765


def main(host: str = HOST, port: int = PORT, open_browser: bool = True) -> None:
    agent = DocumentAgent(load_settings())
    handler = _make_handler(agent)
    server = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{port}"
    print(f"Document Summary Agent Web UI: {url}")
    if open_browser:
        webbrowser.open(url)
    server.serve_forever()


def _make_handler(agent: DocumentAgent) -> type[BaseHTTPRequestHandler]:
    class WebHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            try:
                if self.path == "/":
                    self._send_html(INDEX_HTML)
                elif self.path == "/api/documents":
                    documents = [_document_json(document) for document in agent.library.list_documents()]
                    self._send_json({"documents": documents})
                elif self.path == "/api/conversations":
                    summaries = [asdict(summary) for summary in agent.list_conversations()]
                    self._send_json({"conversations": summaries})
                elif self.path.startswith("/api/conversations/"):
                    conversation_id = self.path.removeprefix("/api/conversations/")
                    conversation = agent.load_conversation(conversation_id)
                    self._send_json({"conversation": _conversation_json(conversation)})
                else:
                    self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            except Exception as error:
                self._send_json({"error": str(error)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:
            try:
                if self.path == "/api/upload":
                    filename, content = self._read_multipart_file()
                    upload_path = _write_upload_temp(content, filename)
                    document, already_exists = agent.ingest_pdf(upload_path)
                    self._send_json(
                        {
                            "document": _document_json(document),
                            "already_exists": already_exists,
                        }
                    )
                elif self.path == "/api/ask":
                    payload = self._read_json_body()
                    document_id = _json_str(payload, "document_id")
                    question = _json_str(payload, "question")
                    conversation_id = _json_optional_str(payload, "conversation_id")
                    document = agent.library.load(document_id)
                    answer, new_conversation_id = agent.answer(document, question, conversation_id)
                    conversation = agent.load_conversation(new_conversation_id)
                    self._send_json(
                        {
                            "answer": answer,
                            "conversation_id": new_conversation_id,
                            "conversation": _conversation_json(conversation),
                        }
                    )
                elif self.path == "/api/export":
                    payload = self._read_json_body()
                    filename = _json_str(payload, "filename")
                    content = _json_str(payload, "content")
                    conversation_id = _json_optional_str(payload, "conversation_id")
                    output = agent.export_answer(filename, content, conversation_id)
                    self._send_json({"output": output})
                else:
                    self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            except Exception as error:
                self._send_json({"error": str(error)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        @override
        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

        def _read_json_body(self) -> dict[str, object]:
            length = _content_length(self.headers.get("Content-Length"))
            raw = self.rfile.read(length)
            value = json.loads(raw.decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("Expected JSON object.")
            return cast(dict[str, object], value)

        def _read_multipart_file(self) -> tuple[str, bytes]:
            content_type = self.headers.get("Content-Type", "")
            boundary = _multipart_boundary(content_type)
            length = _content_length(self.headers.get("Content-Length"))
            body = self.rfile.read(length)
            return _extract_multipart_file(body, boundary)

        def _send_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return WebHandler


def _content_length(value: str | None) -> int:
    if value is None or not value.isdigit():
        raise ValueError("Missing Content-Length.")
    return int(value)


def _multipart_boundary(content_type: str) -> str:
    match = re.search(r"boundary=(?P<boundary>[^;]+)", content_type)
    if match is None:
        raise ValueError("Missing multipart boundary.")
    return match.group("boundary").strip('"')


def _extract_multipart_file(body: bytes, boundary: str) -> tuple[str, bytes]:
    delimiter = b"--" + boundary.encode("utf-8")
    for raw_part in body.split(delimiter):
        part = raw_part.strip()
        if part in (b"", b"--"):
            continue
        header_blob, separator, content = part.partition(b"\r\n\r\n")
        if separator == b"":
            continue
        headers = header_blob.decode("utf-8", errors="replace").split("\r\n")
        disposition = next(
            (header for header in headers if header.lower().startswith("content-disposition:")),
            "",
        )
        fields = _content_disposition_fields(disposition)
        if fields.get("name") == "file":
            filename = fields.get("filename", "upload.pdf")
            clean_content = content.removesuffix(b"\r\n").removesuffix(b"--")
            return filename, clean_content
    raise ValueError("No uploaded file found.")


def _content_disposition_fields(disposition: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for part in disposition.split(";"):
        key, separator, value = part.strip().partition("=")
        if separator:
            fields[key] = value.strip('"')
    return fields


def _write_upload_temp(content: bytes, filename: str) -> Path:
    suffix = Path(filename).suffix or ".pdf"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as file:
        file.write(content)
        return Path(file.name)


def _json_str(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or value == "":
        raise ValueError(f"Expected string field: {key}")
    return value


def _json_optional_str(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"Expected optional string field: {key}")
    return value or None


def _document_json(document: ParsedDocument) -> dict[str, object]:
    return {
        "document_id": document.document_id,
        "title": document.title,
        "source_name": document.source_name,
        "page_count": document.page_count,
    }


def _conversation_json(conversation: Conversation) -> dict[str, object]:
    return {
        "conversation_id": conversation.conversation_id,
        "title": conversation.title,
        "document_id": conversation.document_id,
        "document_title": conversation.document_title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "messages": [asdict(message) for message in conversation.messages],
        "tool_calls": [asdict(tool_call) for tool_call in conversation.tool_calls],
    }


INDEX_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Document Summary Agent</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f7f7f4;
      --panel: #ffffff;
      --line: #d9d6cc;
      --text: #22251f;
      --muted: #676b5f;
      --accent: #0b6bcb;
      --accent-dark: #084f96;
      --ok: #22733f;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.5 "Segoe UI", "Microsoft YaHei", sans-serif;
    }
    .app {
      display: grid;
      grid-template-columns: 320px 1fr;
      min-height: 100vh;
    }
    aside {
      border-right: 1px solid var(--line);
      background: #fbfaf7;
      padding: 16px;
      overflow: auto;
    }
    main {
      display: grid;
      grid-template-rows: auto 1fr auto;
      min-width: 0;
      min-height: 100vh;
    }
    h1 { margin: 0 0 16px; font-size: 22px; }
    h2 { margin: 18px 0 8px; font-size: 14px; color: var(--muted); }
    button, input, textarea {
      font: inherit;
    }
    button {
      border: 1px solid var(--accent);
      background: var(--accent);
      color: white;
      border-radius: 6px;
      padding: 8px 12px;
      cursor: pointer;
    }
    button.secondary {
      background: var(--panel);
      color: var(--accent);
    }
    button:disabled { opacity: .55; cursor: wait; }
    input[type="file"], input[type="text"], textarea {
      width: 100%;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: white;
      padding: 9px 10px;
    }
    .list {
      display: grid;
      gap: 8px;
    }
    .item {
      width: 100%;
      text-align: left;
      border: 1px solid var(--line);
      background: var(--panel);
      color: var(--text);
    }
    .item.active {
      border-color: var(--accent);
      box-shadow: inset 3px 0 0 var(--accent);
    }
    .topbar {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--line);
      padding: 14px 18px;
      background: var(--panel);
    }
    .status { color: var(--muted); }
    .chat {
      overflow: auto;
      padding: 18px;
    }
    .message {
      max-width: 920px;
      margin: 0 0 14px;
      padding: 12px 14px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: var(--panel);
      white-space: pre-wrap;
    }
    .message.user {
      margin-left: auto;
      border-color: #bad4f0;
      background: #f0f7ff;
    }
    .role {
      margin-bottom: 6px;
      color: var(--muted);
      font-size: 12px;
    }
    .composer {
      border-top: 1px solid var(--line);
      padding: 14px 18px;
      background: var(--panel);
      display: grid;
      gap: 10px;
    }
    .row {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 10px;
      align-items: center;
    }
    .export {
      display: grid;
      grid-template-columns: minmax(160px, 260px) auto;
      gap: 10px;
    }
    @media (max-width: 780px) {
      .app { grid-template-columns: 1fr; }
      aside { border-right: 0; border-bottom: 1px solid var(--line); max-height: 45vh; }
      main { min-height: 55vh; }
      .topbar, .row, .export { grid-template-columns: 1fr; display: grid; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <h1>文档助手</h1>
      <input id="file" type="file" accept="application/pdf,.pdf" />
      <button id="upload" style="width:100%; margin-top:10px;">上传并解析</button>
      <h2>已解析文档</h2>
      <div id="documents" class="list"></div>
      <h2>历史对话</h2>
      <div id="conversations" class="list"></div>
    </aside>
    <main>
      <div class="topbar">
        <strong id="current">尚未选择文档</strong>
        <span id="status" class="status">准备就绪</span>
      </div>
      <section id="chat" class="chat"></section>
      <section class="composer">
        <div class="row">
          <textarea id="question" rows="3" placeholder="输入你的问题"></textarea>
          <button id="ask">提问</button>
        </div>
        <div class="export">
          <input id="exportName" type="text" value="answer.md" />
          <button id="export" class="secondary">导出当前回答</button>
        </div>
      </section>
    </main>
  </div>
  <script>
    let selectedDocumentId = null;
    let selectedConversationId = null;
    let lastAnswer = "";

    const $ = (id) => document.getElementById(id);

    async function api(path, options = {}) {
      const response = await fetch(path, options);
      const data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || "请求失败");
      return data;
    }

    function setStatus(text) { $("status").textContent = text; }

    function renderMessages(messages) {
      const chat = $("chat");
      chat.innerHTML = "";
      for (const message of messages) {
        const node = document.createElement("div");
        node.className = `message ${message.role}`;
        node.innerHTML = `<div class="role">${message.role === "user" ? "我" : "助手"}</div>${escapeHtml(message.content)}`;
        chat.appendChild(node);
      }
      chat.scrollTop = chat.scrollHeight;
    }

    function escapeHtml(text) {
      return text.replace(/[&<>"']/g, (char) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
      })[char]);
    }

    async function refreshDocuments() {
      const data = await api("/api/documents");
      const box = $("documents");
      box.innerHTML = "";
      for (const documentInfo of data.documents) {
        const button = document.createElement("button");
        button.className = "item";
        button.textContent = `${documentInfo.title} (${documentInfo.page_count} 页)`;
        button.onclick = () => {
          selectedDocumentId = documentInfo.document_id;
          selectedConversationId = null;
          $("current").textContent = documentInfo.source_name;
          renderMessages([]);
          setStatus("已选择文档，可以开始提问");
        };
        box.appendChild(button);
      }
    }

    async function refreshConversations() {
      const data = await api("/api/conversations");
      const box = $("conversations");
      box.innerHTML = "";
      for (const item of data.conversations) {
        const button = document.createElement("button");
        button.className = "item";
        button.textContent = `${item.title} · ${item.document_title}`;
        button.onclick = async () => {
          const loaded = await api(`/api/conversations/${item.conversation_id}`);
          const conversation = loaded.conversation;
          selectedConversationId = conversation.conversation_id;
          selectedDocumentId = conversation.document_id;
          $("current").textContent = `${conversation.document_title} · ${conversation.conversation_id.slice(0, 8)}`;
          renderMessages(conversation.messages);
          const assistantMessages = conversation.messages.filter((message) => message.role === "assistant");
          lastAnswer = assistantMessages.length ? assistantMessages[assistantMessages.length - 1].content : "";
          setStatus("已加载历史对话");
        };
        box.appendChild(button);
      }
    }

    $("upload").onclick = async () => {
      const file = $("file").files[0];
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      $("upload").disabled = true;
      setStatus("正在解析 PDF...");
      try {
        const data = await api("/api/upload", { method: "POST", body: form });
        selectedDocumentId = data.document.document_id;
        selectedConversationId = null;
        $("current").textContent = data.document.source_name;
        renderMessages([]);
        await refreshDocuments();
        setStatus(data.already_exists ? "这个 PDF 已解析过，可以直接提问" : "PDF 解析完成");
      } catch (error) {
        setStatus(error.message);
      } finally {
        $("upload").disabled = false;
      }
    };

    $("ask").onclick = async () => {
      const question = $("question").value.trim();
      if (!selectedDocumentId || !question) return;
      $("ask").disabled = true;
      setStatus("正在请求模型...");
      try {
        const data = await api("/api/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            document_id: selectedDocumentId,
            question,
            conversation_id: selectedConversationId
          })
        });
        selectedConversationId = data.conversation_id;
        lastAnswer = data.answer;
        $("question").value = "";
        renderMessages(data.conversation.messages);
        await refreshConversations();
        setStatus("回答完成");
      } catch (error) {
        setStatus(error.message);
      } finally {
        $("ask").disabled = false;
      }
    };

    $("export").onclick = async () => {
      if (!lastAnswer) return;
      try {
        const data = await api("/api/export", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            filename: $("exportName").value,
            content: lastAnswer,
            conversation_id: selectedConversationId
          })
        });
        await refreshConversations();
        setStatus(data.output);
      } catch (error) {
        setStatus(error.message);
      }
    };

    refreshDocuments().catch((error) => setStatus(error.message));
    refreshConversations().catch((error) => setStatus(error.message));
  </script>
</body>
</html>
"""
