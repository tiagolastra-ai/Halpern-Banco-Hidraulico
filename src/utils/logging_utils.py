"""
Utilities to standardize logging configuration and reuse a logging-based
replacement for the builtin ``print`` function inside chatty modules.
"""

from __future__ import annotations

import builtins
import logging
import sys
from typing import Callable

DEFAULT_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"


def configure_logging(level_name: str | None, *, force: bool = True) -> int:
    """
    Configure the root logger once using the provided level name.

    Args:
        level_name: String representation of the desired logging level
        force: Whether to override existing handlers (default True)

    Returns:
        Numeric logging level that was applied
    """
    normalized = str(level_name or "INFO").upper()
    level = getattr(logging, normalized, logging.INFO)
    logging.basicConfig(level=level, format=DEFAULT_LOG_FORMAT, force=force)
    logging.getLogger().setLevel(level)
    return level


def _infer_log_level(message: str) -> int:
    """Infer a log level based on common tags/emojis used in console output."""
    if not message:
        return logging.INFO

    lowered = message.lower()

    if "🚨" in message or "[critical" in lowered or "critical" in lowered:
        return logging.CRITICAL
    if "❌" in message or "[error" in lowered or "error" in lowered:
        return logging.ERROR
    if (
        "⚠" in message
        or "[warning" in lowered
        or "warning" in lowered
        or "safe-mode" in lowered
        or "sensor-error" in lowered
        or "valve-error" in lowered
    ):
        return logging.WARNING
    if "[debug" in lowered or "debug" in lowered:
        return logging.DEBUG

    return logging.INFO


def create_print_wrapper(logger: logging.Logger) -> Callable[..., None]:
    """
    Return a function that mimics ``print`` while routing messages to logging.

    Args:
        logger: Logger instance that will emit the messages

    Returns:
        Callable suitable to replace ``print`` inside the module
    """

    def _log_print(*args, sep: str = " ", end: str = "\n", level: int | None = None, **kwargs):
        file = kwargs.get("file")
        # If a custom target is provided, fallback to the builtin behaviour
        if file not in (None, sys.stdout, sys.stderr):
            builtins.print(*args, sep=sep, end=end, **kwargs)
            return

        message = sep.join(str(arg) for arg in args)
        if end and end != "\n":
            message = f"{message}{end.strip()}"

        logger.log(level or _infer_log_level(message), message)

    return _log_print


__all__ = ["configure_logging", "create_print_wrapper", "DEFAULT_LOG_FORMAT"]


