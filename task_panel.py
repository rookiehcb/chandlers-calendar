from datetime import date

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from appearance import record_symbol, symbol, tag_ink, tool_button
from model import task_sections
from motion import SlideEffect, animate_progress, slide


class TaskRow(QFrame):
    activated = Signal()

    def __init__(self, calendar, record, overdue=False):
        super().__init__(objectName="taskLine")
        self.calendar = calendar
        self.record_id = record.id
        self.setProperty("history", record.done or overdue)
        self.setMinimumHeight(46)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(record.title)
        self.setToolTip(calendar.record_tooltip(record))
        self.activated.connect(lambda: calendar.edit(record, self))
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 4, 5, 4)
        row.setSpacing(7)
        complete = self.complete = tool_button("task", ("恢复 " if record.done else "完成 ") + record.title, calendar.theme.muted)
        complete.setIcon(record_symbol(record, calendar.today.isoformat(), calendar.theme))
        complete.setIconSize(QSize(22, 22))
        complete.setFixedSize(31, 31)
        complete.clicked.connect(lambda: calendar.toggle_completed(record))
        row.addWidget(complete)
        if record.start:
            day = date.fromisoformat(record.start)
            label = QLabel(f"{day.month}月{day.day}日", objectName="taskDate")
            label.setFixedWidth(65)
            row.addWidget(label)
        title = QLabel(record.title, objectName="taskTitle", wordWrap=True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setProperty("completed", record.done)
        tag = calendar.store.tags.get(record.tag_ids[0]) if record.tag_ids else None
        if tag:
            title.setStyleSheet(f"color: {tag_ink(tag.color, calendar.theme)};")
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(title, 1)

        archive_slot = QWidget()
        archive_slot.setFixedSize(24, 24)
        slot = QHBoxLayout(archive_slot)
        slot.setContentsMargins(0, 0, 0, 0)
        self.archive = tool_button("archive", "归档 " + record.title, calendar.theme.muted)
        self.archive.setFixedSize(24, 24)
        self.archive.clicked.connect(lambda: calendar.set_archived(record, True))
        self.archive.hide()
        slot.addWidget(self.archive)
        row.addWidget(archive_slot)

    def enterEvent(self, event):
        self.archive.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.archive.hasFocus():
            self.archive.hide()
        super().leaveEvent(event)

    def focusInEvent(self, event):
        self.archive.show()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        if not self.underMouse() and not self.archive.hasFocus():
            self.archive.hide()
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        self.calendar.open_entry_menu(self.record_id, event.globalPos())
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.activated.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class FolderRow(QFrame):
    def __init__(self, calendar, path):
        super().__init__(objectName="taskLine")
        self.setMinimumHeight(42)
        self.setToolTip(str(path))
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 3, 5, 3)
        row.setSpacing(5)
        name = path.name or path.anchor
        link = QPushButton(name, objectName="folderLink")
        link.setIcon(symbol("folder", calendar.theme.accent))
        link.setToolTip(str(path))
        link.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        link.clicked.connect(lambda: calendar.open_folder(path))
        row.addWidget(link, 1)
        remove = tool_button("close", "移除快捷入口", calendar.theme.muted)
        remove.clicked.connect(lambda: calendar.remove_folder(path))
        row.addWidget(remove)


class CompletionTrail(QWidget):
    def __init__(self, parent, rect, image, center, theme, completed):
        super().__init__(parent)
        self.setGeometry(rect)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.image = image
        self.center = center
        self.theme = theme
        self.completed = completed
        self.progress = 0.0
        self.entry = animate_progress(self, self.update_progress, 145, eased=False)
        self.entry.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self.entry.start()

    def update_progress(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.progress
        painter.setOpacity(1.0 - min(1.0, max(0.0, (t - 0.32) / 0.68)))
        height = self.height() * (1.0 - 0.20 * t)
        painter.translate(0, (self.height() - height) / 2)
        painter.scale(1, height / max(1, self.height()))
        painter.drawPixmap(QPoint(), self.image)
        square = QRectF(self.center.x() - 9, self.center.y() - 9, 18, 18)
        painter.setPen(QPen(QColor(self.theme.accent), 1.5))
        painter.setBrush(QColor(self.theme.accent if self.completed else self.theme.row))
        painter.drawRoundedRect(square, 4, 4)
        if self.completed:
            check_pen = QPen(QColor(self.theme.accent_ink), 1.7)
            check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(check_pen)
            center = QPointF(self.center)
            start = center + QPointF(-4, 0)
            corner = center + QPointF(-1, 3)
            end = center + QPointF(5, -4)
            stroke = min(1.0, t / 0.48)
            painter.drawLine(start, QLineF(start, corner).pointAt(min(1.0, 2 * stroke)))
            if stroke > 0.5:
                painter.drawLine(corner, QLineF(corner, end).pointAt(2 * stroke - 1.0))
        painter.end()


class TaskPanel(QFrame):
    WIDTH = 333

    def __init__(self, calendar):
        super().__init__(objectName="taskBoard")
        self.calendar = calendar
        self.completion_trail = None
        self.setFixedWidth(self.WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(11, 9, 11, 10)
        layout.setSpacing(7)
        header = QHBoxLayout()
        header.addWidget(QLabel("待办", objectName="taskHeading"))
        header.addStretch()
        self.history_button = tool_button("history", "显示逾期与最近确认", calendar.theme.muted)
        self.folders_button = tool_button("folder", "显示快速访问", calendar.theme.muted)
        self.panel_buttons = QButtonGroup(self)
        for button, index in ((self.history_button, 0), (self.folders_button, 1)):
            button.setCheckable(True)
            self.panel_buttons.addButton(button, index)
            header.addWidget(button)
        layout.addLayout(header)

        self.active_scroll, self.rows = self.scroll_rows()
        active_scroll = self.active_scroll
        layout.addWidget(active_scroll, 1)

        self.lower = QStackedWidget()
        self.lower.setFixedHeight(273)
        history = QFrame(objectName="taskHistory")
        history_layout = QVBoxLayout(history)
        history_layout.setContentsMargins(7, 7, 7, 6)
        history_layout.setSpacing(3)
        self.history_scroll, self.history_rows = self.scroll_rows()
        history_scroll = self.history_scroll
        history_layout.addWidget(history_scroll)
        self.lower.addWidget(history)

        folders = QFrame(objectName="taskHistory")
        folder_layout = QVBoxLayout(folders)
        folder_layout.setContentsMargins(7, 7, 7, 6)
        folder_layout.setSpacing(4)
        folder_header = QHBoxLayout()
        folder_header.addWidget(QLabel("快速访问", objectName="taskGroup"))
        folder_header.addStretch()
        self.add_folder_button = tool_button("plus", "固定文件夹", calendar.theme.muted)
        self.add_folder_button.clicked.connect(calendar.pick_folder)
        folder_header.addWidget(self.add_folder_button)
        folder_layout.addLayout(folder_header)
        folders_scroll, self.folder_rows = self.scroll_rows()
        folder_layout.addWidget(folders_scroll)
        self.lower.addWidget(folders)
        layout.addWidget(self.lower)
        self.lower.setCurrentIndex(calendar.sidebar_index)
        self.panel_buttons.button(calendar.sidebar_index).setChecked(True)
        self.panel_buttons.idClicked.connect(self.select_panel)

    def select_panel(self, index):
        self.lower.setCurrentIndex(index)
        self.calendar.sidebar_index = index
        self.calendar.save_window_state()

    @staticmethod
    def scroll_rows():
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background: transparent;")
        content = QWidget(objectName="taskContent")
        rows = QVBoxLayout(content)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        rows.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(content)
        return scroll, rows

    @staticmethod
    def clear(rows):
        while rows.count():
            widget = rows.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def add_section(self, rows, group, tasks, *, overdue=False):
        label = QLabel(group, objectName="taskGroup")
        label.setContentsMargins(4, 5, 0, 2)
        rows.addWidget(label)
        label.show()
        for task in tasks:
            item = TaskRow(self.calendar, task, overdue)
            rows.addWidget(item)
            item.show()

    def visible_rows(self):
        for scroll, rows in ((self.active_scroll, self.rows), (self.history_scroll, self.history_rows)):
            viewport = scroll.viewport()
            if not viewport.isVisible():
                continue
            rows.activate()
            for index in range(rows.count()):
                row = rows.itemAt(index).widget()
                if isinstance(row, TaskRow):
                    pos = row.mapTo(viewport, QPoint())
                    effect = row.graphicsEffect()
                    if isinstance(effect, SlideEffect):
                        pos += effect.position_offset()
                    yield row, viewport, pos

    def capture_change(self, record_id):
        self.stop_completion_trail()
        positions = {}
        removed = None
        for row, viewport, pos in self.visible_rows():
            positions[row.record_id] = viewport, pos
            rect = row.rect().translated(pos)
            if row.record_id == record_id and viewport.rect().intersects(rect):
                center = row.complete.mapTo(row, row.complete.rect().center())
                removed = viewport, rect, row.grab(), center
        return positions, removed

    def stop_completion_trail(self):
        if self.completion_trail is not None:
            self.completion_trail.hide()
            self.completion_trail.deleteLater()
            self.completion_trail = None

    def animate_change(self, change, record_id, completed):
        if change is None:
            return
        positions, removed = change
        for row, viewport, pos in self.visible_rows():
            old = positions.get(row.record_id)
            if old is not None and old[0] is viewport:
                delta = max(-45, min(45, old[1].y() - pos.y()))
                if delta and viewport.rect().intersects(row.rect().translated(pos)):
                    slide(row, QPoint(0, delta), duration=145)
            elif row.record_id == record_id and viewport.rect().intersects(row.rect().translated(pos)):
                slide(row, QPoint(0, -5), opacity=0.45, duration=145)
        if removed is not None:
            viewport, rect, image, center = removed
            trail = CompletionTrail(viewport, rect, image, center, self.calendar.theme, completed)
            self.completion_trail = trail
            trail.destroyed.connect(lambda: self.forget_trail(trail))

    def forget_trail(self, trail):
        if self.completion_trail is trail:
            self.completion_trail = None

    def refresh(self):
        self.stop_completion_trail()
        self.clear(self.rows)
        self.clear(self.history_rows)
        self.history_button.setIcon(symbol("history", self.calendar.theme.muted))
        self.folders_button.setIcon(symbol("folder", self.calendar.theme.muted))
        self.add_folder_button.setIcon(symbol("plus", self.calendar.theme.muted))
        self.refresh_folders()
        active, overdue, finished = task_sections(self.calendar.store.records.values(), self.calendar.today.isoformat())
        for group, tasks in active.items():
            if tasks:
                self.add_section(self.rows, group, tasks)
        if not any(active.values()):
            self.rows.addWidget(QLabel("没有待处理事项", objectName="quiet"))
        if overdue:
            self.add_section(self.history_rows, "逾期", overdue, overdue=True)
        self.add_section(self.history_rows, "最近确认", finished)
        if not finished:
            self.history_rows.addWidget(QLabel("暂无确认事项", objectName="quiet"))

    def refresh_folders(self):
        self.clear(self.folder_rows)
        for path in self.calendar.folders:
            self.folder_rows.addWidget(FolderRow(self.calendar, path))
        if not self.calendar.folders:
            self.folder_rows.addWidget(QLabel("点击 + 固定常用文件夹", objectName="quiet"))
