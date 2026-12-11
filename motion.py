from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QTimer, QVariantAnimation
from PySide6.QtWidgets import QGraphicsEffect, QStyledItemDelegate


def animations_allowed(widget):
    owner = widget
    while owner is not None:
        check = getattr(owner, "motion_enabled", None)
        if check is not None:
            return check()
        owner = owner.parentWidget()
    return False


def animate_progress(owner, update, duration=145, *, eased=True):
    animation = QVariantAnimation(owner)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setDuration(duration)
    if eased:
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.valueChanged.connect(update)
    return animation


def drop_item(progress, index, count):
    delay = index * min(0.105, 0.46 / max(1, count - 1))
    t = min(1.0, max(0.0, (progress - delay) / 0.54))
    eased = 1 - (1 - t) ** 3
    return round(-8 * (1 - eased)), eased


class SlideEffect(QGraphicsEffect):
    def __init__(self, widget, offset, previous, opacity, scale):
        super().__init__(widget)
        self.offset = offset
        self.previous = previous
        self.opacity = opacity
        self.scale = scale
        self.progress = 0.0

    def position_offset(self):
        return self.offset * (1.0 - self.progress)

    def boundingRectFor(self, rect):
        if self.previous is not None or self.scale != 1.0:
            return rect
        return rect.united(rect.translated(self.offset))

    def update_progress(self, value):
        self.progress = value
        self.update()

    def draw(self, painter):
        rect = self.sourceBoundingRect()
        if self.previous is not None:
            painter.setClipRect(rect)
            painter.save()
            painter.setOpacity(1.0 - self.progress)
            painter.drawPixmap(self.offset * -self.progress, self.previous)
            painter.restore()
        elif self.scale != 1.0:
            painter.setClipRect(rect)
        painter.save()
        painter.setOpacity(self.opacity + (1 - self.opacity) * self.progress)
        painter.translate(self.position_offset())
        if self.scale != 1.0:
            scale = 1.0 - (1.0 - self.scale) * (1.0 - self.progress)
            origin = rect.topLeft()
            painter.translate(origin)
            painter.scale(scale, scale)
            painter.translate(-origin)
        self.drawSource(painter)
        painter.restore()


def stop_slide(widget):
    if isinstance(widget.graphicsEffect(), SlideEffect):
        widget.setGraphicsEffect(None)


def slide(widget, offset=None, *, previous=None, opacity=1.0, scale=1.0, duration=145):
    effect = SlideEffect(widget, offset or QPoint(), previous, opacity, scale)
    widget.setGraphicsEffect(effect)
    animation = animate_progress(effect, effect.update_progress, duration)

    def settle():
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)

    animation.finished.connect(lambda: QTimer.singleShot(0, widget, settle))
    animation.start()
    return effect


class DropView(QObject):
    """Animate Qt's built-in dropdown list while keeping the original delegate and hit targets."""

    def __init__(self, view, owner=None):
        super().__init__(view)
        self.view = view
        self.owner = owner or view
        self.progress = 1.0
        self.animation = animate_progress(self, self.update_progress, 150, eased=False)
        delegate = view.itemDelegate()
        view.setItemDelegate(DropDelegate(self, delegate))
        view.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Show and animations_allowed(self.owner):
            self.animation.stop()
            self.update_progress(0.0)
            self.animation.start()
        elif event.type() == QEvent.Type.Hide:
            self.animation.stop()
            self.update_progress(1.0)
        return False

    def update_progress(self, value):
        self.progress = value
        self.view.viewport().update()


class DropDelegate(QStyledItemDelegate):
    def __init__(self, motion, original):
        super().__init__(motion)
        self.motion = motion
        self.original = original

    def sizeHint(self, option, index):
        return self.original.sizeHint(option, index)

    def paint(self, painter, option, index):
        view = self.motion.view
        if self.motion.progress >= 1:
            self.original.paint(painter, option, index)
            return
        first = view.indexAt(QPoint(1, 1))
        start = first.row() if first.isValid() else 0
        count = min(view.model().rowCount(view.rootIndex()), max(1, view.height() // max(1, option.rect.height())))
        offset, alpha = drop_item(self.motion.progress, max(0, index.row() - start), count)
        painter.save()
        painter.setClipRect(option.rect)
        painter.translate(0, offset)
        painter.setOpacity(alpha)
        self.original.paint(painter, option, index)
        painter.restore()
