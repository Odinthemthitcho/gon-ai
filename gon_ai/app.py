"""Điểm khởi chạy chính của ứng dụng GỌN AI trên Windows."""

from __future__ import annotations

import argparse
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from gon_ai.config.logging_setup import get_logger, setup_logging
from gon_ai.constants import APP_NAME, APP_ORG, APP_VERSION
from gon_ai.ui.main_window import MainWindow
from gon_ai.ui.workers import AppController


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gon-ai", description="GỌN AI — Quản lý dữ liệu cá nhân thông minh trên Windows")
    parser.add_argument("--minimized", action="store_true", help="Khởi động nền trên System Tray")
    parser.add_argument("--data-dir", type=str, default=None, help="Thư mục lưu dữ liệu tùy chỉnh")
    args, qt_args = parser.parse_known_args(argv)

    if args.data_dir:
        os.environ["GON_AI_DATA_DIR"] = args.data_dir

    setup_logging()
    log = get_logger("app")
    log.info("Starting %s %s (Python %s)", APP_NAME, APP_VERSION, sys.version.split()[0])

    # Hỗ trợ Windows DPI Scaling chuẩn sắc nét trên Full HD, 2K, 4K & 1366x768
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([sys.argv[0], *qt_args])
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationVersion(APP_VERSION)
    app.setFont(QFont("Segoe UI", 10))
    app.setQuitOnLastWindowClosed(False)

    controller = AppController()
    win = MainWindow(controller, enable_tray=True)
    if args.minimized and win.tray and win.tray.tray:
        win.hide()
    else:
        win.show()

    exit_code = app.exec()
    controller.shutdown()
    return int(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
