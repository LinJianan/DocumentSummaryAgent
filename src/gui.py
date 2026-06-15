from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Protocol, cast

from src.agent import DocumentAgent
from src.config import load_settings
from src.conversation import Conversation, ConversationSummary
from src.models import ParsedDocument


class _WeightedPane(Protocol):
    def add(self, child: tk.Widget, *, weight: int = 0) -> None: ...


class _SelectableListbox(Protocol):
    def curselection(self) -> tuple[int, ...]: ...


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Document Summary Agent")
        self.geometry("980x680")
        self.minsize(820, 560)

        self.agent: DocumentAgent | None = None
        self.current_document: ParsedDocument | None = None
        self.current_conversation_id: str | None = None
        self.conversation_summaries: list[ConversationSummary] = []
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()

        self._build_ui()
        self._load_agent()
        self.after(100, self._poll_events)

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        top = ttk.Frame(self, padding=12)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)

        self.upload_button = ttk.Button(top, text="上传 PDF", command=self._select_pdf)
        self.upload_button.grid(row=0, column=0, padx=(0, 10))

        self.document_label = ttk.Label(top, text="尚未选择文档")
        self.document_label.grid(row=0, column=1, sticky="w")

        question_frame = ttk.Frame(self, padding=(12, 0, 12, 8))
        question_frame.grid(row=1, column=0, sticky="ew")
        question_frame.columnconfigure(0, weight=1)

        self.question_entry = ttk.Entry(question_frame)
        self.question_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.question_entry.bind("<Return>", lambda _event: self._ask())

        self.ask_button = ttk.Button(question_frame, text="提问", command=self._ask)
        self.ask_button.grid(row=0, column=1)

        body = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        body.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))

        left = ttk.Frame(body)
        left.rowconfigure(1, weight=1)
        left.rowconfigure(3, weight=1)
        left.columnconfigure(0, weight=1)
        ttk.Label(left, text="已解析文档").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.document_list = tk.Listbox(left, exportselection=False)
        self.document_list.grid(row=1, column=0, sticky="nsew")
        self.document_list.bind("<<ListboxSelect>>", self._select_existing_document)

        ttk.Label(left, text="历史对话").grid(row=2, column=0, sticky="w", pady=(12, 6))
        self.conversation_list = tk.Listbox(left, exportselection=False)
        self.conversation_list.grid(row=3, column=0, sticky="nsew")
        self.conversation_list.bind("<<ListboxSelect>>", self._select_existing_conversation)
        _add_weighted_pane(body, left, weight=1)

        right = ttk.Frame(body)
        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        ttk.Label(right, text="回答").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.answer_text = tk.Text(right, wrap="word", height=20)
        self.answer_text.grid(row=1, column=0, sticky="nsew")

        export_bar = ttk.Frame(right)
        export_bar.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        export_bar.columnconfigure(0, weight=1)
        self.export_name = ttk.Entry(export_bar)
        self.export_name.insert(0, "answer.md")
        self.export_name.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.export_button = ttk.Button(export_bar, text="导出回答", command=self._export_answer)
        self.export_button.grid(row=0, column=1)
        _add_weighted_pane(body, right, weight=3)

        self.status_label = ttk.Label(self, text="准备就绪", padding=(12, 0, 12, 8))
        self.status_label.grid(row=3, column=0, sticky="ew")

    def _load_agent(self) -> None:
        try:
            self.agent = DocumentAgent(load_settings())
        except (FileNotFoundError, ValueError, TypeError) as error:
            self._set_status(str(error))
            messagebox.showwarning("配置未完成", str(error))
            return
        self._refresh_documents()
        self._refresh_conversations()

    def _refresh_documents(self) -> None:
        if self.agent is None:
            return
        self.document_list.delete(0, tk.END)
        for document in self.agent.library.list_documents():
            self.document_list.insert(tk.END, f"{document.title} ({document.page_count} pages)")

    def _refresh_conversations(self) -> None:
        if self.agent is None:
            return
        self.conversation_summaries = self.agent.list_conversations()
        self.conversation_list.delete(0, tk.END)
        for summary in self.conversation_summaries:
            self.conversation_list.insert(
                tk.END,
                f"{summary.title} · {summary.document_title} · {summary.message_count} 条",
            )

    def _select_pdf(self) -> None:
        path_text = filedialog.askopenfilename(
            title="选择 PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if path_text:
            self._run_in_thread("ingest", Path(path_text))

    def _ask(self) -> None:
        question = self.question_entry.get().strip()
        if self.agent is None:
            messagebox.showwarning("配置未完成", "请先配置 config/config.toml。")
            return
        if self.current_document is None:
            messagebox.showinfo("请选择文档", "请先上传或选择一个已解析 PDF。")
            return
        if question == "":
            return
        self._set_status("正在请求模型...")
        self.ask_button.configure(state=tk.DISABLED)
        self._run_in_thread("answer", (self.current_document, question, self.current_conversation_id))

    def _export_answer(self) -> None:
        if self.agent is None:
            return
        content = self.answer_text.get("1.0", tk.END).strip()
        filename = self.export_name.get().strip()
        if content == "" or filename == "":
            return
        try:
            message = self.agent.export_answer(filename, content, self.current_conversation_id)
        except (OSError, ValueError) as error:
            messagebox.showerror("导出失败", str(error))
            return
        self._refresh_conversations()
        self._set_status(message)

    def _select_existing_document(self, _event: tk.Event[tk.Listbox]) -> None:
        if self.agent is None:
            return
        selection = _listbox_selection(self.document_list)
        if not selection:
            return
        documents = self.agent.library.list_documents()
        index = selection[0]
        if index < len(documents):
            document = documents[index]
            self.current_document = document
            self.current_conversation_id = None
            self.document_label.configure(text=document.source_name)
            self._set_status("已选择已解析文档，可以直接提问。")

    def _select_existing_conversation(self, _event: tk.Event[tk.Listbox]) -> None:
        if self.agent is None:
            return
        selection = _listbox_selection(self.conversation_list)
        if not selection:
            return
        index = selection[0]
        if index >= len(self.conversation_summaries):
            return
        summary = self.conversation_summaries[index]
        try:
            conversation = self.agent.load_conversation(summary.conversation_id)
            document = self.agent.library.load(conversation.document_id)
        except (OSError, ValueError) as error:
            messagebox.showerror("加载失败", str(error))
            return
        self.current_conversation_id = conversation.conversation_id
        self.current_document = document
        self.document_label.configure(text=f"{document.source_name} · 会话 {conversation.conversation_id[:8]}")
        self._render_conversation(conversation)
        self._set_status("已加载历史对话，可以继续提问。")

    def _run_in_thread(self, action: str, payload: object) -> None:
        thread = threading.Thread(target=self._worker, args=(action, payload), daemon=True)
        thread.start()

    def _worker(self, action: str, payload: object) -> None:
        try:
            if self.agent is None:
                raise RuntimeError("Agent is not configured.")
            if action == "ingest":
                path = payload
                if not isinstance(path, Path):
                    raise TypeError("Expected Path payload.")
                self.events.put(("ingest_done", self.agent.ingest_pdf(path)))
            elif action == "answer":
                answer_payload = _as_triple(payload)
                if answer_payload is None:
                    raise TypeError("Expected document and question payload.")
                document, question, conversation_id = answer_payload
                if not isinstance(document, ParsedDocument) or not isinstance(question, str):
                    raise TypeError("Expected document and question payload.")
                if conversation_id is not None and not isinstance(conversation_id, str):
                    raise TypeError("Expected document and question payload.")
                self.events.put(("answer_done", self.agent.answer(document, question, conversation_id)))
        except Exception as error:
            self.events.put(("error", error))

    def _poll_events(self) -> None:
        while True:
            try:
                event, payload = self.events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event, payload)
        self.after(100, self._poll_events)

    def _handle_event(self, event: str, payload: object) -> None:
        if event == "ingest_done":
            ingest_payload = _as_pair(payload)
            if ingest_payload is None:
                self._set_status("解析结果格式异常。")
                return
            document, already_exists = ingest_payload
            if isinstance(document, ParsedDocument) and isinstance(already_exists, bool):
                self.current_document = document
                self.document_label.configure(text=document.source_name)
                self._refresh_documents()
                message = "这个 PDF 已经解析过，可以直接提问。" if already_exists else "PDF 解析完成。"
                self._set_status(message)
        elif event == "answer_done":
            answer_payload = _as_pair(payload)
            if answer_payload is not None:
                answer, conversation_id = answer_payload
                if isinstance(answer, str) and isinstance(conversation_id, str):
                    self.current_conversation_id = conversation_id
                    if self.agent is not None:
                        self._render_conversation(self.agent.load_conversation(conversation_id))
                    else:
                        self.answer_text.delete("1.0", tk.END)
                        self.answer_text.insert(tk.END, answer)
                    self._refresh_conversations()
            self.ask_button.configure(state=tk.NORMAL)
            self._set_status("回答完成。")
        elif event == "error":
            self.ask_button.configure(state=tk.NORMAL)
            messagebox.showerror("运行失败", str(payload))
            self._set_status(str(payload))

    def _set_status(self, message: str) -> None:
        self.status_label.configure(text=message)

    def _render_conversation(self, conversation: Conversation) -> None:
        chunks: list[str] = []
        for message in conversation.messages:
            role = "我" if message.role == "user" else "助手"
            chunks.append(f"{role}：\n{message.content}")
        if conversation.tool_calls:
            chunks.append("\n工具调用：")
            for tool_call in conversation.tool_calls:
                chunks.append(
                    f"- {tool_call.tool_name}\n"
                    f"  arguments: {_clip_display(tool_call.arguments)}\n"
                    f"  output: {_clip_display(tool_call.output)}"
                )
        self.answer_text.delete("1.0", tk.END)
        self.answer_text.insert(tk.END, "\n\n".join(chunks))


def main() -> None:
    app = App()
    app.mainloop()


def _add_weighted_pane(pane: ttk.PanedWindow, child: tk.Widget, *, weight: int) -> None:
    cast(_WeightedPane, pane).add(child, weight=weight)


def _listbox_selection(listbox: tk.Listbox) -> tuple[int, ...]:
    return cast(_SelectableListbox, listbox).curselection()


def _as_pair(value: object) -> tuple[object, object] | None:
    if not isinstance(value, tuple):
        return None
    items = cast(tuple[object, ...], value)
    if len(items) != 2:
        return None
    return items[0], items[1]


def _as_triple(value: object) -> tuple[object, object, object] | None:
    if not isinstance(value, tuple):
        return None
    items = cast(tuple[object, ...], value)
    if len(items) != 3:
        return None
    return items[0], items[1], items[2]


def _clip_display(text: str, max_chars: int = 500) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "..."
