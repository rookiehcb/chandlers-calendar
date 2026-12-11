from dataclasses import dataclass
from functools import lru_cache
from string import Template

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRegion
from PySide6.QtWidgets import QComboBox, QLabel, QMenu, QSizeGrip, QStyle, QStyleOption, QStyleOptionMenuItem, QToolButton

from model import task_status
from motion import animate_progress, animations_allowed, drop_item


@dataclass(frozen=True)
class Theme:
    panel: str
    paper: str
    ink: str
    text: str
    muted: str
    faint: str
    line: str
    edge: str
    quiet: str
    hover: str
    row: str
    active: str
    accent: str
    accent_ink: str
    danger: str


THEMES = {
    "dark": Theme("#202328", "#26292e", "#eff1f0",
                  "#d6d9d9", "#a1aaa9", "#858d8d", "#373d41", "#484e50",
                  "#282d31", "#374344", "#303638", "#374646", "#a4d3c6", "#17342e", "#e0a097"),
    "light": Theme("#fbfaf6", "#f6f5f0", "#222c2c",
                   "#384746", "#576865", "#6c7874", "#dfdfd6", "#d1d7ce",
                   "#eeeee7", "#e1ede6", "#f5f5ee", "#dcebe4", "#286c60", "#ffffff", "#a33d3d"),
}


STYLE = Template("""
QWidget { font-family: "Microsoft YaHei UI", "Segoe UI"; font-size: 13px; color: $text; }
QFrame#surface { background: $surface; border: 1px solid $edge; border-radius: 21px; }
QFrame#dialogSurface { background: $panel; border: 1px solid $edge; border-radius: 19px; }
QFrame#titlePreview { background: $panel; border: 1px solid $edge; border-radius: 7px; }
QFrame#taskBoard { background: $quiet; border: 1px solid $line; border-radius: 15px; }
QFrame#taskHistory { background: $panel; border: 1px solid $line; border-radius: 10px; }
QLabel#appTitle { font-family: "Segoe Script", Gabriola, "Segoe UI"; font-size: 25px; font-weight: 600; color: $ink; }
QLabel#month { font-size: 30px; font-weight: 700; color: $ink; }
QLabel#year { font-size: 13px; font-weight: 600; color: $muted; }
QLabel#heading { font-size: 20px; font-weight: 650; color: $ink; }
QLabel#taskHeading { font-size: 23px; font-weight: 680; color: $ink; }
QLabel#quiet, QLabel#weekday { color: $muted; }
QLabel#weekday { font-size: 13px; font-weight: 600; }
QLabel#weekend { color: $faint; font-weight: 500; }
QFrame#undoBar { background: $paper; border: 1px solid $edge; border-radius: 9px; }
QFrame#emptyActions { background: transparent; }
QLabel#dayNumber { font-size: 20px; font-weight: 650; color: $ink; }
QLabel#mutedDay { font-size: 18px; color: $faint; }
QLabel#today { border-radius: 16px; background: $accent; color: $accent_ink; font-size: 19px; font-weight: 700; }
QLabel#calendarHint { font-size: 13px; color: $muted; }
QLabel#outside { font-size: 12px; color: $faint; }
QLabel#holiday, QLabel#overdue { font-size: 11px; color: $danger; }
QLabel#workday { font-size: 11px; color: $muted; }
QFrame#day { background: $dayScrim; border: 1px solid transparent; border-radius: 9px; }
QFrame#day:hover { background: $hover; }
QFrame#day[current="true"] { background: $quiet; border-color: $line; }
QFrame#nav { background: $quiet; border-radius: 10px; }
QFrame#divider { background: $line; }
QFrame#taskLine { background: $row; border: 1px solid $line; border-radius: 9px; }
QFrame#taskLine:hover, QFrame#taskLine[history="true"]:hover { background: $hover; border-color: $edge; }
QFrame#taskLine:focus { border-color: $accent; }
QLabel#taskGroup { font-size: 13px; font-weight: 650; color: $muted; }
QLabel#taskDate { font-size: 13px; color: $muted; }
QLabel#taskTitle { font-size: 15px; font-weight: 550; color: $ink; }
QLabel#taskTitle[completed="true"] { color: $muted; }
QLabel#tagFormTitle { font-size: 13px; font-weight: 650; color: $ink; }
QPushButton, QToolButton {
    background: $quiet; border: 1px solid transparent; border-radius: 8px;
    padding: 4px 10px; color: $text;
}
QPushButton:hover, QToolButton:hover { background: $hover; color: $ink; }
QPushButton:focus, QToolButton:focus { border-color: $accent; }
QPushButton:checked, QToolButton:checked { background: $active; color: $ink; }
QPushButton:disabled, QToolButton:disabled { color: $faint; }
QPushButton#navButton { padding: 5px 13px; color: $muted; }
QPushButton#navButton:!checked { background: transparent; }
QPushButton#navButton:checked { background: $active; color: $ink; font-weight: 650; }
QPushButton#primary { padding: 6px 16px; background: $accent; color: $accent_ink; font-weight: 650; }
QPushButton#primary:hover { border-color: $ink; }
QPushButton#dangerAction { color: $danger; border: 1px solid $danger; background: $panel; }
QPushButton#dangerAction:hover { background: $hover; }
QPushButton#archiveFilter { border: 1px solid $edge; background: $quiet; }
QPushButton#archiveFilter:hover { border-color: $accent; background: $hover; }
QPushButton#archiveFilter:checked { color: $ink; border-color: $accent; background: $active; }
QToolButton#chrome { padding: 0; background: transparent; }
QToolButton#chrome:hover { background: $hover; }
QToolButton#chrome:checked { background: $active; }
QPushButton#calendarLine { padding: 0 6px; background: $row; border: 1px solid $line; border-radius: 6px; text-align: left; font-size: 13px; }
QPushButton#calendarLine[completed="true"] { color: $muted; }
QPushButton#calendarLine:hover { background: $hover; border-color: $edge; }
QPushButton#calendarLine:focus, QPushButton#overflow:focus { border-color: $accent; }
QPushButton#overflow { padding: 0 5px; text-align: left; color: $muted; font-size: 12px; }
QPushButton#folderLink { background: transparent; padding: 5px; text-align: left; }
QMenu { background: $panel; padding: 5px; border: 1px solid $edge; border-radius: 11px; }
QMenu::item { color: $ink; padding: 7px 17px 7px 28px; border-radius: 6px; }
QMenu::icon { left: 5px; }
QMenu::item:selected { background: $hover; }
QMenu::item:disabled { color: $faint; }
QMenu::separator { height: 1px; margin: 4px 6px; background: $line; }
QMenu#rowActions::item { padding: 7px 14px; }
QLineEdit, QComboBox, QDateEdit, QTimeEdit, QPlainTextEdit, QTextBrowser, QListWidget {
    background: $paper; border: 1px solid $line; border-radius: 7px; padding: 6px;
    color: $ink; selection-background-color: $active; selection-color: $ink;
}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTimeEdit:focus, QPlainTextEdit:focus {
    border-color: $accent;
}
QLineEdit#recordTitle {
    background: transparent; border: 1px solid transparent; padding: 4px 0;
    font-size: 22px; font-weight: 650; color: $ink;
}
QLineEdit#recordTitle:focus { border-bottom-color: $line; }
QPlainTextEdit#writing, QTextBrowser#writing {
    background: transparent; border: none; padding: 1px 0; font-size: 14px;
}
QFrame#writingSurface { border: 1px solid $line; border-radius: 11px; background: $paper; }
QComboBox { padding: 5px 27px 5px 9px; }
QComboBox::drop-down { border: none; width: 25px; }
QComboBox::down-arrow { width: 0; height: 0; }
QDateEdit::drop-down { width: 22px; border: none; }
QDateEdit::down-arrow { width: 0; height: 0; }
QListWidget::item { padding: 6px 5px; }
QListWidget#recordsList { background: transparent; border: none; padding: 0; }
QListWidget#recordsList::item {
    background: $quiet; border: 1px solid $line; border-radius: 9px;
    margin: 3px 1px; padding: 8px 38px 8px 10px;
}
QListWidget#recordsList::item:hover, QListWidget#recordsList::item:selected {
    background: $hover; border-color: $edge; color: $ink;
}
QCalendarWidget QWidget, QCalendarWidget QAbstractItemView { background: $panel; color: $text; }
QCalendarWidget QWidget#qt_calendar_navigationbar { background: $quiet; }
QCalendarWidget QToolButton { padding: 5px 7px; border-radius: 6px; background: $quiet; font-weight: 600; }
QCalendarWidget QToolButton:hover { background: $hover; }
QCalendarWidget QAbstractItemView:enabled {
    border: 1px solid $line; selection-background-color: $active; selection-color: $ink;
}
QCalendarWidget QAbstractItemView::item:hover { background: $hover; }
QFileDialog { background: $panel; }
QFileDialog QTreeView, QFileDialog QListView { background: $paper; border: 1px solid $line; border-radius: 6px; }
QScrollArea, QWidget#taskContent { border: none; background: transparent; }
QScrollBar:vertical { width: 7px; background: transparent; margin: 3px 0; }
QScrollBar::handle:vertical { background: $edge; border-radius: 3px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QToolTip { border: 1px solid $edge; background: $panel; color: $ink; padding: 4px; }
QSizeGrip { width: 15px; height: 15px; }
""")


def apply_theme(app, theme, opacity=86):
    palette = QPalette()
    for role, color in {
        "Window": theme.panel, "Base": theme.paper, "AlternateBase": theme.quiet,
        "WindowText": theme.text, "Text": theme.ink, "ButtonText": theme.text,
        "Button": theme.quiet, "Highlight": theme.active, "HighlightedText": theme.ink,
        "ToolTipBase": theme.panel, "ToolTipText": theme.ink, "PlaceholderText": theme.faint,
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    tokens = vars(theme).copy()
    base = QColor(theme.panel)
    tokens["surface"] = (
        f"rgba({base.red()}, {base.green()}, {base.blue()}, {round(opacity * 2.55)})"
    )
    tokens["dayScrim"] = f"rgba({base.red()}, {base.green()}, {base.blue()}, {max(0, (90 - opacity) * 2)})"
    app.setStyleSheet(STYLE.substitute(tokens))


class DropMenu(QMenu):
    def __init__(self, parent):
        super().__init__(parent)
        self.progress = 1.0
        self.entry = animate_progress(self, self.update_progress, 150, eased=False)

    def showEvent(self, event):
        if animations_allowed(self):
            self.entry.stop()
            self.update_progress(0.0)
            self.entry.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.entry.stop()
        self.progress = 1.0
        super().hideEvent(event)

    def update_progress(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, event):
        if self.progress >= 1.0:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        panel = QStyleOption()
        panel.initFrom(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelMenu, panel, painter, self)
        entries = [(action, self.actionGeometry(action)) for action in self.actions() if action.isVisible()]
        entries = [(action, rect) for action, rect in entries if rect.intersects(self.rect())]
        index = 0
        count = sum(not action.isSeparator() for action, _ in entries)
        for action, rect in entries:
            option = QStyleOptionMenuItem()
            self.initStyleOption(option, action)
            option.rect = rect
            painter.save()
            painter.setClipRect(rect)
            if not action.isSeparator():
                y, alpha = drop_item(self.progress, index, count)
                painter.translate(0, y)
                painter.setOpacity(alpha)
                index += 1
            self.style().drawControl(QStyle.ControlElement.CE_MenuItem, option, painter, self)
            painter.restore()
        painter.end()


def popup_menu(parent, *, recurring=False):
    menu = DropMenu(parent)
    menu.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, not recurring)
    return menu


def tool_button(name, label, color, parent=None):
    button = QToolButton(parent, objectName="chrome")
    button.setIcon(symbol(name, color))
    button.setIconSize(QSize(18, 18))
    button.setFixedSize(29, 29)
    button.setToolTip(label)
    button.setAccessibleName(label)
    return button


class ResizeGrip(QSizeGrip):
    def paintEvent(self, event):
        if not self.isEnabled():
            return
        color = self.window().theme.faint
        painter = QPainter(self)
        pen = QPen(QColor(color), 1.25)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for size in (4, 8, 12):
            x, y = self.width() - 3, self.height() - 3
            painter.drawLine(x - size, y, x, y - size)
        painter.end()


class MenuCombo(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.menu = None

    def showPopup(self):
        if not self.count() or self.menu is not None:
            return
        menu = popup_menu(self)
        menu.setMinimumWidth(self.width())
        for index in range(self.count()):
            action = menu.addAction(self.itemIcon(index), self.itemText(index))
            action.setCheckable(True)
            action.setChecked(index == self.currentIndex())
            action.triggered.connect(lambda _checked=False, selected=index: self.choose(selected))
        self.menu = menu
        menu.aboutToHide.connect(self.reset_popup)
        menu.popup(self.mapToGlobal(QPoint(0, self.height() + 4)))

    def choose(self, index):
        self.setCurrentIndex(index)
        self.activated.emit(index)

    def reset_popup(self):
        self.menu = None
        super().hidePopup()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        color = self.palette().buttonText().color().name()
        symbol("down", color).paint(painter, QRect(self.width() - 23, (self.height() - 15) // 2, 15, 15))
        painter.end()


def record_symbol(record, today, theme):
    if record.kind != "task":
        return symbol(record.kind, theme.muted)
    state = task_status(record, today)
    color = {"done": theme.accent, "overdue": theme.danger, "task": theme.muted}[state]
    return symbol(state, color)


def mix_color(start, end, fraction):
    return QColor.fromRgbF(
        start.redF() + (end.redF() - start.redF()) * fraction,
        start.greenF() + (end.greenF() - start.greenF()) * fraction,
        start.blueF() + (end.blueF() - start.blueF()) * fraction,
    )


def contrast(first, second):
    def luminance(color):
        values = [color.redF(), color.greenF(), color.blueF()]
        linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                  for channel in values]
        return sum(channel * weight for channel, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


@lru_cache(maxsize=256)
def tag_ink(value, theme):
    color = QColor(value)
    ink = QColor(theme.ink)
    backgrounds = [
        QColor(theme.row), QColor(theme.hover), QColor(theme.panel),
        mix_color(QColor(theme.panel), color, 0.32),
    ]
    for step in range(11):
        candidate = mix_color(color, ink, step / 10)
        if all(contrast(candidate, bg) >= 4.5 for bg in backgrounds):
            return candidate.name()
    return ink.name()


def tag_badge(tag, theme):
    badge = QLabel(textFormat=Qt.TextFormat.PlainText)
    title = badge.fontMetrics().elidedText(tag.name, Qt.TextElideMode.ElideRight, 85)
    badge.setText(title)
    badge.setAccessibleName(tag.name)
    if title != tag.name:
        badge.setToolTip(tag.name)
    color = QColor(tag.color)
    badge.setStyleSheet(
        f"padding: 3px 8px; border-radius: 7px; color: {tag_ink(tag.color, theme)}; "
        f"background: rgba({color.red()}, {color.green()}, {color.blue()}, 65);"
    )
    return badge


def clip_rounded_window(widget, radius=21):
    path = QPainterPath()
    path.addRoundedRect(QRectF(widget.rect()), radius, radius)
    widget.setMask(QRegion(path.toFillPolygon().toPolygon()))


@lru_cache(maxsize=128)
def symbol(kind: str, color: str) -> QIcon:
    canvas = QPixmap(36, 36)
    canvas.setDevicePixelRatio(2)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.35)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if kind == "event":
        painter.drawEllipse(2, 2, 14, 14)
        painter.drawLine(9, 5, 9, 9)
        painter.drawLine(9, 9, 12, 10)
    elif kind == "task":
        painter.drawRoundedRect(2, 2, 14, 14, 3, 3)
    elif kind == "note":
        painter.drawRoundedRect(3, 2, 12, 14, 2, 2)
        for y, end in ((6, 12), (9, 12), (12, 10)):
            painter.drawLine(6, y, end, y)
    elif kind == "theme":
        painter.drawEllipse(2, 2, 14, 14)
        painter.setBrush(QColor(color))
        painter.drawPie(2, 2, 14, 14, 90 * 16, 180 * 16)
    elif kind == "close":
        painter.drawLine(5, 5, 13, 13)
        painter.drawLine(13, 5, 5, 13)
    elif kind in ("back", "next"):
        outer, center = (11, 7) if kind == "back" else (7, 11)
        painter.drawLine(outer, 5, center, 9)
        painter.drawLine(center, 9, outer, 13)
    elif kind == "down":
        painter.drawLine(5, 7, 9, 11)
        painter.drawLine(9, 11, 13, 7)
    elif kind in ("done", "overdue"):
        if kind == "overdue":
            painter.drawRoundedRect(2, 2, 14, 14, 3, 3)
            painter.drawLine(9, 5, 9, 9)
            painter.drawPoint(QPointF(9, 12))
        else:
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(2, 2, 14, 14, 3, 3)
            pen.setColor(QColor("#ffffff") if QColor(color).lightness() < 150 else QColor("#20342e"))
            painter.setPen(pen)
            painter.drawLine(5, 9, 8, 12)
            painter.drawLine(8, 12, 13, 6)
    elif kind in ("archive", "restore"):
        painter.drawRoundedRect(3, 6, 12, 9, 2, 2)
        painter.drawRoundedRect(2, 3, 14, 3, 1, 1)
        if kind == "restore":
            painter.drawLine(9, 8, 9, 13)
            painter.drawLine(7, 10, 9, 8)
            painter.drawLine(9, 8, 11, 10)
        else:
            painter.drawLine(7, 9, 11, 9)
    elif kind == "delete":
        painter.drawLine(3, 5, 15, 5)
        painter.drawLine(7, 3, 11, 3)
        painter.drawRoundedRect(5, 5, 8, 10, 1, 1)
        painter.drawLine(8, 8, 8, 12)
        painter.drawLine(10, 8, 10, 12)
    elif kind == "pin":
        for a, b in (((7, 3), (13, 3)), ((8, 3), (7, 8)), ((12, 3), (13, 8)),
                     ((5, 8), (15, 8)), ((5, 8), (5, 10)), ((15, 8), (15, 10)),
                     ((5, 10), (15, 10)), ((10, 10), (10, 16))):
            painter.drawLine(*a, *b)
    elif kind == "tag":
        painter.drawPolyline([QPointF(x, y) for x, y in ((2, 4), (8, 4), (15, 10), (10, 15), (2, 8), (2, 4))])
        painter.drawEllipse(4, 5, 2, 2)
    elif kind == "folder":
        painter.drawPolyline([QPointF(x, y) for x, y in ((2, 13), (2, 4), (7, 4), (9, 6), (16, 6))])
        painter.drawRoundedRect(2, 6, 14, 8, 1, 1)
    elif kind == "plus":
        painter.drawLine(4, 9, 14, 9)
        painter.drawLine(9, 4, 9, 14)
    elif kind == "settings":
        for start, end, y in ((3, 15, 5), (3, 15, 9), (3, 15, 13)):
            painter.drawLine(start, y, end, y)
        painter.drawEllipse(5, 4, 2, 2)
        painter.drawEllipse(10, 8, 2, 2)
        painter.drawEllipse(7, 12, 2, 2)
    elif kind == "history":
        painter.drawArc(3, 3, 13, 13, -115 * 16, 255 * 16)
        painter.drawLine(3, 4, 3, 8)
        painter.drawLine(3, 8, 7, 8)
        painter.drawLine(9, 6, 9, 10)
        painter.drawLine(9, 10, 12, 10)
    painter.end()
    return QIcon(canvas)
