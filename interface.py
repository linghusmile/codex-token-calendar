"""Native Qt month view. Does not access any conversation files."""
import calendar
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
import subprocess
import time

from PySide6.QtCore import Qt, QRectF, QTimer, QSize
from PySide6.QtGui import (QPainter, QPen, QColor, QFont, QIcon,
                           QKeySequence, QShortcut, QPixmap)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QAbstractButton, QMessageBox, QGridLayout,
                               QToolTip, QMenu)
from PySide6.QtSvg import QSvgRenderer

import collector

ICON = Path(__file__).with_name("calendar.svg")
INK, MUTED, FAINT, LINE, TEAL = "#192f31", "#5b7376", "#859699", "#e2eae8", "#087769"
HEAT = ["#f3f6f6", "#dff5ed", "#b2e9d8", "#73ceba", "#259d89", "#087769"]
WEEK = "一二三四五六日"
LEFT, RIGHT, CENTER = (Qt.AlignVCenter | Qt.AlignLeft, Qt.AlignVCenter | Qt.AlignRight, Qt.AlignCenter)
STYLE = """
QWidget {color:#192f31; background:transparent;}
QWidget#window {background:#f5f8f7;}
QWidget#panel {background:#ffffff;border:1px solid #dfe8e5;border-radius:17px;}
QPushButton {border:1px solid #dce5e3; border-radius:9px; background:#fff; padding:0px 12px;}
QPushButton:hover, QPushButton:focus {background:#ebf8f4;border-color:#93cbbc;}
QPushButton:pressed {background:#d5efe7;}
QPushButton:disabled {color:#afbcbb;}
QPushButton#icon {padding:0px;}
QToolTip { background:#193d38; color:#fff; padding:5px; border:0px;}
QMenu {background:white; padding:5px; border:1px solid #dae6e2;}
QMenu::item {padding:8px 16px;}
QMenu::item:selected {background:#def4ed;}
QMessageBox {background:#fff;}
"""


@lru_cache(None)
def font(size, weight=400):
    f = QFont()
    f.setFamilies(["DejaVu Sans", "Noto Sans CJK SC"])
    f.setPixelSize(size)
    f.setWeight(QFont.Weight(weight))
    return f


def compact(n):
    for base, unit in [(10**9, "B"), (10**6, "M"), (10**3, "K")]:
        if n >= base:
            a = f"{n / base:.1f}".removesuffix(".0")
            return a + unit
    return str(n)


def painter(widget):
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    return p


def box(p, x, y, w, h, color, r=0, stroke=None, width=1):
    p.setBrush(QColor(color))
    p.setPen(QPen(QColor(stroke), width) if stroke else Qt.NoPen)
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def text(p, x, y, w, h, value, size=13, color=INK, weight=400, align=LEFT):
    p.setFont(font(size, weight))
    p.setPen(QColor(color))
    p.drawText(QRectF(x, y, w, h), align, value)


def icon(shape, color=INK):
    paths = {
        "back": "M15 6l-6 6 6 6", "next": "M9 6l6 6-6 6",
        "refresh": "M20 11a8 8 0 1 0-2 6M20 5v6h-6",
        "help": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9.5 9a2.5 2.5 0 1 1 4 2c-1 .7-1.5 1-1.5 2.3M12 16.6v.1",
    }
    svg = f'<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="{paths[shape]}" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(pix)


def button(title, callback, glyph=None):
    b = QPushButton("" if glyph else title)
    b.setFixedHeight(34)
    b.setAccessibleName(title)
    b.setFont(font(13, 500))
    if glyph:
        b.setObjectName("icon")
        b.setFixedWidth(34)
        b.setIcon(icon(glyph))
        b.setIconSize(QSize(19, 19))
        b.setToolTip(title)
    b.setFocusPolicy(Qt.ClickFocus)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(callback)
    return b


def label(title, size=13, weight=400, color=INK):
    l = QLabel(title)
    l.setFont(font(size, weight))
    l.setStyleSheet(f"color:{color}")
    return l


def panel():
    w = QWidget()
    w.setObjectName("panel")
    return w


class Summary(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(104)

    def paintEvent(self, event):
        p = painter(self)
        w = self.width()
        box(p, 1, 1, w-2, 102, "#ffffff", 16, LINE)
        cuts = [0, int(w*.36), int(w*.72), w]
        for i, (title, value, points) in enumerate(self.items):
            x, end = cuts[i]+23, cuts[i+1]-23
            if i:
                box(p, x-23, 23, 1, 58, LINE)
            text(p, x, 15, 200, 24, title, 13, MUTED, 500)
            size = 26 if len(value) <= 11 else 23
            text(p, x-1, 41, end-x, 44, value, size, TEAL if i==0 else INK, 700)
            if i == 2:
                text(p, end-105, 45, 105, 39, f"共 {len(points)} 天", 13, MUTED, 400, RIGHT)
                continue
            x0 = x + p.fontMetrics().horizontalAdvance(value) + 16
            if end-x0 < 55:
                continue
            scale = max(1, max(points))
            # One bar per hour or day. A pale base marks empty intervals.
            bw = min((end-x0)/len(points), 4.7)
            for j, v in enumerate(points):
                h = 3 + 33*(v/scale)**.55
                box(p, end-bw*(len(points)-j), 77-h, max(1, bw-1.1), h,
                    ("#27a58f" if v == scale else "#82d3be") if v else "#e3eeea", 1)
        p.end()


class Day(QAbstractButton):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.day = None
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(self.sizePolicy().Policy.Expanding, self.sizePolicy().Policy.Expanding)
        self.clicked.connect(lambda: owner.select(self.day))

    def assign(self, day, value, level):
        self.day, self.value, self.level = day, value, level
        self.setEnabled(bool(day and day <= self.owner.today))
        self.setCursor(Qt.PointingHandCursor if self.isEnabled() else Qt.ArrowCursor)
        tip = f"{day}　{value:,} tokens" if self.isEnabled() else ""
        self.setAccessibleName(tip)
        self.setToolTip(tip)
        self.update()

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def paintEvent(self, event):
        if not self.day:
            return
        p = painter(self)
        w, h = self.width(), self.height()
        active = self.day == self.owner.selected
        today = self.day == self.owner.today
        enabled = self.isEnabled()
        hover = enabled and (self.underMouse() or self.hasFocus())
        border = INK if active else ("#509d90" if hover else None)
        bg = HEAT[self.level] if enabled else "#fafbfb"
        if active:
            box(p, 1.5, 1.5, w-3, h-3, "#ffffff", 11, border, 2)
        pad = 4.5 if active else 1.5
        box(p, pad, pad, w-2*pad, h-2*pad, bg, 8, None if active else border)
        fg = ("#ffffff" if self.level >= 4 else INK) if enabled else "#b4c1c0"
        text(p, 10, 4, w-18, h*.42, str(self.day.day), 13, fg, 600 if today else 500)
        if today:
            box(p, w-17, 4+h*.21-3, 6, 6, fg, 3)
        if self.value:
            text(p, 0, h*.43, w, h*.46, compact(self.value), 14 if w>73 else 12, fg, 700, CENTER)
        p.end()


class Legend(QWidget):
    def paintEvent(self, event):
        p = painter(self)
        x, y = self.width()-153, self.height()/2
        text(p, 1, 0, x, self.height(), "K = 千  ·  M = 百万  ·  B = 十亿", 12, MUTED)
        text(p, x, 0, 20, self.height(), "少", 12, MUTED)
        for i, c in enumerate(HEAT):
            box(p, x+22+i*18, y-6, 13, 13, c, 3)
        text(p, x+136, 0, 17, self.height(), "多", 12, MUTED)
        p.end()


class Detail(QWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.hover = -1

    def paintEvent(self, event):
        p = painter(self)
        w, h = self.width(), self.height()
        d, rec = self.current
        total, inp, cache, out, reason = rec["values"]
        x = 23
        box(p, 1, 1, w-2, h-2, "#ffffff", 16, LINE)
        text(p, x, 18, w-46, 32, f"{d.month} 月 {d.day} 日", 19, INK, 700)
        text(p, x, 18, w-46, 32, "星期"+WEEK[d.weekday()], 13, MUTED, 400, RIGHT)
        text(p, x, 59, w-46, 22, "当日用量  /  tokens", 13, MUTED)
        text(p, x-1, 82, w-44, 45, f"{total:,}", 29 if w > 292 else 25, TEAL, 700)
        bar = w-2*x
        box(p, x, 141, bar, 8, "#edf2f1", 4)
        if total:
            box(p, x, 141, bar, 8, "#6c91c3", 4)
            box(p, x, 141, bar*min(inp/total, 1), 8, TEAL, 4)
        gap = min(36, (h-333)/4)
        for i, (tag, value) in enumerate([("输入", inp), ("其中缓存命中", cache), ("输出", out), ("其中推理", reason)]):
            y = 161+i*gap
            sub = i%2
            if not sub:
                box(p, x, y+10, 8, 8, TEAL if not i else "#6c91c3", 3)
            if i == 1 and inp:
                tag = f"缓存命中 {cache/inp:.1%}"
            text(p, x+16, y, 118, 28, tag, 12 if sub else 14, MUTED if sub else INK)
            text(p, x, y, bar, 28, f"{value:,}", 13 if sub else 14, MUTED if sub else INK, 400 if sub else 600, RIGHT)
        line = 170+gap*4
        box(p, x, line, bar, 1, LINE)
        text(p, x, line+10, bar, 29, "分时用量", 14, INK, 600)
        text(p, x, line+10, bar, 29, f'{rec["sessions"]} 个会话', 12, MUTED, 400, RIGHT)
        vals = rec["hourly"]
        peak = max(max(vals), 1)
        self.chart = QRectF(x, line+49, bar, h-line-100)
        base = self.chart.bottom()
        for i, v in enumerate(vals):
            height = max(4, v / peak * self.chart.height()) if v else 3
            c = TEAL if v == peak or i == self.hover else "#71cbb5" if v else "#e2ece9"
            box(p, x+i*bar/24, base-height, bar/24-2.5, height, c, 2)
        for i in range(0, 25, 6):
            text(p, x+i*bar/24-14, base+6, 28, 20, f"{i:02}", 11, MUTED, 400, CENTER)
        if not total:
            text(p, x, line+39, bar, h-line-93, "当天没有用量记录", 13, MUTED, 400, CENTER)
        p.end()

    def mouseMoveEvent(self, e):
        i = -1
        if self.chart.contains(e.position()):
            i = min(23, int((e.position().x()-self.chart.left()) * 24 / self.chart.width()))
            v = self.current[1]["hourly"][i]
            QToolTip.showText(e.globalPosition().toPoint(), f"{i:02}:00 – {i+1:02}:00　{v:,} tokens", self)
        else:
            QToolTip.hideText()
        if self.hover != i:
            self.hover = i
            self.update()

    def leaveEvent(self, e):
        self.hover = -1
        self.update()


EMPTY = dict(values=collector.ZERO, sessions=0, hourly=[0]*24)


class Window(QWidget):
    def __init__(self, index=collector.INDEX):
        super().__init__()
        self.index = index
        self.stamp = None
        self.today = self.selected = collector.now().date()
        self.days = {}
        self.setObjectName("window")
        self.setWindowTitle("Codex 用量日历")
        self.setWindowIcon(QIcon(str(ICON)))
        self.setMinimumSize(875, 653)
        self.resize(1040, 746)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(26, 20, 26, 21)
        outer.setSpacing(17)
        head = QHBoxLayout()
        head.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(QSize(39, 39)))
        head.addWidget(logo)
        head.addWidget(label("Codex 用量日历", 21, 700))
        head.addStretch()
        self.status = label("", 12, 400, MUTED)
        head.addWidget(self.status)
        self.refresh = button("立即同步", self.sync, "refresh")
        head.addWidget(self.refresh)
        head.addWidget(button("统计说明", self.help, "help"))
        outer.addLayout(head)
        self.summary = Summary()
        outer.addWidget(self.summary)
        body = QHBoxLayout()
        body.setSpacing(17)
        cal = panel()
        left = QVBoxLayout(cal)
        left.setContentsMargins(19, 17, 19, 14)
        left.setSpacing(6)
        nav = QHBoxLayout()
        nav.setSpacing(7)
        self.month = button("", self.choose_month)
        self.month.setStyleSheet("QPushButton {border:none;padding:0px 3px;}")
        self.month.setFont(font(18, 700))
        self.month.setToolTip("选择月份")
        self.month.setAccessibleName("选择月份")
        nav.addWidget(self.month)
        nav.addStretch()
        nav.addWidget(button("今天", lambda: self.select(self.today)))
        self.prev = button("上个月", lambda: self.move_month(-1), "back")
        nav.addWidget(self.prev)
        self.next = button("下个月", lambda: self.move_month(1), "next")
        nav.addWidget(self.next)
        left.addLayout(nav)
        self.grid = QGridLayout()
        self.grid.setSpacing(5)
        for col, name in enumerate(WEEK):
            l = label("周"+name, 12, 500, MUTED)
            l.setAlignment(CENTER)
            l.setFixedHeight(29)
            self.grid.addWidget(l, 0, col)
            self.grid.setColumnStretch(col, 1)
        self.cells = []
        for i in range(42):
            cell = Day(self)
            self.cells.append(cell)
            self.grid.addWidget(cell, i//7+1, i%7)
        left.addLayout(self.grid, 1)
        legend = Legend()
        legend.setFixedHeight(28)
        left.addWidget(legend)
        body.addWidget(cal, 68)
        self.detail = Detail()
        body.addWidget(self.detail, 32)
        outer.addLayout(body, 1)
        self.reload()
        for key, n in [("Left", -1), ("Right", 1), ("Up", -7), ("Down", 7)]:
            QShortcut(QKeySequence(key), self, lambda n=n: self.select(min(self.today, self.selected+timedelta(days=n))))
        for key, action in [("Home", lambda: self.select(self.today)), ("PgUp", lambda: self.move_month(-1)),
                            ("PgDown", lambda: self.move_month(1)), ("Ctrl+R", self.sync), ("Ctrl+W", self.close)]:
            QShortcut(QKeySequence(key), self, action)

    def choose_month(self):
        menu = QMenu(self)
        year = self.today.year
        first = min([int(k[:4]) for k in self.days]+[year, self.selected.year])
        for y in range(year, first-1, -1):
            if y != year:
                menu.addSeparator()
            for m in range(self.today.month if y == year else 12, 0, -1):
                a = menu.addAction(f"{y} 年 {m} 月")
                a.triggered.connect(lambda _, y=y, m=m: self.goto(y, m))
        menu.exec(self.month.mapToGlobal(self.month.rect().bottomLeft()))
        menu.deleteLater()

    def move_month(self, n):
        d = self.selected.replace(day=1)
        other = d + timedelta(days=32 if n>0 else -1)
        if other.replace(day=1) <= self.today:
            self.goto(other.year, other.month)

    def goto(self, y, m):
        start = date(y, m, 1)
        end = min(self.today, start.replace(day=calendar.monthrange(y, m)[1]))
        # Show the last active day on opening a past month.
        self.select(self.today if end == self.today else next(
            (end-timedelta(days=i) for i in range(end.day)
             if (end-timedelta(days=i)).isoformat() in self.days), start))

    def select(self, d):
        self.selected = d
        y, m = d.year, d.month
        self.month.setText(f"{y} 年 {m} 月  ⌄")
        self.next.setEnabled((y, m) < (self.today.year, self.today.month))
        first, length = calendar.monthrange(y, m)
        rows = (first+length+6)//7
        values = [self.days.get(date(y, m, k).isoformat(), EMPTY)["values"][0] for k in range(1, length+1)]
        used = sorted(v for v in values if v)
        today = self.days.get(self.today.isoformat(), EMPTY)
        self.summary.items = [
            ("今日用量  /  tokens", f'{today["values"][0]:,}', today["hourly"]),
            (f"{m} 月用量  /  tokens", f"{sum(values):,}", values),
            (f"{m} 月活跃天数", f"{len(used)} 天", values)]
        self.summary.update()
        for i in range(6):
            self.grid.setRowStretch(i+1, int(i<rows))
        for i, cell in enumerate(self.cells):
            cell.setVisible(i<rows*7)
            k = i-first
            if 0 <= k < length:
                v = values[k]
                level = 1 + (min(4, 5*used.index(v)//len(used))) if v else 0
                cell.assign(date(y, m, k+1), v, level)
            else:
                cell.assign(None, 0, 0)
        self.detail.current = d, self.days.get(d.isoformat(), EMPTY)
        self.detail.update()

    def reload(self):
        try:
            stamp = self.index.stat().st_mtime
        except OSError:
            stamp = 0
        today = collector.now().date()
        if stamp != self.stamp or today != self.today:
            self.stamp = stamp
            data = collector.load(self.index)
            self.days = collector.aggregate(data)
            self.warnings = data.get("warnings", 0)
            selected = today if self.selected == self.today else self.selected
            self.today = today
            self.select(selected)
        if not stamp:
            msg = "正在读取本机记录…"
        elif time.time()-stamp > 50:
            msg = "后台未更新，点击同步重试"
        elif self.warnings:
            msg = f"有 {self.warnings} 条记录未读取"
        else:
            msg = "已同步　" + datetime.fromtimestamp(stamp, collector.ZONE).strftime("%H:%M:%S")
        color = "#16a37c" if msg.startswith("已同步") else "#d89129"
        self.status.setText(f'<span style="color:{color}">●</span>　{msg}　')

    def sync(self):
        self.status.setText("正在同步…　")
        self.refresh.setEnabled(False)
        # An explicit refresh also recovers a stopped collector.
        subprocess.Popen(["systemctl", "--user", "reload-or-restart", "codex-token-calendar.service"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        QTimer.singleShot(1100, self.after_sync)

    def after_sync(self):
        self.refresh.setEnabled(True)
        self.reload()

    def help(self):
        QMessageBox.information(self, "统计说明",
            "按北京时间归日，每 15 秒检查本机 Codex 会话和归档日志。关闭窗口后仍会统计。\n\n"
            "总量 = 输入 + 输出。缓存命中已包含在输入中，推理已包含在输出中。分支会话只计新增用量。"
            "这里只显示本机有记录的 token，不代表账户账单或剩余额度。\n\n"
            "颜色越深，表示当天在所选月份中的用量排名越高。圆点标记今天，边框标记所选日期。"
            "将鼠标停在日期或分时柱上可查看精确值。\n\n"
            "方向键切换日期，Page Up / Down 翻月，Home 回到今天。")
