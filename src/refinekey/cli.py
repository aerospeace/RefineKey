"""RefineKey hotkey-daemon command-line workflow."""

from __future__ import annotations

import argparse
import importlib
import logging
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, Iterator

from . import keyboard
from .clipboard import LinuxClipboard, WindowsClipboard, platform_clipboard
from .config import Config, Entry, copy_default_config, load_config
from .hotkey import monitor
from .menu import show_context_menu
from .openai_client import check_api_access, preview_refinement, refine_text
from .service_client import ServiceConfig, check_api_access as check_service_access, preview_refinement as preview_service_refinement, refine_text as service_refine_text

MUTEX_NAME = "Local\\RefineKeyClipboardMutex"
PASTE_SETTLE_SECONDS = 0.18
LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3
logger = logging.getLogger(__name__)


def default_log_path() -> Path:
    """Return the platform's conventional per-user log path."""
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA") or os.getenv("APPDATA")
        if not base:
            raise RuntimeError("LOCALAPPDATA and APPDATA are not set; pass --log-file")
        return Path(base) / "RefineKey" / "refinekey.log"
    if sys.platform.startswith("linux"):
        state_home = os.getenv("XDG_STATE_HOME")
        base = Path(state_home).expanduser() if state_home else Path.home() / ".local" / "state"
        return base / "refinekey" / "refinekey.log"
    raise RuntimeError(f"Unsupported platform {sys.platform!r}; pass --log-file")


def configure_logging(path: Path | None = None, *, verbose: bool = False) -> Path:
    """Write application logs to a rotating file and stderr when available."""
    destination = path or default_log_path()
    destination = destination.expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)

    application_logger = logging.getLogger("refinekey")
    for existing in list(application_logger.handlers):
        if getattr(existing, "_refinekey_handler", False):
            application_logger.removeHandler(existing)
            existing.close()

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        destination,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler._refinekey_handler = True  # type: ignore[attr-defined]
    file_handler.setFormatter(formatter)
    application_logger.addHandler(file_handler)

    if sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler._refinekey_handler = True  # type: ignore[attr-defined]
        console_handler.setFormatter(formatter)
        application_logger.addHandler(console_handler)

    application_logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    application_logger.propagate = False
    return destination


def _resolve_api_key(config: Config) -> str | None:
    """Prefer the environment and fall back to the optional config value."""
    return os.getenv("OPENAI_API_KEY") or config.openai_api_key


def _resolve_service_config(config: Config) -> ServiceConfig | None:
    """Create a ServiceConfig from environment variables or config file."""
    if not config.service_base_url:
        return None

    api_key = (
        os.getenv("SERVICE_API_KEY")
        or config.service_api_key
        or os.getenv("OPENAI_API_KEY")
        or config.openai_api_key
    )
    if not api_key:
        return None
    
    return ServiceConfig(
        base_url=config.service_base_url,
        api_key=api_key,
        model=config.service_model,
        api_type=config.service_api_type,
    )


@contextmanager
def single_instance() -> Iterator[None]:
    if sys.platform.startswith("linux"):
        fcntl = importlib.import_module("fcntl")
        runtime_dir = Path(os.getenv("XDG_RUNTIME_DIR", tempfile.gettempdir()))
        lock_path = runtime_dir / f"refinekey-{os.getuid()}.lock"
        with lock_path.open("w") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Another RefineKey invocation is already running") from exc
            yield
        return
    win32api = importlib.import_module("win32api")
    win32event = importlib.import_module("win32event")
    handle = win32event.CreateMutex(None, False, MUTEX_NAME)
    wait = win32event.WaitForSingleObject(handle, 5000)
    if wait not in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED):
        win32api.CloseHandle(handle)
        raise RuntimeError("Another RefineKey invocation is already running")
    try:
        yield
    finally:
        win32event.ReleaseMutex(handle)
        win32api.CloseHandle(handle)


def run(
    clipboard: WindowsClipboard | LinuxClipboard,
    prompt: str,
    rewrite: Callable[[str, str, str], str] = refine_text,
    copy: Callable[[], None] = keyboard.copy,
    paste: Callable[[], None] = keyboard.paste,
    api_key: str | None = None,
    settle: Callable[[float], None] = time.sleep,
    dry_run: bool = False,
    preview: Callable[[str, str], None] = preview_refinement,
    service_config: ServiceConfig | None = None,
) -> int:
    snapshot = clipboard.snapshot()
    try:
        if service_config:
            key = None
        else:
            key = api_key if api_key is not None else os.getenv("OPENAI_API_KEY")
        if not key and not dry_run and not service_config:
            raise RuntimeError("API key is not set")
        clipboard.clear()
        sequence = clipboard.sequence_number()
        copy()
        selected = clipboard.wait_for_text(sequence)
        if selected is None or not selected.strip():
            logger.debug("No non-whitespace text was selected; action skipped.")
            return 0
        if dry_run:
            preview(selected, prompt)
            logger.info("Dry run completed; no text was pasted.")
            return 0
        if service_config:
            improved = rewrite(selected, service_config, prompt)
        else:
            assert key is not None
            improved = rewrite(selected, key, prompt)
        if not improved or not improved.strip():
            raise RuntimeError("Service returned an empty response")
        clipboard.set_text(improved)
        paste()
        # Simulated keyboard events are asynchronous; retain the rewritten
        # clipboard until the target has processed its ordinary paste.
        settle(PASTE_SETTLE_SECONDS)
        return 0
    finally:
        clipboard.restore(snapshot)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="refinekey",
        description="Monitor a configured hotkey and improve selected text.",
    )
    parser.add_argument(
        "--config", type=Path, metavar="PATH",
        help="use PATH instead of %%APPDATA%%\\RefineKey\\config.toml",
    )
    parser.add_argument(
        "--log-file", type=Path, metavar="PATH",
        help="write logs to PATH instead of the platform's default log file",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="include hotkey activity, action details, and live OpenAI payloads/results",
    )
    parser.add_argument(
        "--dry-run", "--dry-mode", dest="dry_run", action="store_true",
        help="log OpenAI request payloads without sending them or replacing text",
    )
    subparsers = parser.add_subparsers(dest="command")
    copy_parser = subparsers.add_parser("copy-config", help="copy the default configuration template")
    copy_parser.add_argument("--force", action="store_true", help="replace an existing configuration")
    subparsers.add_parser("check", help="validate the configuration and OpenAI access")
    return parser


def _run_daemon(config: Config, *, dry_run: bool = False) -> None:
    api_key = _resolve_api_key(config)
    service_config = _resolve_service_config(config)
    if service_config:
        logger.info(
            "Using custom service endpoint %s (%s)",
            service_config.base_url,
            service_config.api_type,
        )

    def transform(entry: Entry) -> Callable[[], None]:
        action_name = entry.name or entry.hotkey

        def invoke() -> None:
            logger.debug("Running action: %s", action_name)
            try:
                if service_config:
                    run(
                        platform_clipboard(),
                        entry.prompt,
                        rewrite=service_refine_text,
                        preview=lambda text, prompt: preview_service_refinement(text, service_config, prompt),
                        api_key=None,
                        dry_run=dry_run,
                        service_config=service_config,
                    )
                else:
                    run(
                        platform_clipboard(),
                        entry.prompt,
                        api_key=api_key,
                        dry_run=dry_run,
                    )
            except Exception:
                logger.exception("Action failed: %s", action_name)
        return invoke

    actions = [(entry, transform(entry)) for entry in config.entries]
    named = [(entry.name, action) for entry, action in actions if entry.name is not None]
    hotkeys = {entry.hotkey: action for entry, action in actions if entry.hotkey is not None}
    hotkeys[config.menu_hotkey] = lambda: show_context_menu(named)
    for entry in config.entries:
        if entry.hotkey is not None:
            logger.info("Registered action hotkey %s for %s", entry.hotkey, entry.name or entry.hotkey)
    logger.info("Registered menu hotkey %s", config.menu_hotkey)
    monitor(hotkeys)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging_configured = False
    try:
        if args.command == "copy-config":
            destination = copy_default_config(args.config, overwrite=args.force)
            print(f"Created {destination}")
            return 0
        if args.command == "check" and (args.verbose or args.log_file is not None):
            log_path = configure_logging(args.log_file, verbose=args.verbose)
            logging_configured = True
            logger.debug("Running RefineKey check (dry_run=%s, log_file=%s)", args.dry_run, log_path)
        if args.command == "check":
            config = load_config(args.config)
            if args.dry_run:
                print("Configuration is valid. Dry run skipped the service access check.")
                return 0
            service_config = _resolve_service_config(config)
            if service_config:
                check_service_access(service_config)
                print("Configuration and service access are valid.")
                return 0
            key = _resolve_api_key(config)
            if not key:
                raise RuntimeError(
                    "OPENAI_API_KEY is not set and openai.api_key is not configured"
                )
            check_api_access(key)
            print("Configuration and OpenAI access are valid.")
            return 0
        if sys.platform != "win32" and not sys.platform.startswith("linux"):
            print("refinekey daemon is supported only on Windows and Linux.", file=sys.stderr)
            return 2
        log_path = configure_logging(args.log_file, verbose=args.verbose)
        logging_configured = True
        logger.debug("Starting RefineKey (dry_run=%s, log_file=%s)", args.dry_run, log_path)
        config = load_config(args.config)
        with single_instance():
            _run_daemon(config, dry_run=args.dry_run)
            return 0
    except Exception as exc:
        if logging_configured:
            logger.exception("RefineKey stopped because of an error")
        else:
            print(f"refinekey: {exc}", file=sys.stderr)
        return 1
