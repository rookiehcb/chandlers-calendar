from dataclasses import dataclass
from datetime import timedelta

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from appearance import record_symbol, tag_badge, tag_ink
from model import day_labels


class RecordLine(QPushButton):
    HEIGHT = 29

    def __init__(self, calendar, day, record):
        super().__init__(objectName="calendarLine")
        self.calendar = calendar
        self.day = day
        self.record_id = record.id
        self.span_cells = []
        self.continues_left = False
        self.continues_right = False
        self.title = record.title
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setIconSize(QSize(14, 14))
        self.setProperty("completed", record.done)
        self.setIcon(record_symbol(record, calendar.today.isoformat(), calendar.theme))
        self.tags = [calendar.store.tags[key] for key in record.tag_ids if key in calendar.store.tags]
        self.setAccessibleName(record.title)
        self.preview = None
        self.hover_delay = QTimer(self, singleShot=True, interval=190)
        self.hover_delay.timeout.connect(self.show_title)
        tag = calendar.store.tags.get(record.tag_ids[0]) if record.tag_ids else None
        if tag:
            tint = QColor(tag.color)
            alpha = 28 if record.done else (80 if calendar.theme_name == "dark" else 48)
            self.setStyleSheet(
                f"QPushButton#calendarLine {{ color: {tag_ink(tag.color, calendar.theme)}; "
                f"background: rgba({tint.red()}, {tint.green()}, {tint.blue()}, {alpha}); }}"
                f"QPushButton#calendarLine:hover {{ background: {calendar.theme.hover}; border-color: {tint.name()}; }}"
            )
        self.clicked.connect(lambda: calendar.open_record(record, self))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        prefix = "‹  " if self.continues_left else ""
        margin = 30 + self.fontMetrics().horizontalAdvance(prefix) + (12 if self.continues_right else 0)
        text = self.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, max(0, self.width() - margin))
        self.setText((prefix + text).replace("&", "&&"))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.continues_right:
            painter = QPainter(self)
            painter.setPen(QColor(self.calendar.theme.muted))
            painter.drawText(self.rect().adjusted(4, 0, -6, 0),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "›")
            painter.end()

    def leaveEvent(self, event):
        self.clear_title()
        super().leaveEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self.hover_delay.start()

    def hideEvent(self, event):
        self.clear_title()
        super().hideEvent(event)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            return True
        return super().event(event)

    def show_title(self):
        if self.preview is not None or not self.isVisible() or not self.underMouse():
            return
        preview = QFrame(self, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowTransparentForInput)
        preview.setObjectName("titlePreview")
        preview.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        preview.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        layout = QVBoxLayout(preview)
        layout.setContentsMargins(10, 6, 10, 6)
        title = QLabel(self.title, wordWrap=True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setMaximumWidth(330)
        layout.addWidget(title)
        if self.tags:
            chips = QGridLayout()
            for i, tag in enumerate(self.tags[:12]):
                chips.addWidget(tag_badge(tag, self.calendar.theme), i // 3, i % 3)
            if len(self.tags) > 12:
                chips.addWidget(QLabel(f"+{len(self.tags) - 12}"), 4, 0)
            layout.addLayout(chips)
        preview.adjustSize()
        point = QCursor.pos() + QPoint(12, 15)
        bounds = (QGuiApplication.screenAt(point) or self.screen()).availableGeometry()
        preview.move(
            min(max(point.x(), bounds.left()), bounds.right() - preview.width() + 1),
            min(max(point.y(), bounds.top()), bounds.bottom() - preview.height() + 1),
        )
        self.preview = preview
        preview.show()

    def clear_title(self):
        self.hover_delay.stop()
        if self.preview is not None:
            self.preview.hide()
            self.preview.deleteLater()
            self.preview = None

    def contextMenuEvent(self, event):
        self.clear_title()
        day = self.day
        if self.span_cells:
            x = event.globalPos().x()
            cell = min(self.span_cells, key=lambda item: abs(item.mapToGlobal(item.rect().center()).x() - x))
            day = cell.day
        self.calendar.open_entry_menu(self.record_id, event.globalPos(), day)
        event.accept()


class DayCell(QFrame):
    ROW_TOP = 39
    ROW_PITCH = RecordLine.HEIGHT + 2

    def __init__(self, calendar, day, records, adjacent, today):
        super().__init__(objectName="day")
        self.calendar = calendar
        self.day = day
        self.setProperty("adjacent", adjacent)
        self.setProperty("current", day == today)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumHeight(72)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 4, 5, 4)
        layout.setSpacing(3)
        header = QHBoxLayout()
        header.setSpacing(3)
        role = "today" if day == today else ("mutedDay" if adjacent else "dayNumber")
        number = QLabel(str(day.day), objectName=role, alignment=Qt.AlignmentFlag.AlignCenter)
        number.setFixedSize(32, 32)
        header.addWidget(number)
        lunar, holiday = day_labels(day)
        subtitle = QLabel(lunar, objectName="outside" if adjacent else "calendarHint")
        header.addWidget(subtitle)
        header.addStretch()
        if holiday:
            header.addWidget(QLabel(holiday, objectName="holiday" if holiday == "休" else "workday"))
        for label in (number, subtitle):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addLayout(header)

        rows = QVBoxLayout()
        rows.setSpacing(2)
        self.span_spacer = QWidget()
        rows.addWidget(self.span_spacer)
        self.span_spacer.hide()
        self.reserved = 0
        self.hidden_spans = 0
        self.lines = [RecordLine(calendar, day, record) for record in records if not record.spans_other_days()]
        for line in self.lines:
            rows.addWidget(line)
        self.more = QPushButton(objectName="overflow")
        self.more.setFixedHeight(RecordLine.HEIGHT)
        self.more.setToolTip("查看当天全部事项")
        self.more.clicked.connect(lambda: calendar.open_day(day, records, self.more))
        rows.addWidget(self.more)
        layout.addLayout(rows)
        layout.addStretch()
        self.adjust_lines()

    def capacity(self):
        return max(1, (self.height() - self.ROW_TOP - 2) // self.ROW_PITCH)

    def reserve_for_spans(self, reserved, hidden):
        self.reserved = reserved
        self.hidden_spans = hidden
        self.span_spacer.setFixedHeight(max(0, reserved * self.ROW_PITCH - 2))
        self.span_spacer.setVisible(reserved > 0)
        self.adjust_lines()

    def adjust_lines(self):
        slots = self.capacity() - self.reserved
        overflow = self.hidden_spans > 0 or len(self.lines) > slots
        visible = max(0, slots - (1 if overflow else 0))
        for position, line in enumerate(self.lines):
            line.setVisible(position < visible)
        self.more.setVisible(overflow)
        if overflow:
            self.more.setText(f"+{len(self.lines) + self.hidden_spans - visible}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_lines()

    def contextMenuEvent(self, event):
        self.calendar.open_add_menu(self.day, event.globalPos())
        event.accept()


@dataclass
class WeekBar:
    columns: range
    lane: int
    button: RecordLine


class MonthGrid(QWidget):
    def __init__(self, calendar):
        super().__init__()
        self.calendar = calendar
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(3)
        self.cells = {}
        self.weeks = []
        for column, weekday in enumerate("一二三四五六日"):
            label = QLabel(weekday, objectName="weekday" if column < 5 else "weekend",
                           alignment=Qt.AlignmentFlag.AlignCenter)
            self.grid.addWidget(label, 0, column)
            self.grid.setColumnStretch(column, 1)
        for row in range(1, 7):
            self.grid.setRowStretch(row, 1)

    def rebuild(self, month, today, records):
        for _cells, bars in self.weeks:
            for bar in bars:
                bar.button.hide()
                bar.button.deleteLater()
        for cell in self.cells.values():
            self.grid.removeWidget(cell)
            cell.hide()
            cell.deleteLater()
        self.cells = {}
        self.weeks = []
        active = [record for record in records if not record.archived]
        spanning = [record for record in active if record.spans_other_days()]
        first = month - timedelta(days=month.weekday())
        for week in range(6):
            days = [first + timedelta(days=7 * week + column) for column in range(7)]
            cells = []
            for column, day in enumerate(days):
                items = [record for record in active if record.covers(day)]
                cell = DayCell(self.calendar, day, items, day.month != month.month, today)
                self.grid.addWidget(cell, week + 1, column)
                cell.show()
                self.cells[day] = cell
                cells.append(cell)
            self.weeks.append((cells, self.week_bars(days, cells, spanning)))
        self.place_bars()

    def week_bars(self, days, cells, records):
        spans = []
        for record in records:
            left = None
            previous = None
            for index in range(8):
                occurrence = record.occurrence_on(days[index]) if index < 7 else None
                if occurrence == previous:
                    continue
                if left is not None:
                    spans.append((left, index, record))
                left = index if occurrence is not None else None
                previous = occurrence
        lane_ends = []
        bars = []
        for left, right, record in sorted(spans, key=lambda span: (span[0], -span[1])):
            lane = next((i for i, end in enumerate(lane_ends) if end <= left), len(lane_ends))
            if lane == len(lane_ends):
                lane_ends.append(right)
            else:
                lane_ends[lane] = right
            button = RecordLine(self.calendar, days[left], record)
            button.setParent(self)
            button.hide()
            button.span_cells = cells[left:right]
            if left == 0:
                button.continues_left = record.occurrence_on(days[0] - timedelta(days=1)) == record.occurrence_on(days[0])
            if right == 7:
                button.continues_right = record.occurrence_on(days[6] + timedelta(days=1)) == record.occurrence_on(days[6])
            bars.append(WeekBar(range(left, right), lane, button))
        return bars

    def place_bars(self):
        if not self.isVisible():
            return
        # Position overlays against the current grid, before making them visible.
        self.grid.activate()
        for cells, bars in self.weeks:
            limit = min(cell.capacity() for cell in cells)
            per_day = [[bar for bar in bars if column in bar.columns] for column in range(7)]
            if any(
                max((bar.lane + 1 for bar in spans), default=0) + len(cell.lines) > limit
                for cell, spans in zip(cells, per_day)
            ):
                limit -= 1
            for cell, spans in zip(cells, per_day):
                visible = [bar for bar in spans if bar.lane < limit]
                reserved = max((bar.lane + 1 for bar in visible), default=0)
                cell.reserve_for_spans(reserved, len(spans) - len(visible))
            for bar in bars:
                if bar.lane >= limit:
                    bar.button.hide()
                    continue
                left = cells[bar.columns.start]
                right = cells[bar.columns.stop - 1]
                x = left.x() + 5
                y = left.y() + DayCell.ROW_TOP + bar.lane * DayCell.ROW_PITCH
                bar.button.setGeometry(x, y, right.geometry().right() - 4 - x, RecordLine.HEIGHT)
                bar.button.raise_()
                bar.button.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.place_bars()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_bars()
