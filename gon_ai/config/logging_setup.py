"""Thiết lập nhật ký xoay vòng UTF-8 cho GỌN AI."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from gon_ai.constants import get_default_data_dir

_INITIALIZED = False


def setup_logging(log_dir: Path | None = None, level: int = logging.INFO) -> Path:
    """Cấu hình rotating file logger (tối đa 5MB x 4 tệp) + console logger."""
    global _INITIALIZED
    target_dir = log_dir or (get_default_data_dir() / "logs")
    target_dir.mkdir(parents=True, exist_ok=True)
    log_path = target_dir / "gon_ai.log"

    root_logger = logging.getLogger("gon_ai")
    root_logger.setLevel(level)

    if not _INITIALIZED:
        fmt = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,
            backupCount=4,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        root_logger.addHandler(file_handler)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(fmt)
        console_handler.setLevel(logging.WARNING)
        root_logger.addHandler(console_handler)
        _INITIALIZED = True

    return log_path


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"gon_ai.{name}")
