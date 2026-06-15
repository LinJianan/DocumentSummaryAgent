from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast
import tomllib


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.toml"


@dataclass(frozen=True)
class OpenAISettings:
    api_key: str
    base_url: str
    model: str


@dataclass(frozen=True)
class AppSettings:
    data_dir: Path
    export_dir: Path
    conversation_dir: Path


@dataclass(frozen=True)
class Settings:
    openai: OpenAISettings
    app: AppSettings


def load_settings(config_path: Path = DEFAULT_CONFIG_PATH) -> Settings:
    if not config_path.exists():
        raise FileNotFoundError(
            f"Missing config file: {config_path}. Copy config/config.example.toml "
            "to config/config.toml and fill in your API settings."
        )

    raw = cast(dict[str, object], tomllib.loads(config_path.read_text(encoding="utf-8")))
    openai_raw = _read_table(raw, "openai")
    app_raw = _read_table(raw, "app")

    api_key = _read_required_str(openai_raw, "api_key")
    base_url = _read_str(openai_raw, "base_url", "https://api.openai.com/v1")
    model = _read_required_str(openai_raw, "model")
    data_dir = _resolve_project_path(_read_str(app_raw, "data_dir", "data/library"))
    export_dir = _resolve_project_path(_read_str(app_raw, "export_dir", "exports"))
    conversation_dir = _resolve_project_path(
        _read_str(app_raw, "conversation_dir", "data/conversations")
    )

    return Settings(
        openai=OpenAISettings(api_key=api_key, base_url=base_url, model=model),
        app=AppSettings(
            data_dir=data_dir,
            export_dir=export_dir,
            conversation_dir=conversation_dir,
        ),
    )


def _read_required_str(table: Mapping[str, object], key: str) -> str:
    value = _read_str(table, key, "")
    if value == "" or value.startswith("YOUR_"):
        raise ValueError(f"Please set openai.{key} in config/config.toml.")
    return value


def _read_str(table: Mapping[str, object], key: str, default: str) -> str:
    value = table.get(key, default)
    if not isinstance(value, str):
        raise TypeError(f"Expected {key} to be a string.")
    return value


def _read_table(table: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = table.get(key, {})
    if not isinstance(value, dict):
        raise TypeError(f"Expected {key} to be a table.")
    return cast(dict[str, object], value)


def _resolve_project_path(path_text: str) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path
