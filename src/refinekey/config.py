"""Loading and validating RefineKey's user-editable TOML configuration."""

from __future__ import annotations

import importlib
import os
import shutil
import sys
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

tomllib = importlib.import_module("tomllib" if sys.version_info >= (3, 11) else "tomli")


@dataclass(frozen=True)
class Entry:
    prompt: str
    name: str | None = None
    hotkey: str | None = None


@dataclass(frozen=True)
class Config:
    entries: tuple[Entry, ...]
    menu_hotkey: str
    openai_api_key: str | None = None
    service_base_url: str | None = None
    service_api_key: str | None = None
    service_model: str = "fast"
    service_api_type: str = "chat_completions"


def default_config_path() -> Path:
    """Return the platform's conventional per-user configuration path."""
    if sys.platform == "win32":
        appdata = os.getenv("APPDATA")
        if not appdata:
            raise RuntimeError("APPDATA is not set; pass --config with a config file path")
        return Path(appdata) / "RefineKey" / "config.toml"
    if sys.platform.startswith("linux"):
        config_home = os.getenv("XDG_CONFIG_HOME")
        base = Path(config_home).expanduser() if config_home else Path.home() / ".config"
        return base / "refinekey" / "config.toml"
    raise RuntimeError(f"Unsupported platform {sys.platform!r}; pass --config with a config file path")


def copy_default_config(destination: Path | None = None, *, overwrite: bool = False) -> Path:
    """Install the bundled configuration template and return its destination."""
    destination = destination or default_config_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        raise RuntimeError(f"Configuration already exists at {destination}; use --force to replace it")
    template = files("refinekey").joinpath("config.example.toml")
    with template.open("rb") as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target)
    return destination


def _text(value: object, field: str, *, required: bool = False) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        qualifier = "a non-empty string" if required else "a non-empty string when provided"
        raise RuntimeError(f"Configuration value '{field}' must be {qualifier}")
    return value.strip()


def _validate_service_base_url(base_url: str | None) -> str | None:
    if base_url is None:
        return None
    normalized = base_url.rstrip("/")
    if normalized.endswith("/chat/completions") or normalized.endswith("/responses"):
        raise RuntimeError(
            "Configuration value 'service.base_url' must be the API root (for example 'https://example.com/v1'), not a specific endpoint"
        )
    return base_url


def load_config(path: Path | None = None) -> Config:
    config_path = path or default_config_path()
    try:
        with config_path.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError as exc:
        raise RuntimeError(f"Configuration not found at {config_path}. Run 'refinekey copy-config'.") from exc
    except tomllib.TOMLDecodeError as exc:
        raise RuntimeError(f"Invalid TOML in {config_path}: {exc}") from exc

    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list) or not raw_entries:
        raise RuntimeError("Configuration value 'entries' must be a non-empty list")
    entries: list[Entry] = []
    for index, raw in enumerate(raw_entries, 1):
        if not isinstance(raw, dict):
            raise RuntimeError(f"Configuration entry {index} must be a table")
        prompt = _text(raw.get("prompt"), f"entries[{index}].prompt", required=True)
        name = _text(raw.get("name"), f"entries[{index}].name")
        hotkey = _text(raw.get("hotkey"), f"entries[{index}].hotkey")
        if name is None and hotkey is None:
            raise RuntimeError(f"Configuration entry {index} must have a name, a hotkey, or both")
        assert prompt is not None
        entries.append(Entry(prompt=prompt, name=name, hotkey=hotkey))

    menu = data.get("menu")
    if not isinstance(menu, dict):
        raise RuntimeError("Configuration table 'menu' is required")
    menu_hotkey = _text(menu.get("hotkey"), "menu.hotkey", required=True)
    assert menu_hotkey is not None
    hotkeys = [entry.hotkey for entry in entries if entry.hotkey] + [menu_hotkey]
    if len(set(hotkeys)) != len(hotkeys):
        raise RuntimeError("Keyboard shortcuts must be unique")

    openai = data.get("openai")
    if openai is not None and not isinstance(openai, dict):
        raise RuntimeError("Configuration table 'openai' must be a table when provided")
    openai_api_key = _text(
        openai.get("api_key") if openai is not None else None,
        "openai.api_key",
    )
    
    service = data.get("service")
    if service is not None and not isinstance(service, dict):
        raise RuntimeError("Configuration table 'service' must be a table when provided")
    service_base_url = _text(
        service.get("base_url") if service is not None else None,
        "service.base_url",
    )
    service_base_url = _validate_service_base_url(service_base_url)
    service_api_key = _text(
        service.get("api_key") if service is not None else None,
        "service.api_key",
    )
    service_model = _text(
        service.get("model") if service is not None else None,
        "service.model",
    ) or "fast"
    service_api_type = _text(
        service.get("api_type") if service is not None else None,
        "service.api_type",
    ) or "chat_completions"
    if service_api_type not in {"chat_completions", "responses"}:
        raise RuntimeError(
            "Configuration value 'service.api_type' must be 'chat_completions' or 'responses'"
        )
    
    return Config(
        entries=tuple(entries),
        menu_hotkey=menu_hotkey,
        openai_api_key=openai_api_key,
        service_base_url=service_base_url,
        service_api_key=service_api_key,
        service_model=service_model,
        service_api_type=service_api_type,
    )
