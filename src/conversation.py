from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
import json
from typing import Literal, cast
from uuid import uuid4


MessageRole = Literal["user", "assistant"]


@dataclass(frozen=True)
class ConversationMessage:
    role: MessageRole
    content: str
    created_at: str


@dataclass(frozen=True)
class ToolCallRecord:
    tool_name: str
    arguments: str
    output: str
    created_at: str


@dataclass(frozen=True)
class Conversation:
    conversation_id: str
    title: str
    document_id: str
    document_title: str
    created_at: str
    updated_at: str
    messages: tuple[ConversationMessage, ...]
    tool_calls: tuple[ToolCallRecord, ...]


@dataclass(frozen=True)
class ConversationSummary:
    conversation_id: str
    title: str
    document_id: str
    document_title: str
    updated_at: str
    message_count: int


class ConversationStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, document_id: str, document_title: str, first_question: str) -> Conversation:
        now = _now()
        conversation = Conversation(
            conversation_id=uuid4().hex,
            title=_make_title(first_question),
            document_id=document_id,
            document_title=document_title,
            created_at=now,
            updated_at=now,
            messages=(),
            tool_calls=(),
        )
        self.save(conversation)
        return conversation

    def load(self, conversation_id: str) -> Conversation:
        return _conversation_from_json(_read_json_object(self._path(conversation_id)))

    def save(self, conversation: Conversation) -> None:
        _write_json(self._path(conversation.conversation_id), _conversation_to_json(conversation))

    def append_message(
        self,
        conversation_id: str,
        role: MessageRole,
        content: str,
    ) -> Conversation:
        conversation = self.load(conversation_id)
        now = _now()
        updated = Conversation(
            conversation_id=conversation.conversation_id,
            title=conversation.title,
            document_id=conversation.document_id,
            document_title=conversation.document_title,
            created_at=conversation.created_at,
            updated_at=now,
            messages=(
                *conversation.messages,
                ConversationMessage(role=role, content=content, created_at=now),
            ),
            tool_calls=conversation.tool_calls,
        )
        self.save(updated)
        return updated

    def append_tool_call(
        self,
        conversation_id: str,
        tool_name: str,
        arguments: str,
        output: str,
    ) -> Conversation:
        conversation = self.load(conversation_id)
        now = _now()
        updated = Conversation(
            conversation_id=conversation.conversation_id,
            title=conversation.title,
            document_id=conversation.document_id,
            document_title=conversation.document_title,
            created_at=conversation.created_at,
            updated_at=now,
            messages=conversation.messages,
            tool_calls=(
                *conversation.tool_calls,
                ToolCallRecord(
                    tool_name=tool_name,
                    arguments=arguments,
                    output=output,
                    created_at=now,
                ),
            ),
        )
        self.save(updated)
        return updated

    def list_summaries(self) -> list[ConversationSummary]:
        summaries: list[ConversationSummary] = []
        for path in sorted(self.root.glob("*.json")):
            conversation = _conversation_from_json(_read_json_object(path))
            summaries.append(
                ConversationSummary(
                    conversation_id=conversation.conversation_id,
                    title=conversation.title,
                    document_id=conversation.document_id,
                    document_title=conversation.document_title,
                    updated_at=conversation.updated_at,
                    message_count=len(conversation.messages),
                )
            )
        return sorted(summaries, key=lambda item: item.updated_at, reverse=True)

    def _path(self, conversation_id: str) -> Path:
        if not conversation_id.isalnum():
            raise ValueError("Invalid conversation id.")
        return self.root / f"{conversation_id}.json"


def _now() -> str:
    return datetime.now(tz=UTC).isoformat()


def _make_title(first_question: str) -> str:
    compact = " ".join(first_question.split())
    if compact == "":
        return "新对话"
    return compact[:40]


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json_object(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return cast(dict[str, object], value)


def _conversation_to_json(conversation: Conversation) -> dict[str, object]:
    return cast(dict[str, object], asdict(conversation))


def _conversation_from_json(data: dict[str, object]) -> Conversation:
    messages = _read_list(data, "messages")
    tool_calls = _read_list(data, "tool_calls")
    return Conversation(
        conversation_id=_read_str(data, "conversation_id"),
        title=_read_str(data, "title"),
        document_id=_read_str(data, "document_id"),
        document_title=_read_str(data, "document_title"),
        created_at=_read_str(data, "created_at"),
        updated_at=_read_str(data, "updated_at"),
        messages=tuple(_message_from_json(item) for item in _dict_items(messages)),
        tool_calls=tuple(_tool_call_from_json(item) for item in _dict_items(tool_calls)),
    )


def _message_from_json(data: dict[str, object]) -> ConversationMessage:
    role = _read_str(data, "role")
    if role not in ("user", "assistant"):
        raise ValueError(f"Invalid message role: {role}")
    return ConversationMessage(
        role=role,
        content=_read_str(data, "content"),
        created_at=_read_str(data, "created_at"),
    )


def _tool_call_from_json(data: dict[str, object]) -> ToolCallRecord:
    return ToolCallRecord(
        tool_name=_read_str(data, "tool_name"),
        arguments=_read_str(data, "arguments"),
        output=_read_str(data, "output"),
        created_at=_read_str(data, "created_at"),
    )


def _read_str(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Expected string key {key}")
    return value


def _read_list(data: dict[str, object], key: str) -> list[object]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"Expected list key {key}")
    return cast(list[object], value)


def _dict_items(items: list[object]) -> tuple[dict[str, object], ...]:
    dicts: list[dict[str, object]] = []
    for item in items:
        if isinstance(item, dict):
            dicts.append(cast(dict[str, object], item))
    return tuple(dicts)
