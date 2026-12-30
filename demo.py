"""Render the README preview offline, using only synthetic data."""
from datetime import date
import os
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory


def main():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from interface import Window, STYLE, font

    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(font(14))
    app.setStyleSheet(STYLE)
    rng = Random(42)
    with TemporaryDirectory() as folder:
        window = Window(Path(folder) / "empty.json")
        window.today = date(2024, 4, 26)
        for day in range(1, window.today.day + 1):
            d = window.today.replace(day=day)
            if d.weekday() == 6 or day in (3, 13, 18):
                continue
            scale = rng.choice([4, 8, 13, 20, 24, 38])
            by_hour = [rng.randrange(250, 24000) * scale if h in (8, 9, 10, 11, 14, 15, 16, 17, 19, 20) else 0
                       for h in range(24)]
            n = sum(by_hour)
            out = n // 9
            values = [n, n - out, (n - out) * 4 // 5, out, out // 3]
            window.days[d.isoformat()] = dict(values=values, hourly=by_hour, sessions=rng.randint(2, 7))
        window.select(window.today)
        window.status.setText("演示数据 · 仅供示例")
        window.show()
        app.processEvents()
        if not window.grab().save(str(Path(__file__).with_name("demo.png"))):
            raise OSError("Could not save demo.png")
        window.close()


if __name__ == "__main__":
    main()
