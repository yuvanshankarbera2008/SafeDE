"""Reusable PySide6 UI widgets and formatting helpers for SafeDE PC."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


def format_bytes(num_bytes: int | float) -> str:
    """Format byte counts into beginner-friendly units (B, KB, MB, GB, TB)."""
    value = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} TB"


class SafeDELogoWidget(QWidget):
    """Compact painted shield-with-checkmark SafeDE logo."""

    def __init__(self, size: int = 38, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#1D4ED8"))
        grad.setColorAt(1.0, QColor("#0D9488"))
        painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(1, 1, w - 2, h - 2, w * 0.24, w * 0.24)

        # Shield outline
        shield = QPainterPath()
        shield.moveTo(w * 0.50, h * 0.18)
        shield.lineTo(w * 0.24, h * 0.29)
        shield.lineTo(w * 0.24, h * 0.49)
        shield.cubicTo(w * 0.24, h * 0.67, w * 0.35, h * 0.78, w * 0.50, h * 0.84)
        shield.cubicTo(w * 0.65, h * 0.78, w * 0.76, h * 0.67, w * 0.76, h * 0.49)
        shield.lineTo(w * 0.76, h * 0.29)
        shield.closeSubpath()

        pen = QPen(QColor("#FFFFFF"), max(2.0, w * 0.055))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QColor(255, 255, 255, 42))
        painter.drawPath(shield)

        # Checkmark
        check_pen = QPen(QColor("#FFFFFF"), max(2.2, w * 0.068))
        check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(check_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        check = QPainterPath()
        check.moveTo(w * 0.37, h * 0.50)
        check.lineTo(w * 0.46, h * 0.60)
        check.lineTo(w * 0.64, h * 0.40)
        painter.drawPath(check)


class CardFrame(QFrame):
    """Standard rounded SafeDE card container."""

    def __init__(self, accent: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("cardAccent" if accent else "card")


class StatCard(CardFrame):
    """Compact KPI statistic card for the dashboard."""

    def __init__(self, title: str, initial_value: str = "0", hint: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent=parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(6)

        self.label_title = QLabel(title)
        self.label_title.setObjectName("statLabel")
        self.label_value = QLabel(initial_value)
        self.label_value.setObjectName("statValue")
        self.label_hint = QLabel(hint)
        self.label_hint.setObjectName("muted")
        self.label_hint.setWordWrap(True)

        layout.addWidget(self.label_title)
        layout.addWidget(self.label_value)
        if hint:
            layout.addWidget(self.label_hint)
        else:
            self.label_hint.hide()
            layout.addWidget(self.label_hint)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.label_value.setText(value)
        if hint is not None:
            self.label_hint.setText(hint)
            self.label_hint.setVisible(bool(hint))


class StatusBadge(QLabel):
    """Colored pill badge for connection and transfer states."""

    COLORS = {
        "Completed": ("#065F46", "#D1FAE5"),
        "Verified": ("#065F46", "#D1FAE5"),
        "Connected": ("#065F46", "#D1FAE5"),
        "Active": ("#065F46", "#D1FAE5"),
        "Receiving": ("#1E40AF", "#DBEAFE"),
        "Verifying": ("#0F766E", "#CCFBF1"),
        "Waiting": ("#92400E", "#FEF3C7"),
        "Interrupted": ("#9A3412", "#FFEDD5"),
        "Failed": ("#991B1B", "#FEE2E2"),
        "Cancelled": ("#475569", "#E2E8F0"),
        "Disconnected": ("#475569", "#E2E8F0"),
        "Disabled": ("#475569", "#E2E8F0"),
    }

    def __init__(self, text: str = "Disconnected", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_status(text)

    def set_status(self, text: str) -> None:
        self.setText(text)
        fg, bg = self.COLORS.get(text, ("#1E293B", "#E2E8F0"))
        self.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border-radius: 10px; "
            f"padding: 4px 10px; font-size: 11px; font-weight: 700;"
        )


def make_page_header(title: str, subtitle: str) -> QWidget:
    """Create a consistent page header block."""
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 6)
    layout.setSpacing(4)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    s = QLabel(subtitle)
    s.setObjectName("pageSubtitle")
    s.setWordWrap(True)
    layout.addWidget(t)
    layout.addWidget(s)
    return widget


def make_row_label(key_text: str, value_text: str = "") -> tuple[QWidget, QLabel]:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 2, 0, 2)
    k = QLabel(key_text)
    k.setObjectName("muted")
    v = QLabel(value_text)
    v.setWordWrap(True)
    v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(k)
    layout.addStretch(1)
    layout.addWidget(v, 2)
    return row, v
