from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

from PySide6.QtCore import QEvent, QItemSelection, QItemSelectionModel, QPoint, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QActionGroup, QKeySequence, QShortcut, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QDialogButtonBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidgetItem,
    QMainWindow, QMenu, QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget, QFrame, QApplication)

from . import appearance
from .catalog import DETAIL_FIELDS,display_rating,labels
from .roll_picker import RollFolderPicker
from .statistics import Stats
from .studio import META, Choice, Pages, PhotoTiles, Pictures, Tiles, Toast, Tween, action, fit, icon, label, reduced, stock_icon
from .stocks import BY_NAME,KINDS,compact_model,marked_aliases,resolve
from .tag_filters import TagFilters,tag_index
from .viewer import Loupe, TagSheet
from .vision import suggest, vectors


def button(layout,text,action):
    b=QPushButton(text);b.clicked.connect(lambda checked=False:action());layout.addWidget(b);return b


def combo(values):
    w=Choice()
    for label,value in values:w.addItem(label,value)
    return w


def dialog_buttons(dialog,layout,yes="确定"):
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(yes);buttons.button(QDialogButtonBox.Cancel).setText("取消")
    buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)


def pending(p):
    return bool(p["pending"]) or p["pending_rating"]>=0


def frame_info(p):
    missing=p["missing"];dirty=pending(p)
    status="缺"+missing[0] if len(missing)==1 else f"缺 {len(missing)} 项" if missing else "资料齐全"
    needs="待补："+"、".join(missing) if missing and (dirty or len(missing)>1) else ""
    return dict(pid=p["id"],name=p["name"],rating=display_rating(p),
                status="待写入" if dirty else status,needs=needs,subjects="、".join(labels(p,"主题",True)))


def read_library(lib,aspect):
    rolls,photos=lib.snapshot();by_roll=defaultdict(list)
    for p in photos:by_roll[p["rid"]].append(p)
    covers={r["cover_pid"] or max(by_roll[r["id"]],key=display_rating)["id"] for r in rolls if r["id"] in by_roll}
    covers.update(p["id"] for p in photos if display_rating(p)==5)
    byid={p["id"]:p for p in photos}
    for pid in covers:byid[pid]["preview_aspect"]=aspect(pid)
    written=tag_index(photos)
    return dict(rolls=rolls,photos=photos,byid=byid,rollmap={r["id"]:r for r in rolls},
                by_roll=by_roll,first_favorite=lib.first_favorite(),written_tags=written,
                all_tags=tag_index(photos,True) if any(p["pending"] for p in photos) else written,
                counts={"missing":sum(bool(p["missing"]) for p in photos),"dirty":sum(pending(p) for p in photos)})


ROLL_FILTERS={"种类":"film_kind","型号":"film_model"}


class Job(QThread):
    def __init__(self,fn,parent):
        super().__init__(parent);self.fn=fn;self.error="";self.result=None

    def run(self):
        try:self.result=self.fn()
        except Exception as e:self.error=str(e)


class Window(QMainWindow):
    scan_progress=Signal(str)

    def __init__(self,library):
        super().__init__();self.lib=library;self.job=None;self.scope=None;self.scope_title="全部照片";self.drill_ids=None
        self.import_directory=None;self.scan_progress.connect(self.statusBar().showMessage)
        self._rev=0;self._view_rev=0;self._stats_key=None;self._quick=None;self.missing_field=None;self._reset_scroll=False;self._compact=None
        self.pictures=Pictures(library);self.setWindowTitle("胶片手记 · Film Logbook");self.resize(1240,810)
        self.host=QWidget();self.host.setObjectName("workspace");self.setCentralWidget(self.host)
        base=QHBoxLayout(self.host);base.setContentsMargins(0,0,0,0);base.setSpacing(0)
        self.rail=QFrame();self.rail.setObjectName("rail");self.rail.setFixedWidth(184);base.addWidget(self.rail)
        rail=QVBoxLayout(self.rail);rail.setContentsMargins(14,25,14,17);rail.setSpacing(5)
        brand=QHBoxLayout();brand.setSpacing(8);mark=QLabel();mark.setPixmap(icon("mark",size=33).pixmap(QSize(33,33)));brand.addWidget(mark)
        self.brand_text=QWidget();bt=QVBoxLayout(self.brand_text);bt.setSpacing(0);bt.setContentsMargins(0,0,0,0)
        bt.addWidget(label("胶片手记","railBrand"));bt.addWidget(label("FILM LOGBOOK","railSmall"));brand.addWidget(self.brand_text);brand.addStretch();rail.addLayout(brand)
        rail.addSpacing(33);self.captions=[];self.navs=[]
        def caption(text):
            w=label(text,"railCaption");rail.addWidget(w);self.captions.append(w)
        def nav(text,fn,glyph,check=True):
            b=action(text,fn,glyph,color="#d7ded2");b.setCheckable(check);b.setAccessibleName(text);b.setToolTip(text)
            self.navs.append((b,text));rail.addWidget(b);return b
        caption("工作区");self.home_btn=nav("胶卷片库",self.home,"grid");self.stats_btn=nav("拍摄统计",self.show_stats,"chart")
        rail.addSpacing(24);caption("整理队列")
        self.missing_btn=nav("待补资料",lambda:self.quick("missing"),"tag");self.dirty_btn=nav("待写入",lambda:self.quick("dirty"),"draft")
        rail.addStretch()
        self.add_btn=nav("添加胶卷",self.choose_folder,"plus",False);self.add_btn.setObjectName("addRoll");self.add_btn.setIcon(icon("plus","#302721"))
        spacer=QWidget();spacer.setObjectName("railLine");spacer.setFixedHeight(1);rail.addSpacing(9);rail.addWidget(spacer);rail.addSpacing(5)
        self.settings_btn=nav("设置",None,"settings",False);self.settings_btn.setObjectName("settingsButton")
        menu=QMenu(self.settings_btn);self.settings_btn.setMenu(menu)
        modes=QActionGroup(menu)
        for mode,name in (("light","日间模式"),("dark","夜间模式")):
            item=menu.addAction(name);item.setData(mode);item.setCheckable(True);modes.addAction(item)
            item.setChecked(appearance.theme().mode==mode)
        modes.triggered.connect(self.select_appearance)
        menu.addSeparator();motion=menu.addAction("减少动态效果");motion.setCheckable(True);motion.setChecked(reduced())
        motion.toggled.connect(self.toggle_motion)
        self.local_info=label("","railSmall");rail.addWidget(self.local_info)
        self.work=QWidget();base.addWidget(self.work,1);outer=QVBoxLayout(self.work);outer.setContentsMargins(26,17,26,15);outer.setSpacing(9)
        top=QHBoxLayout();outer.addLayout(top);self.back_btn=action("返回",self.go_back,"back","quiet");top.addWidget(self.back_btn)
        self.breadcrumb=label("本地片库","muted");top.addWidget(self.breadcrumb);top.addStretch()
        self.filter_btn=action("筛选",self.toggle_filters,"filter");self.filter_btn.setCheckable(True);top.addWidget(self.filter_btn)
        self.filter_box=QWidget();self.filter_box.setObjectName("filterBox");outer.addWidget(self.filter_box)
        filter_rows=QVBoxLayout(self.filter_box);filter_rows.setContentsMargins(10,4,10,5);filter_rows.setSpacing(4)
        filt=QHBoxLayout();filt.setSpacing(7);filter_rows.addLayout(filt)
        self.filter_box.hide();self.filter_anim=Tween(self,lambda n:self.filter_box.setMaximumHeight(round(n)))
        self.stars=combo([("全部","all"),("4–5 星","high")]+[(f"{i} 星",i) for i in range(5,0,-1)]+[("未评分",0)])
        self.filters={}
        for title,w in [("星级",self.stars)]+[(cat,Choice()) for cat in ROLL_FILTERS]:
            filt.addWidget(label({"种类":"胶片大类","型号":"胶卷型号"}.get(title,title),"muted"));filt.addWidget(w)
            w.setMinimumContentsLength(8 if title=="型号" else 3);w.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon);w.setMaximumWidth(158)
            if title!="星级":self.filters[title]=w
            w.currentIndexChanged.connect(self.refresh_page)
        filt.addStretch();filt.addWidget(action("清除照片筛选",self.clear_filters,tone="quiet"))
        self.tag_filters=TagFilters();filter_rows.addWidget(self.tag_filters);self.tag_filters.changed.connect(self.refresh_page)
        self.pages=Pages();outer.addWidget(self.pages,1)
        self.overview=QWidget();ov=QVBoxLayout(self.overview);ov.setContentsMargins(0,0,0,0);ov.setSpacing(7)
        ov.addWidget(label("FILM ARCHIVE   /   COLLECTION","kicker"))
        line=QHBoxLayout();ov.addLayout(line);self.ovtitle=label("胶卷片库","title");line.addWidget(self.ovtitle)
        line.addStretch();line.addWidget(action("全部照片",lambda:self.open_gallery(),"arrow","quiet"))
        self.ovmeta=label("","subtle");ov.addWidget(self.ovmeta);ov.addSpacing(6)
        self.folders=Tiles("roll",self.pictures);self.folders.setViewMode(QListView.IconMode);self.folders.setResizeMode(QListView.Adjust)
        self.folders.setMovement(QListView.Static);self.folders.setAccessibleName("胶卷封面");self.folders.setSelectionRectVisible(False)
        self.folders.itemClicked.connect(self.activate_folder);self.folders.itemActivated.connect(self.activate_folder);ov.addWidget(self.folders,3)
        self.folders.setContextMenuPolicy(Qt.CustomContextMenu);self.folders.customContextMenuRequested.connect(self.roll_menu)
        self.empty_info=label("","subtle");ov.addWidget(self.empty_info)
        self.fav_section=QWidget();fav=QVBoxLayout(self.fav_section);fav.setContentsMargins(0,14,0,0);fav.setSpacing(5)
        fl=QHBoxLayout();fl.addWidget(label("五星选片","sectionTitle"));fl.addStretch();self.fav_info=label("","muted");fl.addWidget(self.fav_info)
        fl.addWidget(action("更换首图…",lambda:self.choose_cover(None),tone="quiet"));fav.addLayout(fl)
        self.faves=PhotoTiles("strip",self.pictures,lambda p:{"pid":p["id"],"aspect":p["preview_aspect"]})
        self.faves.setViewMode(QListView.IconMode);self.faves.setMovement(QListView.Static);self.faves.setWrapping(False)
        self.faves.setFlow(QListView.LeftToRight);self.faves.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.faves.setAccessibleName("五星照片")
        self.faves.clicked.connect(lambda item:self.detail(item.data(Qt.UserRole),self.faves))
        self.faves.activated.connect(lambda item:self.detail(item.data(Qt.UserRole),self.faves));fav.addWidget(self.faves)
        self.faves.setContextMenuPolicy(Qt.CustomContextMenu);self.faves.customContextMenuRequested.connect(lambda pos:self.menu_at(pos,self.faves))
        ov.addWidget(self.fav_section);ov.addStretch(1)
        self.pages.addWidget(self.overview)
        self.gallery=QWidget();g=QVBoxLayout(self.gallery);g.setContentsMargins(0,0,0,0);g.setSpacing(8)
        self.gkicker=label("CONTACT SHEET   /   底片索引","kicker");g.addWidget(self.gkicker)
        gh=QHBoxLayout();g.addLayout(gh);self.gtitle=QLabel();self.gtitle.setObjectName("title");gh.addWidget(self.gtitle)
        gh.addStretch();self.cover_btn=button(gh,"更换封面…",lambda:self.choose_cover(self.scope))
        self.note_btn=button(gh,"卷档案…",self.roll_notes);self.refresh_btn=button(gh,"刷新本卷",self.rescan)
        gtools=QHBoxLayout();g.addLayout(gtools)
        self.status_filter=combo([("全部标记状态","all"),("待补资料","missing"),("待写入","dirty"),
                                  ("资料齐全且无草稿","clean"),("原片缺主题","original_theme")])
        gtools.addWidget(self.status_filter);self.status_filter.currentIndexChanged.connect(self.refresh_gallery)
        self.queue_hint=label("选择要补的项目；同一张照片在「全部」只算一次","muted");gtools.addWidget(self.queue_hint)
        gtools.addStretch();self.mode_buttons=[]
        for idx,(txt,glyph) in enumerate([("网格","grid"),("列表","list")]):
            b=action(txt,lambda i=idx:self.set_view(i),glyph,"segment");b.setCheckable(True);b.setChecked(idx==0);gtools.addWidget(b);self.mode_buttons.append(b)
        self.grid_on=True
        gtools.addSpacing(6);gtools.addWidget(label("大小","muted"));self.zoom=QSlider(Qt.Horizontal);self.zoom.setRange(116,285);self.zoom.setValue(186)
        self._zoom_anchor=None;self.zoom.setAccessibleName("照片大小");self.zoom.setMaximumWidth(150);gtools.addWidget(self.zoom)
        self.zoom.valueChanged.connect(self.size_frames);self.zoom.sliderPressed.connect(self.remember_zoom_anchor)
        self.zoom.sliderReleased.connect(lambda:setattr(self,"_zoom_anchor",None))
        self.missing_bar=QWidget();mb=QHBoxLayout(self.missing_bar);mb.setContentsMargins(0,0,0,2);mb.setSpacing(5)
        self.missing_buttons={}
        for field in (None,*DETAIL_FIELDS):
            b=action("",lambda f=field:self.select_missing(f),tone="segment");b.setCheckable(True)
            self.missing_buttons[field]=b;mb.addWidget(b)
        mb.addStretch();g.addWidget(self.missing_bar)
        self.wall=PhotoTiles("frame",self.pictures,frame_info);self.wall.setSelectionMode(QAbstractItemView.ExtendedSelection);self.wall.setAccessibleName("照片接触印样")
        self.wall.setContextMenuPolicy(Qt.CustomContextMenu);self.wall.customContextMenuRequested.connect(self.menu_at)
        self.wall.doubleClicked.connect(lambda item:self.detail(item.data(Qt.UserRole)))
        self.wall.selectionModel().selectionChanged.connect(self.update_actions);g.addWidget(self.wall,1)
        self.gallery_empty=label("","subtle");self.gallery_empty.setAlignment(Qt.AlignCenter);self.gallery_empty.setWordWrap(True)
        g.addWidget(self.gallery_empty,1);self.gallery_empty.hide()
        control=QWidget();control.setObjectName("selectionBox");control.setFixedHeight(48);g.addWidget(control)
        gl=QHBoxLayout(control);gl.setContentsMargins(12,4,8,4);self.gcount=label("","muted");gl.addWidget(self.gcount);gl.addStretch()
        self.pickhint=label("双击看大图  ·  拖动空白处可框选","muted");gl.addWidget(self.pickhint)
        self.edit_btn=action("补资料",lambda:self.edit(self.ids()),"tag")
        self.ai_btn=action("主题建议",self.theme_suggestions,"spark");self.discard_btn=action("撤销草稿",self.discard_drafts,tone="quiet")
        self.write_btn=action("写入元数据",self.write,"check","primary")
        for b in (self.edit_btn,self.ai_btn,self.discard_btn,self.write_btn):gl.addWidget(b)
        self.pages.addWidget(self.gallery)
        self.stats=Stats(self.lib);self.stats.drill.connect(lambda name,ids:self.open_gallery(title=name,ids=ids))
        self.pages.addWidget(self.stats)
        self.loupe=Loupe(self.host,self.pictures);self.loupe.edit_requested.connect(lambda pid:self.edit([pid]))
        self.sheet=TagSheet(self.host);self.sheet.apply_requested.connect(self.stage_sheet);self.sheet.revealed.connect(self.loupe.reserve_for_sheet)
        self.sheet.roll_requested.connect(self.roll_notes)
        self.toast=Toast(self.host)
        self.host.installEventFilter(self);self.overview.installEventFilter(self);self.wall.viewport().installEventFilter(self)
        self.back_key=QShortcut(QKeySequence("Alt+Left"),self);self.back_key.activated.connect(self.go_back)
        self.statusBar().setSizeGripEnabled(False);self.statusBar().hide()
        self.statusBar().messageChanged.connect(lambda txt:self.statusBar().setVisible(bool(txt)))
        self.reload()

    def reload(self):
        self.apply_library(read_library(self.lib,self.pictures.aspect));self.refresh_page();self.sync_overlays()

    def apply_library(self,data):
        for key,value in data.items():setattr(self,key,value)
        self._rev+=1
        self.local_info.setText(f'本地片库  ·  {len(self.rolls)} 卷 / {len(self.photos)} 张')
        self.layout_rail()
        for cat,w in self.filters.items():
            previous=w.currentData();w.blockSignals(True);w.clear();w.addItem("全部",None)
            vals={r[ROLL_FILTERS[cat]]:r["film_icon"] for r in self.rolls if r["id"] in self.by_roll}
            for v in sorted(vals,key=lambda v:(not v,v)):
                shown=compact_model(v) if cat=="型号" else v
                w.addItem(stock_icon(vals[v] if cat=="型号" else ""),shown or "未识别",v)
                w.setItemData(w.count()-1,v or "未识别",Qt.ToolTipRole)
            w.setToolTip("按照片所属卷的胶片资料筛选")
            if previous is not None and w.findData(previous)>=0:w.setCurrentIndex(w.findData(previous))
            w.blockSignals(False)

    def sync_overlays(self):
        if self.sheet.isVisible():
            if all(i in self.byid for i in self.sheet.targets):self.sheet.update_context(self.byid,self.rollmap)
            else:self.sheet.leave(immediate=True)
        if self.loupe.isVisible():
            current=self.loupe.seq[self.loupe.index]
            if current not in self.byid:self.loupe.leave(immediate=True)
            else:
                self.loupe.seq=[pid for pid in self.loupe.seq if pid in self.byid];self.loupe.index=self.loupe.seq.index(current)
                self.loupe.byid=self.byid;self.loupe.rolls=self.rollmap;self.loupe.load()

    def layout_rail(self):
        compact=self.width()<950;self._compact=compact
        self.rail.setFixedWidth(68 if compact else 176)
        self.brand_text.setVisible(not compact);self.local_info.setVisible(not compact)
        for w in self.captions:w.setVisible(not compact)
        for b,name in self.navs:
            suffix=""
            if b is self.dirty_btn:suffix="   "+str(self.counts["dirty"])
            if b is self.missing_btn:suffix="   "+str(self.counts["missing"])
            b.setText("" if compact else name+suffix);b.setToolTip(name+suffix)

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Resize:
            if obj is self.host:
                self.loupe.setGeometry(self.host.rect());self.sheet.setGeometry(self.host.rect());self.toast.place()
                if hasattr(self,"counts") and self._compact!=(self.width()<950):self.layout_rail()
            elif obj is self.overview:self.size_covers()
            elif obj is self.wall.viewport() and not self.grid_on and event.oldSize().width()!=event.size().width():
                QTimer.singleShot(0,self.size_frames)
        return super().eventFilter(obj,event)

    def select_appearance(self,item):
        mode=item.data()
        if mode==appearance.theme().mode:return
        self.pages.veil.clear()
        appearance.apply_theme(QApplication.instance(),mode)
        appearance.preferences().setValue("appearance",mode)

    def toggle_motion(self,enabled):
        QApplication.instance().setProperty("reduceMotion",enabled)
        appearance.preferences().setValue("reduceMotion",enabled)
        if enabled:self.pages.veil.clear()

    def toggle_filters(self):
        on=self.filter_btn.isChecked()
        if on:
            h=self.filter_box.height() if self.filter_box.isVisible() else 0
            self.filter_box.show();self.filter_anim.run(h,self.filter_box.sizeHint().height(),150,lambda:self.filter_box.setMaximumHeight(16777215))
        else:self.filter_anim.run(self.filter_box.height(),0,120,self.filter_box.hide)

    def update_chrome(self):
        cur=self.pages.currentWidget();drill=cur is self.gallery and self.drill_ids is not None
        self.back_btn.setVisible(cur is self.gallery);self.back_btn.setText("返回统计" if drill else "返回片库")
        self.breadcrumb.setText("统计工作台" if cur is self.stats else "拍摄统计  /  照片明细" if drill else
                                "片库  /  整理队列" if cur is self.gallery and self._quick else "片库  /  接触印样" if cur is self.gallery else "本地片库")
        active=self.stats_btn if cur is self.stats or drill else self.missing_btn if cur is self.gallery and self._quick=="missing" else self.dirty_btn if cur is self.gallery and self._quick=="dirty" else self.home_btn
        for b in (self.home_btn,self.stats_btn,self.missing_btn,self.dirty_btn):b.setChecked(b is active)
        active_filters=([self.stars.currentText()] if self.stars.currentIndex()>0 else [])+[w.currentText() for w in self.filters.values() if w.currentIndex()>0]
        active_filters.extend(cat+"："+val.replace("|"," › ") for cat,val in self.tag_filters.selection())
        self.filter_btn.setText("筛选" if not active_filters else f"筛选 · {len(active_filters)}");self.filter_btn.setToolTip(" / ".join(active_filters) or "筛选照片")

    def go_back(self):
        if self.sheet.isVisible():self.sheet.leave();return
        if self.loupe.isVisible():self.loupe.leave();return
        if self.pages.currentWidget() is self.gallery:
            if self.drill_ids is not None:self.show_stats()
            else:self.home()

    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape:
            if self.sheet.isVisible():self.sheet.leave();return
            if self.loupe.isVisible():self.loupe.leave();return
            if self.filter_btn.isChecked():self.filter_btn.click();return
            if self.pages.currentWidget() is self.gallery:self.go_back();return
        super().keyPressEvent(e)

    def quick(self,kind):
        self.clear_filters(False)
        self.open_gallery(title={"missing":"待补资料","dirty":"待写入"}[kind],quick=kind)

    def clear_filters(self,refresh=True):
        self.missing_field=None
        self.tag_filters.clear()
        for w in [self.stars,*self.filters.values(),self.status_filter]:
            w.blockSignals(True);w.setCurrentIndex(0);w.blockSignals(False)
        if refresh:self.refresh_page()

    def filtered(self,drafts,source=None):
        score=self.stars.currentData();out=[];ids=self.tag_filters.matched_ids()
        source=self.photos if source is None else source
        rules=[(ROLL_FILTERS[c],w.currentData()) for c,w in self.filters.items() if w.currentIndex()>0]
        if score=="all" and not rules and ids is None:return source
        for p in source:
            if ids is not None and p["id"] not in ids:continue
            r=display_rating(p) if drafts else p["rating"]
            if score=="high" and r<4 or isinstance(score,int) and r!=score:continue
            if any(self.rollmap[p["rid"]][field]!=v for field,v in rules):continue
            out.append(p)
        return out

    def refresh_page(self,*args):
        if not hasattr(self,"photos"):return
        self._view_rev+=1
        current=self.pages.currentWidget()
        written=current is self.stats or current is self.gallery and self.drill_ids is not None
        self.tag_filters.set_index(self.written_tags if written else self.all_tags)
        if current is self.stats:
            key=(self._rev,self.stars.currentData(),tuple(w.currentData() for w in self.filters.values()),self.tag_filters.selection())
            if key!=self._stats_key:
                self.stats.set_data(self.rolls,self.filtered(False));self._stats_key=key
        elif current is self.gallery:self.refresh_gallery()
        else:self.refresh_overview()
        self.update_chrome()

    def home(self):
        self.pages.reveal(self.overview,self.refresh_page,-1)

    def show_stats(self):
        returning=self.pages.currentWidget() is self.gallery and self.drill_ids is not None
        self.pages.reveal(self.stats,self.refresh_page,-1 if returning else 1)

    def refresh_overview(self):
        frames=self.filtered(True);by_roll=self.by_roll
        if frames is not self.photos:
            by_roll=defaultdict(list)
            for p in frames:by_roll[p["rid"]].append(p)
        offset=self.folders.verticalScrollBar().value();self.folders.clear();favorite_groups=[]
        for i,r in enumerate(self.rolls,1):
            ps=by_roll.get(r["id"],[])
            if not ps:continue
            count=len(ps);missing=sum(bool(p["missing"]) for p in ps);dirty=sum(pending(p) for p in ps)
            pid=r["cover_pid"] or max(ps,key=display_rating)["id"]
            fav=[p for p in ps if display_rating(p)==5];favorite_groups.append(fav[1:]+fav[:1])
            desc=f"{count} 张照片　·　待补资料 {missing}"
            if dirty:desc+=f"　·　待写入 {dirty}"
            item=QListWidgetItem(r["name"]);item.setData(Qt.UserRole,r["id"])
            ratio=self.byid[pid].get("preview_aspect") or self.pictures.aspect(pid)
            item.setData(META,dict(pid=pid,name=r["name"],number=f"{i:02d}",caption=desc,aspect=ratio,
                                   stock=r["film_model"] or r["film_kind"],film_icon=r["film_icon"]))
            item.setToolTip("\n".join(v for v in (r["name"],r["film_kind"],r["film_model"],desc,"右键可更换封面") if v));self.folders.addItem(item)
        self.ovmeta.setText(f"共 {self.folders.count()} 卷，{len(frames)} 张照片")
        self.empty_info.setVisible(not frames);self.empty_info.setText("点「添加胶卷」选择一个或多个文件夹，每个文件夹是一卷。" if not self.rolls else "没有符合当前筛选的照片。")
        favorites=[p for batch in zip_longest(*favorite_groups) for p in batch if p]
        if self.first_favorite:favorites.sort(key=lambda p:p["id"]!=self.first_favorite)
        self.faves.source.replace(favorites)
        self.fav_info.setText(f'{self.faves.count()} 张  ·  点击浏览');self.fav_section.setVisible(bool(self.faves.count()))
        self.size_covers();self.folders.verticalScrollBar().setValue(offset)

    def size_covers(self):
        if self.pages.currentWidget() is not self.overview:return
        # Size from the page, reserving the scrollbar gutter even when the bar is hidden.
        width=max(228,self.overview.contentsRect().width()-self.folders.verticalScrollBar().sizeHint().width()-3)
        cols=max(1,min(4,self.folders.count(),width//310))
        tile=min(550,width//cols);h=min(273,max(150,round(tile*.49)))+84
        if self.folders.tile!=QSize(tile,h):self.folders.set_tile(tile,h)
        rows=(self.folders.count()+cols-1)//cols
        self.folders.setMaximumHeight(max(1,h*rows+4));self.folders.setMinimumHeight(min(h,max(100,self.overview.height()//4)) if rows else 0)
        fw=max(122,min(183,width//6));fh=round(fw*.69);self.faves.setFixedHeight(fh+13)
        if self.faves.tile!=QSize(fw,fh):self.faves.set_tile(fw,fh)

    def activate_folder(self,item):
        if self.pages.currentWidget() is self.overview:self.open_gallery(item.data(Qt.UserRole))

    def open_gallery(self,rid=None,title=None,ids=None,quick=None):
        self.scope=rid;self.scope_title=title or (self.rollmap[rid]["name"] if rid else "全部照片")
        self.drill_ids=set(ids) if ids is not None else None;self._quick=quick;self.missing_field=None;self._reset_scroll=True
        self.status_filter.blockSignals(True);self.status_filter.setCurrentIndex(self.status_filter.findData(quick or "all"));self.status_filter.blockSignals(False)
        self.pages.reveal(self.gallery,self.refresh_page)

    def set_view(self,i):
        anchor=self.first_frame()
        self.grid_on=i==0
        for idx,b in enumerate(self.mode_buttons):b.setChecked(idx==i)
        self.wall.setViewMode(QListView.IconMode if self.grid_on else QListView.ListMode)
        self.wall.setMovement(QListView.Static);self.wall.setResizeMode(QListView.Adjust)
        self.wall.setDragEnabled(False);self.wall.setSelectionRectVisible(True)
        self.wall.setSelectionMode(QAbstractItemView.ExtendedSelection);self.wall.setSpacing(0)
        self.wall.grid_on=self.grid_on;self.size_frames()
        if anchor.isValid():self.wall.scrollTo(anchor,QAbstractItemView.PositionAtTop)

    def first_frame(self):
        index=self.wall.indexAt(QPoint(8,8));return index if index.isValid() else self.wall.index(0)

    def remember_zoom_anchor(self):self._zoom_anchor=self.first_frame()

    def size_frames(self,*args):
        if self.pages.currentWidget() is not self.gallery:return
        width=self.zoom.value()
        size=QSize(width+13,round(width*.7)+60) if self.grid_on else QSize(max(248,self.wall.viewport().width()-3),round(width*.32)+22)
        if self.wall.tile==size:return
        anchor=self._zoom_anchor or self.first_frame();self.wall.set_tile(size.width(),size.height())
        if anchor.isValid():self.wall.scrollTo(anchor,QAbstractItemView.PositionAtTop)

    def select_missing(self,field):
        self._reset_scroll=field!=self.missing_field;self.missing_field=field;self.refresh_gallery()

    def refresh_gallery(self,*args):
        if not hasattr(self,"wall") or not hasattr(self,"photos") or self.pages.currentWidget() is not self.gallery:return
        prior=set() if self._reset_scroll else set(self.ids());scroll=0 if self._reset_scroll else self.wall.verticalScrollBar().value()
        self._view_rev+=1;self._reset_scroll=False;self._zoom_anchor=None
        selection=self.wall.selectionModel();selection.blockSignals(True)
        st=self._quick or self.status_filter.currentData()
        frames=self.filtered(self.drill_ids is None,self.by_roll.get(self.scope,[]) if self.scope is not None else self.photos)
        if self.drill_ids is not None:frames=[p for p in frames if p["id"] in self.drill_ids]
        self.missing_bar.setVisible(st=="missing");self.status_filter.setVisible(self._quick is None)
        self.queue_hint.setVisible(self._quick=="missing")
        if st=="missing":
            counts=Counter(f for p in frames for f in p["missing"]);total=sum(bool(p["missing"]) for p in frames)
            for field,b in self.missing_buttons.items():
                count=counts[field] if field else total
                b.setText(f"{field or '全部'}  {count}");b.setChecked(field==self.missing_field)
                b.setAccessibleName(f"缺{field}：{count} 张" if field else f"全部待补资料：{count} 张")
        visible=frames
        if st=="missing":visible=[p for p in frames if p["missing"] and (not self.missing_field or self.missing_field in p["missing"])]
        elif st=="dirty":visible=[p for p in frames if pending(p)]
        elif st=="clean":visible=[p for p in frames if not p["missing"] and not pending(p)]
        elif st=="original_theme":visible=[p for p in frames if not labels(p,"主题")]
        self.wall.source.replace(visible);self.set_view(0 if self.grid_on else 1)
        if prior:
            chosen=QItemSelection()
            for row,p in enumerate(visible):
                if p["id"] in prior:idx=self.wall.index(row);chosen.select(idx,idx)
            selection.select(chosen,QItemSelectionModel.Select)
        empty=not self.wall.count();self.wall.setVisible(not empty);self.gallery_empty.setVisible(empty)
        if empty:
            if not self.photos:msg="还没有照片，添加第一卷胶片就能开始整理。"
            elif st=="missing" and frames:
                msg=f"当前范围没有缺「{self.missing_field}」的照片" if self.missing_field else "这批照片的五项资料都已补齐"
            elif st=="dirty" and frames:msg="没有待写入的草稿"
            else:msg="没有符合当前筛选的照片"
            self.gallery_empty.setText(msg)
        self.wall.doItemsLayout();self.wall.verticalScrollBar().setValue(scroll)
        selection.blockSignals(False);self.gtitle.setText(self.scope_title)
        self.gkicker.setText("PHOTO NOTES   /   整理队列" if self._quick else "CONTACT SHEET   /   底片索引")
        for b in (self.cover_btn,self.note_btn,self.refresh_btn):b.setVisible(bool(self.scope))
        self.update_actions()

    def ids(self):
        return [i.data(Qt.UserRole) for i in self.wall.selectedIndexes()]

    def update_actions(self):
        ids=self.ids();dirty=any(pending(self.byid[i]) for i in ids)
        self.gcount.setText(f"已选 {len(ids)} / {self.wall.count()} 张" if ids else f"{self.wall.count()} 张照片")
        self.pickhint.setVisible(not ids and self.wall.count()>0);self.edit_btn.setVisible(bool(ids));self.ai_btn.setVisible(len(ids)==1)
        self.discard_btn.setVisible(dirty);self.write_btn.setVisible(dirty)

    def menu_at(self,pos,view=None):
        view=view or self.wall;item=view.indexAt(pos)
        if not item.isValid():return
        pid=item.data(Qt.UserRole);m=QMenu(self);a=m.addAction("查看这张照片");b=m.addAction("补充这张照片的资料…")
        cover=m.addAction("设为本卷封面")
        first=m.addAction("设为五星选片首图") if display_rating(self.byid[pid])==5 else None
        chosen=m.exec(view.viewport().mapToGlobal(pos))
        if chosen==a:self.detail(pid,view)
        elif chosen==b:self.edit([pid])
        elif chosen==cover:self.change_cover(self.byid[pid]["rid"],pid)
        elif first and chosen==first:self.change_cover(None,pid)

    def change_cover(self,rid,pid):
        if rid is None:
            self.lib.set_first_favorite(pid);message="已恢复五星选片顺序" if pid is None else "已更换五星选片首图"
        else:
            self.lib.set_cover(rid,pid);message="已恢复自动封面" if pid is None else "已更换本卷封面"
        self.reload();self.toast.notify(message)

    def roll_menu(self,pos):
        item=self.folders.itemAt(pos)
        if not item:return
        rid=item.data(Qt.UserRole);menu=QMenu(self);pick=menu.addAction("更换封面…");auto=menu.addAction("恢复自动封面")
        auto.setEnabled(self.rollmap[rid]["cover_pid"] is not None)
        chosen=menu.exec(self.folders.viewport().mapToGlobal(pos))
        if chosen==pick:self.choose_cover(rid)
        elif chosen==auto:self.change_cover(rid,None)

    def choose_cover(self,rid):
        favorites=rid is None;current=self.first_favorite if favorites else self.rollmap[rid]["cover_pid"]
        d=QDialog(self);d.setWindowTitle("更换五星选片首图" if favorites else "更换胶卷封面");d.resize(730,540);box=QVBoxLayout(d)
        box.addWidget(label("五星选片" if favorites else self.rollmap[rid]["name"],"sectionTitle"))
        box.addWidget(label("选择排在最前的一张五星照片，其他选片保留" if favorites else "选择一张本卷照片，或恢复按星级自动选片","muted"))
        view=Tiles("frame",self.pictures);view.setViewMode(QListView.IconMode);view.setMovement(QListView.Static)
        view.setResizeMode(QListView.Adjust);view.set_tile(162,157);box.addWidget(view,1)
        candidates=[p for p in self.photos if display_rating(p)==5] if favorites else [p for p in self.photos if p["rid"]==rid]
        for p in candidates:
            item=QListWidgetItem(p["name"]);item.setData(Qt.UserRole,p["id"]);item.setData(META,frame_info(p));view.addItem(item)
            if p["id"]==current:view.setCurrentItem(item)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        restore=buttons.addButton("恢复自动",QDialogButtonBox.ResetRole);ok=buttons.button(QDialogButtonBox.Ok);ok.setText("设为首图" if favorites else "设为封面")
        buttons.button(QDialogButtonBox.Cancel).setText("取消");ok.setEnabled(bool(view.currentItem()))
        view.itemSelectionChanged.connect(lambda:ok.setEnabled(bool(view.selectedItems())));view.itemDoubleClicked.connect(lambda _:d.accept())
        restore.clicked.connect(lambda:d.done(2));buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);box.addWidget(buttons)
        result=d.exec()
        if result==2:self.change_cover(rid,None)
        elif result==QDialog.Accepted and view.currentItem():self.change_cover(rid,view.currentItem().data(Qt.UserRole))

    def detail(self,pid,view=None):
        if self.loupe.isVisible():return
        view=view or self.wall;seq=[p["id"] for p in view.source.frames]
        def anchor(photo_id,returning):
            # A saved draft can remove the frame from this queue or the favorites strip.
            pos=next((i for i,p in enumerate(view.source.frames) if p["id"]==photo_id),None)
            if pos is None:return QRectF()
            item=view.index(pos)
            if returning:
                if view is self.wall and len(self.ids())<=1:view.setCurrentIndex(item)
                view.scrollTo(item,QAbstractItemView.EnsureVisible)
            rect=view.visualRect(item).adjusted(5,5,-8,-8)
            if view is self.wall:
                if self.grid_on:rect=view.visualRect(item).adjusted(4,6,-4,-47)
                else:rect.setWidth(min(120,round(rect.height()*1.45)))
            origin=view.viewport().mapTo(self.host,rect.topLeft())
            return fit(QRectF(origin.x(),origin.y(),rect.width(),rect.height()),self.pictures.get(photo_id))
        self.loupe.show_photo(seq,pid,self.byid,self.rollmap,anchor)

    def edit(self,ids):
        completion=self.pages.currentWidget() is self.gallery and (self._quick or self.status_filter.currentData())=="missing"
        self.sheet.open_for(ids,self.byid,self.photos,self.rollmap,self.missing_field if completion else None,completion)

    def stage_sheet(self,changes):
        try:self.lib.stage_many(changes)
        except ValueError as e:QMessageBox.warning(self,"无法暂存",str(e));return
        self.reload();self.sheet.leave();self.toast.notify(f"{len(changes)} 张照片已暂存草稿")

    def discard_drafts(self):
        ids=self.ids()
        if QMessageBox.question(self,"撤销草稿",f"放弃所选照片的未写入修改？原片不变。")==QMessageBox.Yes:
            self.lib.discard(ids);self.reload()

    def write(self):
        ids=[i for i in self.ids() if pending(self.byid[i])]
        if not ids:return
        if QMessageBox.question(self,"写入 JPG 元数据",f"将修改 {len(ids)} 张原片的标签或星级。每张原片先备份至：\n{self.lib.root/'backups'}\n\n确认写入？",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        def work():
            ok=0;errors=[]
            for i in ids:
                try:ok+=int(self.lib.write_one(i))
                except Exception as e:errors.append(self.byid[i]["name"]+"："+str(e))
            return ok,errors
        def done(result):
            ok,errors=result;self.reload();self.statusBar().showMessage(f"{ok} 张已写入并回读确认，{len(errors)} 张保留草稿。")
            if errors:QMessageBox.warning(self,"部分照片仍待写入","\n".join(errors[:10]))
        self.run_job("正在备份、写入并回读元数据…",work,done)

    def theme_suggestions(self):
        ids=self.ids()
        if len(ids)!=1:return
        p=self.byid[ids[0]]
        def work():return suggest(p,self.photos,vectors(self.lib,self.photos))
        def done(options):
            if not options:QMessageBox.information(self,"主题建议","没有足够相似且已标主题的参考照片。");return
            d=QDialog(self);d.setWindowTitle("根据相似照片建议主题");lay=QVBoxLayout(d)
            lay.addWidget(QLabel("只从你已有的主题中推荐。勾选认可的项后暂存；不会自动写入原片。"))
            checks=[]
            for o in options:
                row=QHBoxLayout();lay.addLayout(row);im=QLabel()
                im.setPixmap(QPixmap(str(self.lib.thumb(o["example_id"]))).scaled(85,65,Qt.KeepAspectRatio,Qt.SmoothTransformation))
                row.addWidget(im);b=QCheckBox(o["tag"]+"　·　参考："+o["example"]);checks.append((b,o["tag"]));row.addWidget(b)
            dialog_buttons(d,lay,"将勾选主题暂存")
            if d.exec()==QDialog.Accepted:
                accepted=["主题|"+t for w,t in checks if w.isChecked()]
                if accepted:self.lib.stage(ids,accepted);self.reload()
        self.run_job("正在本机比对已标主题的照片…",work,done)

    def roll_notes(self,rid=None,field=""):
        r=self.rollmap[self.scope if rid is None else rid];d=QDialog(self);d.setWindowTitle("卷档案 · "+r["name"]);lay=QVBoxLayout(d)
        lay.addWidget(label(r["name"],"sectionTitle"))
        total=sum(p["rid"]==r["id"] for p in self.photos);lay.addWidget(label(f"本卷 {total} 张共用胶片资料；单张已标注的拍摄相机优先","muted"))
        f=QFormLayout();lay.addLayout(f)
        month=QLineEdit(r["month"]);month.setPlaceholderText("YYYY-MM，未知可留空");f.addRow("已确认的拍摄月份",month)
        if r["hint"]:button(f,f"采用目录建议 {r['hint']}",lambda:month.setText(r["hint"]))
        inferred=resolve(r["name"],aliases=marked_aliases(self.rolls))
        models=set(BY_NAME)|{v["film_model"] for v in self.rolls if v["film_model"]}
        stock=Choice();stock.setEditable(True);stock.setAccessibleName("整卷胶卷型号");stock.addItem("");stock.addItems(sorted(models));stock.setCurrentText(r["model_override"])
        stock.lineEdit().setPlaceholderText(inferred["film_model"] or "例如：5207 除碳");f.addRow("胶卷型号",stock)
        kind=combo([("跟随型号 / 目录","")]+[(k,k) for k in KINDS]);kind.setCurrentIndex(max(0,kind.findData(r["kind_override"])));f.addRow("胶片大类",kind)
        f.addRow("",label("文件夹："+(" · ".join(v for v in (inferred["film_kind"],inferred["film_model"]) if v) or "未识别"),"muted"))
        cameras={v for p in self.photos for v in labels(p,"相机",True)}|{v["shooting_camera"] for v in self.rolls if v["shooting_camera"]}
        camera=Choice();camera.setEditable(True);camera.setAccessibleName("整卷拍摄相机");camera.addItem("");camera.addItems(sorted(cameras));camera.setCurrentText(r["shooting_camera"])
        camera.lineEdit().setPlaceholderText("拍这卷底片用的相机，例如 Nikon F2");f.addRow("拍摄相机",camera)
        process=QLineEdit(r["process"]);f.addRow("冲洗工艺",process)
        method=combo([("未知",""),("扫描","扫描"),("相机翻拍","相机翻拍"),("其他","其他")]);method.setCurrentIndex(max(0,method.findData(r["method"])));f.addRow("数字化方式",method)
        device=QLineEdit(r["device"]);device.setPlaceholderText("目录线索："+(r["device_hint"] or "无"));f.addRow("数字化设备",device)
        lay.addWidget(label("保存到本地卷档案，不改写 JPG 元数据。","muted"));dialog_buttons(d,lay,"保存卷档案")
        if field in ("拍摄相机","胶片类型"):(camera if field=="拍摄相机" else stock).setFocus()
        if d.exec()==QDialog.Accepted:
            try:self.lib.roll_notes(r["id"],month.text().strip(),process.text(),method.currentData(),device.text(),stock.currentText(),kind.currentData(),camera.currentText())
            except ValueError as e:QMessageBox.warning(self,"无法保存",str(e));return
            self.reload();self.toast.notify(f"已保存本卷资料 · {total} 张")

    def choose_folder(self):
        picker=RollFolderPicker(self,self.import_directory)
        if picker.exec()==QDialog.Accepted:
            folders=picker.folders()
            if folders:
                self.import_directory=folders[0].parent
                self.scan_folders(folders)
        picker.deleteLater()

    def rescan(self):
        if self.scope:self.scan_folders([Path(self.rollmap[self.scope]["path"])])

    def scan_folders(self,folders):
        start_view=self._view_rev
        def snapshot():
            revision=self._rev
            return revision,read_library(self.lib,self.pictures.aspect)
        def work():
            results=[];errors=[]
            for i,folder in enumerate(folders,1):
                message=f"正在导入 {i}/{len(folders)}：{folder.name}"
                self.scan_progress.emit(message)
                try:results.append(self.lib.scan(folder,lambda n,total:self.scan_progress.emit(f"{message} · {n}/{total} 张")))
                except Exception as exc:errors.append(f"{folder}：{exc}")
            if results:self.scan_progress.emit("正在整理片库索引…")
            return results,errors,snapshot() if results else None
        def done(result):
            results,errors,index=result
            if results:
                revision,data=index
                if revision!=self._rev:  # An edit committed while this snapshot was being prepared.
                    self.run_job("正在同步最新的片库修改…",snapshot,lambda new:done((results,errors,new)),browsable=True)
                    return
                follow=(start_view==self._view_rev and self.pages.currentWidget() is not self.stats
                        and not (self.loupe.isVisible() or self.sheet.isVisible() or QApplication.activeModalWidget()))
                self.apply_library(data)
                if follow and len(folders)==1:self.open_gallery(results[0][0])
                elif follow:self.clear_filters(False);self.home()
                else:self.refresh_page()
                self.sync_overlays()
            n=sum(row[1] for row in results);changed=sum(row[2] for row in results)
            summary=f"已索引 {len(results)} 卷，共 {n} 张；本次新增或更新 {changed} 张"
            if errors:summary+=f"；{len(errors)} 个文件夹未导入"
            self.statusBar().showMessage(summary)
            if errors:
                box=QMessageBox(QMessageBox.Warning,"文件夹未导入",summary,QMessageBox.Ok,self)
                box.setTextFormat(Qt.PlainText);box.setInformativeText(errors[0])
                if len(errors)>1:box.setDetailedText("\n".join(errors))
                box.setAttribute(Qt.WA_DeleteOnClose);box.setWindowModality(Qt.NonModal);box.show()
        self.run_job("正在读取胶卷文件夹…",work,done,browsable=True)

    def run_job(self,title,fn,done,browsable=False):
        if self.job:self.toast.notify("请等当前任务完成后再试");return
        if browsable:
            for b in (self.add_btn,self.refresh_btn,self.write_btn,self.ai_btn):b.setEnabled(False)
        else:self.centralWidget().setEnabled(False)
        self.statusBar().showMessage(title)
        self.job=Job(fn,self);self.on_done=done;self.job.finished.connect(self.finish_job);self.job.start()

    def finish_job(self):
        j=self.job;self.job=None;self.centralWidget().setEnabled(True);self.statusBar().clearMessage()
        for b in (self.add_btn,self.refresh_btn,self.write_btn,self.ai_btn):b.setEnabled(True)
        if j.error:QMessageBox.warning(self,"操作未完成",j.error)
        else:self.on_done(j.result)
        j.deleteLater()

    def closeEvent(self,e):
        if self.job and self.job.isRunning():e.ignore();return
        super().closeEvent(e)
