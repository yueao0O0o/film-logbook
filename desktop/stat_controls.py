from PySide6.QtCore import QDate,QEvent,QRectF,Qt,Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QApplication,QButtonGroup,QCheckBox,QDialog,QDialogButtonBox,QGridLayout,QHBoxLayout,QLineEdit,
                               QListWidget,QListWidgetItem,QMenu,QPushButton,QStyle,QStyledItemDelegate,QStyleOptionViewItem,QVBoxLayout,QWidget,QWidgetAction)

from . import panels
from .appearance import theme
from .studio import Choice,action,icon,label,rounded,stock_icon
from .chart_scale import month_text


class MonthPicker(QPushButton):
    changed=Signal()

    def __init__(self,name):
        super().__init__();self.setAccessibleName(name);self.setToolTip("选择年份，再点选月份")
        popup=QMenu(self);self.setMenu(popup);body=QWidget()
        box=QVBoxLayout(body);box.setContentsMargins(9,8,9,8);box.setSpacing(4)
        nav=QHBoxLayout();box.addLayout(nav);self.year=Choice();self.year.setAccessibleName(name+"的年份")
        for y in range(1900,2100):self.year.addItem(f"{y} 年",y)
        self.previous=action("",lambda:self.year.setCurrentIndex(self.year.currentIndex()-1),"left","quiet")
        self.next=action("",lambda:self.year.setCurrentIndex(self.year.currentIndex()+1),"chevron","quiet")
        self.previous.setAccessibleName("上一年");self.next.setAccessibleName("下一年")
        nav.addWidget(self.previous);nav.addWidget(self.year,1);nav.addWidget(self.next)
        grid=QGridLayout();grid.setSpacing(3);box.addLayout(grid);self.months=[]
        for m in range(1,13):
            b=action(f"{m} 月",lambda month=m:self.choose(month),tone="segment");b.setCheckable(True)
            self.months.append(b);grid.addWidget(b,(m-1)//4,(m-1)%4)
        item=QWidgetAction(popup);item.setDefaultWidget(body);popup.addAction(item)
        self.year.currentIndexChanged.connect(self.mark_selected);popup.aboutToShow.connect(self.prepare)
        today=QDate.currentDate();self.number=None;self.set_month(today.year()*12+today.month()-1)

    def set_month(self,n):
        if self.number==n:return
        self.number=n;self.setText(month_text(n));self.changed.emit()

    def prepare(self):
        self.year.setCurrentIndex(self.year.findData(self.number//12));self.mark_selected()

    def mark_selected(self,*_):
        y=self.year.currentData()
        self.previous.setEnabled(y>1900);self.next.setEnabled(y<2099)
        for i,b in enumerate(self.months):b.setChecked(self.number==y*12+i)

    def choose(self,month):
        self.set_month(self.year.currentData()*12+month-1);self.menu().hide();self.setFocus()


class TimelineGrip(QWidget):
    preview=Signal(int)
    commit=Signal(int)
    automatic=Signal()

    def __init__(self,plot):
        super().__init__();self.plot=plot;self.start=None
        self.setFixedHeight(16);self.setCursor(Qt.SizeVerCursor);self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("调整拍摄时间线高度")
        self.setToolTip("上下拖动调整图高；双击恢复自动。也可用方向键调整，Home 恢复自动。")

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        c=theme();rounded(p,QRectF(self.width()/2-24,self.height()/2-2,48,4),2,c.accent if self.underMouse() or self.hasFocus() else c.edge);p.end()

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:self.start=(e.globalPosition().y(),self.plot.height());e.accept()

    def target(self,e):
        y,height=self.start
        return max(panels.TIMELINE_MIN_HEIGHT,min(panels.TIMELINE_MAX_HEIGHT,height+round(e.globalPosition().y()-y)))

    def mouseMoveEvent(self,e):
        if self.start is not None:self.preview.emit(self.target(e));e.accept()

    def mouseReleaseEvent(self,e):
        if self.start is not None and e.button()==Qt.LeftButton:
            _,initial=self.start;value=self.target(e);self.start=None;self.preview.emit(value)
            if value!=initial:self.commit.emit(value)
            e.accept()

    def mouseDoubleClickEvent(self,e):
        if e.button()==Qt.LeftButton:self.start=None;self.automatic.emit();e.accept()

    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Up,Qt.Key_Down):
            delta=20 if e.key()==Qt.Key_Down else -20
            self.commit.emit(max(panels.TIMELINE_MIN_HEIGHT,min(panels.TIMELINE_MAX_HEIGHT,self.plot.height()+delta)))
        elif e.key()==Qt.Key_Home:self.automatic.emit()
        else:super().keyPressEvent(e)


class PageBar(QWidget):
    turn=Signal(int)

    def __init__(self,name):
        super().__init__();row=QHBoxLayout(self);row.setContentsMargins(0,2,0,2);row.setSpacing(7)
        self.range_label=label("","muted");row.addWidget(self.range_label);row.addSpacing(7)
        self.previous=action("上一页",lambda:self.turn.emit(-1),"left","quiet");row.addWidget(self.previous)
        self.number=label("","muted");row.addWidget(self.number)
        self.next=action("下一页",lambda:self.turn.emit(1),"chevron","quiet");row.addWidget(self.next);row.addStretch()
        self.previous.setAccessibleName(name+"上一页");self.next.setAccessibleName(name+"下一页")

    def show_page(self,page,pages,total,size):
        self.setVisible(pages>1)
        if pages<=1:return
        first=page*size+1;last=min((page+1)*size,total)
        span=str(first) if first==last else f"{first}–{last}"
        self.range_label.setText(f"第 {span} 组，共 {total} 组")
        self.number.setText(f"{page+1} / {pages}")
        self.previous.setEnabled(page>0);self.next.setEnabled(page+1<pages)


def scope_text(roll_ids):
    return "全部胶卷" if roll_ids is None else f"已选 {len(roll_ids)} 卷"


class RollChecks(QStyledItemDelegate):
    def paint(self,p,opt,index):
        opts=QStyleOptionViewItem(opt);self.initStyleOption(opts,index)
        style=opts.widget.style() if opts.widget else QApplication.style()
        box=style.subElementRect(QStyle.SE_ItemViewItemCheckIndicator,opts,opts.widget)
        opts.features &= ~QStyleOptionViewItem.HasCheckIndicator
        opts.rect=opts.rect.adjusted(box.right()-opts.rect.left()+4,0,0,0)
        style.drawControl(QStyle.CE_ItemViewItem,opts,p,opts.widget)
        checked=opts.checkState==Qt.Checked;p.save()
        c=theme();rounded(p,QRectF(box),3,c.primary if checked else c.panel,c.primary if checked else c.edge)
        if checked:icon("check",c.on_primary,14).paint(p,box)
        p.restore()

    def editorEvent(self,event,model,opt,index):
        if event.type()==QEvent.MouseButtonRelease and event.button()==Qt.LeftButton:
            checked=Qt.CheckState(index.data(Qt.CheckStateRole))==Qt.Checked
            return model.setData(index,(Qt.Unchecked if checked else Qt.Checked).value,Qt.CheckStateRole)
        return super().editorEvent(event,model,opt,index)


class RollPicker(QDialog):
    """All follows future imports; an explicit selection contains stable roll IDs."""
    def __init__(self,parent,rolls,roll_ids):
        super().__init__(parent);self.setWindowTitle("参与统计的胶卷");self.resize(505,423)
        box=QVBoxLayout(self);box.setContentsMargins(20,17,20,16);box.setSpacing(8)
        box.addWidget(label("参与统计的胶卷","sectionTitle"))
        box.addWidget(label("按整卷选择范围，顶部的照片筛选在这个范围内生效。","muted"))
        self.search=QLineEdit();self.search.setPlaceholderText("搜索胶卷名称");self.search.setClearButtonEnabled(True);box.addWidget(self.search)
        row=QHBoxLayout();self.all=QCheckBox("全部胶卷（包括以后导入的卷）");row.addWidget(self.all);row.addStretch()
        self.none=action("清空选择",lambda:self.set_all(False),tone="quiet");row.addWidget(self.none);box.addLayout(row)
        self.list=QListWidget();self.list.setAccessibleName("按卷勾选");self.list.setAlternatingRowColors(True);box.addWidget(self.list,1)
        self.list.setItemDelegate(RollChecks(self.list));self.list.setSpacing(2)
        chosen=set(roll_ids or ())
        for r in rolls:
            item=QListWidgetItem(stock_icon(r.get("film_icon","")),r["name"]);item.setData(Qt.UserRole,r["id"])
            item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if roll_ids is None or r["id"] in chosen else Qt.Unchecked)
            item.setToolTip(r.get("path") or r["name"]);self.list.addItem(item)
        self.all.setChecked(roll_ids is None)
        self.all.clicked.connect(self.set_all)
        self.list.itemChanged.connect(self.individual);self.search.textChanged.connect(self.search_rolls)
        footer=QHBoxLayout();self.count=label("","muted");footer.addWidget(self.count);footer.addStretch()
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.button(QDialogButtonBox.Ok).setText("应用")
        buttons.button(QDialogButtonBox.Cancel).setText("取消");buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        footer.addWidget(buttons);box.addLayout(footer);self.update_count()

    def items(self):
        return (self.list.item(i) for i in range(self.list.count()))

    def selection(self):
        return None if self.all.isChecked() else sorted(i.data(Qt.UserRole) for i in self.items() if i.checkState()==Qt.Checked)

    def update_count(self):
        ids=self.selection();n=self.list.count()
        self.count.setText(f"全部 {n} 卷" if ids is None else f"已选 {len(ids)} / {n} 卷")

    def individual(self,*_):
        self.all.setChecked(False);self.update_count()

    def set_all(self,on):
        self.list.blockSignals(True)
        for i in self.items():i.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.list.blockSignals(False);self.all.setChecked(on);self.update_count()

    def search_rolls(self,text):
        text=text.strip().casefold()
        for i in self.items():i.setHidden(text not in i.text().casefold())


class ChartSwitch(QWidget):
    chosen=Signal(str)

    def __init__(self,keys=None,fixed_axes=False):
        super().__init__();self.buttons={};self.group=QButtonGroup(self)
        self.fixed_axes=fixed_axes
        box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(4)
        for key in keys or panels.CHARTS:
            b=action("",lambda k=key:self.chosen.emit(k),tone="segment");b.setCheckable(True);self.group.addButton(b)
            self.buttons[key]=b;box.addWidget(b)

    def show_spec(self,spec):
        for key,b in self.buttons.items():
            view=spec if self.fixed_axes else panels.chart_spec(spec,key)
            name={"bar":"柱状","line":"折线","pie":"饼图","rank":"横条"}[key]
            if view["dimension"]!=spec["dimension"]:name="按月折线"
            if view["metric"]!=spec["metric"]:name="张数饼图"
            tip=f'{panels.CHARTS[key]}：按{panels.DIMENSIONS[view["dimension"]]}看{panels.METRICS[view["metric"]]}'
            b.setText(name);b.setToolTip(tip);b.setAccessibleName(tip);b.setChecked(key==spec["chart"])


class UnitSwitch(QWidget):
    chosen=Signal(str)

    def __init__(self,value):
        super().__init__();self.setAccessibleName("数量单位");self.buttons={};self.group=QButtonGroup(self)
        box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(0)
        for key,text in (("n","张数"),("rolls","卷数")):
            b=action(text,lambda k=key:self.chosen.emit(k))
            b.setProperty("unit",key);b.setCheckable(True);b.setAccessibleName(panels.METRICS[key])
            b.setToolTip("按"+panels.METRICS[key]+"统计");self.group.addButton(b);box.addWidget(b);self.buttons[key]=b
            b.setChecked(key==value)
