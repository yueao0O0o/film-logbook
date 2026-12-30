"""One set of colors for native widgets, style sheets, and painted photo and chart views."""
from dataclasses import dataclass
from string import Template
import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette


@dataclass(frozen=True)
class Theme:
    mode: str = "light"
    paper: str = "#f7f6f2"
    panel: str = "#fffefa"
    alternate: str = "#f5f4ee"
    ink: str = "#252823"
    muted: str = "#62695f"
    line: str = "#d5d8cf"
    edge: str = "#a3aa9c"
    hover: str = "#eeeee6"
    selected: str = "#f1dfcf"
    on_selected: str = "#462c20"
    accent: str = "#a3472c"
    primary: str = "#93462e"
    primary_hover: str = "#7c3926"
    on_primary: str = "#ffffff"
    disabled: str = "#72776d"
    rail: str = "#202522"
    preview: str = "#eae8df"
    canvas: str = "#e9e9e4"
    grid: str = "#e7e8e0"
    brush: str = "#f6ede3"
    faded: str = "#9c887a"
    frames: str = "#467669"
    rolls: str = "#526e8d"
    series: tuple = ("#a85233","#54715c","#597d91","#b48b44","#846480","#5d897e","#9b7760","#757e4e")


DAY = Theme()
NIGHT = Theme(mode="dark", paper="#191d1b", panel="#242a26", alternate="#2a312c",
    ink="#f0efe7", muted="#b5bdb1", line="#455047", edge="#788477", hover="#343d35",
    selected="#4d392e", on_selected="#ffe0c5", accent="#f1ac81", primary="#e6a27a",
    primary_hover="#f3b58e", on_primary="#291d16", disabled="#949c91", rail="#141815",
    preview="#1c201d", canvas="#151816", grid="#343e36", brush="#382f28", faded="#a09082",
    frames="#8ec6b5", rolls="#9cbde0",
    series=("#e6a07a","#94b99b","#8db6d0","#ddbd7b","#bca2c0","#89bfb1","#cba995","#b5c08a"))
_current = DAY
WINDOWS_TEXT={"compact":("紧凑",14),"normal":("舒适（默认）",16),"large":("大字",18)}
_body_px=13


def theme():
    return _current


def preferences():
    return QSettings("FilmLogbook", "Studio")


def windows_ui():return sys.platform=="win32"


def windows_text_mode():
    mode=preferences().value("windowsTextSize","normal")
    return mode if mode in WINDOWS_TEXT else "normal"


def text_px(design_px):
    # These are logical pixels: Qt applies the current monitor's DPI exactly once.
    return design_px+_body_px-13


def configure_text(app):
    global _body_px
    families=set(QFontDatabase.families())
    if windows_ui():
        preferred=("Microsoft YaHei UI","微软雅黑 UI","Microsoft YaHei","微软雅黑","DengXian","等线","Noto Sans CJK SC","Segoe UI")
        _body_px=WINDOWS_TEXT[windows_text_mode()][1]
    else:
        preferred=("PingFang SC","Microsoft YaHei UI","Noto Sans CJK SC","Helvetica Neue","Arial");_body_px=13
    fallback=QFontDatabase.systemFont(QFontDatabase.GeneralFont).family()
    ui=QFont(next((f for f in preferred if f in families),fallback));ui.setPixelSize(_body_px);app.setFont(ui)


def apply_theme(app, mode):
    global _current
    c = _current = NIGHT if mode == "dark" else DAY
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):  # Qt 6.8+ can also request matching platform chrome.
        hints.setColorScheme(Qt.ColorScheme.Dark if c is NIGHT else Qt.ColorScheme.Light)
    pal = app.style().standardPalette()
    roles = {QPalette.Window:c.paper, QPalette.Base:c.panel, QPalette.AlternateBase:c.alternate,
             QPalette.WindowText:c.ink, QPalette.Text:c.ink, QPalette.Button:c.panel, QPalette.ButtonText:c.ink,
             QPalette.PlaceholderText:c.muted, QPalette.Highlight:c.selected, QPalette.HighlightedText:c.on_selected,
             QPalette.Link:c.accent, QPalette.Accent:c.accent, QPalette.ToolTipBase:c.panel, QPalette.ToolTipText:c.ink,
             QPalette.Light:c.hover, QPalette.Midlight:c.line, QPalette.Mid:c.edge, QPalette.Dark:c.line}
    for role, value in roles.items():
        pal.setColor(role, QColor(value))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c.disabled))
    app.setPalette(pal)
    sizes={key:text_px(value) for key,value in (("body",13),("small",12),("caption",11),("brand",19),
                                                 ("title",31),("section",18),("sheet_title",22))}
    app.setStyleSheet(SHEET.substitute(vars(c),**sizes))


SHEET = Template("""
QWidget {color:$ink;font-size:${body}px}
QWidget#workspace,QStackedWidget#pages,QDialog,QMessageBox {background:$paper}
QFrame#rail {background:$rail;border:0}
QFrame#rail QLabel {color:#f2f1e8;background:transparent}
QLabel#railBrand {font-size:${brand}px;font-weight:650}
QFrame#rail QLabel#railSmall {color:#a9b1a8;font-size:${caption}px}
QFrame#rail QLabel#railCaption {color:#a0aaa0;font-size:${caption}px;font-weight:600}
QFrame#rail QPushButton {text-align:left;padding:9px 12px;color:#d6dbd2;background:transparent;border:1px solid transparent;border-radius:7px}
QFrame#rail QPushButton:hover {background:#303832;color:#fffdf6}
QFrame#rail QPushButton:checked {background:#39443b;color:#fff7e6;border-color:#475248}
QFrame#rail QPushButton:focus {border-color:#cda487}
QFrame#rail QPushButton#addRoll {background:#edc6a3;color:#302721;border:1px solid #f4d6bc;border-radius:9px;padding:10px 11px;font-weight:650}
QFrame#rail QPushButton#addRoll:hover {background:#f7d4b7;border-color:#ffe3cb}
QFrame#rail QPushButton#addRoll:pressed {background:#dcb28f}
QFrame#rail QPushButton#addRoll:disabled {background:#4d5149;color:#aeb6aa;border-color:#5b6057}
QPushButton#settingsButton::menu-indicator,QPushButton#addRoll::menu-indicator {image:none;width:0}
QWidget#railLine {background:#3c433d}
QLabel#kicker {color:$accent;font-size:${caption}px;font-weight:650;letter-spacing:1.5px}
QLabel#title {font-size:${title}px;font-weight:650}
QLabel#sectionTitle {font-size:${section}px;font-weight:650}
QLabel#muted,QLabel#subtle,QLabel#small {color:$muted;font-size:${small}px}
QLabel#subtle {font-size:${body}px}
QPushButton,QComboBox,QLineEdit {background:$panel;border:1px solid $line;border-radius:7px;padding:6px 10px;min-height:18px}
QPushButton:hover,QComboBox:hover {background:$hover;border-color:$edge}
QPushButton:pressed {background:$selected}
QPushButton:focus,QComboBox:focus,QLineEdit:focus {border-color:$accent}
QPushButton:disabled {background:$alternate;color:$disabled;border-color:$line}
QPushButton[tone="primary"] {color:$on_primary;background:$primary;border-color:$primary;font-weight:600}
QPushButton[tone="primary"]:hover {background:$primary_hover}
QPushButton[tone="primary"]:disabled {background:$alternate;color:$disabled;border-color:$line}
QPushButton[tone="quiet"] {background:transparent;border-color:transparent;color:$muted}
QPushButton[tone="quiet"]:hover,QPushButton[tone="quiet"]:checked {background:$hover;color:$ink}
QPushButton[tone="quiet"]:focus {border-color:$accent}
QPushButton[tone="segment"] {padding:5px 9px;background:$alternate;color:$muted;border:1px solid $line}
QPushButton[tone="segment"]:checked {background:$selected;color:$on_selected;border-color:$accent}
QFrame#statsScope {background:$panel;border:1px solid $line;border-radius:10px}
QLabel#scopeTitle {font-weight:650;color:$ink}
QLabel#scopeCount {font-size:${small}px;color:$frames}
QPushButton[scopePick="true"] {text-align:left;padding:6px 30px 6px 11px;background:$alternate;border-radius:8px}
QFrame#statsScope QPushButton[scopeActive="true"] {color:$on_selected;background:$brush;border-color:$accent}
QPushButton[scopePick="true"]:hover,QPushButton[scopePick="true"]:focus {border-color:$accent}
QPushButton[monthCell="true"] {background:$panel}
QPushButton[monthCell="true"][band="between"] {background:$brush;color:$accent}
QPushButton[monthCell="true"][band="edge"] {background:$primary;border-color:$primary;color:$on_primary;font-weight:600}
QPushButton[monthCell="true"]:focus {border-color:$accent}
QFrame#statsScope QWidget#filterBox {border:0;border-top:1px solid $line;border-radius:0}
QPushButton[unit] {background:$alternate;color:$muted;padding:4px 12px}
QPushButton[unit="n"] {border-top-right-radius:0;border-bottom-right-radius:0}
QPushButton[unit="rolls"] {border-top-left-radius:0;border-bottom-left-radius:0}
QPushButton[unit]:checked {background:$primary;color:$on_primary;border-color:$primary}
QComboBox {padding:6px 31px 6px 11px;border-radius:8px;combobox-popup:0}
QComboBox:on {border-color:$accent;background:$brush}
QComboBox:disabled {background:$alternate;color:$disabled}
QComboBox QLineEdit {border:0;background:transparent;padding:0}
QSpinBox,QDoubleSpinBox {background:$panel;border:1px solid $line;border-radius:6px;padding:4px 7px}
QSpinBox:focus,QDoubleSpinBox:focus {border-color:$accent}
QSpinBox QLineEdit,QDoubleSpinBox QLineEdit {border:0;background:transparent;padding:0;min-height:0}
QComboBox::drop-down {subcontrol-position:right center;width:22px;border:0}
QComboBox::down-arrow {image:none}
QComboBox QAbstractItemView,QMenu {background:$panel;color:$ink;border:1px solid $line;selection-background-color:$selected;selection-color:$on_selected;padding:5px}
QComboBox QAbstractItemView {outline:0;border-radius:7px}
QMenu {padding:6px;border-radius:9px}
QMenu::item {min-height:21px;padding:5px 22px 5px 29px;border-radius:6px} QMenu::item:selected {background:$brush;color:$accent}
QMenu::separator {height:1px;background:$line;margin:5px 8px}
QLabel#savingValue {color:$frames;font-size:${sheet_title}px;font-weight:650}
QLabel#overBudget {color:$accent;font-size:${sheet_title}px;font-weight:650}
QLabel#formCaption {color:$muted;font-size:${small}px;font-weight:600}
QLabel#shortcutKey {background:$alternate;color:$ink;border:1px solid $line;border-radius:5px;padding:2px 8px;font-weight:600}
QFrame#savingStrip {background:$alternate;border:1px solid $line;border-radius:9px}
QListWidget {border:0;background:transparent;outline:0}
QTreeView {background:$panel;selection-background-color:$selected;selection-color:$on_selected}
QWidget#metricBox,QWidget#chartBox,QWidget#selectionBox,QWidget#filterBox {background:$panel;border:1px solid $line;border-radius:10px}
QScrollArea#panelScroll,QScrollArea#panelScroll>QWidget>QWidget,QScrollArea#panelScroll>QWidget#qt_scrollarea_viewport {background:$panel;border:0}
QTabWidget::pane {border:0;background:transparent} QTabBar::tab {padding:8px 12px;border:0;border-bottom:2px solid transparent;color:$muted;background:transparent}
QTabBar::tab:selected {color:$accent;border-bottom:2px solid $accent;font-weight:600}
QTableView {background:$panel;alternate-background-color:$alternate;selection-background-color:$selected;selection-color:$on_selected;border:1px solid $line;border-radius:7px;outline:0}
QTableView::item {padding:3px 6px;border:0} QTableView::item:hover {background:$hover}
QHeaderView::section {text-align:left;background:$alternate;color:$muted;border:0;border-bottom:1px solid $line;padding:6px 8px;font-size:${small}px}
QToolTip {background:$panel;color:$ink;border:1px solid $line;padding:6px}
QSlider::groove:horizontal {height:3px;border-radius:1px;background:$line}
QSlider::sub-page:horizontal {background:$accent;border-radius:1px}
QSlider::handle:horizontal {width:13px;margin:-5px 0;border-radius:6px;background:$panel;border:1px solid $accent}
QScrollBar:vertical {background:transparent;width:9px;margin:1px}
QScrollBar::handle:vertical {background:$edge;min-height:28px;border-radius:3px}
QScrollBar:horizontal {background:transparent;height:9px}
QScrollBar::handle:horizontal {background:$edge;min-width:28px;border-radius:3px}
QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
QFrame#sheet,QFrame#loupeInfo {background:$panel;border:1px solid $line}
QFrame#loupeInfo {border-radius:10px}
QWidget#loupeChrome,QWidget#loupeChrome QLabel {background:transparent}
QLabel#sheetTitle {font-size:${sheet_title}px;font-weight:650}
QFrame#sheet QLabel#formCaption {font-size:${small}px;font-weight:600;color:$muted}
QWidget#toast {background:#343d33;border-radius:8px} QLabel#toastText {color:#fbf9ee;padding:6px 10px}
QStatusBar {background:$paper;color:$muted;border:0} QStatusBar::item {border:0}
""")
