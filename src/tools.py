from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    run: Callable[[str], str]


class LocalToolbox:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.tools = {
            "ls": Tool("ls", "List files under a relative directory.", self.ls),
            "cat": Tool("cat", "Read a whole text file.", self.cat),
            "head": Tool("head", "Read the first lines of a text file.", self.head),
            "tail": Tool("tail", "Read the last lines of a text file.", self.tail),
            "write": Tool("write", "Write text to a relative file path.", self.write),
        }

    def describe(self) -> str:
        return "\n".join(f"- {tool.name}: {tool.description}" for tool in self.tools.values())

    def run(self, tool_name: str, argument: str) -> str:
        tool = self.tools.get(tool_name)
        if tool is None:
            return f"Unknown tool: {tool_name}"
        return tool.run(argument)

    def ls(self, argument: str) -> str:
        path = self._resolve(argument or ".")
        if not path.exists():
            return f"Not found: {argument}"
        if path.is_file():
            return path.name
        return "\n".join(sorted(child.name + ("/" if child.is_dir() else "") for child in path.iterdir()))

    def cat(self, argument: str) -> str:
        path = self._resolve(argument)
        return path.read_text(encoding="utf-8")

    def head(self, argument: str) -> str:
        path, count = self._path_and_count(argument, default=20)
        return "\n".join(path.read_text(encoding="utf-8").splitlines()[:count])

    def tail(self, argument: str) -> str:
        path, count = self._path_and_count(argument, default=20)
        return "\n".join(path.read_text(encoding="utf-8").splitlines()[-count:])

    def write(self, argument: str) -> str:
        path_text, separator, content = argument.partition("\n")
        if separator == "":
            return "write expects: relative/path.txt\\ncontent"
        path = self._resolve(path_text)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"Wrote {path.relative_to(self.workspace)}"

    def _path_and_count(self, argument: str, default: int) -> tuple[Path, int]:
        raw_path, _, raw_count = argument.partition(" ")
        count = default
        if raw_count.strip().isdigit():
            count = int(raw_count.strip())
        return self._resolve(raw_path), count

    def _resolve(self, relative_path: str) -> Path:
        path = (self.workspace / relative_path.strip()).resolve()
        if self.workspace not in (path, *path.parents):
            raise ValueError("Tool access is limited to the configured workspace.")
        return path
