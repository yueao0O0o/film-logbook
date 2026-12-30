"""Native visual primitives shared by the gallery, loupe and statistics."""
import os
import base64
import subprocess
import sys
from functools import lru_cache

from PySide6.QtCore import QAbstractListModel, QEasingCurve, QModelIndex, QPoint, QPointF, QRectF, Qt, QSize, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QIconEngine, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QComboBox, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListView, QListWidget,
                               QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionButton, QWidget)
from .stocks import BY_NAME,REMOVED_SUFFIX
from . import appearance
from .appearance import theme

META=int(Qt.UserRole)+1


def setup(app):
    app.setApplicationName("Film Logbook");app.setStyle("Fusion")
    appearance.configure_text(app)
    settings=appearance.preferences()
    appearance.apply_theme(app,settings.value("appearance","light"))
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


def font(px,weight=QFont.Normal,mono=False,scaled=True):
    return _font(appearance.text_px(px) if scaled else px,weight,mono,QApplication.font().family())


@lru_cache(maxsize=64)
def _font(px,weight,mono,family):
    f=(QFont("Menlo") if sys.platform=="darwin" else QFontDatabase.systemFont(QFontDatabase.FixedFont)) if mono else QFont(family)
    f.setPixelSize(px);f.setWeight(weight);return f


PATHS={
    "grid":'<rect x="3" y="3" width="7" height="7" rx="1.4"/><rect x="14" y="3" width="7" height="7" rx="1.4"/><rect x="3" y="14" width="7" height="7" rx="1.4"/><rect x="14" y="14" width="7" height="7" rx="1.4"/>',
    "chart":'<path d="M3 3v17h18M6 15l4-4 4 2 6-7"/><circle cx="20" cy="6" r="1.2"/>',
    "columns":'<path d="M5 19v-6m7 6V5m7 14v-9" stroke-width="4.2"/>',
    "tag":'<path d="M3 4h8l10 10-7 7L3 10z"/><circle cx="8" cy="8" r="1"/>',
    "draft":'<path d="M4 20l5-1L20 8l-4-4L5 15zM14 6l4 4"/>',
    "plus":'<path d="M12 4v16M4 12h16"/>',
    "newroll":'<rect x="3" y="5" width="13" height="15" rx="3"/><path d="M6 5V3h7v2M3 10h13M3 16h8m8-7v8m-4-4h8"/>',
    "folder":'<path d="M3 7V5a1 1 0 0 1 1-1h6l2 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "ledger":'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h3m3 0h2m-8 4h3m3 0h2"/>',
    "calendar":'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18m-14 4h3m3 0h3"/>',
    "reset":'<path d="M4 10a8 8 0 1 1 1.8 7.4M4 4v6h6"/>',
    "share":'<path d="M12 15V3m-4 4 4-4 4 4M7 10H5v11h14V10h-2"/>',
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
    "settings":'<path d="m9.8 3-.6 2.3-2 .9-2.1-.7-2 3.4 1.6 1.7v2.6l-1.6 1.7 2 3.4 2.1-.7 2 .9.6 2.3h4.4l.6-2.3 2-.9 2.1.7 2-3.4-1.6-1.7v-2.6l1.6-1.7-2-3.4-2.1.7-2-.9-.6-2.3z"/><circle cx="12" cy="12" r="3"/>',
    "film":'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16m10-16v16M3 9h4m-4 6h4m10-6h4m-4 6h4"/>',
    "info":'<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v1"/>',
}
MARK=('<rect x="1" y="1" width="22" height="22" rx="5.9" fill="#e9c4a4"/>'
      '<g fill="none" stroke="#3c382e" stroke-width="1.25" stroke-linecap="round">'
      '<circle cx="12" cy="12" r="7.7"/>'+
      ''.join(f'<path d="M11.28 4.45l4.22 7.3" transform="rotate({i*60} 12 12)"/>' for i in range(6))+'</g>')


@lru_cache(maxsize=96)
def svg_icon(name,color,size):
    body=MARK if name=="mark" else f'<g fill="none" stroke="{color}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</g>'
    svg=QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'.encode())
    pix=QPixmap(size*2,size*2);pix.fill(Qt.transparent)
    p=QPainter(pix);svg.render(p);p.end();pix.setDevicePixelRatio(2)
    return QIcon(pix)


class ThemeGlyph(QIconEngine):
    """Existing buttons and chart legends resolve their current ink when Qt paints them."""
    def __init__(self,name,role,size):
        super().__init__();self.name=name;self.role=role;self.size=size

    def clone(self):
        return ThemeGlyph(self.name,self.role,self.size)

    def source(self):
        return svg_icon(self.name,getattr(theme(),self.role),self.size)

    def paint(self,painter,rect,mode,state):
        self.source().paint(painter,rect,Qt.AlignCenter,mode,state)

    def pixmap(self,size,mode,state):
        return self.source().pixmap(size,mode,state)

    def scaledPixmap(self,size,mode,state,scale):
        return self.source().pixmap(size,scale,mode,state)


def icon(name,color="muted",size=18):
    if name=="mark" or color.startswith("#"):return svg_icon(name,color,size)
    return QIcon(ThemeGlyph(name,color,size))


def action(text,slot=None,glyph=None,tone=None,color=None,button_class=QPushButton):
    b=button_class(text);b.setCursor(Qt.PointingHandCursor)
    if glyph:b.setIcon(icon(glyph,color or ("on_primary" if tone=="primary" else "muted")));b.setIconSize(QSize(17,17))
    if tone:b.setProperty("tone",tone)
    if slot:b.clicked.connect(lambda _=False:slot())
    return b


def draw_caret(p,x,y,up,color):
    d=-1 if up else 1
    path=QPainterPath(QPointF(x-3.5,y-1.6*d));path.lineTo(x,y+2*d);path.lineTo(x+3.5,y-1.6*d)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color),1.65,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin));p.drawPath(path)


class RailMenuButton(QPushButton):
    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        opt=QStyleOptionButton();self.initStyleOption(opt);opt.text="";opt.icon=QIcon()
        self.style().drawControl(QStyle.CE_PushButton,opt,p,self)
        add=self.objectName()=="addRoll";x=10 if self.text() else (self.width()-25)/2;y=self.height()/2
        if add:rounded(p,QRectF(x,y-12.5,25,25),6,"#f9dcc1" if self.isEnabled() else "#7f8278")
        self.icon().paint(p,QRectF(x+(3 if add else 2),y-9.5,19,19).toRect())
        if self.text():
            ink="#38291f" if add else "#d6dbd2"
            textline(p,QRectF(x+32,0,self.width()-x-58,self.height()),self.text(),ink,13,QFont.DemiBold if add else QFont.Normal)
            draw_caret(p,self.width()-15,y,self.menu().isVisible(),"#6b4a32" if add else "#bdc6bc")
        p.end()


class MenuChoiceButton(QPushButton):
    def paintEvent(self,e):
        super().paintEvent(e);p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        x=self.width()-15;y=self.height()/2;opened=self.isDown() or bool(self.menu() and self.menu().isVisible());c=theme()
        rounded(p,QRectF(x-9,y-8,18,16),5,c.selected if opened else c.alternate)
        draw_caret(p,x,y,opened,c.accent if opened else c.muted);p.end()


class ChoiceRows(QStyledItemDelegate):
    def __init__(self,choice):
        super().__init__(choice);self.choice=choice

    def sizeHint(self,opt,index):
        size=super().sizeHint(opt,index)
        return QSize(size.width()+49,max(35,size.height()+8))

    def paint(self,p,opt,index):
        c=theme();rect=opt.rect.adjusted(2,1,-2,-1)
        current=index.row()==self.choice.currentIndex() and index.data()==self.choice.currentText()
        hot=opt.state & (QStyle.State_Selected|QStyle.State_MouseOver)
        p.save();p.setRenderHint(QPainter.Antialiasing)
        if hot or current:rounded(p,QRectF(rect),6,c.hover if hot and not current else c.brush)
        if current:rounded(p,QRectF(rect.left()+3,rect.center().y()-6,2.5,12),1.2,c.accent)
        text=rect.adjusted(11,0,-30,0);decoration=index.data(Qt.DecorationRole)
        if isinstance(decoration,QIcon) and not decoration.isNull():
            decoration.paint(p,text.left(),text.center().y()-9,22,18);text.adjust(28,0,0,0)
        face=QFont(opt.font)
        if current:face.setWeight(QFont.DemiBold)
        p.setPen(QColor(c.accent if current else c.ink));p.setFont(face)
        p.drawText(text,Qt.AlignVCenter|Qt.AlignLeft,opt.fontMetrics.elidedText(str(index.data() or ""),Qt.ElideRight,text.width()))
        if current:icon("check","accent",15).paint(p,rect.right()-21,rect.center().y()-7,15,15)
        p.restore()


class Choice(QComboBox):
    def __init__(self,parent=None):
        super().__init__(parent);self.setCursor(Qt.PointingHandCursor);self.setMaxVisibleItems(12)
        view=QListView();view.setUniformItemSizes(True);view.setMouseTracking(True)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);view.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.setView(view);self.setItemDelegate(ChoiceRows(self))

    def showPopup(self):
        view=self.view()
        view.setMinimumWidth(min(self.screen().availableGeometry().width()-18,
                                 max(self.width(),min(520,view.sizeHintForColumn(0)+24))))
        super().showPopup();self.update()

    def hidePopup(self):
        super().hidePopup();self.update()

    def wheelEvent(self,event):
        if self.view().isVisible():super().wheelEvent(event)
        else:event.ignore()

    def paintEvent(self,event):
        super().paintEvent(event);p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        opened=self.view().isVisible();c=theme();x=self.width()-15;y=self.height()/2
        rounded(p,QRectF(x-9,y-8,18,16),5,c.selected if opened else c.alternate)
        draw_caret(p,x,y,opened,c.accent if opened else c.muted);p.end()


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


def textline(p,rect,text,color,px,weight=QFont.Normal,align=Qt.AlignLeft|Qt.AlignVCenter,mono=False,scaled=True):
    p.setFont(font(px,weight,mono,scaled));p.setPen(QColor(color));fm=p.fontMetrics()
    text=fm.elidedText(str(text),Qt.ElideRight,max(1,int(rect.width())))
    area=QRectF(rect)
    if scaled and appearance.text_px(px)>px and area.height()<fm.height():
        extra=(fm.height()-area.height())/2;area.adjust(0,-extra,0,extra)
    p.drawText(area,align,text)


_badges={}


def set_stock_badges(badges):
    global _badges
    _badges=badges;stock_icon.cache_clear()


def badge_style(model):
    return _badges.get(model) or _badges.get(model.removesuffix(REMOVED_SUFFIX),{})


@lru_cache(maxsize=160)
def stock_icon(model):
    return render_stock_icon(model,badge_style(model))


def render_stock_icon(model,style):
    treated=model.endswith(REMOVED_SUFFIX);s=BY_NAME.get(model.removesuffix(REMOVED_SUFFIX))
    if style.get("image"):
        pix=QPixmap()
        if pix.loadFromData(base64.b64decode(style["image"]),"PNG"):return QIcon(pix)
    if not s and not style:return QIcon()
    color=style.get("color") or (s.color if s else "#617462")
    badge=style.get("text") or (s.badge if s else model[:5])
    pix=QPixmap(96,76);pix.fill(Qt.transparent);p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing)
    rounded(p,QRectF(11,3,53,10),4,"#373c36");rounded(p,QRectF(5,11,75,60),9,"#30362e")
    rounded(p,QRectF(6,18,73,44),6,color)
    rounded(p,QRectF(77,24,16,41),2,"#6e4d36")
    for y in (27,39,51):rounded(p,QRectF(84,y,6,5),1,"#e2cfaa")
    ink="#22261e" if QColor(color).lightnessF()>.64 else "#ffffff"
    px=23
    while px>8:
        p.setFont(font(px,QFont.Bold,scaled=False))
        if p.fontMetrics().horizontalAdvance(badge)<=67:break
        px-=1
    textline(p,QRectF(8,18,69,29 if treated else 39),badge,ink,px,QFont.Bold,Qt.AlignCenter,scaled=False)
    if treated:
        strip=QRectF(7,47,70,15);rounded(p,strip,2,"#f7e1b6")
        textline(p,strip,"除碳","#473a26",12,QFont.Bold,Qt.AlignCenter,scaled=False)
    p.end();return QIcon(pix)


class TileSurface:
    def setup_tiles(self,kind,pictures):
        self.kind=kind;self.hover_row=-1;self.last_row=-1;self.mix=1.
        self.setMouseTracking(True);self.viewport().setMouseTracking(True)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel);self.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        self.setItemDelegate(TilePainter(self,pictures));self.hover_anim=Tween(self,self.set_mix)
        self.grid_on=True;self.tile=QSize(200,160);self.setUniformItemSizes(True)

    def set_mix(self,t):
        self.mix=t
        for row in (self.last_row,self.hover_row):
            if 0<=row<self.model().rowCount():self.viewport().update(self.visualRect(self.model().index(row,0)))

    def hover(self,row):
        if row==self.hover_row:return
        self.last_row,self.hover_row=self.hover_row,row;self.hover_anim.run(0,1,135)

    def mouseMoveEvent(self,e):
        if not e.buttons():self.hover(self.indexAt(e.position().toPoint()).row())
        super().mouseMoveEvent(e)

    def leaveEvent(self,e):
        self.hover(-1);super().leaveEvent(e)

    def set_tile(self,w,h):
        self.tile=QSize(w,h);self.setGridSize(self.tile);self.doItemsLayout()


class Tiles(TileSurface,QListWidget):
    def __init__(self,kind,pictures):
        super().__init__();self.setup_tiles(kind,pictures)


class RollCovers(Tiles):
    sizeChanged=Signal(int)
    MIN_SIZE,DEFAULT_SIZE,MAX_SIZE=160,272,448

    def __init__(self,pictures,grid,size):
        super().__init__("roll",pictures);self.cover_size=max(self.MIN_SIZE,min(size,self.MAX_SIZE));self.wheel_remainder=0.
        self.setAccessibleName("胶卷封面");self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.set_grid(grid)

    def first_visible(self):
        # The first slot can have side margins when the grid is distributed across the page.
        return self.itemAt(QPoint(max(1,self.gridSize().width()//2),3)) or self.item(0)

    def set_grid(self,on):
        anchor=self.first_visible();self.grid_on=on
        self.setViewMode(QListView.IconMode if on else QListView.ListMode)
        self.setFlow(QListView.LeftToRight if on else QListView.TopToBottom);self.setWrapping(on)
        self.setResizeMode(QListView.Adjust);self.setMovement(QListView.Static);self.setDragEnabled(False);self.setSelectionRectVisible(True)
        self.setSelectionMode(QListView.ExtendedSelection)
        self.fit_tiles()
        if anchor:self.scrollToItem(anchor,QListView.PositionAtTop)

    def set_cover_size(self,size,anchor=None):
        size=max(self.MIN_SIZE,min(size,self.MAX_SIZE))
        if size==self.cover_size:return
        anchor=anchor or self.first_visible()
        top=self.visualItemRect(anchor).top() if anchor else 0
        self.cover_size=size;self.fit_tiles()
        if anchor:
            bar=self.verticalScrollBar();bar.setValue(bar.value()+self.visualItemRect(anchor).top()-top)
        self.sizeChanged.emit(size)

    def fit_tiles(self):
        # Reserve the scrollbar gutter even before it appears so the number of columns stays stable.
        width=max(1,self.contentsRect().width()-self.verticalScrollBar().sizeHint().width()-2)
        w=min(width,self.cover_size) if self.grid_on else width
        h=round(w*.54)+109 if self.grid_on else max(82,round(self.cover_size*.30)+26)
        size=QSize(w,h);slot=QSize(width//max(1,width//w) if self.grid_on else w,h)
        if self.tile!=size or self.gridSize()!=slot:
            self.tile=size;self.setGridSize(slot);self.doItemsLayout()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"cover_size"):self.fit_tiles()

    def wheelEvent(self,event):
        # Qt maps the physical Command key on macOS to ControlModifier (Ctrl on Windows).
        if event.modifiers() & Qt.ControlModifier:
            dy=event.pixelDelta().y()*.65 if event.pixelDelta().y() else event.angleDelta().y()*.20
            if dy:
                self.wheel_remainder+=dy;step=int(self.wheel_remainder);self.wheel_remainder-=step
                self.set_cover_size(self.cover_size+step,self.itemAt(event.position().toPoint()))
                event.accept();return
        super().wheelEvent(event)


class PhotoRows(QAbstractListModel):
    """Keep the snapshot rows. Qt requests captions and preview data only for visible cells."""
    def __init__(self,describe,parent):
        super().__init__(parent);self.frames=[];self.describe=describe

    def replace(self,frames):
        self.beginResetModel();self.frames=frames;self.endResetModel()

    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.frames)

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():return None
        p=self.frames[index.row()]
        if role==Qt.UserRole:return p["id"]
        if role==Qt.DisplayRole:return p["name"]
        if role==META:return self.describe(p)
        if role in (Qt.ToolTipRole,Qt.AccessibleTextRole):
            info=self.describe(p);return "　·　".join(t for t in (p["name"],info.get("status"),info.get("needs")) if t)
        return None


class PhotoTiles(TileSurface,QListView):
    def __init__(self,kind,pictures,describe):
        super().__init__();self.source=PhotoRows(describe,self);self.setModel(self.source);self.setup_tiles(kind,pictures)

    def count(self):return len(self.source.frames)
    def index(self,row):return self.source.index(row,0)


class TilePainter(QStyledItemDelegate):
    def __init__(self,view,pictures):
        super().__init__(view);self.view=view;self.pictures=pictures

    def sizeHint(self,opt,index):
        tile=self.view.tile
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
        kind=view.kind;c=theme()
        if kind=="roll":
            rounded(p,rect,12,c.brush if chosen else c.panel,c.accent if chosen or focused else c.edge if t>.3 else c.line,2 if chosen else 1)
            portrait=view.grid_on and data["aspect"]<.92 and rect.width()>=310
            if not view.grid_on:
                image=QRectF(rect.x()+5,rect.y()+5,round(rect.height()*1.48),rect.height()-10)
                x=image.right()+14;room=rect.right()-x-13;y=rect.center().y()-32
                right=room>=460
                name_width=room-173 if right else room
                textline(p,QRectF(x,y,name_width,24),data["name"],c.ink,15,QFont.DemiBold)
                date=QRectF(x+name_width+4,y,169,24) if right else QRectF(x,y+24,room,17)
                date_text=data["date"] if right else data["date"]+"　·　"+data["caption"]
                textline(p,date,date_text,c.muted,12,align=(Qt.AlignRight if right else Qt.AlignLeft)|Qt.AlignVCenter)
                stock_y=y+(29 if right else 42)
                badge=stock_icon(data["film_icon"]);offset=0 if badge.isNull() else 29
                if offset:badge.paint(p,QRectF(x,stock_y,25,20).toRect())
                textline(p,QRectF(x+offset,stock_y,name_width-offset,20),data["stock"] or "型号待补",c.accent,12,QFont.Medium)
                if right:textline(p,QRectF(x+name_width+4,stock_y,169,20),data["caption"],c.muted,11,align=Qt.AlignRight|Qt.AlignVCenter)
            elif portrait:
                image=QRectF(rect.x()+7,rect.y()+7,rect.width()*.46,rect.height()-14)
                x=image.right()+12;room=rect.right()-x-9;y=rect.center().y()-35
                textline(p,QRectF(x,rect.top()+15,room,19),data["date"],c.muted,11)
                p.setFont(font(15,QFont.DemiBold));p.setPen(QColor(c.ink))
                p.drawText(QRectF(x,y,room,62),Qt.AlignVCenter|Qt.TextWrapAnywhere,data["name"])
                y+=68
            else:
                image=rect.adjusted(6,6,-6,-96);x=rect.x()+11;room=rect.width()-22;y=image.bottom()+4
                textline(p,QRectF(x,y,room,17),data["date"],c.muted,11);y+=17
                textline(p,QRectF(x,y,room,22),data["number"]+"   "+data["name"],c.ink,15,QFont.DemiBold);y+=23
            rounded(p,image,6,c.preview)
            if data["pid"]:picture(p,image,self.pictures.tile(data["pid"],image,view,index),False,6)
            if not data["pid"]:textline(p,image,"空胶卷",c.muted,13,align=Qt.AlignCenter)
            if view.grid_on:
                badge=stock_icon(data["film_icon"]);offset=0
                if not badge.isNull():badge.paint(p,QRectF(x,y+1,27,21).toRect());offset=32
                textline(p,QRectF(x+offset,y,room-offset,22),data["stock"] or "型号待补",c.accent,12,QFont.Medium)
                textline(p,QRectF(x,y+23,room,18),data["caption"],c.muted,11)
            if t>.02:
                p.save();p.setOpacity(t);arr=QRectF(image.right()-42,image.bottom()-42,29,29)
                rounded(p,arr,14,c.panel);icon("arrow",c.ink).paint(p,arr.adjusted(6,6,-6,-6).toRect());p.restore()
        else:
            rounded(p,rect,7,c.selected if chosen else c.panel,c.accent if chosen or focused else c.edge if t>.3 else c.line,2 if chosen else 1)
            if view.grid_on:
                image=rect.adjusted(3,3,-3,-46)
            else:image=QRectF(rect.left()+4,rect.top()+4,min(120,rect.height()*1.45),rect.height()-8)
            rounded(p,image,4,"#171b19");picture(p,image,self.pictures.tile(data["pid"],image,view,index),False,4)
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
            textline(p,QRectF(x,y,width,19),data["name"],c.ink,12,QFont.DemiBold)
            stars="★"*data["rating"]+"☆"*(5-data["rating"]) if data["rating"] else "未评分"
            detail=data["needs"] or ("" if view.grid_on else data["subjects"])
            textline(p,QRectF(x,y+19,width,17),stars+("   "+detail if detail else ""),c.accent,11)
        if data.get("offline"):
            text=data["offline"] if kind=="roll" else "原片丢失"
            p.setFont(font(11,QFont.DemiBold));bw=min(max(28,image.width()-8),p.fontMetrics().horizontalAdvance(text)+14)
            badge=QRectF(image.left()+4,image.top()+4,bw,20);rounded(p,badge,5,"#8b402f")
            textline(p,badge,text,"#fffaf4",11,QFont.DemiBold,Qt.AlignCenter)
        p.restore()
