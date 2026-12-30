"""The applied scope stays in the toolbar; edits to a month interval stay in its dialog."""
from PySide6.QtCore import QDate,Qt
from PySide6.QtWidgets import (QBoxLayout,QDialog,QDialogButtonBox,QFrame,QGridLayout,QHBoxLayout,
                               QPushButton,QSizePolicy,QVBoxLayout,QWidget)

from .chart_scale import month_text
from .studio import Choice,MenuChoiceButton,action,label


def mark(widget,key,value):
    if widget.property(key)==value:return
    widget.setProperty(key,value);widget.style().unpolish(widget);widget.style().polish(widget);widget.update()


def period_text(span):
    if span is None:return "全部月份"
    a,b=span
    return month_text(a) if a==b else f"{month_text(a)} 至 {month_text(b)}"


class StatsScopeBar(QFrame):
    def __init__(self):
        super().__init__();self.setObjectName("statsScope");self.setAccessibleName("拍摄统计全局筛选")
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);self.compact=None
        self.body=QVBoxLayout(self);self.body.setContentsMargins(12,8,12,8);self.body.setSpacing(7)
        self.grid=QGridLayout();self.grid.setHorizontalSpacing(14);self.grid.setVerticalSpacing(6);self.body.addLayout(self.grid)
        self.identity=QWidget();self.info=QBoxLayout(QBoxLayout.TopToBottom,self.identity)
        self.info.setContentsMargins(0,0,0,0);self.info.setSpacing(1)
        self.title=label("统计范围","scopeTitle");self.info.addWidget(self.title)
        self.count=label("","scopeCount");self.info.addWidget(self.count)
        self.controls=QWidget();self.fields=QHBoxLayout(self.controls);self.fields.setContentsMargins(0,0,0,0);self.fields.setSpacing(7)
        self.roll_btn=action("全部胶卷",glyph="film",button_class=MenuChoiceButton)
        self.month_btn=action("全部月份",glyph="calendar",button_class=MenuChoiceButton)
        for b,name in ((self.roll_btn,"选择全局胶卷范围"),(self.month_btn,"选择全局拍摄月份")):
            b.setProperty("scopePick",True);b.setAccessibleName(name);b.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);self.fields.addWidget(b)
        self.photo_host=QWidget();self.photo_host.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed)
        self.photo_slot=QHBoxLayout(self.photo_host);self.photo_slot.setContentsMargins(0,0,0,0)
        self.fields.addStretch()
        self.reset=action("重置筛选",glyph="reset",tone="quiet");self.reset.setAccessibleName("重置全局筛选")
        self.reset.setToolTip("恢复全部胶卷、全部月份，并清除照片条件；保留面板自身的条件")
        self.grid.setColumnStretch(1,1);self.arrange()

    def arrange(self):
        self.photo_host.setVisible(self.photo_slot.count()>0)
        required=(max(self.title.sizeHint().width(),self.count.sizeHint().width())+self.roll_btn.sizeHint().width()
                  +self.month_btn.sizeHint().width()+self.photo_slot.sizeHint().width()+self.reset.sizeHint().width()+78)
        compact=self.width()<required
        if compact==self.compact:return
        self.compact=compact
        for w in (self.identity,self.controls,self.photo_host,self.reset):self.grid.removeWidget(w)
        self.info.setDirection(QBoxLayout.LeftToRight if compact else QBoxLayout.TopToBottom)
        self.info.setSpacing(8 if compact else 1)
        self.grid.addWidget(self.identity,0,0,1,2 if compact else 1,Qt.AlignLeft)
        if compact:
            self.grid.addWidget(self.photo_host,0,2);self.grid.addWidget(self.controls,1,0,1,4)
        else:
            self.fields.insertWidget(2,self.photo_host);self.grid.addWidget(self.controls,0,1,1,2)
        self.grid.addWidget(self.reset,0,3,Qt.AlignRight)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.arrange()

    def show_scope(self,ids,rolls,span,n_rolls,n_photos,photo_conditions):
        selected=set(ids or ())
        names=[r["name"] for r in rolls if r["id"] in selected]
        if ids is None:text="全部胶卷"
        elif not ids:text="未选胶卷"
        elif len(names)==1 and len(ids)==1:
            fm=self.roll_btn.fontMetrics();text=fm.elidedText(names[0],Qt.ElideRight,fm.horizontalAdvance("卷")*12)
        else:text=f"已选 {len(ids)} 卷"
        self.roll_btn.setText(text)
        tip="、".join(names[:6])+(" 等 "+str(len(names))+" 卷" if len(names)>6 else "")
        self.roll_btn.setToolTip("胶卷范围："+(tip or ("全部胶卷，包含以后导入的卷" if ids is None else "尚未选择胶卷")))
        self.month_btn.setText(period_text(span))
        self.month_btn.setToolTip("拍摄月份："+(period_text(span) if span else "全部月份，包含月份未知的胶卷"))
        mark(self.roll_btn,"scopeActive",ids is not None);mark(self.month_btn,"scopeActive",span is not None)
        self.count.setText(f"命中 {n_rolls} 卷 · {n_photos} 张")
        self.count.setToolTip("全局筛选命中数，含符合条件的空卷；自建面板可以进一步缩小范围")
        self.reset.setEnabled(ids is not None or span is not None or bool(photo_conditions));self.arrange()


class MonthRangeDialog(QDialog):
    def __init__(self,parent,span,latest):
        super().__init__(parent);self.setWindowTitle("拍摄月份");self.resize(406,330)
        self.start,self.end=span or (None,None);self.endpoint=0;self.span=span
        box=QVBoxLayout(self);box.setContentsMargins(18,15,18,14);box.setSpacing(9)
        box.addWidget(label("拍摄月份","sectionTitle"))
        quick=QHBoxLayout();self.presets={}
        for key,title,period in (("all","全部月份",None),("latest","最新拍摄月",(latest,latest)),
                                 ("three","近 3 个月",(max(1900*12,latest-2),latest) if latest is not None else None)):
            b=action(title,lambda value=period:self.finish(value),tone="segment");self.presets[key]=b
            b.setEnabled(key=="all" or latest is not None);quick.addWidget(b)
            if key=="all":b.setToolTip("恢复全部月份，包含月份未知的胶卷；保留选卷和照片条件")
            elif latest is not None:b.setToolTip("立即应用："+period_text(period))
        quick.addStretch();box.addLayout(quick)
        note="快捷范围截至 "+month_text(latest)+"（所选胶卷和照片条件中的最新月份）" if latest is not None else "当前范围没有已知月份，仍可手选起止月份"
        hint=label(note,"muted");hint.setWordWrap(True);box.addWidget(hint)
        interval=QHBoxLayout();self.edges=[]
        for i,name in enumerate(("起始","结束")):
            if i:interval.addWidget(label("至","muted"))
            b=action("",lambda side=i:self.focus_edge(side),tone="segment")
            b.setCheckable(True);b.setAccessibleName("编辑"+name+"月份");interval.addWidget(b,1);self.edges.append(b)
        box.addLayout(interval)
        nav=QHBoxLayout();self.year=Choice();self.year.setAccessibleName("选择年份")
        for y in range(1900,2100):self.year.addItem(f"{y} 年",y)
        self.previous=action("",lambda:self.year.setCurrentIndex(self.year.currentIndex()-1),"left","quiet")
        self.next=action("",lambda:self.year.setCurrentIndex(self.year.currentIndex()+1),"chevron","quiet")
        self.previous.setAccessibleName("上一年");self.next.setAccessibleName("下一年")
        nav.addWidget(self.previous);nav.addWidget(self.year,1);nav.addWidget(self.next);box.addLayout(nav)
        grid=QGridLayout();grid.setSpacing(4);box.addLayout(grid);self.months=[]
        for m in range(12):
            b=action(f"{m+1} 月",lambda month=m:self.pick(month));b.setProperty("monthCell",True);grid.addWidget(b,m//4,m%4)
            self.months.append(b)
        self.message=label("","muted");box.addWidget(self.message)
        self.buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);self.apply_btn=self.buttons.button(QDialogButtonBox.Ok)
        self.apply_btn.setText("应用范围");mark(self.apply_btn,"tone","primary");self.buttons.button(QDialogButtonBox.Cancel).setText("取消")
        self.buttons.accepted.connect(lambda:self.finish((self.start,self.end)));self.buttons.rejected.connect(self.reject);box.addWidget(self.buttons)
        for b in self.findChildren(QPushButton):b.setAutoDefault(False)
        self.apply_btn.setDefault(True)
        year=self.start//12 if self.start is not None else latest//12 if latest is not None else QDate.currentDate().year()
        self.year.setCurrentIndex(self.year.findData(year));self.year.currentIndexChanged.connect(self.redraw);self.redraw()

    def focus_edge(self,side):
        self.endpoint=side;n=(self.start,self.end)[side]
        if n is not None:self.year.setCurrentIndex(self.year.findData(n//12))
        self.redraw()

    def pick(self,month):
        n=self.year.currentData()*12+month
        if self.endpoint==0 or self.start is None:
            self.start=n
            if self.end is None or self.end<n:self.end=n
            self.endpoint=1
        else:self.end=n
        self.redraw()

    def redraw(self,*_):
        year=self.year.currentData();self.previous.setEnabled(year>1900);self.next.setEnabled(year<2099)
        for i,(n,name) in enumerate(((self.start,"起始"),(self.end,"结束"))):
            self.edges[i].setText(name+" · "+(month_text(n) if n is not None else "选择月份"));self.edges[i].setChecked(i==self.endpoint)
        self.edges[1].setEnabled(self.start is not None)
        valid=self.start is not None and self.end is not None and self.start<=self.end
        for i,b in enumerate(self.months):
            n=year*12+i;role="edge" if n in (self.start,self.end) else "between" if valid and self.start<n<self.end else ""
            mark(b,"band",role);b.setAccessibleName(month_text(n))
        self.apply_btn.setEnabled(valid)
        self.message.setText("结束月份不能早于起始月份" if self.start is not None and not valid else
                             "请选择起始月份" if self.endpoint==0 else
                             "可直接应用这个月，也可继续选结束月" if self.start==self.end else "选择结束月，或应用当前范围")

    def finish(self,span):
        self.span=span;self.accept()
