"""Native visual primitives shared by the gallery, loupe and statistics."""
import os
import subprocess
import sys
from collections import OrderedDict
from functools import lru_cache

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QSettings, QSize, QTimer, QVariantAnimation
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QImageReader, QPainter,
                           QPainterPath, QPalette, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QComboBox, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QWidget)
from .stocks import BY_NAME,REMOVED_SUFFIX

PAPER="#f7f6f2"; PANEL="#fffefa"; INK="#252823"; MUTED="#666c63"; LINE="#dcded5"
ACCENT="#a3472c"; SOFT="#f4e5d9"; NAV="#202522"; DARK="#171b19"
META=int(Qt.UserRole)+1


SHEET="""
QWidget {color:#252823;font-size:13px}
QWidget#workspace,QStackedWidget#pages {background:#f7f6f2}
QFrame#rail {background:#202522;border:0}
QFrame#rail QLabel {color:#f2f1e8;background:transparent}
QLabel#railBrand {font-size:19px;font-weight:650}
QFrame#rail QLabel#railSmall {color:#a9b1a8;font-size:11px}
QFrame#rail QLabel#railCaption {color:#a0aaa0;font-size:11px;font-weight:600}
QFrame#rail QPushButton {text-align:left;padding:9px 12px;color:#d6dbd2;background:transparent;border:1px solid transparent;border-radius:7px}
QFrame#rail QPushButton:hover {background:#303832;color:#fffdf6}
QFrame#rail QPushButton:checked {background:#39443b;color:#fff7e6;border-color:#475248}
QFrame#rail QPushButton:focus {border-color:#cda487}
QFrame#rail QPushButton#addRoll {background:#e8c2a4;color:#302721;border-color:#e8c2a4;font-weight:650}
QFrame#rail QPushButton#addRoll:hover {background:#f4cfb2}
QWidget#railLine {background:#3c433d}
QLabel#kicker {color:#875438;font-size:11px;font-weight:650;letter-spacing:1.5px}
QLabel#title {font-size:31px;font-weight:650;color:#242a25}
QLabel#sectionTitle {font-size:18px;font-weight:650}
QLabel#muted,QLabel#subtle {color:#666c63;font-size:12px}
QLabel#subtle {font-size:13px}
QPushButton,QComboBox,QLineEdit {background:#fffefa;border:1px solid #d5d8cf;border-radius:7px;padding:6px 10px;min-height:18px}
QPushButton:hover,QComboBox:hover {background:#f0efe8;border-color:#bcbfb3}
QPushButton:pressed {background:#e7e6dd}
QPushButton:focus,QComboBox:focus,QLineEdit:focus {border-color:#a76445}
QPushButton:disabled {background:#eeeee8;color:#898e82;border-color:#e0e1d9}
QPushButton[tone="primary"] {color:white;background:#93462e;border-color:#93462e;font-weight:600}
QPushButton[tone="primary"]:hover {background:#7c3926}
QPushButton[tone="primary"]:disabled {background:#ddd9cf;color:#807b71;border-color:#ddd9cf}
QPushButton[tone="quiet"] {background:transparent;border-color:transparent;color:#545c52}
QPushButton[tone="quiet"]:hover,QPushButton[tone="quiet"]:checked {background:#ebe9e1;color:#282e27}
QPushButton[tone="quiet"]:focus {border-color:#b17655}
QPushButton[tone="segment"] {padding:5px 9px;background:#eaeae3;color:#60655b;border:1px solid #e1e2d8}
QPushButton[tone="segment"]:checked {background:#faf9f4;color:#753d2a;border-color:#ba967d}
QComboBox {padding-right:19px}
QComboBox::drop-down {subcontrol-position:right center;width:19px;border:0}
QComboBox::down-arrow {image:none}
QComboBox QAbstractItemView,QMenu {background:#fffefa;color:#252823;border:1px solid #cdcec4;selection-background-color:#f1dfcf;selection-color:#462c20;padding:5px}
QMenu::item {padding:6px 16px;border-radius:4px} QMenu::item:selected {background:#f1dfcf}
QListWidget {border:0;background:transparent;outline:0}
QWidget#metricBox,QWidget#chartBox,QWidget#selectionBox,QWidget#filterBox {background:#fffefa;border:1px solid #dcddd4;border-radius:10px}
QTabWidget::pane {border:0;background:transparent} QTabBar::tab {padding:8px 12px;border:0;border-bottom:2px solid transparent;color:#666e62;background:transparent}
QTabBar::tab:selected {color:#713c29;border-bottom:2px solid #a14b2c;font-weight:600}
QTableWidget {background:#fffefa;alternate-background-color:#faf9f4;selection-background-color:#f0e1d2;selection-color:#352b23;
  border:1px solid #dedfd5;border-radius:7px;outline:0}
QTableWidget::item {padding:3px 6px;border:0} QTableWidget::item:hover {background:#edece4}
QHeaderView::section {text-align:left;background:#efefe8;color:#596253;border:0;border-bottom:1px solid #dcddd4;padding:6px 8px;font-size:12px}
QToolTip {background:#242b25;color:#fffaf1;border:0;padding:6px}
QSlider::groove:horizontal {height:3px;border-radius:1px;background:#d3d5ca}
QSlider::sub-page:horizontal {background:#aa684a;border-radius:1px}
QSlider::handle:horizontal {width:13px;margin:-5px 0;border-radius:6px;background:#fdfbf4;border:1px solid #a97b60}
QScrollBar:vertical {background:transparent;width:9px;margin:1px}
QScrollBar::handle:vertical {background:#bdc1b8;min-height:28px;border-radius:3px}
QScrollBar:horizontal {background:transparent;height:9px}
QScrollBar::handle:horizontal {background:#bdc1b8;min-width:28px;border-radius:3px}
QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
QFrame#sheet {background:#fffefa;border-left:1px solid #cfcec3}
QLabel#sheetTitle {font-size:22px;font-weight:650}
QFrame#sheet QLabel#formCaption {font-size:12px;font-weight:600;color:#50594e}
QWidget#toast {background:#343d33;border-radius:8px} QLabel#toastText {color:#fbf9ee;padding:6px 10px}
QDialog,QMessageBox {background:#f7f6f2}
QStatusBar {background:#f7f6f2;color:#596253;border:0} QStatusBar::item {border:0}
"""


def setup(app):
    app.setApplicationName("Film Logbook");app.setStyle("Fusion")
    families=set(QFontDatabase.families())
    family=next((f for f in ("PingFang SC","Microsoft YaHei UI","Noto Sans CJK SC","Helvetica Neue","Arial") if f in families),app.font().family())
    ui=QFont(family);ui.setPixelSize(13);app.setFont(ui)
    pal=app.palette()
    for role,color in [(QPalette.Window,PAPER),(QPalette.WindowText,INK),(QPalette.Base,PANEL),
            (QPalette.AlternateBase,"#f4f4ed"),(QPalette.Text,INK),(QPalette.Button,PANEL),
            (QPalette.ButtonText,INK),(QPalette.Highlight,"#dcb59b"),(QPalette.HighlightedText,"#302820")]:
        pal.setColor(role,QColor(color))
    app.setPalette(pal);app.setStyleSheet(SHEET)
    settings=QSettings("FilmLogbook","Studio")
    if settings.contains("reduceMotion"):
        reduce=settings.value("reduceMotion",False,type=bool)
    else:
        reduce=False
        if sys.platform=="darwin":
            try:
                p=subprocess.run(["/usr/bin/defaults","read","com.apple.universalaccess","reduceMotion"],
                                 capture_output=True,timeout=.5)
                reduce=p.stdout.strip().lower() in (b"1",b"true",b"yes")
            except (OSError,subprocess.TimeoutExpired):pass
        elif os.name=="nt":
            import ctypes
            val=ctypes.c_int(1)
            if ctypes.windll.user32.SystemParametersInfoW(0x1042,0,ctypes.byref(val),0):reduce=not bool(val.value)
    app.setProperty("reduceMotion",reduce)
    app.setWindowIcon(icon("mark",size=64))


def reduced():
    return bool(QApplication.instance().property("reduceMotion"))


def label(text="",name=None):
    w=QLabel(text);w.setTextFormat(Qt.PlainText)
    if name:w.setObjectName(name)
    return w


@lru_cache(maxsize=24)
def font(px,weight=QFont.Normal,mono=False):
    f=(QFont("Menlo") if sys.platform=="darwin" else QFontDatabase.systemFont(QFontDatabase.FixedFont)) if mono else QFont(QApplication.font())
    f.setPixelSize(px);f.setWeight(weight);return f


PATHS={
    "grid":'<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
    "chart":'<path d="M3 3v17h18M6 15l4-4 4 2 6-7"/><circle cx="20" cy="6" r="1.2"/>',
    "columns":'<path d="M5 19v-6m7 6V5m7 14v-9" stroke-width="4.2"/>',
    "tag":'<path d="M3 4h8l10 10-7 7L3 10z"/><circle cx="8" cy="8" r="1"/>',
    "draft":'<path d="M4 20l5-1L20 8l-4-4L5 15zM14 6l4 4"/>',
    "plus":'<path d="M12 4v16M4 12h16"/>',
    "arrow":'<path d="M4 12h15m-6-6 6 6-6 6"/>',
    "back":'<path d="M20 12H5m6 6-6-6 6-6"/>',
    "chevron":'<path d="m9 5 7 7-7 7"/>',
    "left":'<path d="m15 5-7 7 7 7"/>',
    "filter":'<path d="M3 6h10m4 0h4M3 12h3m4 0h11M3 18h12m4 0h2"/><circle cx="15" cy="6" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    "list":'<path d="M8 6h13M8 12h13M8 18h13M3 6h1M3 12h1M3 18h1"/>',
    "close":'<path d="m6 6 12 12M18 6 6 18"/>',
    "star":'<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9z"/>',
    "spark":'<path d="m10 3 2 5 5 2-5 2-2 5-2-5-5-2 5-2zM19 14l1 2.6 2.5 1-2.5 1-1 2.4-1-2.4-2.4-1 2.4-1z"/>',
    "check":'<path d="m4 12 5 5L20 6"/>',
    "motion":'<path d="M3 7h6M2 12h5M3 17h6"/><circle cx="15" cy="12" r="7"/>',
    "film":'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16m10-16v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
    "info":'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v1"/>',
}
MARK=('<rect x="1" y="1" width="22" height="22" rx="5.9" fill="#e9c4a4"/>'
      '<g fill="none" stroke="#3c382e" stroke-width="1.25" stroke-linecap="round">'
      '<circle cx="12" cy="12" r="7.7"/>'+
      ''.join(f'<path d="M11.28 4.45l4.22 7.3" transform="rotate({i*60} 12 12)"/>' for i in range(6))+'</g>')


@lru_cache(maxsize=96)
def icon(name,color=MUTED,size=18):
    body=MARK if name=="mark" else f'<g fill="none" stroke="{color}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</g>'
    svg=QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'.encode())
    pix=QPixmap(size*2,size*2);pix.fill(Qt.transparent)
    p=QPainter(pix);svg.render(p);p.end();pix.setDevicePixelRatio(2)
    return QIcon(pix)


def action(text,slot=None,glyph=None,tone=None,color=MUTED):
    b=QPushButton(text);b.setCursor(Qt.PointingHandCursor)
    if glyph:b.setIcon(icon(glyph,color));b.setIconSize(QSize(17,17))
    if tone:b.setProperty("tone",tone)
    if slot:b.clicked.connect(lambda _=False:slot())
    return b


class Choice(QComboBox):
    def paintEvent(self,event):
        super().paintEvent(event);p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        x=self.width()-12;y=self.height()/2
        path=QPainterPath(QPointF(x-3.5,y-1.5));path.lineTo(x,y+2);path.lineTo(x+3.5,y-1.5)
        p.setPen(QPen(QColor(MUTED),1.25,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin));p.drawPath(path);p.end()


class Tween:
    def __init__(self,parent,draw):
        self.draw=draw;self.after=None;self.a=QVariantAnimation(parent)
        self.a.setEasingCurve(QEasingCurve.OutCubic);self.a.valueChanged.connect(lambda v:self.draw(float(v)))
        self.a.finished.connect(self.finish)

    def stop(self):
        self.a.stop();self.after=None

    def run(self,start,end,ms,after=None):
        self.stop();self.after=after
        if reduced() or not ms or abs(start-end)<.001:
            self.draw(end);self.finish();return
        self.a.setStartValue(float(start));self.a.setEndValue(float(end));self.a.setDuration(ms);self.draw(start);self.a.start()

    def finish(self):
        fn=self.after;self.after=None
        if fn:fn()


class Toast(QWidget):
    def __init__(self,parent):
        super().__init__(parent);self.setObjectName("toast");self.setAttribute(Qt.WA_StyledBackground)
        self.setAttribute(Qt.WA_TransparentForMouseEvents);box=QHBoxLayout(self);box.setContentsMargins(6,2,6,2)
        self.message=label("","toastText");box.addWidget(self.message);self.opacity=QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity);self.motion=Tween(self,self.opacity.setOpacity)
        self.timer=QTimer(self);self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda:self.motion.run(1,0,130,self.hide));self.hide()

    def place(self):
        parent=self.parentWidget();self.move((parent.width()-self.width())//2,parent.height()-self.height()-68)

    def notify(self,text):
        self.message.setText(text);self.adjustSize();self.place();self.show();self.raise_()
        self.motion.run(0,1,135);self.timer.start(2300)


class Veil(QWidget):
    def __init__(self,parent):
        super().__init__(parent);self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.picture=QPixmap();self.fraction=1.;self.direction=1;self.anim=Tween(self,self.step);self.hide()

    def step(self,t):self.fraction=t;self.update()

    def clear(self):
        self.anim.stop();self.hide();self.picture=QPixmap()

    def paintEvent(self,e):
        p=QPainter(self);p.setOpacity(1.-self.fraction)
        p.drawPixmap(round(-12*self.direction*self.fraction),0,self.picture);p.end()


class Pages(QStackedWidget):
    def __init__(self):
        super().__init__();self.setObjectName("pages");self.veil=Veil(self)

    def reveal(self,widget,prepare,direction=1):
        old=self.currentWidget();self.veil.clear()
        snap=old.grab() if old is not widget and old and self.isVisible() and not reduced() else QPixmap()
        self.setCurrentWidget(widget);prepare()
        if not snap.isNull():
            v=self.veil;v.picture=snap;v.direction=direction;v.setGeometry(self.rect());v.show();v.raise_()
            v.anim.run(0,1,185,v.clear)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,"veil"):self.veil.clear()


class Pictures:
    """Only paint visible previews; cap decoded image memory independently of roll size."""
    def __init__(self,library):
        self.library=library;self.items=OrderedDict();self.cost=0;self.aspects={}

    def aspect(self,pid):
        path=self.library.thumb(pid)
        try:stamp=path.stat().st_mtime_ns
        except OSError:return 1.
        cached=self.aspects.get(pid)
        if cached and cached[0]==stamp:return cached[1]
        s=QImageReader(str(path)).size();ratio=s.width()/s.height() if s.isValid() and s.height()>0 else 1.
        self.aspects[pid]=(stamp,ratio);return ratio

    def get(self,pid):
        path=self.library.thumb(pid)
        try:key=(pid,path.stat().st_mtime_ns)
        except OSError:return QPixmap()
        if key in self.items:
            self.items.move_to_end(key);return self.items[key]
        image=QPixmap(str(path));self.items[key]=image;self.cost+=image.width()*image.height()*4
        while self.cost>70*1024**2 and len(self.items)>1:
            _,old=self.items.popitem(last=False);self.cost-=old.width()*old.height()*4
        return image


def rounded(p,rect,r,fill,stroke=None,width=1):
    p.setPen(QPen(QColor(stroke),width) if stroke else Qt.NoPen);p.setBrush(QColor(fill))
    p.drawRoundedRect(QRectF(rect),r,r)


def fit(rect,pix,cover=False):
    if pix.isNull():return QRectF(rect)
    scale=(max if cover else min)(rect.width()/pix.width(),rect.height()/pix.height())
    w,h=pix.width()*scale,pix.height()*scale
    return QRectF(rect.center().x()-w/2,rect.center().y()-h/2,w,h)


def picture(p,rect,pix,cover=False,radius=0,zoom=1):
    if pix.isNull():return
    dest=fit(rect,pix,cover)
    if zoom!=1:
        center=dest.center();dest.setSize(dest.size()*zoom);dest.moveCenter(center)
    p.save();path=QPainterPath();path.addRoundedRect(QRectF(rect),radius,radius);p.setClipPath(path)
    p.setRenderHint(QPainter.SmoothPixmapTransform);p.drawPixmap(dest,pix,QRectF(pix.rect()));p.restore()


def textline(p,rect,text,color,px,weight=QFont.Normal,align=Qt.AlignLeft|Qt.AlignVCenter,mono=False):
    p.setFont(font(px,weight,mono));p.setPen(QColor(color))
    text=p.fontMetrics().elidedText(str(text),Qt.ElideRight,max(1,int(rect.width())))
    p.drawText(QRectF(rect),align,text)


@lru_cache(maxsize=80)
def stock_icon(model):
    treated=model.endswith(REMOVED_SUFFIX);s=BY_NAME.get(model.removesuffix(REMOVED_SUFFIX))
    if not s:return QIcon()
    pix=QPixmap(96,76);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing)
    rounded(p,QRectF(11,3,53,10),4,"#373c36");rounded(p,QRectF(5,11,75,60),9,"#30362e")
    rounded(p,QRectF(6,18,73,44),6,s.color)
    rounded(p,QRectF(77,24,16,41),2,"#6e4d36")
    for y in (27,39,51):rounded(p,QRectF(84,y,6,5),1,"#e2cfaa")
    textline(p,QRectF(8,18,69,29 if treated else 39),s.badge,"#ffffff",19 if len(s.badge)>4 else 23,QFont.Bold,Qt.AlignCenter)
    if treated:
        strip=QRectF(7,47,70,15);rounded(p,strip,2,"#f7e1b6")
        textline(p,strip,"除碳","#473a26",12,QFont.Bold,Qt.AlignCenter)
    p.end();return QIcon(pix)


class Tiles(QListWidget):
    def __init__(self,kind,pictures):
        super().__init__();self.kind=kind;self.hover_row=-1;self.last_row=-1;self.mix=1.
        self.setMouseTracking(True);self.viewport().setMouseTracking(True)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel);self.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        self.setItemDelegate(TilePainter(self,pictures));self.hover_anim=Tween(self,self.set_mix)
        self.grid_on=True;self.tile=QSize(200,160);self.setUniformItemSizes(kind!="strip")

    def set_mix(self,t):
        self.mix=t
        for row in (self.last_row,self.hover_row):
            if 0<=row<self.count():self.viewport().update(self.visualItemRect(self.item(row)))

    def hover(self,row):
        if row==self.hover_row:return
        self.last_row,self.hover_row=self.hover_row,row;self.hover_anim.run(0,1,135)

    def mouseMoveEvent(self,e):
        if not e.buttons():self.hover(self.indexAt(e.position().toPoint()).row())
        super().mouseMoveEvent(e)

    def leaveEvent(self,e):
        self.hover(-1);super().leaveEvent(e)

    def set_tile(self,w,h):
        self.tile=QSize(w,h);self.setGridSize(QSize() if self.kind=="strip" else self.tile);self.doItemsLayout()


class TilePainter(QStyledItemDelegate):
    def __init__(self,view,pictures):
        super().__init__(view);self.view=view;self.pictures=pictures

    def sizeHint(self,opt,index):
        tile=self.view.tile
        if self.view.kind=="strip":
            data=index.data(META) or {};ratio=data.get("aspect",1.)
            return QSize(max(18,round((tile.height()-11)*ratio))+11,tile.height())
        if self.view.kind=="frame" and self.view.grid_on:return QSize(tile.width()-9,tile.height()-8)
        return tile

    def paint(self,p,opt,index):
        data=index.data(META)
        if not data:return
        view=self.view;row=index.row();t=view.mix if row==view.hover_row else (1-view.mix if row==view.last_row else 0)
        chosen=bool(opt.state&QStyle.State_Selected)
        focused=bool(opt.state&QStyle.State_HasFocus) and view.hasFocus()
        rect=(QRectF(opt.rect).adjusted(1,3,-1,-1) if view.kind=="frame" and view.grid_on
              else QRectF(opt.rect).adjusted(4,4,-7,-7))
        p.save();p.setRenderHint(QPainter.Antialiasing)
        pix=self.pictures.get(data["pid"]);kind=view.kind
        if kind=="roll":
            rounded(p,rect,12,PANEL,ACCENT if chosen or focused else "#bba894" if t>.3 else LINE)
            portrait=data.get("aspect",1)<.92 and rect.width()>=300
            if portrait:
                image=QRectF(rect.x()+7,rect.y()+7,rect.width()*.46,rect.height()-14)
                x=image.right()+13;room=rect.right()-x-9;y=rect.center().y()-31
            else:
                image=rect.adjusted(6,6,-6,-85);x=rect.x()+13;room=rect.width()-26;y=image.bottom()+7
            rounded(p,image,6,"#eae8df");picture(p,image,pix,False,6)
            if portrait:
                textline(p,QRectF(x,rect.top()+16,room,22),"ROLL  /  "+data["number"],MUTED,11,QFont.DemiBold,mono=True)
                p.setFont(font(15,QFont.DemiBold));p.setPen(QColor(INK))
                p.drawText(QRectF(x,y-21,room,66),Qt.AlignVCenter|Qt.TextWrapAnywhere,data["name"])
                y+=46
            else:
                textline(p,QRectF(x,y,room,22),data["number"]+"   "+data["name"],INK,15,QFont.DemiBold);y+=23
            if data.get("stock"):
                badge=stock_icon(data.get("film_icon",""));offset=0
                if not badge.isNull():badge.paint(p,QRectF(x,y+1,27,21).toRect());offset=32
                textline(p,QRectF(x+offset,y,room-offset,22),data["stock"],ACCENT,12,QFont.Medium)
            textline(p,QRectF(x,y+25,room,18),data["caption"],MUTED,11)
            if t>.02:
                p.save();p.setOpacity(t);arr=QRectF(image.right()-42,image.bottom()-42,29,29)
                rounded(p,arr,14,"#f9f3e7");icon("arrow",INK).paint(p,arr.adjusted(6,6,-6,-6).toRect());p.restore()
        elif kind=="strip":
            picture(p,rect,pix,False,0)
            if t>.03 or focused:
                p.setOpacity(max(t,.8 if focused else 0));p.setPen(QPen(QColor(ACCENT),2));p.setBrush(Qt.NoBrush);p.drawRoundedRect(rect.adjusted(1,1,-1,-1),6,6)
        else:
            rounded(p,rect,7,"#f3e9dd" if chosen else PANEL,ACCENT if chosen or focused else "#bdab96" if t>.3 else LINE,2 if chosen else 1)
            if view.grid_on:
                image=rect.adjusted(3,3,-3,-46)
            else:image=QRectF(rect.left()+4,rect.top()+4,min(120,rect.height()*1.45),rect.height()-8)
            rounded(p,image,4,DARK);picture(p,image,pix,False,4)
            if data["status"]!="资料齐全" or chosen or t>.4:
                txt=data["status"];p.setFont(font(10,QFont.Medium));bw=min(image.width()-8,p.fontMetrics().horizontalAdvance(txt)+15)
                badge=QRectF(image.right()-bw-5,image.top()+5,bw,18)
                bg="#8b462c" if txt=="待写入" else "#30453b" if txt=="资料齐全" else "#403a44"
                rounded(p,badge,4,bg);textline(p,badge,txt,"#ffffff",10,QFont.Medium,Qt.AlignCenter)
            else:
                badge=QRectF(image.right()-22,image.top()+5,16,16);rounded(p,badge,8,"#30453b")
                icon("check","#f6f7ea",12).paint(p,badge.adjusted(2,2,-2,-2).toRect())
            x=rect.left()+10 if view.grid_on else image.right()+15;y=image.bottom()+3 if view.grid_on else rect.top()+4
            width=rect.right()-x-9
            textline(p,QRectF(x,y,width,19),data["name"],INK,12,QFont.DemiBold)
            stars="★"*data["rating"]+"☆"*(5-data["rating"]) if data["rating"] else "未评分"
            detail=data["needs"] or ("" if view.grid_on else data["subjects"])
            textline(p,QRectF(x,y+19,width,17),stars+("   "+detail if detail else ""),ACCENT,11)
        p.restore()
