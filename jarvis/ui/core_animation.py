"""
jarvis/ui/core_animation.py
Custom PySide6 Widget rendering the futuristic circular holographic audio visualizer
matching the reference HUD:
- Ultra-thin concentric cyan rings, rotating arcs, outer dotted ring, 12/6 o'clock tick markers
- Wide horizontal glowing cyan vertical-bar audio waveform extending across the circle
  and tapering into fine dots on both sides
- Zero microphone icon in the center
- Dynamic reaction to IDLE, LISTENING, TRANSCRIBING, THINKING, SPEAKING, INTERRUPTED, OFFLINE, ERROR
"""

import math
from typing import List
from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QRadialGradient
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF
import config


STATE_PALETTES = {
    config.STATE_IDLE: {
        "primary": QColor(0, 225, 255, 235),
        "secondary": QColor(0, 145, 225, 130),
        "glow": QColor(0, 210, 255, 40),
        "speed": 0.55,
    },
    config.STATE_WAKE_LISTENING: {
        "primary": QColor(0, 225, 255, 235),
        "secondary": QColor(0, 145, 225, 130),
        "glow": QColor(0, 210, 255, 40),
        "speed": 0.6,
    },
    config.STATE_SLEEPING: {
        "primary": QColor(56, 189, 248, 150),
        "secondary": QColor(30, 80, 130, 90),
        "glow": QColor(0, 180, 255, 22),
        "speed": 0.3,
    },
    config.STATE_LISTENING: {
        "primary": QColor(0, 245, 255, 255),
        "secondary": QColor(0, 195, 255, 180),
        "glow": QColor(0, 240, 255, 65),
        "speed": 1.35,
    },
    config.STATE_LISTENING_CMD: {
        "primary": QColor(0, 245, 255, 255),
        "secondary": QColor(0, 195, 255, 180),
        "glow": QColor(0, 240, 255, 65),
        "speed": 1.35,
    },
    config.STATE_ACTIVATED: {
        "primary": QColor(0, 255, 255, 255),
        "secondary": QColor(56, 189, 248, 200),
        "glow": QColor(0, 245, 255, 72),
        "speed": 1.65,
    },
    config.STATE_TRANSCRIBING: {
        "primary": QColor(56, 225, 255, 245),
        "secondary": QColor(14, 165, 233, 175),
        "glow": QColor(14, 165, 233, 55),
        "speed": 2.1,
    },
    config.STATE_THINKING: {
        "primary": QColor(0, 220, 255, 250),
        "secondary": QColor(59, 130, 246, 185),
        "glow": QColor(0, 200, 255, 68),
        "speed": 2.5,
    },
    config.STATE_PLANNING: {
        "primary": QColor(0, 220, 255, 250),
        "secondary": QColor(59, 130, 246, 185),
        "glow": QColor(0, 200, 255, 68),
        "speed": 2.3,
    },
    config.STATE_SECURITY_CHECK: {
        "primary": QColor(0, 240, 255, 245),
        "secondary": QColor(34, 211, 238, 175),
        "glow": QColor(0, 240, 255, 55),
        "speed": 1.9,
    },
    config.STATE_EXECUTING: {
        "primary": QColor(0, 195, 255, 245),
        "secondary": QColor(56, 189, 248, 175),
        "glow": QColor(0, 195, 255, 60),
        "speed": 2.2,
    },
    config.STATE_SPEAKING: {
        "primary": QColor(0, 245, 255, 255),
        "secondary": QColor(56, 189, 248, 200),
        "glow": QColor(0, 240, 255, 78),
        "speed": 1.75,
    },
    config.STATE_INTERRUPTED: {
        "primary": QColor(245, 158, 11, 230),
        "secondary": QColor(0, 220, 255, 140),
        "glow": QColor(245, 158, 11, 45),
        "speed": 1.0,
    },
    config.STATE_OFFLINE: {
        "primary": QColor(245, 158, 11, 180),
        "secondary": QColor(100, 116, 139, 110),
        "glow": QColor(245, 158, 11, 25),
        "speed": 0.35,
    },
    config.STATE_ERROR: {
        "primary": QColor(244, 63, 94, 235),
        "secondary": QColor(190, 18, 60, 150),
        "glow": QColor(244, 63, 94, 52),
        "speed": 1.0,
    },
    config.STATE_RETURNING: {
        "primary": QColor(0, 225, 255, 215),
        "secondary": QColor(0, 145, 225, 120),
        "glow": QColor(0, 210, 255, 32),
        "speed": 0.75,
    },
}


class AICoreWidget(QWidget):
    """Reference-matched circular holographic visualizer with wide vertical-bar waveform."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 280)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        self.current_state = config.STATE_IDLE
        self.angle = 0.0
        self.phase = 0.0
        self.pulse = 0.0
        self.audio_rms = 0.0
        self.smoothed_rms = 0.0
        self.waveform: List[float] = [0.0] * 32
        self.smoothed_wave: List[float] = [0.0] * 32

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate_step)
        self.timer.start(30)

    def set_state(self, state: str):
        self.current_state = state if state in STATE_PALETTES else config.STATE_IDLE
        self.update()

    def set_audio_level(self, rms: float, waveform: List[float], source: str = "idle"):
        self.audio_rms = max(0.0, min(1.0, float(rms)))
        if waveform:
            if len(waveform) == 32:
                self.waveform = list(waveform)
            else:
                step = max(1, len(waveform) / 32.0)
                self.waveform = [
                    float(waveform[min(len(waveform) - 1, int(i * step))])
                    for i in range(32)
                ]

    def _animate_step(self):
        palette = STATE_PALETTES.get(self.current_state, STATE_PALETTES[config.STATE_IDLE])
        anim_scale = max(0.2, min(1.5, getattr(config, "ANIMATION_INTENSITY", 1.0)))
        speed = palette["speed"] * anim_scale

        self.smoothed_rms = self.smoothed_rms * 0.72 + self.audio_rms * 0.28
        for i in range(32):
            self.smoothed_wave[i] = self.smoothed_wave[i] * 0.65 + self.waveform[i] * 0.35

        self.audio_rms *= 0.88
        self.angle = (self.angle + speed * 0.75 * (1.0 + self.smoothed_rms * 0.7)) % 360.0
        self.phase += 0.08 * speed
        self.pulse = 0.5 + 0.5 * math.sin(self.phase)
        self.update()

    @staticmethod
    def _scaled_color(color: QColor, intensity: float) -> QColor:
        return QColor(color.red(), color.green(), color.blue(), max(0, min(255, int(color.alpha() * intensity))))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        cx = w / 2.0
        cy = h / 2.0
        # Circle radius fits comfortably vertically while leaving horizontal room for wide waveform wings
        base_r = min(h * 0.42, w * 0.23)

        palette = STATE_PALETTES.get(self.current_state, STATE_PALETTES[config.STATE_IDLE])
        accent = max(0.4, min(1.2, getattr(config, "CYAN_ACCENT_INTENSITY", 1.0)))
        prim = self._scaled_color(palette["primary"], min(1.15, accent))
        sec = self._scaled_color(palette["secondary"], min(1.15, accent))
        glow = self._scaled_color(palette["glow"], min(1.2, accent))

        # 1. Soft atmospheric radial glow behind the rings
        aura_r = base_r * (1.28 + 0.08 * self.smoothed_rms + 0.02 * self.pulse)
        aura = QRadialGradient(cx, cy, aura_r)
        aura.setColorAt(0.0, glow)
        aura.setColorAt(0.55, QColor(glow.red(), glow.green(), glow.blue(), int(glow.alpha() * 0.35)))
        aura.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(aura))
        painter.drawEllipse(QPointF(cx, cy), aura_r, aura_r)

        # 2. Outer fine dotted ring (matching reference photo's outermost dotted halo)
        dot_r = base_r * 1.02
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor(prim.red(), prim.green(), prim.blue(), int(95 * accent))))
        num_dots = 96
        for i in range(num_dots):
            rad = math.radians(i * (360.0 / num_dots) + self.angle * 0.12)
            dx = cx + dot_r * math.cos(rad)
            dy = cy + dot_r * math.sin(rad)
            painter.drawEllipse(QPointF(dx, dy), 0.9, 0.9)

        # 3. 12 o'clock and 6 o'clock vertical tick markers
        tick_pen = QPen(QColor(prim.red(), prim.green(), prim.blue(), 220), 2.4)
        tick_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(tick_pen)
        painter.drawLine(QPointF(cx, cy - base_r * 1.06), QPointF(cx, cy - base_r * 0.98))
        painter.drawLine(QPointF(cx, cy + base_r * 0.98), QPointF(cx, cy + base_r * 1.06))

        # 4. Ultra-thin concentric HUD rings
        painter.setBrush(Qt.NoBrush)
        for ratio, width_px, alpha_mul in [
            (0.87, 1.3, 0.60),
            (0.76, 1.0, 0.42),
            (0.65, 1.1, 0.55),
        ]:
            r = base_r * ratio
            painter.setPen(QPen(QColor(prim.red(), prim.green(), prim.blue(), int(255 * alpha_mul)), width_px))
            painter.drawEllipse(QPointF(cx, cy), r, r)

        # 5. Subtle rotating glowing orbital arcs (matching the reference photo's thin curved highlights)
        arc_pen = QPen(prim, 1.9)
        arc_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(arc_pen)
        rect_outer = QRectF(cx - base_r * 0.87, cy - base_r * 0.87, base_r * 1.74, base_r * 1.74)
        painter.drawArc(rect_outer, int((self.angle + 25) * 16), int(78 * 16))
        painter.drawArc(rect_outer, int((self.angle + 205) * 16), int(78 * 16))

        inner_pen = QPen(QColor(200, 248, 255, 185), 1.4)
        inner_pen.setCapStyle(Qt.RoundCap)
        painter.setPen(inner_pen)
        rect_inner = QRectF(cx - base_r * 0.76, cy - base_r * 0.76, base_r * 1.52, base_r * 1.52)
        painter.drawArc(rect_inner, int((-self.angle * 1.2 + 70) * 16), int(52 * 16))
        painter.drawArc(rect_inner, int((-self.angle * 1.2 + 250) * 16), int(52 * 16))

        # Scanning arc during processing/thinking
        if self.current_state in (
            config.STATE_THINKING,
            config.STATE_TRANSCRIBING,
            config.STATE_PLANNING,
            config.STATE_SECURITY_CHECK,
            config.STATE_EXECUTING,
        ):
            scan_pen = QPen(QColor(255, 255, 255, 215), 2.3)
            scan_pen.setCapStyle(Qt.RoundCap)
            painter.setPen(scan_pen)
            rect_scan = QRectF(cx - base_r * 0.94, cy - base_r * 0.94, base_r * 1.88, base_r * 1.88)
            painter.drawArc(rect_scan, int((self.angle * 2.4) * 16), int(85 * 16))

        # 6. Wide horizontal vertical-bar waveform extending past left/right circle boundaries
        wave_span = min(w * 0.86, base_r * 3.75)
        start_x = cx - wave_span / 2.0
        num_bars = 73  # odd number so center bar sits cleanly at cx
        bar_step = wave_span / float(num_bars - 1)
        max_bar_half_h = base_r * 0.36

        is_active = self.current_state in (
            config.STATE_LISTENING,
            config.STATE_LISTENING_CMD,
            config.STATE_SPEAKING,
            config.STATE_ACTIVATED,
        )
        is_thinking = self.current_state in (
            config.STATE_THINKING,
            config.STATE_TRANSCRIBING,
            config.STATE_PLANNING,
            config.STATE_EXECUTING,
        )

        # Subtle horizontal glow behind the center bars
        for i in range(num_bars):
            u = (i / float(num_bars - 1)) * 2.0 - 1.0  # -1.0 .. +1.0
            x = start_x + i * bar_step

            # Three harmonic Gaussian clusters matching the reference photo (left wing, center, right wing)
            center_cluster = math.exp(-((u / 0.14) ** 2))
            left_cluster = math.exp(-(((u + 0.43) / 0.15) ** 2))
            right_cluster = math.exp(-(((u - 0.43) / 0.15) ** 2))
            outer_taper = math.exp(-((u / 0.85) ** 2))
            shape_env = 0.72 * center_cluster + 1.00 * (left_cluster + right_cluster) + 0.12 * outer_taper

            wave_idx = min(31, int(((u + 1.0) * 0.5) * 31))
            live_val = abs(self.smoothed_wave[wave_idx])

            if is_active:
                mod = 0.48 + 0.52 * abs(math.sin(self.phase * 2.3 + u * 9.0))
                bar_half_h = (0.20 + self.smoothed_rms * 0.55 + live_val * 0.65) * max_bar_half_h * shape_env * mod
            elif is_thinking:
                mod = 0.40 + 0.60 * abs(math.sin(self.phase * 3.2 - abs(u) * 10.0))
                bar_half_h = 0.52 * max_bar_half_h * shape_env * mod
            elif self.current_state == config.STATE_OFFLINE:
                bar_half_h = 1.6
            elif self.current_state == config.STATE_ERROR:
                mod = 0.5 + 0.5 * abs(math.sin(self.phase * 4.5 + u * 14.0))
                bar_half_h = 0.45 * max_bar_half_h * shape_env * mod
            else:
                # Calm signature idle wave matching the photo's crisp cyan bars
                mod = 0.78 + 0.22 * math.sin(self.phase * 1.4 + u * 6.0)
                bar_half_h = 0.44 * max_bar_half_h * shape_env * mod

            bar_half_h = max(1.1, min(max_bar_half_h, bar_half_h))
            # Edge fade into fine dots
            edge_alpha = max(0.15, 1.0 - (abs(u) ** 1.6) * 0.85)
            bar_alpha = int(min(255, 245 * edge_alpha * accent))

            if bar_half_h <= 2.2:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(prim.red(), prim.green(), prim.blue(), bar_alpha)))
                painter.drawEllipse(QPointF(x, cy), 1.3, 1.3)
            else:
                # Soft cyan glow around taller bars
                glow_pen = QPen(QColor(prim.red(), prim.green(), prim.blue(), int(bar_alpha * 0.28)), 5.0)
                glow_pen.setCapStyle(Qt.RoundCap)
                painter.setPen(glow_pen)
                painter.drawLine(QPointF(x, cy - bar_half_h), QPointF(x, cy + bar_half_h))

                core_col = QColor(
                    min(255, prim.red() + 65),
                    min(255, prim.green() + 30),
                    255,
                    bar_alpha,
                )
                core_pen = QPen(core_col, 2.2)
                core_pen.setCapStyle(Qt.RoundCap)
                painter.setPen(core_pen)
                painter.drawLine(QPointF(x, cy - bar_half_h), QPointF(x, cy + bar_half_h))

        painter.end()
