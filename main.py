"""Tray and launcher for the native token calendar."""
import fcntl
import os
from pathlib import Path
import socket
import subprocess
import sys

from PySide6.QtCore import QSocketNotifier, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from interface import ICON, STYLE, EMPTY, Window, font
import collector


def main():
    os.umask(0o077)
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", collector.DATA)) / "codex-token-calendar"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    addr = str(runtime / "show.sock")
    lock = (runtime / "app.lock").open("a")
    channel = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    hidden = "--tray" in sys.argv
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if not hidden:
            channel.sendto(b"show", addr)
        return
    Path(addr).unlink(missing_ok=True)
    channel.bind(addr)
    app = QApplication(sys.argv)
    app.setApplicationName("Codex 用量日历")
    app.setDesktopFileName("codex-token-calendar")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setStyle("Fusion")
    app.setFont(font(14))
    app.setStyleSheet(STYLE)
    window = Window()
    tray = QSystemTrayIcon(app.windowIcon(), app)
    menu = QMenu()
    count = menu.addAction("正在同步…")
    menu.addSeparator()

    def update():
        window.reload()
        n = window.days.get(window.today.isoformat(), EMPTY)["values"][0]
        msg = f"今日已用 {n:,} tokens" if window.stamp else "正在同步…"
        count.setText(msg)
        tray.setToolTip("Codex 用量日历\n" + msg)

    def show():
        update()
        if not window.isVisible():
            window.select(window.today)
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def receive(*_):
        if channel.recv(32) == b"show":
            show()

    notifier = QSocketNotifier(channel.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(receive)
    count.triggered.connect(show)
    menu.addAction("打开用量日历", show)
    menu.addAction("立即同步", window.sync)
    menu.addSeparator()
    menu.addAction("退出托盘（继续统计）", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda why: show() if why in (
        QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
    app.setQuitOnLastWindowClosed(False)
    tray.show()
    timer = QTimer(app)
    timer.timeout.connect(update)
    timer.start(3000)
    if not window.stamp or window.index.stat().st_mtime < collector.now().timestamp()-50:
        subprocess.Popen(["systemctl", "--user", "start", "codex-token-calendar.service"])
    update()
    if not hidden:
        show()
    app.exec()
    tray.hide()
    channel.close()
    Path(addr).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
