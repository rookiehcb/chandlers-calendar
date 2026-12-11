from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QDate, QLocale, QPoint, QRect, QSize, QTime, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QKeySequence, QPainter, QPen, QPixmap, QTextCharFormat
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCalendarWidget, QCheckBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QKeySequenceEdit, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton,
    QScrollArea, QSlider, QSpinBox, QTimeEdit, QToolButton, QVBoxLayout, QWidget,
)

from appearance import MenuCombo, popup_menu, symbol, tag_badge, tool_button
from model import COLORS, KINDS, REPEATS, Record, Store, Tag
from motion import animate_progress, animations_allowed, drop_item, slide, stop_slide


class CalendarDateEdit(QDateEdit):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        color = self.palette().buttonText().color().name()
        symbol("down", color).paint(painter, QRect(self.width() - 20, (self.height() - 14) // 2, 14, 14))
        painter.end()


class DatePicker(QCalendarWidget):
    def __init__(self):
        super().__init__()
        self.progress = 1.0
        self.entry = animate_progress(self, self.update_progress, 150, eased=False)

    def showEvent(self, event):
        super().showEvent(event)
        if animations_allowed(self):
            self.update_progress(0.0)
            self.entry.start()

    def hideEvent(self, event):
        self.entry.stop()
        self.progress = 1.0
        super().hideEvent(event)

    def update_progress(self, progress):
        self.progress = progress
        self.updateCells()

    def paintCell(self, painter, rect, day):
        painter.save()
        if self.progress < 1.0:
            first = QDate(self.yearShown(), self.monthShown(), 1)
            first = first.addDays(1 - first.dayOfWeek())
            row = max(0, first.daysTo(day) // 7)
            offset, alpha = drop_item(self.progress, row, 6)
            painter.setClipRect(rect)
            painter.translate(0, offset)
            painter.setOpacity(alpha)
        super().paintCell(painter, rect, day)
        if day == QDate.currentDate() and day != self.selectedDate():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(self.palette().text().color(), 1))
            painter.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 5, 5)
            painter.restore()
        painter.restore()


def date_field(value: str) -> QDateEdit:
    selected = QDate.fromString(value, Qt.DateFormat.ISODate) if value else QDate.currentDate()
    field = CalendarDateEdit(selected)
    field.setCalendarPopup(True)
    picker = DatePicker()
    picker.setLocale(QLocale(QLocale.Language.Chinese, QLocale.Country.China))
    picker.setMinimumSize(288, 245)
    picker.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
    picker.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    palette = QApplication.palette()
    weekend = QTextCharFormat()
    weekend.setForeground(palette.placeholderText().color())
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        picker.setWeekdayTextFormat(day, weekend)
    field.setCalendarWidget(picker)
    month_button = picker.findChild(QToolButton, "qt_calendar_monthbutton")
    if month_button is not None and month_button.menu() is not None:
        original = month_button.menu()
        menu = popup_menu(month_button, recurring=True)
        menu.addActions(original.actions())
        menu.triggered.connect(original.triggered.emit)
        month_button.setMenu(menu)
    for name, glyph in (("qt_calendar_prevmonth", "back"), ("qt_calendar_nextmonth", "next")):
        button = picker.findChild(QToolButton, name)
        if button is not None:
            button.setArrowType(Qt.ArrowType.NoArrow)
            button.setIcon(symbol(glyph, palette.buttonText().color().name()))
            button.setIconSize(QSize(18, 18))
    field.setDisplayFormat("yyyy-MM-dd")
    return field


def time_field(value: str, fallback: str) -> QTimeEdit:
    field = QTimeEdit(QTime.fromString(value or fallback, "HH:mm"))
    field.setDisplayFormat("HH:mm")
    field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    return field


class SurfaceDialog(QDialog):
    def __init__(self, parent, name):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(name)
        self.theme = parent.theme
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        surface = self.surface = QFrame(objectName="dialogSurface")
        layout.addWidget(surface)
        self.content = QVBoxLayout(surface)
        self.content.setContentsMargins(20, 15, 20, 18)
        self.content.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(QLabel(name, objectName="heading"))
        header.addStretch()
        close = tool_button("close", "关闭", parent.theme.muted)
        close.clicked.connect(self.reject)
        header.addWidget(close)
        self.content.addLayout(header)
        self.anchor = None
        self.anchor_area = None

    def showEvent(self, event):
        super().showEvent(event)
        if self.anchor is not None:
            source = self.anchor_area or self.anchor.rect()
            point = self.anchor.mapToGlobal(source.bottomLeft()) + QPoint(0, 5)
            bounds = (QGuiApplication.screenAt(point) or self.parentWidget().screen()).availableGeometry()
            direction = -1
            if point.y() + self.height() > bounds.bottom():
                point.setY(self.anchor.mapToGlobal(source.topLeft()).y() - self.height() - 5)
                direction = 1
            self.move(
                max(bounds.left(), min(point.x(), bounds.right() - self.width() + 1)),
                max(bounds.top(), min(point.y(), bounds.bottom() - self.height() + 1)),
            )
            if animations_allowed(self):
                slide(self.surface, QPoint(0, direction * 8), opacity=0.40, scale=0.985, duration=155)

    def hideEvent(self, event):
        stop_slide(self.surface)
        super().hideEvent(event)


def message_dialog(parent, name, message, action="", *, destructive=False):
    dialog = SurfaceDialog(parent, name)
    dialog.setMinimumWidth(370)
    text = QLabel(message, wordWrap=True)
    text.setTextFormat(Qt.TextFormat.PlainText)
    dialog.content.addWidget(text)
    buttons = QHBoxLayout()
    buttons.addStretch()
    dismiss = QPushButton("取消" if action else "关闭")
    dismiss.setDefault(True)
    dismiss.clicked.connect(dialog.reject if action else dialog.accept)
    buttons.addWidget(dismiss)
    if action:
        submit = QPushButton(action, objectName="dangerAction" if destructive else "primary")
        submit.setAutoDefault(False)
        submit.clicked.connect(dialog.accept)
        buttons.addWidget(submit)
    dialog.content.addLayout(buttons)
    dismiss.setFocus()
    return dialog.exec() == QDialog.DialogCode.Accepted


class SettingsDialog(SurfaceDialog):
    def __init__(self, parent):
        super().__init__(parent, "设置")
        self.setMinimumWidth(460)
        form = QFormLayout()
        form.setSpacing(12)
        self.title = QLineEdit(parent.calendar_title)
        self.title.setMaxLength(80)
        form.addRow("窗口标题", self.title)
        self.theme_choice = MenuCombo()
        for key, name in (("dark", "深色"), ("light", "浅色")):
            self.theme_choice.addItem(name, key)
        self.theme_choice.setCurrentIndex(self.theme_choice.findData(parent.theme_name))
        form.addRow("主题", self.theme_choice)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(55, 100)
        self.opacity.setValue(parent.opacity)
        value = QLabel(f"{parent.opacity}%")
        value.setFixedWidth(42)
        self.opacity.valueChanged.connect(lambda percent: value.setText(f"{percent}%"))
        row = QHBoxLayout()
        row.addWidget(self.opacity, 1)
        row.addWidget(value)
        form.addRow("面板不透明度", row)
        self.acrylic = QCheckBox("使用 Windows 毛玻璃")
        self.acrylic.setChecked(parent.acrylic_enabled)
        form.addRow("", self.acrylic)
        self.archive_hours = QSpinBox()
        self.archive_hours.setRange(1, 8760)
        self.archive_hours.setSuffix(" 小时")
        self.archive_hours.setValue(parent.archive_hours)
        self.archive_hours.setToolTip("从逾期开始或点击确认完成时计时")
        form.addRow("自动归档时限", self.archive_hours)
        self.hotkey = QKeySequenceEdit(QKeySequence(parent.hotkey_text))
        self.hotkey.setMaximumSequenceLength(1)
        self.hotkey.setClearButtonEnabled(True)
        self.hotkey.setAccessibleName("显示月历快捷键")
        self.hotkey.setEnabled(parent.hotkey is not None)
        form.addRow("显示月历快捷键", self.hotkey)
        self.hotkey_status = QLabel(parent.hotkey_error or "按 Ctrl 或 Alt 加字母、数字或 F1–F11。清空可关闭。", objectName="quiet", wordWrap=True)
        form.addRow("", self.hotkey_status)
        self.keep_front = QCheckBox("切换应用时保持月历在最前")
        self.keep_front.setChecked(parent.keep_front)
        form.addRow("", self.keep_front)
        self.motion = QCheckBox("启用界面动效")
        self.motion.setChecked(parent.animations)
        form.addRow("", self.motion)
        self.start_at_login = QCheckBox("登录 Windows 时自动启动")
        self.start_at_login.setEnabled(parent.startup is not None)
        if parent.startup is not None:
            try:
                self.start_at_login.setChecked(parent.startup.enabled())
            except OSError:
                self.start_at_login.setEnabled(False)
                self.start_at_login.setToolTip("无法读取 Windows 的自启动设置。")
        else:
            self.start_at_login.setToolTip("安装版提供此设置。")
        form.addRow("", self.start_at_login)
        labels = QPushButton("管理标签")
        labels.setIcon(symbol("tag", parent.theme.muted))
        labels.clicked.connect(lambda: parent.manage_tags(self))
        form.addRow("事项标签", labels)
        backup = QPushButton("管理备份与迁移")
        backup.clicked.connect(lambda: self.open_backups(parent))
        form.addRow("数据", backup)
        self.content.addLayout(form)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = QPushButton("应用", objectName="primary")
        save.clicked.connect(self.apply)
        actions.addWidget(cancel)
        actions.addWidget(save)
        self.content.addLayout(actions)

    def apply(self):
        calendar = self.parentWidget()
        previous_hotkey = calendar.hotkey_text
        if calendar.hotkey is not None:
            error = calendar.bind_hotkey(self.hotkey.keySequence())
            if error:
                self.hotkey_status.setText(error)
                self.hotkey.setFocus()
                return
            calendar.hotkey_error = ""
        if self.start_at_login.isEnabled():
            try:
                desired = self.start_at_login.isChecked()
                if desired != calendar.startup.enabled():
                    calendar.startup.set_enabled(desired)
            except OSError as error:
                if calendar.hotkey is not None and calendar.hotkey_text != previous_hotkey:
                    calendar.bind_hotkey(QKeySequence(previous_hotkey))
                message_dialog(self, "无法修改自启动", str(error))
                return
        self.accept()

    def open_backups(self, calendar):
        if BackupDialog(self, calendar).exec() == QDialog.DialogCode.Accepted:
            self.reject()


class BackupDialog(SurfaceDialog):
    def __init__(self, parent, calendar):
        super().__init__(parent, "备份与迁移")
        self.calendar = calendar
        self.setFixedWidth(490)
        self.content.addWidget(QLabel("每天自动备份一次。启动时如果当天还没有备份，月历会补做当天的备份。", wordWrap=True))
        self.location = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content.addWidget(self.location)
        paths = QHBoxLayout()
        choose = QPushButton("选择备份目录")
        choose.clicked.connect(self.choose_directory)
        paths.addWidget(choose)
        reset = QPushButton("恢复默认目录")
        reset.clicked.connect(lambda: self.set_directory(None))
        paths.addWidget(reset)
        paths.addStretch()
        self.content.addLayout(paths)
        self.status = QLabel(objectName="quiet", wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.content.addWidget(self.status)
        controls = QHBoxLayout()
        for title, action in (
            ("立即备份", self.backup_now), ("从备份恢复", self.restore_file), ("迁移旧数据", self.migrate),
        ):
            button = QPushButton(title, objectName="primary" if title == "立即备份" else "")
            button.clicked.connect(action)
            controls.addWidget(button)
        self.content.addLayout(controls)
        self.update_location()

    def update_location(self):
        backups = self.calendar.backups
        self.location.setText(str(backups.destination))
        self.status.setText(self.calendar.backup_error or "恢复或迁移前会自动备份当前数据。")

    def choose_directory(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择备份目录", str(self.calendar.backups.destination.parent))
        if chosen:
            self.set_directory(Path(chosen))

    def set_directory(self, directory):
        try:
            self.calendar.set_backup_directory(directory)
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
            return
        self.calendar.daily_backup()
        self.update_location()

    def backup_now(self):
        try:
            saved = self.calendar.backups.snapshot()
        except (OSError, ValueError) as error:
            self.status.setText(f"备份失败。{error}")
            return
        self.status.setText(f"已保存 {saved.name}")

    def restore_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择月历备份", str(self.calendar.backups.destination), "月历备份 (*.zip)"
        )
        if filename:
            self.restore(Path(filename))

    def migrate(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择旧版程序目录或 data 文件夹")
        if chosen:
            self.restore(Path(chosen), migration=True)

    def restore(self, source, *, migration=False):
        manager = self.calendar.backups
        try:
            prepared = manager.prepare(source, migration=migration)
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
            return
        verb = "迁移" if migration else "恢复"
        note_count = sum(record.kind == "note" for record in prepared.records.values())
        description = (
            f"将{verb} {len(prepared.records)} 条事项（含 {note_count} 篇笔记）"
            f"和 {len(prepared.tags)} 个标签。当前数据会被替换，并先保存一份备份。"
        )
        if not message_dialog(self, f"确认{verb}", description, f"开始{verb}"):
            manager.clean_transaction()
            return
        try:
            safety_copy = self.calendar.restore_data(prepared)
        except (OSError, ValueError) as error:
            if manager.data.exists() and not (manager.previous / "previous").exists():
                manager.clean_transaction()
            self.status.setText(f"{verb}失败。{error}")
            return
        message_dialog(self, f"{verb}完成", f"原数据备份已保存至\n{safety_copy}")
        self.accept()


class RecordDialog(SurfaceDialog):
    def __init__(self, parent, record: Record, store: Store, existing: bool):
        name = KINDS[record.kind] if existing else "添加" + KINDS[record.kind]
        if record.kind == "note":
            name = "笔记属性"
        super().__init__(parent, name)
        self.original = record
        self.store = store
        self.theme = parent.theme
        self.result_record = None
        self.remove_record = False
        self.tag_ids = list(record.tag_ids)
        self.setMinimumWidth(410)
        layout = self.content
        self.title = QLineEdit(record.title, objectName="recordTitle")
        self.title.setPlaceholderText(KINDS[record.kind] + "标题")
        self.title.setAccessibleName(KINDS[record.kind] + "标题")
        layout.addWidget(self.title)
        self.start = date_field(record.start)
        if record.kind != "note":
            self.body = QPlainTextEdit(record.body, objectName="writing")
            self.body.setAccessibleName("正文")
            self.body.setPlaceholderText("补充说明…")
        form = QFormLayout()
        form.setSpacing(6)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        if record.kind == "event":
            self.event_fields(form, record)
            layout.addLayout(form)
        elif record.kind == "task":
            self.task_fields(layout, record, existing)
        else:
            self.start.setToolTip("归档日期")
            self.start.setAccessibleName("归档日期")
        metadata = QHBoxLayout()
        if record.kind == "note":
            metadata.addWidget(self.start)
        self.tag_button = QPushButton("添加标签")
        self.tag_button.clicked.connect(self.open_tags)
        self.tag_button.setEnabled(bool(store.tags))
        if not store.tags:
            self.tag_button.setToolTip("可在设置的「管理标签」中创建标签")
        metadata.addWidget(self.tag_button)
        self.tag_strip = QScrollArea(widgetResizable=True)
        self.tag_strip.setFixedHeight(32)
        self.tag_strip.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tag_strip.viewport().setStyleSheet("background: transparent;")
        chips = QWidget(objectName="taskContent")
        self.tag_summary = QHBoxLayout(chips)
        self.tag_summary.setContentsMargins(0, 0, 0, 0)
        self.tag_summary.setSpacing(5)
        self.tag_summary.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.tag_strip.setWidget(chips)
        metadata.addWidget(self.tag_strip, 1)
        self.update_tag_summary()
        layout.addLayout(metadata)
        if record.kind == "event":
            self.body.setFixedHeight(70)
            layout.addWidget(self.paper(self.body))
        elif record.kind == "task":
            layout.addWidget(self.details)
        self.error = QLabel(objectName="quiet")
        self.error.hide()
        layout.addWidget(self.error)
        row = QHBoxLayout()
        if existing:
            delete = QPushButton("删除")
            delete.clicked.connect(self.confirm_delete)
            row.addWidget(delete)
        row.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = QPushButton("保存", objectName="primary")
        save.clicked.connect(self.save)
        save.setDefault(True)
        row.addWidget(cancel)
        row.addWidget(save)
        layout.addLayout(row)
        self.title.setFocus()

    def paper(self, widget):
        frame = QFrame(objectName="writingSurface")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.addWidget(widget)
        return frame

    def event_fields(self, form, record):
        self.end = date_field(record.end or record.start)
        self.all_day = QCheckBox("全天")
        self.all_day.setChecked(not record.start_time)
        self.start_time = time_field(record.start_time, "09:00")
        self.end_time = time_field(record.end_time, "10:00")
        self.repeat = MenuCombo()
        for key, title in REPEATS.items():
            self.repeat.addItem(title, key)
        self.repeat.setCurrentIndex(self.repeat.findData(record.repeat))
        form.addRow("开始日期", self.start)
        form.addRow("结束日期", self.end)
        form.addRow("", self.all_day)
        form.addRow("开始时间", self.start_time)
        form.addRow("结束时间", self.end_time)
        form.addRow("重复", self.repeat)
        self.all_day.toggled.connect(self.start_time.setDisabled)
        self.all_day.toggled.connect(self.end_time.setDisabled)
        self.start_time.setDisabled(self.all_day.isChecked())
        self.end_time.setDisabled(self.all_day.isChecked())

    def task_fields(self, layout, record, existing):
        self.undated = QCheckBox("无截止日期")
        self.undated.setChecked(not record.start)
        self.undated.toggled.connect(self.start.setDisabled)
        self.start.setDisabled(self.undated.isChecked())
        self.start.setAccessibleName("截止日期")
        date_row = QHBoxLayout()
        date_row.addWidget(QLabel("截止日期", objectName="quiet"))
        date_row.addWidget(self.start)
        date_row.addWidget(self.undated)
        date_row.addStretch()
        layout.addLayout(date_row)

        self.details = QFrame(self)
        details = QVBoxLayout(self.details)
        details.setContentsMargins(0, 0, 0, 0)
        self.pinned = QCheckBox("置顶")
        self.pinned.setChecked(record.pinned)
        self.done_box = QCheckBox("已完成")
        self.done_box.setChecked(record.done)
        row = QHBoxLayout()
        row.addWidget(self.pinned)
        row.addWidget(self.done_box)
        self.done_box.setVisible(existing)
        row.addStretch()
        details.addLayout(row)
        self.body.setFixedHeight(84)
        details.addWidget(self.paper(self.body))
        more = QPushButton("更多选项", checkable=True)
        more.setChecked(bool(record.body or record.pinned or record.done or existing))
        if more.isChecked():
            more.setText("收起选项")
        more.toggled.connect(self.toggle_details)
        more.toggled.connect(lambda show: more.setText("收起选项" if show else "更多选项"))
        date_row.addWidget(more)
        self.details.setVisible(more.isChecked())

    def toggle_details(self, show):
        self.details.setVisible(show)
        self.adjustSize()

    def open_tags(self):
        menu = popup_menu(self)
        for tag in self.store.tags.values():
            action = menu.addAction(tag.name)
            action.setCheckable(True)
            action.setChecked(tag.id in self.tag_ids)
            action.toggled.connect(lambda checked, key=tag.id: self.change_tag(key, checked))
        menu.popup(self.tag_button.mapToGlobal(self.tag_button.rect().bottomLeft()))

    def change_tag(self, tag_id, checked):
        if checked:
            if tag_id not in self.tag_ids:
                self.tag_ids.append(tag_id)
        elif tag_id in self.tag_ids:
            self.tag_ids.remove(tag_id)
        self.update_tag_summary()

    def update_tag_summary(self):
        while self.tag_summary.count():
            widget = self.tag_summary.takeAt(0).widget()
            widget.deleteLater()
        for tag_id in self.tag_ids:
            tag = self.store.tags.get(tag_id)
            if tag is None:
                continue
            self.tag_summary.addWidget(tag_badge(tag, self.theme))

    def show_error(self, message):
        self.error.setText(message)
        self.error.show()

    def confirm_delete(self):
        if message_dialog(self, "删除事项", f"永久删除「{self.original.title}」？", "删除", destructive=True):
            self.remove_record = True
            self.accept()

    def save(self):
        title = self.title.text().strip()
        if not title:
            self.show_error("请输入标题。")
            self.title.setFocus()
            return
        start = self.start.date().toString(Qt.DateFormat.ISODate)
        body = self.original.body if self.original.kind == "note" else self.body.toPlainText()
        record = replace(self.original, title=title, body=body, start=start, tag_ids=self.tag_ids.copy())
        if record.kind == "event":
            record.end = self.end.date().toString(Qt.DateFormat.ISODate)
            if not self.all_day.isChecked():
                record.start_time = self.start_time.time().toString("HH:mm")
                record.end_time = self.end_time.time().toString("HH:mm")
            else:
                record.start_time = record.end_time = ""
            if (record.end, record.end_time) < (record.start, record.start_time):
                self.show_error("结束日期和时间必须晚于或等于开始。")
                return
            record.repeat = self.repeat.currentData()
        elif record.kind == "task":
            record.start = "" if self.undated.isChecked() else start
            record.pinned = self.pinned.isChecked()
            record.done = self.done_box.isChecked()
        self.result_record = record
        self.accept()


class TagsDialog(SurfaceDialog):
    def __init__(self, parent, store, commit=None):
        super().__init__(parent, "管理标签")
        self.store = store
        self.commit = commit or store.save_tags
        self.tags = store.tags.copy()
        self.active = None
        self.setMinimumWidth(460)
        layout = self.content
        toolbar = QHBoxLayout()
        toolbar.addStretch()
        create = QPushButton("新建标签", objectName="primary")
        create.setIcon(symbol("plus", parent.theme.accent_ink))
        create.clicked.connect(self.start_new)
        toolbar.addWidget(create)
        layout.addLayout(toolbar)
        self.list = QListWidget(objectName="recordsList")
        self.list.currentItemChanged.connect(self.select)
        layout.addWidget(self.list, 1)

        self.editor = QFrame(objectName="writingSurface")
        editor_layout = QVBoxLayout(self.editor)
        self.editor_title = QLabel(objectName="tagFormTitle", textFormat=Qt.TextFormat.PlainText)
        editor_layout.addWidget(self.editor_title)
        self.name = QLineEdit()
        self.name.setPlaceholderText("标签名称")
        self.color = MenuCombo()
        for name, color in COLORS.items():
            self.color.addItem(self.swatch(color), name, color)
        form = QFormLayout()
        form.addRow("名称", self.name)
        form.addRow("颜色", self.color)
        editor_layout.addLayout(form)
        self.error = QLabel(objectName="quiet")
        self.error.hide()
        editor_layout.addWidget(self.error)
        actions = QHBoxLayout()
        self.delete_button = QPushButton("删除标签", objectName="dangerAction")
        self.delete_button.clicked.connect(self.delete_tag)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reset)
        actions.addWidget(cancel)
        self.save_button = QPushButton("添加标签", objectName="primary")
        self.save_button.clicked.connect(self.save_tag)
        actions.addWidget(self.save_button)
        editor_layout.addLayout(actions)
        layout.addWidget(self.editor)
        self.editor.hide()
        self.render()
        self.adjustSize()

    def render(self):
        self.list.clear()
        if not self.tags:
            empty = QListWidgetItem("还没有标签")
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(empty)
        for tag in self.tags.values():
            item = QListWidgetItem(self.list)
            item.setData(Qt.ItemDataRole.UserRole, tag.id)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"编辑标签 {tag.name}")
            item.setSizeHint(QSize(0, 40))
            row = QWidget()
            row.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            line = QHBoxLayout(row)
            line.setContentsMargins(14, 0, 14, 0)
            line.addWidget(tag_badge(tag, self.theme))
            line.addStretch()
            line.addWidget(QLabel("编辑", objectName="quiet"))
            self.list.setItemWidget(item, row)
        self.list.setFixedHeight(min(244, max(44, 40 * self.list.count() + 3)))

    @staticmethod
    def swatch(color):
        image = QPixmap(18, 18)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(2, 3, 14, 13, 3, 3)
        painter.end()
        return QIcon(image)

    def select(self, item, _previous=None):
        key = item.data(Qt.ItemDataRole.UserRole) if item else None
        if key in self.tags:
            self.active = key
            tag = self.tags[key]
            self.editor_title.setText("编辑标签")
            self.name.setText(tag.name)
            self.color.setCurrentIndex(max(0, self.color.findData(tag.color)))
            self.error.hide()
            self.delete_button.show()
            self.save_button.setText("保存更改")
            self.editor.show()
            self.adjustSize()

    def start_new(self):
        self.reset()
        self.editor_title.setText("添加标签")
        self.color.setCurrentIndex(0)
        self.save_button.setText("添加标签")
        self.delete_button.hide()
        self.editor.show()
        self.adjustSize()
        self.name.setFocus()

    def reset(self):
        self.active = None
        self.list.setCurrentRow(-1)
        self.name.clear()
        self.error.hide()
        self.editor.hide()
        self.adjustSize()

    def save_tag(self):
        name = self.name.text().strip()
        if not name:
            self.error.setText("请输入标签名称。")
            self.error.show()
            return
        previous = self.tags.get(self.active)
        tag = replace(previous, name=name, color=self.color.currentData()) if previous else Tag(name, self.color.currentData())
        self.apply_tags({**self.tags, tag.id: tag})

    def delete_tag(self):
        if self.active and message_dialog(
            self, "删除标签", f"解除「{self.tags[self.active].name}」与所有事项的关联？", "删除标签", destructive=True
        ):
            self.apply_tags({key: tag for key, tag in self.tags.items() if key != self.active})

    def apply_tags(self, tags):
        try:
            self.commit(tags)
        except OSError as error:
            message_dialog(self, "标签保存失败", str(error))
            return
        self.tags = tags
        self.render()
        self.reset()
