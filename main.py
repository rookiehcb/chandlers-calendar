from __future__ import annotations

import argparse
import json
import os
import sys
from ctypes import wintypes
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import QEvent, QFileSystemWatcher, QLockFile, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QMouseEvent, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFileDialog, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QSizePolicy, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from appearance import (
    THEMES, MenuCombo, ResizeGrip, apply_theme, clip_rounded_window,
    popup_menu, record_symbol, symbol, tag_badge, tool_button,
)
from backup import Backups, SETTINGS_FILE
from day_cell import MonthGrid
from dialogs import BackupDialog, RecordDialog, SettingsDialog, SurfaceDialog, TagsDialog, message_dialog
from model import KINDS, Record, Store, read_json, should_auto_archive, task_status, write_text
from motion import DropView, slide, stop_slide
from startup import StartupRegistration
from task_panel import TaskPanel
from windows_layer import DesktopLayer, GlobalHotkey, enable_acrylic, system_animations

APP_DIR = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
DEFAULT_TITLE = "Chandler's calendar"
DEFAULT_HOTKEY = "Ctrl+Alt+L"


def shortcut_keys(sequence):
    if not sequence.count():
        return None
    key = sequence[0]
    modifiers = key.keyboardModifiers()
    if sequence.count() != 1 or not modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
        raise ValueError("请同时按 Ctrl 或 Alt，再按一个字母、数字或 F1–F11。")
    if modifiers.value & ~(Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier).value:
        raise ValueError("可用修饰键为 Ctrl、Alt 和 Shift。")
    code = int(key.key())
    if Qt.Key.Key_F1 <= code <= Qt.Key.Key_F11:
        code = code - Qt.Key.Key_F1 + 0x70
    elif not (48 <= code <= 57 or 65 <= code <= 90):
        raise ValueError("快捷键可使用字母、数字或 F1–F11。")
    return sum(flag for modifier, flag in (
        (Qt.KeyboardModifier.AltModifier, 1), (Qt.KeyboardModifier.ControlModifier, 2),
        (Qt.KeyboardModifier.ShiftModifier, 4),
    ) if modifiers & modifier), code


class DragHeader(QWidget):
    def __init__(self):
        super().__init__()
        self.origin = None
        self.setToolTip("拖动窗口，双击切换尺寸")

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = event.globalPosition().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is not None and not self.window().pinned:
            distance = (event.globalPosition().toPoint() - self.origin).manhattanLength()
            if distance >= QApplication.startDragDistance():
                self.origin = None
                self.window().windowHandle().startSystemMove()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.origin = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = None
            self.window().cycle_size()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class ElidedLabel(QLabel):
    def __init__(self, value, **kwargs):
        super().__init__(textFormat=Qt.TextFormat.PlainText, **kwargs)
        self.value = value
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.value, Qt.TextElideMode.ElideRight, self.width()))


class RecordList(QListWidget):
    def __init__(self, calendar, *, actions=True):
        super().__init__(objectName="recordsList")
        self.calendar = calendar
        self.compact = not actions
        self.hover_id = None
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.archive_button = None
        if not actions:
            return
        self.archive_button = tool_button("archive", "归档", calendar.theme.muted, self.viewport())
        self.archive_button.hide()
        self.archive_button.clicked.connect(self.archive_current)
        self.itemEntered.connect(self.show_row_action)
        self.verticalScrollBar().valueChanged.connect(self.hide_row_action)

    def append_record(self, record):
        calendar = self.calendar
        item = QListWidgetItem(self)
        item.setData(Qt.ItemDataRole.UserRole, record.id)
        item.setData(Qt.ItemDataRole.AccessibleTextRole, calendar.record_label(record))
        item.setToolTip(calendar.record_tooltip(record))
        item.setSizeHint(QSize(0, 62))
        content = QWidget()
        content.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line = QHBoxLayout(content)
        line.setContentsMargins(12, 5, 38 if self.archive_button is not None else 12, 5)
        icon = QLabel()
        icon.setPixmap(record_symbol(record, calendar.today.isoformat(), calendar.theme).pixmap(21, 21))
        line.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(2)
        if self.compact:
            title = QLabel(record.title, textFormat=Qt.TextFormat.PlainText, wordWrap=True)
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(title)
            meta = QLabel(calendar.record_meta(record, compact=True), objectName="quiet", wordWrap=True)
            meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.addWidget(meta)
            if len(record.title) > 22:
                item.setSizeHint(QSize(0, 88 + 20 * (len(record.title) // 30)))
        else:
            text.addWidget(ElidedLabel(record.title))
            text.addWidget(ElidedLabel(calendar.record_meta(record), objectName="quiet"))
        line.addLayout(text, 1)
        labels = [calendar.store.tags[key] for key in record.tag_ids if key in calendar.store.tags]
        for tag in labels[:3]:
            line.addWidget(tag_badge(tag, calendar.theme), alignment=Qt.AlignmentFlag.AlignVCenter)
        if len(labels) > 3:
            line.addWidget(QLabel(f"+{len(labels) - 3}", objectName="quiet"))
        self.setItemWidget(item, content)

    def show_row_action(self, item):
        self.hover_id = item.data(Qt.ItemDataRole.UserRole)
        record = self.calendar.store.records.get(self.hover_id)
        if record is None:
            self.hide_row_action()
            return
        caption = "恢复到事项" if record.archived else "归档"
        self.archive_button.setToolTip(caption)
        self.archive_button.setAccessibleName(caption)
        self.archive_button.setIcon(symbol("restore" if record.archived else "archive", self.calendar.theme.muted))
        bounds = self.visualItemRect(item)
        self.archive_button.move(bounds.right() - 34, bounds.center().y() - 14)
        self.archive_button.show()
        self.archive_button.raise_()

    def archive_current(self):
        record = self.calendar.store.records.get(self.hover_id)
        if record is not None:
            self.calendar.set_archived(record, not record.archived)

    def hide_row_action(self):
        if self.archive_button is not None:
            self.archive_button.hide()
        self.hover_id = None

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.Leave and hasattr(self, "archive_button"):
            if not self.viewport().rect().contains(self.viewport().mapFromGlobal(QCursor.pos())):
                self.hide_row_action()
        return super().viewportEvent(event)


class CalendarPanel(QWidget):
    MINIMUM = QSize(845, 566)
    SIZE_PRESETS = ((970, 620), (1180, 760), (1460, 920))

    def __init__(self, store: Store, desktop_enabled=True, *, startup=None):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(self.MINIMUM)
        self.store = store
        self.startup = startup
        self.backups = Backups(store.directory)
        self.backup_error = ""
        try:
            destination = read_json(store.directory / SETTINGS_FILE, {}).get("directory")
            self.backups.set_destination(destination)
        except (OSError, TypeError, ValueError, AttributeError) as error:
            self.backup_error = str(error)
        self.today = date.today()
        self.month = self.today.replace(day=1)
        self.desktop_enabled = desktop_enabled
        self.desktop_layer = None
        self.active_menu = None
        self.cells = {}
        self.quitting = False
        self.tray = None
        self.config = self.store.window_state()
        self.hotkey = None
        self.hotkey_text = str(self.config.get("hotkey", DEFAULT_HOTKEY))
        self.hotkey_error = ""
        self.keep_front = bool(self.config.get("keep_front", False))
        self.animations = bool(self.config.get("animations", True))
        self.transition = None
        self.edit_dialog = None
        self.undo_record = None
        self.calendar_title = str(self.config.get("title", DEFAULT_TITLE)).strip() or DEFAULT_TITLE
        self.setWindowTitle(self.calendar_title)
        self.archive_hours = min(8760, max(1, int(self.config.get("archive_hours", 24))))
        self.folders = [Path(path) for path in self.config.get("folders", []) if isinstance(path, str) and path]
        self.sidebar_index = 1 if self.config.get("sidebar_index") == 1 else 0
        self.theme_name = self.config.get("theme", "dark")
        if self.theme_name not in THEMES:
            self.theme_name = "dark"
        self.theme = THEMES[self.theme_name]
        self.opacity = min(100, max(55, int(self.config.get("opacity", 84))))
        self.acrylic_enabled = bool(self.config.get("acrylic", True))
        self.pinned = bool(self.config.get("pinned", False))
        self.acrylic_active = False
        apply_theme(QApplication.instance(), self.theme, self.opacity)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        surface = QFrame(objectName="surface")
        root.addWidget(surface)
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(13, 8, 13, 5)
        layout.setSpacing(8)
        self.header = self.build_header()
        layout.addWidget(self.header)
        body = QHBoxLayout()
        body.setSpacing(12)
        self.task_panel = TaskPanel(self)
        body.addWidget(self.task_panel)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.build_calendar())
        self.pages.addWidget(self.build_records())
        body.addWidget(self.pages, 1)
        layout.addLayout(body, 1)
        self.undo_bar = QFrame(self, objectName="undoBar")
        undo_layout = QHBoxLayout(self.undo_bar)
        undo_layout.setContentsMargins(10, 4, 6, 4)
        self.undo_label = QLabel()
        undo_layout.addWidget(self.undo_label, 1)
        undo = QPushButton("撤销")
        undo.clicked.connect(self.undo_last_change)
        undo_layout.addWidget(undo)
        self.undo_bar.hide()
        self.undo_timer = QTimer(self, singleShot=True, interval=9000)
        self.undo_timer.timeout.connect(self.clear_undo)
        footer = QHBoxLayout()
        footer.addStretch()
        self.resize_grip = ResizeGrip(surface)
        footer.addWidget(self.resize_grip)
        layout.addLayout(footer)
        self.restore_geometry()
        self.apply_size_lock()
        self.sweep_archives(refresh=False)
        self.refresh_calendar()
        self.refresh_tasks()
        self.refresh_records()

        app = QApplication.instance()
        app.screenRemoved.connect(self.screen_removed)
        self.order_timer = QTimer(self)
        self.order_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.order_timer.setInterval(33)
        self.order_timer.timeout.connect(self.sync_desktop)
        self.day_timer = QTimer(self)
        self.day_timer.setInterval(1000)
        self.day_timer.timeout.connect(self.update_day)
        self.day_timer.start()
        self.archive_timer = QTimer(self, interval=30000)
        self.archive_timer.timeout.connect(self.sweep_archives)
        self.archive_timer.start()
        self.note_watcher = QFileSystemWatcher(self)
        self.note_refresh = QTimer(self, singleShot=True, interval=160)
        self.note_refresh.timeout.connect(self.sync_notes)
        self.note_watcher.fileChanged.connect(lambda _path: self.note_refresh.start())
        self.note_watcher.directoryChanged.connect(lambda _path: self.note_refresh.start())
        self.watch_notes()
        self.install_tray()
        if self.desktop_enabled and sys.platform == "win32" and QApplication.platformName() == "windows":
            self.hotkey = GlobalHotkey(int(self.winId()))
            self.hotkey_error = self.bind_hotkey(QKeySequence(self.hotkey_text))
        self.backup_timer = QTimer(self, interval=60000)
        self.backup_timer.timeout.connect(self.daily_backup)
        self.backup_timer.start()
        QTimer.singleShot(1000, self, self.daily_backup)

    def build_header(self):
        header = DragHeader()
        header.setFixedHeight(46)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(4, 0, 2, 0)
        layout.setSpacing(4)
        self.caption = QLabel(self.calendar_title, objectName="appTitle", textFormat=Qt.TextFormat.PlainText)
        self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.caption.setMaximumWidth(460)
        layout.addWidget(self.caption, 1)
        layout.addStretch()
        navigation = QFrame(objectName="nav")
        buttons = QHBoxLayout(navigation)
        buttons.setContentsMargins(3, 2, 3, 2)
        buttons.setSpacing(1)
        self.calendar_nav = QPushButton("日历", objectName="navButton", checkable=True, checked=True)
        self.records_nav = QPushButton("事项", objectName="navButton", checkable=True)
        self.calendar_nav.setFixedWidth(61)
        self.records_nav.setFixedWidth(61)
        self.calendar_nav.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.records_nav.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.calendar_nav.clicked.connect(lambda: self.switch_page(0))
        self.records_nav.clicked.connect(lambda: self.switch_page(1))
        buttons.addWidget(self.calendar_nav)
        buttons.addWidget(self.records_nav)
        layout.addWidget(navigation)
        layout.addSpacing(8)
        self.pin_nav = tool_button("pin", "解锁窗口位置" if self.pinned else "锁定窗口位置", self.theme.muted)
        self.pin_nav.setCheckable(True)
        self.pin_nav.setChecked(self.pinned)
        self.pin_nav.toggled.connect(self.set_pinned)
        layout.addWidget(self.pin_nav)
        self.settings_nav = tool_button("settings", "设置", self.theme.muted)
        self.settings_nav.clicked.connect(self.open_settings)
        layout.addWidget(self.settings_nav)
        self.close_nav = tool_button("close", "收起到系统托盘", self.theme.muted)
        self.close_nav.clicked.connect(self.close)
        layout.addWidget(self.close_nav)
        return header

    def build_calendar(self):
        page = QWidget()
        month_layout = QVBoxLayout(page)
        month_layout.setContentsMargins(0, 0, 0, 0)
        month_layout.setSpacing(6)
        actions = QHBoxLayout()
        actions.setSpacing(3)
        heading = QVBoxLayout()
        heading.setSpacing(0)
        self.year_heading = QLabel(objectName="year")
        self.month_heading = QLabel(objectName="month")
        heading.addWidget(self.year_heading)
        heading.addWidget(self.month_heading)
        actions.addLayout(heading)
        actions.addStretch()
        self.previous = tool_button("back", "上个月", self.theme.muted)
        self.previous.clicked.connect(lambda: self.change_month(-1))
        self.today_button = QPushButton("回到今天")
        self.today_button.clicked.connect(self.go_today)
        self.following = tool_button("next", "下个月", self.theme.muted)
        self.following.clicked.connect(lambda: self.change_month(1))
        for button in (self.previous, self.today_button, self.following):
            actions.addWidget(button)
        month_layout.addLayout(actions)
        self.month_grid = MonthGrid(self)
        month_layout.addWidget(self.month_grid, 1)
        return page

    def build_records(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 5, 0, 0)
        actions = QHBoxLayout()
        self.query = QLineEdit(placeholderText="搜索标题和正文")
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.refresh_records)
        actions.addWidget(self.query, 1)
        self.kind_filter = MenuCombo()
        self.kind_filter.addItem("全部类型", "")
        for kind, name in KINDS.items():
            self.kind_filter.addItem(name, kind)
        self.kind_filter.currentIndexChanged.connect(self.refresh_records)
        actions.addWidget(self.kind_filter)
        self.tag_filter = MenuCombo()
        self.tag_filter.currentIndexChanged.connect(self.refresh_records)
        actions.addWidget(self.tag_filter)
        self.archive_filter = QPushButton("归档事项", checkable=True, objectName="archiveFilter")
        self.archive_filter.setIcon(symbol("archive", self.theme.muted))
        self.archive_filter.toggled.connect(self.refresh_records)
        actions.addWidget(self.archive_filter)
        add = QPushButton("新增", objectName="primary")
        add.clicked.connect(lambda: self.open_add_menu(None, add.mapToGlobal(add.rect().bottomLeft())))
        actions.addWidget(add)
        layout.addLayout(actions)
        self.empty_actions = QFrame(objectName="emptyActions")
        empty_layout = QHBoxLayout(self.empty_actions)
        empty_layout.setContentsMargins(0, 0, 0, 0)
        self.reset_filters = QPushButton("清除搜索和筛选")
        self.reset_filters.clicked.connect(self.clear_record_filters)
        empty_layout.addWidget(self.reset_filters)
        self.exit_archive = QPushButton("查看全部事项")
        self.exit_archive.clicked.connect(self.show_all_records)
        empty_layout.addWidget(self.exit_archive)
        empty_layout.addStretch()
        layout.addWidget(self.empty_actions)
        search = QShortcut(QKeySequence("Ctrl+F"), self)
        search.activated.connect(self.focus_search)
        self.record_list = RecordList(self)
        self.record_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.record_list.itemActivated.connect(self.open_record_item)
        self.record_list.itemClicked.connect(self.open_record_item)
        self.record_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.record_list.customContextMenuRequested.connect(self.record_menu)
        layout.addWidget(self.record_list, 1)
        self.reload_tags()
        return page

    def switch_page(self, index):
        changed = self.pages.currentIndex() != index
        self.stop_transition()
        if changed:
            stop_slide(self.month_grid)
        self.pages.setCurrentIndex(index)
        self.calendar_nav.setChecked(index == 0)
        self.records_nav.setChecked(index == 1)
        if index == 1:
            self.sync_notes()
        if changed and self.isVisible() and self.motion_enabled():
            page = self.pages.currentWidget()
            effect = QGraphicsOpacityEffect(page, opacity=0.55)
            page.setGraphicsEffect(effect)
            self.transition = QPropertyAnimation(effect, b"opacity", self)
            self.transition.setDuration(135)
            self.transition.setEndValue(1.0)
            self.transition.finished.connect(self.stop_transition)
            self.transition.start()

    def focus_search(self):
        self.switch_page(1)
        self.query.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def motion_enabled(self):
        return self.animations and (sys.platform != "win32" or system_animations())

    def stop_transition(self):
        if self.transition is not None:
            self.transition.stop()
            self.transition.deleteLater()
            self.transition = None
            self.pages.currentWidget().setGraphicsEffect(None)

    def update_heading(self):
        self.year_heading.setText(f"{self.month.year} 年")
        self.month_heading.setText(f"{self.month.month} 月")
        self.today_button.setVisible(self.month != self.today.replace(day=1))

    def refresh_calendar(self):
        stop_slide(self.month_grid)
        self.update_heading()
        self.month_grid.rebuild(self.month, self.today, self.store.records.values())
        self.cells = self.month_grid.cells

    def change_month(self, step):
        month = self.month.year * 12 + self.month.month - 1 + step
        year, month_zero = divmod(month, 12)
        if 1900 <= year <= 2099:
            stop_slide(self.month_grid)
            previous = self.month_grid.grab() if self.month_grid.isVisible() and self.motion_enabled() else None
            self.month = date(year, month_zero + 1, 1)
            self.refresh_calendar()
            if previous is not None and not previous.isNull():
                slide(self.month_grid, QPoint(20 if step > 0 else -20, 0),
                      previous=previous, opacity=0.24, duration=165)

    def go_today(self):
        self.month = self.today.replace(day=1)
        self.refresh_calendar()

    def update_day(self):
        today = date.today()
        if today != self.today:
            self.today = today
            self.refresh_calendar()
            self.refresh_tasks()

    def open_add_menu(self, day, position):
        menu = popup_menu(self)
        for kind, name in KINDS.items():
            action = menu.addAction(symbol(kind, self.theme.muted), "添加" + name)
            action.triggered.connect(
                lambda _checked=False, selected=kind: QTimer.singleShot(0, lambda: self.create(selected, day))
            )
        if day is not None:
            records = [record for record in self.store.records.values() if not record.archived and record.covers(day)]
            menu.addSeparator()
            action = menu.addAction(symbol("delete", self.theme.danger), "清除所有事项")
            action.setEnabled(bool(records))
            action.triggered.connect(lambda: QTimer.singleShot(0, lambda: self.clear_records(records, day)))
        self.active_menu = menu
        menu.popup(position)

    def create(self, kind, day):
        selected_day = day or self.today
        selected = selected_day.isoformat()
        if kind == "note":
            self.open_note(self.store.new_note(selected_day))
            return
        start = "" if kind == "task" and day is None else selected
        self.edit(Record(kind, start=start, end=selected if kind == "event" else ""))

    def record_tooltip(self, record):
        names = [self.store.tags[tag_id].name for tag_id in record.tag_ids if tag_id in self.store.tags]
        return record.title + ("\n" + " · ".join(names) if names else "")

    def record_label(self, record):
        return f"{record.title}\n{self.record_meta(record)}"

    def record_meta(self, record, *, compact=False):
        when = record.start or "无截止日期"
        same_year = record.start[:4] == (record.end or record.start)[:4]
        shorten = compact and bool(record.start) and same_year
        if shorten:
            when = when[5:]
        if record.end and record.end != record.start:
            when += " – " + (record.end[5:] if shorten else record.end)
        if record.start_time:
            when += f"  {record.start_time}–{record.end_time}"
        status = task_status(record, self.today.isoformat()) if record.kind == "task" else ""
        state = {"done": " · 已完成", "overdue": " · 逾期"}.get(status, "")
        return f"{KINDS[record.kind]}  ·  {when}{state}"

    def open_day(self, day, records, source=None):
        dialog = SurfaceDialog(self, f"{day.month} 月 {day.day} 日")
        dialog.anchor = source
        dialog.setMinimumWidth(460)
        dialog.resize(580, min(520, max(230, len(records) * 62 + 85)))
        entries = RecordList(self, actions=False)
        for record in records:
            entries.append_record(record)
        selected = None

        def select_item(item):
            nonlocal selected
            bounds = entries.visualItemRect(item)
            position = self.mapFromGlobal(entries.viewport().mapToGlobal(bounds.topLeft()))
            selected = item.data(Qt.ItemDataRole.UserRole), QRect(position, bounds.size())
            dialog.accept()

        entries.itemClicked.connect(select_item)
        entries.itemActivated.connect(select_item)
        dialog.content.addWidget(entries)
        if entries.count():
            entries.setCurrentRow(0)
            entries.setFocus()
        if dialog.exec() == QDialog.DialogCode.Accepted and selected is not None:
            key, area = selected
            if key in self.store.records:
                self.open_record(self.store.records[key], self, area)
        if source is not None and source.isVisible():
            source.setFocus(Qt.FocusReason.PopupFocusReason)

    def open_record_item(self, item):
        key = item.data(Qt.ItemDataRole.UserRole)
        if key in self.store.records:
            records = item.listWidget()
            source = records.viewport() if records is self.record_list else None
            area = records.visualItemRect(item) if source is not None else None
            self.open_record(self.store.records[key], source, area)

    def record_menu(self, point):
        item = self.record_list.itemAt(point)
        if item is None:
            return
        self.open_entry_menu(item.data(Qt.ItemDataRole.UserRole), self.record_list.viewport().mapToGlobal(point))

    def open_entry_menu(self, record_id, position, day=None):
        record = self.store.records.get(record_id)
        if record is None:
            return
        menu = popup_menu(self)
        menu.setObjectName("rowActions")
        if record.kind == "task" and not record.archived:
            pin_text = "取消置顶" if record.pinned else "置顶"
            menu.addAction(symbol("pin", self.theme.muted), pin_text,
                           lambda: self.save_record(replace(record, pinned=not record.pinned)))
        if record.kind == "note":
            menu.addAction(symbol("note", self.theme.muted), "打开笔记",
                           lambda: QTimer.singleShot(0, lambda: self.open_note(record)))
            menu.addAction(symbol("settings", self.theme.muted), "笔记属性",
                           lambda: QTimer.singleShot(0, lambda: self.edit(record)))
        archive_icon = "restore" if record.archived else "archive"
        archive_label = "恢复到事项" if record.archived else "归档"
        menu.addAction(symbol(archive_icon, self.theme.muted), archive_label,
                       lambda: QTimer.singleShot(0, lambda: self.set_archived(record, not record.archived)))
        menu.addAction(symbol("delete", self.theme.danger), "清除" if day else "删除",
                       lambda: QTimer.singleShot(0, lambda: self.clear_records([record], day)))
        self.active_menu = menu
        menu.popup(position)

    def clear_records(self, records, day=None):
        if not records:
            return
        name = "清除事项" if day else "删除事项"
        dialog = SurfaceDialog(self, name)
        dialog.setMinimumWidth(370)
        if len(records) == 1:
            summary = f"清除「{records[0].title}」？" if day else f"永久删除「{records[0].title}」？"
        else:
            summary = f"清除 {day.month} 月 {day.day} 日的 {len(records)} 条事项？"
        label = QLabel(summary, wordWrap=True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        dialog.content.addWidget(label)
        if day and any(record.spans_other_days() for record in records):
            dialog.content.addWidget(QLabel("跨天和重复日程仅移除这一天。其余事项会永久删除。", wordWrap=True))
        elif day:
            dialog.content.addWidget(QLabel("清除会永久删除对应事项和笔记文件。", wordWrap=True))
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(dialog.reject)
        cancel.setDefault(True)
        cancel.setFocus()
        submit = QPushButton("确认清除" if day else "确认删除", objectName="dangerAction")
        submit.setAutoDefault(False)
        submit.clicked.connect(dialog.accept)
        actions.addWidget(cancel)
        actions.addWidget(submit)
        dialog.content.addLayout(actions)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        finished = 0
        try:
            for item in records:
                current = self.store.records.get(item.id)
                if current is None:
                    continue
                if day and current.spans_other_days():
                    skipped = list(dict.fromkeys([*current.excluded_days, day.isoformat()]))
                    self.store.save(replace(current, excluded_days=skipped))
                else:
                    self.store.remove(current)
                finished += 1
        except OSError as error:
            message_dialog(self, "事项清除未完成", f"已处理 {finished} 条。\n{error}")
        self.watch_notes()
        self.refresh()

    def open_record(self, record, source=None, area=None):
        if record.kind == "note":
            self.open_note(record)
        else:
            self.edit(record, source, area)

    def open_note(self, record):
        try:
            path = self.store.prepare_note(record)
        except (OSError, UnicodeError) as error:
            message_dialog(self, "无法打开笔记", str(error))
            return
        self.watch_notes()
        self.refresh()
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            message_dialog(self, "无法打开笔记", f"请在 Windows 中为 .md 文件选择默认应用。\n{path}")

    def watch_notes(self):
        directory = self.store.directory / "notes"
        desired = {str(path) for path in directory.glob("*.md")}
        if directory.exists():
            desired.add(str(directory))
        watching = set(self.note_watcher.files()) | set(self.note_watcher.directories())
        if watching - desired:
            self.note_watcher.removePaths(list(watching - desired))
        if desired - watching:
            self.note_watcher.addPaths(list(desired - watching))

    def sync_notes(self):
        self.store.sync_note_content()
        self.watch_notes()
        self.refresh_records()

    def edit(self, record, source=None, area=None):
        if self.edit_dialog is not None:
            return
        dialog = RecordDialog(self, record, self.store, record.id in self.store.records)
        self.edit_dialog = dialog
        dialog.anchor = source
        dialog.anchor_area = area
        try:
            outcome = dialog.exec()
        finally:
            self.edit_dialog = None
        if source is not None and source.isVisible():
            source.setFocus(Qt.FocusReason.PopupFocusReason)
        if outcome != QDialog.DialogCode.Accepted:
            return
        try:
            if dialog.remove_record:
                self.store.remove(record)
            elif dialog.result_record is not None:
                self.save_record(dialog.result_record)
                return
        except OSError as error:
            message_dialog(self, "写入失败", str(error))
        self.watch_notes()
        self.refresh()

    def save_record(self, record):
        if record.kind == "task":
            original = self.store.records.get(record.id)
            if original is not None and (original.start, original.done) != (record.start, record.done):
                record = replace(record, archive_hold_until="")
            if record.done and not record.completed_at:
                record = replace(record, completed_at=datetime.now(timezone.utc).isoformat())
            elif not record.done and record.completed_at:
                record = replace(record, completed_at="")
        try:
            self.store.save(record)
        except (OSError, UnicodeError) as error:
            message_dialog(self, "写入失败", str(error))
            return
        self.watch_notes()
        self.refresh()
        return True

    def toggle_completed(self, record):
        change = self.task_panel.capture_change(record.id) if self.motion_enabled() else None
        if self.save_record(replace(record, done=not record.done)):
            self.offer_undo(record, "已确认完成" if not record.done else "已恢复为待办")
            self.task_panel.animate_change(change, record.id, not record.done)

    def set_archived(self, record, archived):
        hold = ""
        if not archived and record.kind == "task":
            hold = (datetime.now(timezone.utc) + timedelta(hours=self.archive_hours)).isoformat()
        if self.save_record(replace(record, archived=archived, archive_hold_until=hold)):
            self.offer_undo(record, "已归档" if archived else "已从归档恢复")

    def offer_undo(self, record, label):
        self.undo_record = (record, self.store.records[record.id])
        self.undo_label.setText(label)
        self.position_undo()
        self.undo_bar.show()
        self.undo_bar.raise_()
        self.undo_timer.start()
        if self.motion_enabled():
            effect = QGraphicsOpacityEffect(self.undo_bar, opacity=0.45)
            self.undo_bar.setGraphicsEffect(effect)
            self.undo_fade = QPropertyAnimation(effect, b"opacity", effect)
            self.undo_fade.setDuration(145)
            self.undo_fade.setEndValue(1.0)
            self.undo_fade.start()

    def clear_undo(self):
        self.undo_timer.stop()
        self.undo_record = None
        self.undo_bar.hide()
        self.undo_bar.setGraphicsEffect(None)

    def undo_last_change(self):
        if not self.undo_record:
            return
        before, after = self.undo_record
        if self.store.records.get(before.id) != after:
            self.clear_undo()
            return
        change = (self.task_panel.capture_change(before.id)
                  if before.done != after.done and self.motion_enabled() else None)
        try:
            self.store.save(before)
        except OSError as error:
            message_dialog(self, "无法撤销", str(error))
            return
        self.clear_undo()
        self.refresh()
        self.task_panel.animate_change(change, before.id, before.done)

    def sweep_archives(self, refresh=True):
        now = datetime.now(timezone.utc)
        changed = False
        for record in tuple(self.store.records.values()):
            if should_auto_archive(record, now, self.archive_hours):
                try:
                    self.store.save(replace(record, archived=True, archive_hold_until=""))
                    changed = True
                except OSError:
                    continue  # Retry at the next poll.
        if changed and refresh:
            self.refresh()

    def refresh(self):
        self.refresh_calendar()
        self.refresh_tasks()
        self.refresh_records()

    def reload_tags(self):
        selected = self.tag_filter.currentData()
        self.tag_filter.blockSignals(True)
        self.tag_filter.clear()
        self.tag_filter.addItem("全部标签", "")
        for tag in self.store.tags.values():
            self.tag_filter.addItem(tag.name, tag.id)
        self.tag_filter.setCurrentIndex(max(0, self.tag_filter.findData(selected)))
        self.tag_filter.blockSignals(False)

    def manage_tags(self, owner=None):
        TagsDialog(owner or self, self.store, self.commit_tags).exec()

    def commit_tags(self, tags):
        self.store.save_tags(tags)
        self.reload_tags()
        self.refresh()

    def pick_folder(self):
        dialog = QFileDialog(self, "固定文件夹", str(Path.home()))
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        views = {combo.view() for combo in dialog.findChildren(QComboBox)}
        for field in dialog.findChildren(QLineEdit):
            completer = field.completer()
            if completer is not None and completer.popup() is not None:
                views.add(completer.popup())
        for view in views:
            DropView(view, dialog)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selectedFiles():
            self.add_folder(Path(dialog.selectedFiles()[0]))

    def add_folder(self, path):
        if not path.is_dir():
            message_dialog(self, "无法固定文件夹", str(path))
            return
        normalized = os.path.normcase(str(path.resolve()))
        if any(os.path.normcase(str(item)) == normalized for item in self.folders):
            return
        self.folders.append(Path(path.resolve()))
        self.task_panel.refresh_folders()
        self.save_window_state()

    def remove_folder(self, path):
        if path in self.folders:
            self.folders.remove(path)
            self.task_panel.refresh_folders()
            self.save_window_state()

    def open_folder(self, path):
        if not path.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            message_dialog(self, "无法打开文件夹", str(path))

    def refresh_records(self):
        self.record_list.hide_row_action()
        self.record_list.clear()
        query = self.query.text().strip()
        kind = self.kind_filter.currentData()
        tag_id = self.tag_filter.currentData()
        archived = self.archive_filter.isChecked()
        records = sorted(self.store.records.values(), key=lambda record: record.start, reverse=True)
        for record in records:
            if record.archived == archived and record.matches(query, kind, tag_id):
                self.record_list.append_record(record)
        self.reset_filters.setVisible(bool(query or kind or tag_id))
        self.exit_archive.setVisible(archived)
        self.empty_actions.setVisible(not self.record_list.count() and bool(query or kind or tag_id or archived))
        if self.record_list.count() == 0:
            empty = "没有归档事项" if archived else "还没有事项"
            if query or kind or tag_id:
                empty = "没有符合条件的事项"
            item = QListWidgetItem(empty)
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setSizeHint(QSize(0, self.empty_row_height()))
            self.record_list.addItem(item)

    def clear_record_filters(self):
        self.query.clear()
        self.kind_filter.setCurrentIndex(0)
        self.tag_filter.setCurrentIndex(0)

    def show_all_records(self):
        self.clear_record_filters()
        self.archive_filter.setChecked(False)

    def refresh_tasks(self):
        self.task_panel.refresh()

    def change_theme(self, name, *, persist=True):
        self.theme_name = name
        self.theme = THEMES[name]
        apply_theme(QApplication.instance(), self.theme, self.opacity)
        for control, icon in (
            (self.pin_nav, "pin"), (self.close_nav, "close"),
            (self.previous, "back"), (self.following, "next"),
            (self.settings_nav, "settings"), (self.archive_filter, "archive"),
        ):
            control.setIcon(symbol(icon, self.theme.muted))
        self.refresh()
        self.update_acrylic()
        if persist:
            self.save_window_state()

    def daily_backup(self):
        try:
            self.backups.snapshot("daily")
        except (OSError, ValueError) as error:
            self.backup_error = f"自动备份失败。{error}"
        else:
            self.backup_error = ""

    def set_backup_directory(self, directory):
        old = self.backups.destination
        self.backups.set_destination(directory)
        try:
            self.backups.destination.mkdir(parents=True, exist_ok=True)
            write_text(self.store.directory / SETTINGS_FILE, json.dumps(
                {"directory": str(self.backups.destination) if directory else None},
                ensure_ascii=False, indent=2,
            ) + "\n")
        except OSError:
            self.backups.destination = old
            raise

    def restore_data(self, prepared):
        self.note_refresh.stop()
        watched = self.note_watcher.files() + self.note_watcher.directories()
        if watched:
            self.note_watcher.removePaths(watched)
        try:
            self.store, safety_copy = self.backups.replace_with(prepared)
        finally:
            self.watch_notes()
        self.clear_undo()
        self.config = config = self.store.window_state()
        self.calendar_title = str(config.get("title", DEFAULT_TITLE)).strip() or DEFAULT_TITLE
        self.setWindowTitle(self.calendar_title)
        self.caption.setText(self.calendar_title)
        if self.tray is not None:
            self.tray.setToolTip(self.calendar_title)
        self.archive_hours = min(8760, max(1, config.get("archive_hours", 24)))
        self.opacity = min(100, max(55, config.get("opacity", 84)))
        self.acrylic_enabled = bool(config.get("acrylic", True))
        self.animations = bool(config.get("animations", True))
        self.keep_front = bool(config.get("keep_front", False))
        if self.desktop_layer:
            self.desktop_layer.set_keep_front(self.keep_front)
        if self.hotkey:
            self.hotkey_error = self.bind_hotkey(QKeySequence(str(config.get("hotkey", DEFAULT_HOTKEY))))
        else:
            self.hotkey_text = str(config.get("hotkey", DEFAULT_HOTKEY))
        self.pinned = bool(config.get("pinned", False))
        previous = self.pin_nav.blockSignals(True)
        self.pin_nav.setChecked(self.pinned)
        self.pin_nav.blockSignals(previous)
        label = "解锁窗口位置" if self.pinned else "锁定窗口位置"
        self.pin_nav.setToolTip(label)
        self.pin_nav.setAccessibleName(label)
        self.setMinimumSize(self.MINIMUM)
        self.setMaximumSize(16777215, 16777215)
        self.restore_geometry()
        self.apply_size_lock()
        self.sidebar_index = 1 if config.get("sidebar_index") == 1 else 0
        self.task_panel.lower.setCurrentIndex(self.sidebar_index)
        self.task_panel.panel_buttons.button(self.sidebar_index).setChecked(True)
        self.folders = [Path(folder) for folder in config.get("folders", []) if isinstance(folder, str) and folder]
        self.reload_tags()
        name = config.get("theme", "dark")
        self.change_theme(name if name in THEMES else "dark", persist=False)
        return safety_copy

    def open_settings(self):
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.animations = dialog.motion.isChecked()
            self.keep_front = dialog.keep_front.isChecked()
            if self.desktop_layer and self.desktop_layer.keep_front != self.keep_front:
                self.desktop_layer.set_keep_front(self.keep_front)
            self.calendar_title = dialog.title.text().strip() or DEFAULT_TITLE
            self.setWindowTitle(self.calendar_title)
            self.caption.setText(self.calendar_title)
            if self.tray is not None:
                self.tray.setToolTip(self.calendar_title)
            self.opacity = dialog.opacity.value()
            self.acrylic_enabled = dialog.acrylic.isChecked()
            self.archive_hours = dialog.archive_hours.value()
            self.sweep_archives(refresh=False)
            self.change_theme(dialog.theme_choice.currentData())

    def bind_hotkey(self, sequence):
        try:
            keys = shortcut_keys(sequence)
        except ValueError as error:
            return str(error)
        text = sequence.toString(QKeySequence.SequenceFormat.PortableText)
        if self.hotkey.active is not None and self.hotkey_text == text:
            return ""
        if not self.hotkey.bind(keys):
            return "该组合键已被 Windows 或其他软件占用。"
        self.hotkey_text = text
        return ""

    def update_acrylic(self):
        if self.isVisible() and QApplication.platformName() == "windows":
            if self.acrylic_enabled:
                clip_rounded_window(self)
            else:
                self.clearMask()
            applied = enable_acrylic(int(self.winId()), self.acrylic_enabled, self.theme_name == "dark")
            self.acrylic_active = self.acrylic_enabled and applied

    def set_pinned(self, pinned):
        self.pinned = pinned
        label = "解锁窗口位置" if pinned else "锁定窗口位置"
        self.pin_nav.setToolTip(label)
        self.pin_nav.setAccessibleName(label)
        self.apply_size_lock()
        self.save_window_state()

    def apply_size_lock(self):
        if self.pinned:
            self.setFixedSize(self.size())
        else:
            self.setMinimumSize(self.MINIMUM)
            self.setMaximumSize(16777215, 16777215)
        self.resize_grip.setEnabled(not self.pinned)

    def cycle_size(self):
        if self.pinned:
            return
        bounds = self.screen().availableGeometry()
        presets = [QSize(min(width, bounds.width()), min(height, bounds.height()))
                   for width, height in self.SIZE_PRESETS]
        nearest = min(
            range(len(presets)),
            key=lambda index: abs(presets[index].width() - self.width()) + abs(presets[index].height() - self.height()),
        )
        self.resize(presets[(nearest + 1) % len(presets)])
        self.keep_visible()
        self.save_window_state()

    def install_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.close_nav.setToolTip("关闭")
            self.close_nav.setAccessibleName("关闭")
            return
        app = QApplication.instance()
        app.setQuitOnLastWindowClosed(False)
        icon = symbol("event", "#a0c9bd")
        app.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(self.calendar_title)
        menu = popup_menu(self, recurring=True)
        menu.addAction("显示日历", self.restore_from_tray)
        menu.addSeparator()
        menu.addAction("退出", self.quit_application)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activated)
        self.tray.show()

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.restore_from_tray()

    def restore_from_tray(self):
        modal = QApplication.activeModalWidget()
        if modal is None:
            self.switch_page(0)
        self.keep_visible()
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        target = modal or self
        target.raise_()
        target.activateWindow()
        if self.desktop_layer is not None:
            self.desktop_layer.summon(int(target.winId()))

    def quit_application(self):
        self.quitting = True
        if self.hotkey:
            self.hotkey.clear()
        self.close()
        QApplication.instance().quit()

    def restore_geometry(self):
        config = self.config
        self.resize(config.get("width", 1120), config.get("height", 715))
        if "left" in config and "top" in config:
            location = QPoint(config["left"], config["top"])
            if QApplication.screenAt(location):
                self.move(location)
                self.keep_visible()
                return
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 20, screen.top() + 22)

    def keep_visible(self):
        current = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        bounds = current.availableGeometry()
        width = min(self.width(), bounds.width())
        height = min(self.height(), bounds.height())
        left = min(max(self.x(), bounds.left()), bounds.right() + 1 - width)
        top = min(max(self.y(), bounds.top()), bounds.bottom() + 1 - height)
        if self.pinned and (width != self.width() or height != self.height()):
            self.setFixedSize(width, height)
        self.setGeometry(QRect(left, top, width, height))

    def screen_removed(self, _screen):
        def move_to_remaining_screen():
            self.keep_visible()
            self.save_window_state()

        QTimer.singleShot(0, move_to_remaining_screen)

    def showEvent(self, event):
        super().showEvent(event)
        if self.desktop_enabled and sys.platform == "win32" and self.desktop_layer is None:
            self.desktop_layer = DesktopLayer(int(self.winId()))
        if self.desktop_layer is not None:
            QTimer.singleShot(0, self.start_desktop_layer)
            self.order_timer.start()
        QTimer.singleShot(0, self.update_acrylic)

    def hideEvent(self, event):
        if not event.spontaneous():  # Qt also sends a hide event for native minimization.
            self.order_timer.stop()
            if self.desktop_layer is not None:
                self.desktop_layer.stop()
        super().hideEvent(event)

    def start_desktop_layer(self):
        if self.isVisible() and self.desktop_layer is not None:
            self.desktop_layer.keep_front = self.keep_front
            self.desktop_layer.start()

    def nativeEvent(self, event_type, message):
        if getattr(self, "desktop_enabled", False) and event_type == b"windows_generic_MSG":
            event = wintypes.MSG.from_address(int(message))
            hotkey = getattr(self, "hotkey", None)
            if event.message == 0x0312 and hotkey and event.wParam == hotkey.active:
                self.restore_from_tray()
                return True, 0
            if event.message == 0x0112 and event.wParam & 0xFFF0 == 0xF020:
                return True, 0  # Keep the desktop widget in place instead of animating a restore.
        return super().nativeEvent(event_type, message)

    def empty_row_height(self):
        return min(72, max(43, 43 + (self.height() - 570) // 16))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "undo_bar"):
            self.position_undo()
        if hasattr(self, "record_list"):
            self.query.setFixedHeight(min(54, max(31, 31 + (self.height() - 570) // 18)))
            if self.record_list.count() == 1:
                item = self.record_list.item(0)
                if item.data(Qt.ItemDataRole.UserRole) is None:
                    item.setSizeHint(QSize(0, self.empty_row_height()))
        if getattr(self, "acrylic_enabled", False) and self.isVisible() and QApplication.platformName() == "windows":
            clip_rounded_window(self)

    def position_undo(self):
        self.undo_bar.adjustSize()
        self.undo_bar.move(self.width() - self.undo_bar.width() - 25,
                           self.height() - self.undo_bar.height() - 27)

    def sync_desktop(self):
        if self.desktop_layer and self.isVisible():
            self.desktop_layer.sync()

    def save_window_state(self):
        try:
            self.store.save_window_state(
                {"left": self.x(), "top": self.y(), "width": self.width(), "height": self.height(),
                 "theme": self.theme_name, "opacity": self.opacity, "acrylic": self.acrylic_enabled,
                 "pinned": self.pinned, "title": self.calendar_title, "archive_hours": self.archive_hours,
                 "hotkey": self.hotkey_text, "keep_front": self.keep_front, "animations": self.animations,
                 "folders": [str(path) for path in self.folders], "sidebar_index": self.sidebar_index}
            )
        except OSError as error:
            message_dialog(self, "窗口位置保存失败", str(error))

    def closeEvent(self, event):
        self.save_window_state()
        if self.tray is not None and not self.quitting:
            event.ignore()
            self.hide()
            return
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)


def main():
    parser = argparse.ArgumentParser(description="Windows 桌面月历原型")
    parser.add_argument("--data-dir", type=Path, default=APP_DIR / "data")
    parser.add_argument("--windowed", action="store_true", help="使用普通应用窗口")
    parser.add_argument("--startup", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    startup = StartupRegistration.from_application()
    close_mutex = None
    try:
        if options.startup and (startup is None or not startup.enabled()):
            return 0
        manager = Backups(options.data_dir)
        manager.data.parent.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(manager.data.with_name(f".{manager.data.name}.calendar.lock")))
        if not lock.tryLock(0):
            if options.startup:
                return 0
            QMessageBox.information(None, "桌面月历", "这个数据目录已由一个月历窗口打开。")
            return 1
        legacy_path = manager.data / "calendar.lock"
        if legacy_path.exists():
            legacy_lock = QLockFile(str(legacy_path))
            if not legacy_lock.tryLock(0):
                QMessageBox.information(None, "桌面月历", "旧版月历正在使用这个目录，请先从托盘退出旧版。")
                return 1
            legacy_lock.unlock()
        manager.recover_interrupted_restore()
        manager.data.mkdir(exist_ok=True)
        if startup is not None:
            close_mutex = startup.installation_mutex()
        window = CalendarPanel(Store(manager.data), desktop_enabled=not options.windowed, startup=startup)
    except (OSError, ValueError) as error:
        if close_mutex:
            close_mutex()
        QMessageBox.critical(None, "无法打开月历", str(error))
        return 1
    window.show()
    try:
        return app.exec()
    finally:
        if close_mutex:
            close_mutex()


if __name__ == "__main__":
    sys.exit(main())
