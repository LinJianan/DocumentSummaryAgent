from __future__ import annotations

from pathlib import Path

from src.config import Settings
from src.conversation import Conversation, ConversationStore, ConversationSummary
from src.library import DocumentLibrary
from src.llm import LlmClient
from src.models import ParsedDocument
from src.tools import LocalToolbox


class DocumentAgent:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.library = DocumentLibrary(settings.app.data_dir)
        self.conversations = ConversationStore(settings.app.conversation_dir)
        self.toolbox = LocalToolbox(settings.app.export_dir)
        self.llm = LlmClient(settings.openai)
        self.settings.app.export_dir.mkdir(parents=True, exist_ok=True)

    def ingest_pdf(self, path: Path) -> tuple[ParsedDocument, bool]:
        result = self.library.ingest_pdf(path)
        return result["document"], result["already_exists"]

    def list_conversations(self) -> list[ConversationSummary]:
        return self.conversations.list_summaries()

    def load_conversation(self, conversation_id: str) -> Conversation:
        return self.conversations.load(conversation_id)

    def answer(
        self,
        document: ParsedDocument,
        question: str,
        conversation_id: str | None,
    ) -> tuple[str, str]:
        conversation = self._conversation_for_question(document, question, conversation_id)
        self.conversations.append_message(conversation.conversation_id, "user", question)
        conversation = self.conversations.load(conversation.conversation_id)
        system_prompt = (
            "You are a document analysis agent. Answer from the parsed PDF content. "
            "If the document does not contain enough evidence, say so. "
            "You may suggest output file content in txt, md, or html formats when useful. "
            "Available local tools are MCP-style helpers, but the GUI currently executes file "
            f"writes through the app layer. Tools:\n{self.toolbox.describe()}"
        )
        user_prompt = (
            f"Document title: {document.title}\n"
            f"Source file: {document.source_name}\n"
            f"Pages: {document.page_count}\n\n"
            f"Conversation history:\n{_format_history(conversation)}\n\n"
            f"Parsed content:\n{_clip(document.full_text, 80_000)}\n\n"
            f"User question:\n{question}"
        )
        answer = self.llm.complete(system_prompt=system_prompt, user_prompt=user_prompt)
        self.conversations.append_message(conversation.conversation_id, "assistant", answer)
        return answer, conversation.conversation_id

    def export_answer(self, filename: str, content: str, conversation_id: str | None) -> str:
        arguments = f"{filename}\n{content}"
        return self.run_tool("write", arguments, conversation_id)

    def run_tool(self, tool_name: str, arguments: str, conversation_id: str | None) -> str:
        try:
            output = self.toolbox.run(tool_name, arguments)
        except (OSError, ValueError) as error:
            if conversation_id is not None:
                self.conversations.append_tool_call(
                    conversation_id=conversation_id,
                    tool_name=tool_name,
                    arguments=arguments,
                    output=f"ERROR: {error}",
                )
            raise
        if conversation_id is not None:
            self.conversations.append_tool_call(
                conversation_id=conversation_id,
                tool_name=tool_name,
                arguments=arguments,
                output=output,
            )
        return output

    def _conversation_for_question(
        self,
        document: ParsedDocument,
        question: str,
        conversation_id: str | None,
    ) -> Conversation:
        if conversation_id is None:
            return self.conversations.create(
                document_id=document.document_id,
                document_title=document.title,
                first_question=question,
            )
        conversation = self.conversations.load(conversation_id)
        if conversation.document_id != document.document_id:
            return self.conversations.create(
                document_id=document.document_id,
                document_title=document.title,
                first_question=question,
            )
        return conversation


def _clip(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n\n[Content clipped because it is too long.]"


def _format_history(conversation: Conversation) -> str:
    if not conversation.messages:
        return "(empty)"
    recent_messages = conversation.messages[-8:]
    return "\n".join(f"{message.role}: {_clip(message.content, 2_000)}" for message in recent_messages)
