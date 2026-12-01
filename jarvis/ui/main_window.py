"""
jarvis/ui/main_window.py
Futuristic JARVIS Desktop HUD matching the reference interface:
- Pure obsidian black canvas with subtle central vignette and chamfered top/bottom cyan frame lines
- Header: Diamond JARVIS logo, JARVIS / PERSONAL AI ASSISTANT, Online dot, LOCAL TIME, Bell, Gear, Window controls
- 4 Compact Corner Panels with glowing cyan corner brackets:
    Top-Left: SYSTEM (CPU, RAM, TEMP bars + percentages)
    Bottom-Left: NETWORK (Download Mbps, Upload Mbps)
    Top-Right: ASSISTANT (Jarvis status orb, readiness, model & AI link)
    Bottom-Right: QUICK ACCESS (4 square icon buttons: Explorer, Browser, Music, Applications)
- Spacious Center: Circular Holographic Audio Visualizer with wide vertical-bar waveform (no mic icon)
- Bottom Center: Chamfered trapezoid pill ('• Awaiting Command... •') + subtle flanking voice/text controls
"""

from datetime import datetime
from typing import List, Optional
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QFrame, QProgressBar, QMessageBox,
    QApplication, QLineEdit, QSizeGrip, QSystemTrayIcon, QDialog,
    QTextEdit,
)
from PySide6.QtGui import (
    QIcon, QPainter, QColor, QPen, QBrush, QKeySequence, QShortcut,
    QPainterPath, QRadialGradient, QLinearGradient,
)
from PySide6.QtCore import Qt, Slot, QTimer, QPoint, QPointF, QRectF

import config
from jarvis.actions.app_actions import AppActions
from jarvis.ui.core_animation import AICoreWidget
from jarvis.ui.worker import VoiceWorker, SystemMonitorWorker
from jarvis.ui.system_tray import JarvisSystemTray, create_tray_icon_pixmap
from jarvis.ui.settings_dialog import SettingsDialog


HUD_STYLESHEET = """
QMainWindow, QWidget#hudRoot {
    background-color: #010409;
    color: #dbeafe;
    font-family: 'Segoe UI', 'Roboto', sans-serif;
}
QLabel {
    color: #cbd5e1;
    background: transparent;
}
QLabel#panelTitle {
    color: #7dd3fc;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.4px;
}
QLabel#metricName {
    color: #64748b;
    font-size: 10px;
    font-weight: 600;
}
QLabel#metricValue {
    color: #e2e8f0;
    font-size: 10px;
    font-weight: 600;
    font-family: 'Consolas', monospace;
}
QProgressBar {
    border: none;
    border-radius: 1px;
    background-color: rgba(15, 30, 52, 0.85);
    height: 4px;
    text-align: center;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0284c7, stop:1 #00eaff);
    border-radius: 1px;
}
QPushButton#subtleHudBtn {
    background-color: rgba(4, 12, 24, 0.65);
    color: #64748b;
    border: 1px solid rgba(0, 220, 255, 0.18);
    border-radius: 4px;
    padding: 3px 8px;
    font-size: 10px;
    font-weight: 600;
}
QPushButton#subtleHudBtn:hover {
    color: #00f0ff;
    border-color: rgba(0, 240, 255, 0.55);
    background-color: rgba(0, 220, 255, 0.10);
}
QPushButton#subtleHudBtn:checked {
    color: #00f0ff;
    border-color: #00f0ff;
    background-color: rgba(0, 220, 255, 0.16);
}
QPushButton#quickTile {
    background-color: rgba(6, 16, 32, 0.72);
    border: 1px solid rgba(0, 225, 255, 0.30);
    border-radius: 4px;
    padding: 0px;
}
QPushButton#quickTile:hover {
    background-color: rgba(0, 225, 255, 0.14);
    border-color: #00f0ff;
}
QPushButton#headerIconBtn {
    background: transparent;
    border: none;
    padding: 4px;
    color: #94a3b8;
}
QPushButton#headerIconBtn:hover {
    color: #00f0ff;
}
QPushButton#winCtrlBtn {
    background: transparent;
    border: none;
    padding: 4px 7px;
    font-size: 12px;
    color: #94a3b8;
}
QPushButton#winCtrlBtn:hover {
    color: #00f0ff;
}
QPushButton#winCloseBtn {
    background: transparent;
    border: none;
    padding: 4px 7px;
    font-size: 12px;
    color: #94a3b8;
}
QPushButton#winCloseBtn:hover {
    color: #fb7185;
}
QLineEdit#cmdInput {
    background-color: rgba(4, 11, 24, 0.92);
    color: #e0f2fe;
    border: 1px solid rgba(0, 235, 255, 0.42);
    border-radius: 4px;
    padding: 5px 10px;
    font-size: 11px;
}
QLineEdit#cmdInput:focus {
    border: 1px solid #00f0ff;
}
QFrame#transcriptDrawer {
    background-color: rgba(3, 8, 18, 0.94);
    border: 1px solid rgba(0, 225, 255, 0.35);
    border-radius: 6px;
}
QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: #020610;
    width: 4px;
}
QScrollBar::handle:vertical {
    background: rgba(0, 225, 255, 0.5);
    border-radius: 2px;
}
"""


class DiamondLogoWidget(QWidget):
    """Diamond-shaped cyan JARVIS emblem from the top-left of the reference HUD."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 28)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cx, cy = 14.0, 14.0
        r = 10.5
        cyan = QColor(0, 230, 255, 235)
        outer = [QPointF(cx, cy - r), QPointF(cx + r, cy), QPointF(cx, cy + r), QPointF(cx - r, cy)]
        p.setPen(QPen(cyan, 1.5))
        p.setBrush(QBrush(QColor(0, 225, 255, 22)))
        p.drawPolygon(outer)

        ri = 4.2
        inner = [QPointF(cx, cy - ri), QPointF(cx + ri, cy), QPointF(cx, cy + ri), QPointF(cx - ri, cy)]
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(cyan))
        p.drawPolygon(inner)
        p.end()


class HudVectorIcon(QWidget):
    """Draws ultra-crisp minimal cyan HUD icons (pulse, wifi, star, bolt, bell, gear)."""

    def __init__(self, kind: str, size: int = 14, color: str = "#00e5ff", parent=None):
        super().__init__(parent)
        self.kind = kind
        self._color = QColor(color)
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.setPen(QPen(self._color, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)

        if self.kind == "pulse":
            path = QPainterPath()
            path.moveTo(1, h * 0.55)
            path.lineTo(w * 0.28, h * 0.55)
            path.lineTo(w * 0.42, h * 0.18)
            path.lineTo(w * 0.58, h * 0.85)
            path.lineTo(w * 0.72, h * 0.45)
            path.lineTo(w - 1, h * 0.45)
            p.drawPath(path)
        elif self.kind == "wifi":
            cx, cy = w * 0.5, h * 0.78
            for r in (w * 0.42, w * 0.26):
                p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), 40 * 16, 100 * 16)
            p.setBrush(QBrush(self._color))
            p.drawEllipse(QPointF(cx, cy), 1.3, 1.3)
        elif self.kind == "sparkle":
            cx, cy = w * 0.5, h * 0.5
            r = w * 0.38
            pts = [
                QPointF(cx, cy - r), QPointF(cx + r * 0.28, cy - r * 0.28),
                QPointF(cx + r, cy), QPointF(cx + r * 0.28, cy + r * 0.28),
                QPointF(cx, cy + r), QPointF(cx - r * 0.28, cy + r * 0.28),
                QPointF(cx - r, cy), QPointF(cx - r * 0.28, cy - r * 0.28),
            ]
            p.setBrush(QBrush(QColor(self._color.red(), self._color.green(), self._color.blue(), 120)))
            p.drawPolygon(pts)
        elif self.kind == "bolt":
            pts = [
                QPointF(w * 0.58, h * 0.10), QPointF(w * 0.25, h * 0.55),
                QPointF(w * 0.50, h * 0.55), QPointF(w * 0.42, h * 0.90),
                QPointF(w * 0.75, h * 0.45), QPointF(w * 0.50, h * 0.45),
            ]
            p.drawPolygon(pts)
        elif self.kind == "bell":
            p.drawArc(QRectF(w * 0.24, h * 0.18, w * 0.52, h * 0.52), 0, 180 * 16)
            p.drawLine(QPointF(w * 0.24, h * 0.44), QPointF(w * 0.18, h * 0.70))
            p.drawLine(QPointF(w * 0.76, h * 0.44), QPointF(w * 0.82, h * 0.70))
            p.drawLine(QPointF(w * 0.16, h * 0.70), QPointF(w * 0.84, h * 0.70))
            p.drawArc(QRectF(w * 0.42, h * 0.70, w * 0.16, h * 0.14), 180 * 16, 180 * 16)
        elif self.kind == "gear":
            cx, cy = w * 0.5, h * 0.5
            p.drawEllipse(QPointF(cx, cy), w * 0.18, h * 0.18)
            p.drawEllipse(QPointF(cx, cy), w * 0.34, h * 0.34)
        p.end()


class QuickTileButton(QPushButton):
    """Square chamfered quick-access icon tile matching the bottom-right reference card."""

    def __init__(self, icon_kind: str, tooltip: str, parent=None):
        super().__init__(parent)
        self.icon_kind = icon_kind
        self.setObjectName("quickTile")
        self.setFixedSize(36, 34)
        self.setToolTip(tooltip)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        col = QColor(0, 235, 255, 225) if self.underMouse() else QColor(125, 211, 252, 200)
        p.setPen(QPen(col, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)

        if self.icon_kind == "folder":
            path = QPainterPath()
            path.moveTo(w * 0.24, h * 0.30)
            path.lineTo(w * 0.43, h * 0.30)
            path.lineTo(w * 0.49, h * 0.38)
            path.lineTo(w * 0.76, h * 0.38)
            path.lineTo(w * 0.76, h * 0.72)
            path.lineTo(w * 0.24, h * 0.72)
            path.closeSubpath()
            p.drawPath(path)
        elif self.icon_kind == "globe":
            cx, cy = w * 0.5, h * 0.5
            r = 8.0
            p.drawEllipse(QPointF(cx, cy), r, r)
            p.drawEllipse(QPointF(cx, cy), r * 0.48, r)
            p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        elif self.icon_kind == "music":
            pts = [
                QPointF(w * 0.38, h * 0.28),
                QPointF(w * 0.70, h * 0.50),
                QPointF(w * 0.38, h * 0.72),
            ]
            p.drawPolygon(pts)
        elif self.icon_kind == "apps":
            for dx in (0.31, 0.55):
                for dy in (0.29, 0.54):
                    p.drawRoundedRect(QRectF(w * dx, h * dy, 6.0, 6.0), 1.0, 1.0)
        p.end()


class HudCornerCard(QFrame):
    """Dark glass HUD corner panel with thin cyan border and bright corner brackets."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        # Translucent dark panel fill
        p.setPen(QPen(QColor(0, 210, 255, 68), 1.0))
        p.setBrush(QBrush(QColor(3, 10, 20, 195)))
        p.drawRoundedRect(r, 6.0, 6.0)

        # Brighter cyan corner brackets matching the reference photo
        accent = max(0.4, min(1.2, getattr(config, "CYAN_ACCENT_INTENSITY", 1.0)))
        bracket_pen = QPen(QColor(0, 235, 255, min(255, int(210 * accent))), 1.7)
        p.setPen(bracket_pen)
        L = 10.0
        x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
        # Top-left
        p.drawLine(QPointF(x1, y1 + L), QPointF(x1, y1 + 3))
        p.drawLine(QPointF(x1 + 3, y1), QPointF(x1 + L, y1))
        # Top-right
        p.drawLine(QPointF(x2 - L, y1), QPointF(x2 - 3, y1))
        p.drawLine(QPointF(x2, y1 + 3), QPointF(x2, y1 + L))
        # Bottom-left
        p.drawLine(QPointF(x1, y2 - L), QPointF(x1, y2 - 3))
        p.drawLine(QPointF(x1 + 3, y2), QPointF(x1 + L, y2))
        # Bottom-right
        p.drawLine(QPointF(x2 - L, y2), QPointF(x2 - 3, y2))
        p.drawLine(QPointF(x2, y2 - L), QPointF(x2, y2 - 3))
        p.end()


class AwaitingCommandPill(QPushButton):
    """Chamfered trapezoid bottom pill matching '• Awaiting Command... •' in the photo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.status_text = "Awaiting Command..."
        self.dot_color = QColor(0, 235, 255, 230)
        self.setFixedSize(260, 32)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Click to type a command")

    def set_status(self, text: str, color: Optional[QColor] = None):
        self.status_text = text
        if color is not None:
            self.dot_color = color
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = float(self.width()), float(self.height())
        chamfer = 12.0
        pts = [
            QPointF(chamfer, 1.5),
            QPointF(w - chamfer, 1.5),
            QPointF(w - 2.0, h - 1.5),
            QPointF(2.0, h - 1.5),
        ]
        border_alpha = 200 if self.underMouse() else 135
        p.setPen(QPen(QColor(0, 225, 255, border_alpha), 1.25))
        p.setBrush(QBrush(QColor(4, 12, 24, 225)))
        p.drawPolygon(pts)

        # Flanking glowing cyan dots
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(self.dot_color))
        p.drawEllipse(QPointF(30.0, h / 2.0), 2.2, 2.2)
        p.drawEllipse(QPointF(w - 30.0, h / 2.0), 2.2, 2.2)

        # Centered label
        p.setPen(QColor(186, 230, 253, 235))
        font = p.font()
        font.setPointSize(9)
        font.setWeight(font.Weight.Medium)
        p.setFont(font)
        p.drawText(QRectF(38, 0, w - 76, h), Qt.AlignCenter, self.status_text)
        p.end()


class HudCanvasWidget(QWidget):
    """Pure obsidian black HUD canvas with top/bottom chamfered cyan frame lines."""

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        w, h = float(self.width()), float(self.height())
        accent = max(0.4, min(1.2, getattr(config, "CYAN_ACCENT_INTENSITY", 1.0)))

        # Deep obsidian radial subtle vignette (pure black edges, subtle deep-navy core)
        bg = QRadialGradient(w * 0.5, h * 0.5, max(w, h) * 0.58)
        bg.setColorAt(0.0, QColor(3, 12, 24, 255))
        bg.setColorAt(0.65, QColor(1, 5, 11, 255))
        bg.setColorAt(1.0, QColor(1, 3, 7, 255))
        p.fillRect(0, 0, int(w), int(h), bg)

        # Top chamfered HUD frame line (under header)
        top_y = 54.0
        notch_dip = 10.0
        mid_l = w * 0.34
        mid_r = w * 0.66
        top_path = QPainterPath()
        top_path.moveTo(14.0, top_y)
        top_path.lineTo(mid_l, top_y)
        top_path.lineTo(mid_l + 18.0, top_y + notch_dip)
        top_path.lineTo(mid_r - 18.0, top_y + notch_dip)
        top_path.lineTo(mid_r, top_y)
        top_path.lineTo(w - 14.0, top_y)

        line_col = QColor(0, 215, 255, int(115 * accent))
        p.setPen(QPen(line_col, 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(top_path)

        # Center bright cyan glow highlight bar on top notch
        hl_grad = QLinearGradient(w * 0.43, 0, w * 0.57, 0)
        hl_grad.setColorAt(0.0, QColor(0, 240, 255, 0))
        hl_grad.setColorAt(0.5, QColor(0, 245, 255, int(230 * accent)))
        hl_grad.setColorAt(1.0, QColor(0, 240, 255, 0))
        p.setPen(QPen(QBrush(hl_grad), 2.5))
        p.drawLine(QPointF(w * 0.43, top_y + notch_dip), QPointF(w * 0.57, top_y + notch_dip))

        # Bottom chamfered HUD frame line
        bot_y = h - 24.0
        bot_rise = 12.0
        b_mid_l = w * 0.36
        b_mid_r = w * 0.64
        bot_path = QPainterPath()
        bot_path.moveTo(14.0, bot_y)
        bot_path.lineTo(b_mid_l, bot_y)
        bot_path.lineTo(b_mid_l + 16.0, bot_y - bot_rise)
        bot_path.lineTo(b_mid_r - 16.0, bot_y - bot_rise)
        bot_path.lineTo(b_mid_r, bot_y)
        bot_path.lineTo(w - 14.0, bot_y)
        p.setPen(QPen(line_col, 1.1))
        p.drawPath(bot_path)

        p.end()


class MainWindow(QMainWindow):
    """Reference-matched JARVIS Desktop HUD Window."""

    def __init__(self, start_minimized: bool = False):
        super().__init__()
        self.setWindowTitle(f"{config.ASSISTANT_NAME} — {config.ASSISTANT_SUBTITLE}")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.resize(1200, 720)
        self.setMinimumSize(940, 600)
        self.setWindowIcon(QIcon(create_tray_icon_pixmap()))
        self.setStyleSheet(HUD_STYLESHEET)

        self._drag_pos: Optional[QPoint] = None
        self._notifications: List[str] = []
        self._last_state = config.STATE_IDLE

        self._init_ui()

        self.tray = JarvisSystemTray(self, parent=self)
        self.tray.show()

        self.esc_shortcut = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self.esc_shortcut.activated.connect(self.trigger_emergency_stop)
        self.fs_shortcut = QShortcut(QKeySequence(Qt.Key_F11), self)
        self.fs_shortcut.activated.connect(self._toggle_maximize_or_fullscreen)
        self.type_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.type_shortcut.activated.connect(self._toggle_command_input)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._update_clock)
        self.clock_timer.start(1000)
        self._update_clock()

        self._start_workers()

        if config.START_FULLSCREEN and not start_minimized:
            self.showFullScreen()
        elif start_minimized:
            self.hide()

    # =========================================================================
    # UI Layout (4 Corner Cards + Center Visualizer + Chamfered Header/Footer)
    # =========================================================================
    def _init_ui(self):
        root = HudCanvasWidget(self)
        root.setObjectName("hudRoot")
        self.setCentralWidget(root)

        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. HEADER
        root_layout.addWidget(self._build_header())

        # 2. MAIN HUD WORKSPACE
        mid_container = QWidget(root)
        mid_layout = QHBoxLayout(mid_container)
        mid_layout.setContentsMargins(20, 24, 20, 6)
        mid_layout.setSpacing(10)

        # LEFT COLUMN: Top-Left SYSTEM & Bottom-Left NETWORK
        left_col = QVBoxLayout()
        left_col.setSpacing(10)
        left_col.addWidget(self._build_system_monitor_panel())
        left_col.addStretch(1)
        left_col.addWidget(self._build_network_panel())
        left_wrap = QWidget()
        left_wrap.setFixedWidth(180)
        left_wrap.setLayout(left_col)
        mid_layout.addWidget(left_wrap)

        # CENTER COLUMN: Spacious Circular Holographic Visualizer + subtle caption + optional input bar
        center_col = QVBoxLayout()
        center_col.setContentsMargins(8, 0, 8, 0)
        center_col.setSpacing(6)
        center_col.addStretch(1)

        self.core_widget = AICoreWidget(self)
        center_col.addWidget(self.core_widget, stretch=7, alignment=Qt.AlignCenter)

        self.center_caption = QLabel("", self)
        self.center_caption.setAlignment(Qt.AlignCenter)
        self.center_caption.setWordWrap(True)
        self.center_caption.setMaximumWidth(540)
        self.center_caption.setStyleSheet("color: #7dd3fc; font-size: 11px; padding: 2px 10px;")
        center_col.addWidget(self.center_caption, alignment=Qt.AlignCenter)

        # Collapsible sleek inline command input (toggled by clicking Awaiting Command or Ctrl+K)
        self.cmd_bar_wrap = QWidget(self)
        self.cmd_bar_wrap.setVisible(False)
        self.cmd_bar_wrap.setMaximumWidth(460)
        cmd_row = QHBoxLayout(self.cmd_bar_wrap)
        cmd_row.setContentsMargins(0, 0, 0, 0)
        cmd_row.setSpacing(6)
        self.cmd_input = QLineEdit(self.cmd_bar_wrap)
        self.cmd_input.setObjectName("cmdInput")
        self.cmd_input.setPlaceholderText("Ask JARVIS or enter a command...")
        self.cmd_input.returnPressed.connect(self._submit_text_command)
        send_btn = QPushButton("Send", self.cmd_bar_wrap)
        send_btn.setObjectName("subtleHudBtn")
        send_btn.clicked.connect(self._submit_text_command)
        cmd_row.addWidget(self.cmd_input, stretch=1)
        cmd_row.addWidget(send_btn)
        center_col.addWidget(self.cmd_bar_wrap, alignment=Qt.AlignCenter)

        center_col.addStretch(1)
        mid_layout.addLayout(center_col, stretch=1)

        # RIGHT COLUMN: Top-Right ASSISTANT & Collapsible Transcript & Bottom-Right QUICK ACCESS
        right_col = QVBoxLayout()
        right_col.setSpacing(10)
        right_col.addWidget(self._build_assistant_info_panel())
        right_col.addWidget(self._build_transcript_drawer())
        right_col.addStretch(1)
        right_col.addWidget(self._build_quick_access_panel())
        right_wrap = QWidget()
        right_wrap.setFixedWidth(206)
        right_wrap.setLayout(right_col)
        mid_layout.addWidget(right_wrap)

        root_layout.addWidget(mid_container, stretch=1)

        # 3. BOTTOM CONTROL BAR
        root_layout.addWidget(self._build_bottom_controls())

    def _build_header(self) -> QWidget:
        header = QWidget(self)
        header.setFixedHeight(54)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(18, 6, 16, 4)
        h_layout.setSpacing(10)

        h_layout.addWidget(DiamondLogoWidget(header))

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        name_lbl = QLabel("J A R V I S", header)
        name_lbl.setStyleSheet("color: #e0f2fe; font-size: 13px; font-weight: 700; letter-spacing: 3px;")
        sub_lbl = QLabel("PERSONAL AI ASSISTANT", header)
        sub_lbl.setStyleSheet("color: #64748b; font-size: 9px; letter-spacing: 1.3px;")
        title_col.addWidget(name_lbl)
        title_col.addWidget(sub_lbl)
        h_layout.addLayout(title_col)

        h_layout.addStretch()

        # Green Online Dot + Label
        self.online_dot = QLabel("●", header)
        self.online_dot.setStyleSheet("color: #22c55e; font-size: 11px;")
        self.online_lbl = QLabel("ONLINE", header)
        self.online_lbl.setStyleSheet("color: #cbd5e1; font-size: 10px; font-weight: 600; letter-spacing: 1px;")
        h_layout.addWidget(self.online_dot)
        h_layout.addWidget(self.online_lbl)

        h_layout.addWidget(self._v_divider(header))

        # LOCAL TIME
        time_col = QVBoxLayout()
        time_col.setSpacing(0)
        lt_lbl = QLabel("LOCAL TIME", header)
        lt_lbl.setStyleSheet("color: #64748b; font-size: 8px; letter-spacing: 1px;")
        self.clock_lbl = QLabel("00:00:00", header)
        self.clock_lbl.setStyleSheet("color: #e2e8f0; font-size: 12px; font-family: 'Consolas', monospace; font-weight: 600;")
        time_col.addWidget(lt_lbl)
        time_col.addWidget(self.clock_lbl)
        h_layout.addLayout(time_col)

        h_layout.addWidget(self._v_divider(header))

        # Bell & Gear icons
        self.notif_btn = QPushButton(header)
        self.notif_btn.setObjectName("headerIconBtn")
        self.notif_btn.setFixedSize(26, 26)
        self.notif_btn.setToolTip("Notifications")
        self.notif_btn.clicked.connect(self._show_notifications)
        bell_l = QHBoxLayout(self.notif_btn)
        bell_l.setContentsMargins(5, 5, 5, 5)
        bell_l.addWidget(HudVectorIcon("bell", 15, "#94a3b8", self.notif_btn))
        h_layout.addWidget(self.notif_btn)

        self.settings_btn = QPushButton(header)
        self.settings_btn.setObjectName("headerIconBtn")
        self.settings_btn.setFixedSize(26, 26)
        self.settings_btn.setToolTip("Settings & Diagnostics")
        self.settings_btn.clicked.connect(lambda: self._show_settings_dialog(0))
        gear_l = QHBoxLayout(self.settings_btn)
        gear_l.setContentsMargins(5, 5, 5, 5)
        gear_l.addWidget(HudVectorIcon("gear", 15, "#94a3b8", self.settings_btn))
        h_layout.addWidget(self.settings_btn)

        h_layout.addWidget(self._v_divider(header))

        # Minimize, Maximize, Close
        min_btn = QPushButton("—", header)
        min_btn.setObjectName("winCtrlBtn")
        min_btn.clicked.connect(self.showMinimized)
        h_layout.addWidget(min_btn)

        self.max_btn = QPushButton("□", header)
        self.max_btn.setObjectName("winCtrlBtn")
        self.max_btn.clicked.connect(self._toggle_maximize_or_fullscreen)
        h_layout.addWidget(self.max_btn)

        close_btn = QPushButton("✕", header)
        close_btn.setObjectName("winCloseBtn")
        close_btn.clicked.connect(self.close)
        h_layout.addWidget(close_btn)

        return header

    @staticmethod
    def _v_divider(parent) -> QFrame:
        line = QFrame(parent)
        line.setFixedWidth(1)
        line.setFixedHeight(20)
        line.setStyleSheet("background-color: rgba(148, 163, 184, 0.22);")
        return line

    def _card_header(self, card: QWidget, icon_kind: str, title_text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(HudVectorIcon(icon_kind, 13, "#00e5ff", card))
        title = QLabel(title_text, card)
        title.setObjectName("panelTitle")
        row.addWidget(title)
        row.addStretch()
        chev = QLabel("›", card)
        chev.setStyleSheet("color: #64748b; font-size: 13px; font-weight: 700;")
        row.addWidget(chev)
        return row

    def _build_system_monitor_panel(self) -> HudCornerCard:
        card = HudCornerCard(self)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)
        layout.addLayout(self._card_header(card, "pulse", "SYSTEM"))

        self.cpu_bar, self.cpu_val_lbl = self._add_inline_metric(layout, card, "CPU")
        self.ram_bar, self.ram_val_lbl = self._add_inline_metric(layout, card, "RAM")
        self.temp_bar, self.temp_val_lbl = self._add_inline_metric(layout, card, "TEMP")
        return card

    def _add_inline_metric(self, parent_layout, parent, name: str):
        row = QHBoxLayout()
        row.setSpacing(8)
        n_lbl = QLabel(name, parent)
        n_lbl.setObjectName("metricName")
        n_lbl.setFixedWidth(34)

        bar = QProgressBar(parent)
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setTextVisible(False)

        v_lbl = QLabel("0%", parent)
        v_lbl.setObjectName("metricValue")
        v_lbl.setFixedWidth(38)
        v_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        row.addWidget(n_lbl)
        row.addWidget(bar, stretch=1)
        row.addWidget(v_lbl)
        parent_layout.addLayout(row)
        return bar, v_lbl

    def _build_network_panel(self) -> HudCornerCard:
        card = HudCornerCard(self)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        layout.addLayout(self._card_header(card, "wifi", "NETWORK"))

        self.net_down_lbl = self._add_dot_kv(layout, card, "Download", "0.0 Mbps")
        self.net_up_lbl = self._add_dot_kv(layout, card, "Upload", "0.0 Mbps")
        return card

    def _add_dot_kv(self, parent_layout, parent, label_text: str, value_text: str) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(6)
        dot = QLabel("•", parent)
        dot.setStyleSheet("color: #00e5ff; font-size: 12px;")
        k_lbl = QLabel(label_text, parent)
        k_lbl.setObjectName("metricName")
        v_lbl = QLabel(value_text, parent)
        v_lbl.setObjectName("metricValue")
        row.addWidget(dot)
        row.addWidget(k_lbl)
        row.addStretch()
        row.addWidget(v_lbl)
        parent_layout.addLayout(row)
        return v_lbl

    def _build_assistant_info_panel(self) -> HudCornerCard:
        card = HudCornerCard(self)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        layout.addLayout(self._card_header(card, "sparkle", "ASSISTANT"))

        ident_row = QHBoxLayout()
        ident_row.setSpacing(8)
        self.assistant_orb = QLabel("●", card)
        self.assistant_orb.setStyleSheet("color: #00f0ff; font-size: 13px;")
        ident_row.addWidget(self.assistant_orb, alignment=Qt.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        name_lbl = QLabel("Jarvis", card)
        name_lbl.setStyleSheet("color: #e2e8f0; font-size: 12px; font-weight: 600;")
        self.assistant_sub_lbl = QLabel("Ready to assist you...", card)
        self.assistant_sub_lbl.setStyleSheet("color: #64748b; font-size: 10px;")
        self.info_model_lbl = QLabel(f"{config.XAI_MODEL} · READY", card)
        self.info_model_lbl.setStyleSheet("color: #38bdf8; font-size: 9px;")
        text_col.addWidget(name_lbl)
        text_col.addWidget(self.assistant_sub_lbl)
        text_col.addWidget(self.info_model_lbl)
        ident_row.addLayout(text_col)
        ident_row.addStretch()
        layout.addLayout(ident_row)
        return card

    def _build_quick_access_panel(self) -> HudCornerCard:
        card = HudCornerCard(self)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addLayout(self._card_header(card, "bolt", "QUICK ACCESS"))

        tiles = QHBoxLayout()
        tiles.setSpacing(6)
        specs = [
            ("folder", "File Explorer", "file explorer"),
            ("globe", "Browser", "browser"),
            ("music", "Music", "music"),
            ("apps", "Applications", "applications"),
        ]
        for icon_kind, label, target in specs:
            btn = QuickTileButton(icon_kind, label, card)
            btn.clicked.connect(lambda _, t=target, l=label: self._quick_launch(t, l))
            tiles.addWidget(btn)
        layout.addLayout(tiles)
        return card

    def _build_transcript_drawer(self) -> QFrame:
        self.transcript_drawer = QFrame(self)
        self.transcript_drawer.setObjectName("transcriptDrawer")
        self.transcript_drawer.setVisible(False)
        self.transcript_drawer.setMaximumHeight(200)

        layout = QVBoxLayout(self.transcript_drawer)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(4)

        head = QHBoxLayout()
        lbl = QLabel("TRANSCRIPT", self.transcript_drawer)
        lbl.setObjectName("panelTitle")
        clr_btn = QPushButton("Clear", self.transcript_drawer)
        clr_btn.setObjectName("subtleHudBtn")
        clr_btn.clicked.connect(self._clear_chat)
        head.addWidget(lbl)
        head.addStretch()
        head.addWidget(clr_btn)
        layout.addLayout(head)

        self.scroll_area = QScrollArea(self.transcript_drawer)
        self.scroll_area.setWidgetResizable(True)
        self.chat_container = QWidget()
        self.chat_feed_layout = QVBoxLayout(self.chat_container)
        self.chat_feed_layout.setAlignment(Qt.AlignTop)
        self.chat_feed_layout.setSpacing(5)
        self.scroll_area.setWidget(self.chat_container)
        layout.addWidget(self.scroll_area)
        return self.transcript_drawer

    def _build_bottom_controls(self) -> QWidget:
        bar = QWidget(self)
        bar.setFixedHeight(46)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(18, 2, 12, 8)
        layout.setSpacing(6)

        # Left subtle voice controls
        self.listen_btn = QPushButton("Listen", bar)
        self.listen_btn.setObjectName("subtleHudBtn")
        self.listen_btn.pressed.connect(self._on_listen_pressed)
        self.listen_btn.released.connect(self._on_listen_released)
        layout.addWidget(self.listen_btn)

        self.mute_btn = QPushButton("Mute", bar)
        self.mute_btn.setObjectName("subtleHudBtn")
        self.mute_btn.setCheckable(True)
        self.mute_btn.clicked.connect(self._on_mute_toggled)
        layout.addWidget(self.mute_btn)

        self.stop_voice_btn = QPushButton("Stop", bar)
        self.stop_voice_btn.setObjectName("subtleHudBtn")
        self.stop_voice_btn.clicked.connect(self._on_stop_speaking)
        layout.addWidget(self.stop_voice_btn)

        self.replay_btn = QPushButton("Replay", bar)
        self.replay_btn.setObjectName("subtleHudBtn")
        self.replay_btn.clicked.connect(self._on_replay)
        layout.addWidget(self.replay_btn)

        layout.addStretch(1)

        # Center chamfered trapezoid pill ("• Awaiting Command... •")
        self.awaiting_pill = AwaitingCommandPill(bar)
        self.awaiting_pill.clicked.connect(self._toggle_command_input)
        layout.addWidget(self.awaiting_pill)

        layout.addStretch(1)

        # Right subtle mode & transcript controls
        self.type_btn = QPushButton("Type", bar)
        self.type_btn.setObjectName("subtleHudBtn")
        self.type_btn.setCheckable(True)
        self.type_btn.clicked.connect(self._toggle_command_input)
        layout.addWidget(self.type_btn)

        self.realtime_btn = QPushButton("Live Voice", bar)
        self.realtime_btn.setObjectName("subtleHudBtn")
        self.realtime_btn.setCheckable(True)
        self.realtime_btn.clicked.connect(self._on_realtime_toggled)
        layout.addWidget(self.realtime_btn)

        self.transcript_btn = QPushButton("Transcript", bar)
        self.transcript_btn.setObjectName("subtleHudBtn")
        self.transcript_btn.setCheckable(True)
        self.transcript_btn.clicked.connect(lambda checked: self.transcript_drawer.setVisible(checked))
        layout.addWidget(self.transcript_btn)

        grip = QSizeGrip(bar)
        grip.setFixedSize(12, 12)
        layout.addWidget(grip, alignment=Qt.AlignBottom)
        return bar

    # =========================================================================
    # Frameless Window Dragging & Controls
    # =========================================================================
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().y() <= 54:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton and not self.isMaximized() and not self.isFullScreen():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def _toggle_maximize_or_fullscreen(self):
        if self.isFullScreen() or self.isMaximized():
            self.showNormal()
            self.max_btn.setText("□")
        else:
            self.showMaximized()
            self.max_btn.setText("❐")

    def _update_clock(self):
        self.clock_lbl.setText(datetime.now().strftime("%H:%M:%S"))

    def _toggle_command_input(self):
        visible = not self.cmd_bar_wrap.isVisible()
        self.cmd_bar_wrap.setVisible(visible)
        self.type_btn.setChecked(visible)
        if visible:
            self.cmd_input.setFocus()

    # =========================================================================
    # Workers & Signal Connections
    # =========================================================================
    def _start_workers(self):
        self.voice_worker = VoiceWorker(self)
        self.voice_worker.state_changed.connect(self.on_state_changed)
        self.voice_worker.mic_status_changed.connect(self.on_mic_status_changed)
        self.voice_worker.voice_status_changed.connect(self.on_voice_status_changed)
        self.voice_worker.ai_status_changed.connect(self.on_ai_status_changed)
        self.voice_worker.audio_level_updated.connect(self.on_audio_level)
        self.voice_worker.partial_transcript.connect(self.on_partial_transcript)
        self.voice_worker.user_spoke.connect(self.add_user_message)
        self.voice_worker.jarvis_replied.connect(self.add_jarvis_message)
        self.voice_worker.error_occurred.connect(self.on_error_occurred)
        self.voice_worker.confirmation_requested.connect(self._handle_confirmation_request)
        self.voice_worker.start()

        self.monitor_worker = SystemMonitorWorker(self)
        self.monitor_worker.metrics_updated.connect(self.update_telemetry)
        self.monitor_worker.start()

        self.refresh_assistant_info()

    def refresh_assistant_info(self):
        if hasattr(self, "voice_worker"):
            st = self.voice_worker.brain.grok.connection_status
            mod = self.voice_worker.brain.grok.model
            self.info_model_lbl.setText(f"{mod} · {st}")
            self.listen_btn.setText("Hold" if self.voice_worker.push_to_talk else "Listen")

    # =========================================================================
    # Slots & Control Handlers
    # =========================================================================
    @Slot(float, list, str)
    def on_audio_level(self, rms: float, waveform: list, source: str):
        self.core_widget.set_audio_level(rms, waveform, source)

    @Slot(str)
    def on_partial_transcript(self, text: str):
        if text:
            self.center_caption.setStyleSheet("color: #7dd3fc; font-size: 11px;")
            self.center_caption.setText(f"\"{text}\"")

    @Slot(str, str)
    def on_state_changed(self, state: str, details: str):
        self._last_state = state
        self.core_widget.set_state(state)

        pill_map = {
            config.STATE_IDLE: ("Awaiting Command...", QColor(0, 235, 255, 230)),
            config.STATE_WAKE_LISTENING: ("Awaiting Command...", QColor(0, 235, 255, 230)),
            config.STATE_LISTENING: ("Listening...", QColor(0, 255, 180, 240)),
            config.STATE_LISTENING_CMD: ("Listening...", QColor(0, 255, 180, 240)),
            config.STATE_ACTIVATED: ("JARVIS Activated", QColor(0, 245, 255, 245)),
            config.STATE_TRANSCRIBING: ("Transcribing...", QColor(56, 189, 248, 240)),
            config.STATE_THINKING: ("Processing...", QColor(56, 189, 248, 240)),
            config.STATE_PLANNING: ("Planning Task...", QColor(56, 189, 248, 240)),
            config.STATE_EXECUTING: ("Executing...", QColor(0, 200, 255, 240)),
            config.STATE_SPEAKING: ("Speaking...", QColor(0, 245, 255, 245)),
            config.STATE_INTERRUPTED: ("Interrupted", QColor(245, 158, 11, 230)),
            config.STATE_OFFLINE: ("Offline Mode", QColor(245, 158, 11, 230)),
            config.STATE_ERROR: ("Diagnostic Alert", QColor(244, 63, 94, 235)),
        }
        txt, col = pill_map.get(state, ("Awaiting Command...", QColor(0, 235, 255, 230)))
        self.awaiting_pill.set_status(txt, col)

        if state == config.STATE_IDLE:
            self.assistant_sub_lbl.setText("Ready to assist you...")
        elif state in (config.STATE_LISTENING, config.STATE_LISTENING_CMD):
            self.assistant_sub_lbl.setText("Listening to your voice...")
        elif state in (config.STATE_THINKING, config.STATE_TRANSCRIBING):
            self.assistant_sub_lbl.setText("Processing request...")
        elif state == config.STATE_SPEAKING:
            self.assistant_sub_lbl.setText("Speaking response...")

    @Slot(str)
    def on_mic_status_changed(self, status: str):
        is_paused = "Paused" in status
        self.mute_btn.blockSignals(True)
        self.mute_btn.setChecked(is_paused)
        self.mute_btn.setText("Unmute" if is_paused else "Mute")
        self.mute_btn.blockSignals(False)

    @Slot(str)
    def on_voice_status_changed(self, status: str):
        if status == "MUTED":
            self.assistant_sub_lbl.setText("Microphone muted")

    @Slot(str, str, str)
    def on_ai_status_changed(self, status: str, model: str, detail: str):
        self.info_model_lbl.setText(f"{model} · {status}")

    @Slot(str)
    def on_error_occurred(self, msg: str):
        self._push_notification(msg)
        self.center_caption.setStyleSheet("color: #fda4af; font-size: 11px;")
        self.center_caption.setText(msg)

    @Slot(str, object)
    def _handle_confirmation_request(self, action_desc: str, payload: dict):
        res = QMessageBox.question(
            self,
            f"{config.ASSISTANT_NAME} Security Confirmation",
            f"Do you approve this action?\n\n{action_desc}",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        payload["result"] = res == QMessageBox.Yes
        payload["event"].set()

    @Slot(dict)
    def update_telemetry(self, metrics: dict):
        cpu = int(round(metrics.get("cpu", 0)))
        self.cpu_bar.setValue(cpu)
        self.cpu_val_lbl.setText(f"{cpu}%")

        ram = int(round(metrics.get("ram", 0)))
        self.ram_bar.setValue(ram)
        self.ram_val_lbl.setText(f"{ram}%")

        temp = metrics.get("temperature")
        if temp is not None:
            self.temp_val_lbl.setText(f"{int(round(temp))}°C")
            self.temp_bar.setValue(max(0, min(100, int(round(temp)))))
        else:
            self.temp_val_lbl.setText("N/A")
            self.temp_bar.setValue(0)

        net = metrics.get("network", "OFFLINE")
        down = metrics.get("download_mbps", 0.0)
        up = metrics.get("upload_mbps", 0.0)
        self.net_down_lbl.setText(f"{down:.1f} Mbps")
        self.net_up_lbl.setText(f"{up:.1f} Mbps")

        if net == "ONLINE":
            self.online_dot.setStyleSheet("color: #22c55e; font-size: 11px;")
            self.online_lbl.setText("ONLINE")
        else:
            self.online_dot.setStyleSheet("color: #f59e0b; font-size: 11px;")
            self.online_lbl.setText("OFFLINE")
            if self._last_state == config.STATE_IDLE:
                self.core_widget.set_state(config.STATE_OFFLINE)
                self.awaiting_pill.set_status("Offline Mode", QColor(245, 158, 11, 230))

    # =========================================================================
    # Control Actions
    # =========================================================================
    def _submit_text_command(self):
        text = self.cmd_input.text().strip()
        if not text:
            return
        self.cmd_input.clear()
        self.voice_worker.submit_text_command(text)

    def _on_listen_pressed(self):
        if self.voice_worker.push_to_talk:
            self.voice_worker.ptt_press()
        else:
            self.voice_worker.trigger_manual_listen()

    def _on_listen_released(self):
        if self.voice_worker.push_to_talk:
            self.voice_worker.ptt_release()

    def _on_mute_toggled(self, muted: bool):
        if muted:
            self.voice_worker.pause_listening()
        else:
            self.voice_worker.resume_listening()

    def _on_stop_speaking(self):
        self.voice_worker.stop_speaking()

    def _on_replay(self):
        self.voice_worker.replay_last()

    def _on_realtime_toggled(self, enabled: bool):
        self.voice_worker.toggle_realtime_voice(enabled)

    def _quick_launch(self, app_target: str, label: str):
        ok, msg = AppActions.open_app(app_target)
        if ok:
            self.center_caption.setStyleSheet("color: #7dd3fc; font-size: 11px;")
            self.center_caption.setText(f"Opening {label}.")
        else:
            self.on_error_occurred(msg)

    @Slot(str)
    def add_user_message(self, text: str):
        self._append_transcript("YOU", text, "#38bdf8")

    @Slot(str)
    def add_jarvis_message(self, text: str):
        self._append_transcript(config.ASSISTANT_NAME, text, "#00f0ff")
        self.center_caption.setStyleSheet("color: #e0f2fe; font-size: 11px;")
        self.center_caption.setText(text if len(text) <= 170 else text[:167] + "...")

    def _append_transcript(self, speaker: str, text: str, color: str):
        time_str = datetime.now().strftime("%H:%M")
        lbl = QLabel(f"<b style='color:{color};'>{speaker}</b> <span style='color:#64748b;'>[{time_str}]</span>: {text}")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 10px; color: #dbeafe; padding: 3px; background: rgba(10, 22, 45, 0.55); border-radius: 3px;")
        self.chat_feed_layout.addWidget(lbl)
        QApplication.processEvents()
        self.scroll_area.verticalScrollBar().setValue(self.scroll_area.verticalScrollBar().maximum())

    def _clear_chat(self):
        while self.chat_feed_layout.count():
            item = self.chat_feed_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

    def _push_notification(self, msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        self._notifications.insert(0, f"[{ts}] {msg}")
        self._notifications = self._notifications[:20]

    def _show_notifications(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("JARVIS Notifications")
        dlg.resize(420, 280)
        dlg.setStyleSheet(HUD_STYLESHEET)
        v = QVBoxLayout(dlg)
        txt = QTextEdit(dlg)
        txt.setReadOnly(True)
        txt.setPlainText("\n".join(self._notifications) if self._notifications else "No notifications.")
        v.addWidget(txt)
        btn = QPushButton("Close", dlg)
        btn.setObjectName("subtleHudBtn")
        btn.clicked.connect(dlg.accept)
        v.addWidget(btn)
        dlg.exec()

    # =========================================================================
    # Dialog Shortcuts (Compatible with JarvisSystemTray)
    # =========================================================================
    def _show_settings_dialog(self, initial_tab: int = 0):
        dlg = SettingsDialog(self, self.voice_worker, initial_tab=initial_tab, parent=self)
        dlg.exec()

    def _show_permissions_dialog(self):
        self._show_settings_dialog(initial_tab=4)

    def _show_memory_dialog(self):
        self._show_settings_dialog(initial_tab=3)

    def trigger_emergency_stop(self):
        if hasattr(self, "voice_worker"):
            self.voice_worker.trigger_emergency_stop()

    def show_and_activate(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def closeEvent(self, event):
        if self.tray.isVisible():
            self.hide()
            if config.NOTIFICATIONS_ENABLED:
                self.tray.showMessage(
                    config.ASSISTANT_NAME,
                    "JARVIS is running in the system tray.",
                    QSystemTrayIcon.Information,
                    1800,
                )
            event.ignore()
        else:
            self.close_application()

    def close_application(self):
        if hasattr(self, "clock_timer"):
            self.clock_timer.stop()
        if hasattr(self, "core_widget") and hasattr(self.core_widget, "timer"):
            self.core_widget.timer.stop()
        if hasattr(self, "voice_worker"):
            self.voice_worker.stop()
        if hasattr(self, "monitor_worker"):
            self.monitor_worker.stop()
        if hasattr(self, "tray"):
            self.tray.hide()
        QApplication.quit()
