"""Light and Dark modern QSS themes for SafeDE PC (Blue & Teal accents)."""

from __future__ import annotations

DARK_STYLESHEET = """
QMainWindow, QWidget#rootWidget {
    background-color: #0B1220;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 13px;
}

QWidget#sidebar {
    background-color: #0F172A;
    border-right: 1px solid #1E293B;
}

QLabel {
    color: #E2E8F0;
    background: transparent;
}

QLabel#brandTitle {
    font-size: 20px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel#brandTagline {
    font-size: 11px;
    color: #2DD4BF;
    font-weight: 600;
}

QLabel#pageTitle {
    font-size: 24px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel#pageSubtitle {
    font-size: 13px;
    color: #94A3B8;
}

QLabel#sectionTitle {
    font-size: 15px;
    font-weight: 600;
    color: #F1F5F9;
}

QLabel#muted {
    color: #94A3B8;
}

QLabel#statValue {
    font-size: 22px;
    font-weight: 700;
    color: #F8FAFC;
}

QLabel#statLabel {
    font-size: 12px;
    color: #94A3B8;
}

QFrame#card {
    background-color: #131E33;
    border: 1px solid #1E293B;
    border-radius: 14px;
}

QFrame#cardAccent {
    background-color: #0E2238;
    border: 1px solid #1E3A5F;
    border-radius: 14px;
}

QPushButton#navButton {
    text-align: left;
    padding: 11px 14px;
    border-radius: 10px;
    border: none;
    background: transparent;
    color: #CBD5E1;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#navButton:hover {
    background-color: #1E293B;
    color: #F8FAFC;
}

QPushButton#navButton[active="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1D4ED8, stop:1 #0D9488);
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0D9488);
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 18px;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1D4ED8, stop:1 #0F766E);
}

QPushButton#primaryButton:disabled {
    background: #334155;
    color: #94A3B8;
}

QPushButton#secondaryButton {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#secondaryButton:hover {
    background-color: #273449;
    border-color: #3B82F6;
}

QPushButton#dangerButton {
    background-color: #7F1D1D;
    color: #FEE2E2;
    border: 1px solid #991B1B;
    border-radius: 10px;
    padding: 9px 16px;
    font-weight: 600;
}

QPushButton#dangerButton:hover {
    background-color: #991B1B;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 8px 12px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #2DD4BF;
}

QProgressBar {
    background-color: #1E293B;
    border: none;
    border-radius: 6px;
    height: 10px;
    text-align: center;
    color: #F8FAFC;
    font-size: 10px;
}

QProgressBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #14B8A6);
}

QTableWidget, QListWidget, QTreeWidget {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #1E293B;
    border-radius: 10px;
    gridline-color: #1E293B;
    selection-background-color: #1E3A5F;
    selection-color: #F8FAFC;
}

QHeaderView::section {
    background-color: #131E33;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #1E293B;
    padding: 8px 10px;
    font-weight: 600;
}

QScrollArea {
    border: none;
    background: transparent;
}

QTabWidget::pane {
    border: 1px solid #1E293B;
    border-radius: 12px;
    background: #131E33;
    top: -1px;
}

QTabBar::tab {
    background: #0F172A;
    color: #94A3B8;
    padding: 10px 18px;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background: #131E33;
    color: #2DD4BF;
    border: 1px solid #1E293B;
    border-bottom: none;
}

QCheckBox {
    spacing: 8px;
    color: #E2E8F0;
}
"""

LIGHT_STYLESHEET = """
QMainWindow, QWidget#rootWidget {
    background-color: #F1F5F9;
    color: #0F172A;
    font-family: "Segoe UI", "Inter", system-ui, sans-serif;
    font-size: 13px;
}

QWidget#sidebar {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

QLabel {
    color: #0F172A;
    background: transparent;
}

QLabel#brandTitle {
    font-size: 20px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#brandTagline {
    font-size: 11px;
    color: #0D9488;
    font-weight: 600;
}

QLabel#pageTitle {
    font-size: 24px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#pageSubtitle {
    font-size: 13px;
    color: #475569;
}

QLabel#sectionTitle {
    font-size: 15px;
    font-weight: 600;
    color: #0F172A;
}

QLabel#muted {
    color: #64748B;
}

QLabel#statValue {
    font-size: 22px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#statLabel {
    font-size: 12px;
    color: #64748B;
}

QFrame#card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
}

QFrame#cardAccent {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-radius: 14px;
}

QPushButton#navButton {
    text-align: left;
    padding: 11px 14px;
    border-radius: 10px;
    border: none;
    background: transparent;
    color: #334155;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#navButton:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}

QPushButton#navButton[active="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0D9488);
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#primaryButton {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0D9488);
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    padding: 10px 18px;
    font-size: 13px;
    font-weight: 600;
}

QPushButton#primaryButton:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #1D4ED8, stop:1 #0F766E);
}

QPushButton#primaryButton:disabled {
    background: #CBD5E1;
    color: #64748B;
}

QPushButton#secondaryButton {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#secondaryButton:hover {
    background-color: #F8FAFC;
    border-color: #2563EB;
}

QPushButton#dangerButton {
    background-color: #FEE2E2;
    color: #991B1B;
    border: 1px solid #FCA5A5;
    border-radius: 10px;
    padding: 9px 16px;
    font-weight: 600;
}

QPushButton#dangerButton:hover {
    background-color: #FECACA;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    padding: 8px 12px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #0D9488;
}

QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 6px;
    height: 10px;
    text-align: center;
    color: #0F172A;
    font-size: 10px;
}

QProgressBar::chunk {
    border-radius: 6px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #2563EB, stop:1 #0D9488);
}

QTableWidget, QListWidget, QTreeWidget {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
    gridline-color: #F1F5F9;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
}

QHeaderView::section {
    background-color: #F8FAFC;
    color: #475569;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    padding: 8px 10px;
    font-weight: 600;
}

QScrollArea {
    border: none;
    background: transparent;
}

QTabWidget::pane {
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    background: #FFFFFF;
    top: -1px;
}

QTabBar::tab {
    background: #F1F5F9;
    color: #475569;
    padding: 10px 18px;
    border-top-left-radius: 10px;
    border-top-right-radius: 10px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background: #FFFFFF;
    color: #0D9488;
    border: 1px solid #E2E8F0;
    border-bottom: none;
}

QCheckBox {
    spacing: 8px;
    color: #0F172A;
}
"""


def get_stylesheet(theme: str) -> str:
    return LIGHT_STYLESHEET if theme == "light" else DARK_STYLESHEET
