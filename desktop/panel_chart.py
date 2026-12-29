from PySide6.QtCore import QAbstractTableModel,QModelIndex,QPointF,QRectF,Qt,Signal
from PySide6.QtGui import QColor,QFont,QPainter,QPainterPath,QPen
from PySide6.QtWidgets import (QAbstractItemView,QFrame,QHBoxLayout,QHeaderView,QScrollArea,
                               QTableView,QVBoxLayout,QWidget)
from . import panels as model
from .stat_controls import ChartSwitch,scope_text
from .stocks import compact_model
from .appearance import theme
from .studio import Choice,action,label,rounded,stock_icon,textline


class GroupChart(QWidget):
    drill=Signal(str,object)

    def __init__(self,interactive=True,category_axis=False):
        super().__init__();self.interactive=interactive;self.setMouseTracking(True);self.rows=[];self.shapes=[];self.hot=-1;self.spec=model.fresh()
        self.category_axis=category_axis

    def axis_label(self,row):
        return compact_model(row["label"]) if self.category_axis and self.spec["dimension"]=="model" else row["label"]

    def populate(self,spec,rows):
        self.spec=spec;self.rows=rows;self.hot=-1;self.shapes=[];self.setToolTip("")
        kind=spec["chart"]
        self.setMinimumHeight(max(104,24+34*len(rows)) if kind=="rank" else max(108,22+26*len(rows)) if kind=="pie" else 132)
        self.setMinimumWidth(max(280,60+80*len(rows)) if kind=="bar" else max(280,50+24*len(rows)) if kind=="line" else 280)
        if self.category_axis and kind in ("bar","line"):
            room=max((self.fontMetrics().horizontalAdvance(self.axis_label(r))+16 for r in rows),default=80)
            self.setMinimumWidth(max(280,60+len(rows)*min(155,max(80,room))))
        self.setAccessibleName(f'{model.DIMENSIONS[spec["dimension"]]} · {model.METRICS[spec["metric"]]} · {model.CHARTS[kind]}')
        self.update()

    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);self.shapes=[]
        try:
            if not self.rows:self.empty(p,"没有照片符合这些条件");return
            {"pie":self.pie,"line":self.line,"bar":self.columns,"rank":self.bars}[self.spec["chart"]](p)
        finally:p.end()

    def empty(self,p,msg):textline(p,self.rect(),msg,theme().muted,13,align=Qt.AlignCenter)

    def add_rect(self,r,i):
        path=QPainterPath();path.addRect(r);self.shapes.append((path,i))

    def axis(self,p,rows,left,right,top,bottom):
        key=self.spec["metric"];c=theme()
        mx=5 if key=="average" else 100 if key=="rate" else max([1]+[r["value"] or 0 for r in rows])
        ticks=range(6) if key=="average" else (0,25,50,75,100) if key=="rate" else sorted({0,mx//2,mx})
        for n in ticks:
            y=bottom-(bottom-top)*n/mx;p.setPen(QPen(QColor(c.line),1));p.drawLine(QPointF(left,y),QPointF(right,y))
            textline(p,QRectF(0,y-10,left-6,20),str(n)+("%" if key=="rate" else ""),c.muted,11,align=Qt.AlignRight|Qt.AlignVCenter)
        return mx

    def columns(self,p):
        key=self.spec["metric"];left,right,top,bottom=42,self.width()-15,26,self.height()-42;c=theme()
        mx=self.axis(p,self.rows,left,right,top,bottom);slot=(right-left)/len(self.rows);bw=min(92,slot*.55)
        for i,r in enumerate(self.rows):
            x=left+slot*(i+.5);v=r["value"];height=(v or 0)/mx*(bottom-top)
            if height:rounded(p,QRectF(x-bw/2,bottom-height,bw,height),4,c.series[i%len(c.series)],c.ink if self.hot==i else None)
            textline(p,QRectF(x-slot/2,bottom-height-23,slot,21),model.format_value(key,v),c.ink,12,QFont.DemiBold,Qt.AlignCenter)
            textline(p,QRectF(x-slot/2+3,bottom+4,slot-6,29),self.axis_label(r),c.muted,11,align=Qt.AlignCenter)
            self.add_rect(QRectF(x-slot/2+1,top-10,slot-2,bottom-top+41),i)

    def bars(self,p):
        key=self.spec["metric"];mx=5 if key=="average" else 100 if key=="rate" else max([1]+[r["value"] or 0 for r in self.rows])
        w=self.width();left=min(230,max(82,w*.26));span=max(10,w-left-75);c=theme()
        for i,r in enumerate(self.rows):
            y=12+i*34;area=QRectF(1,y-2,w-3,32)
            if self.hot==i:rounded(p,area,5,c.hover)
            textline(p,QRectF(8,y,left-15,28),r["label"],c.ink,12)
            track=QRectF(left,y+10,span,9);rounded(p,track,4,c.grid)
            if r["value"]:
                bar=QRectF(track);bar.setWidth(max(2,span*r["value"]/mx));rounded(p,bar,4,c.series[i%len(c.series)])
            textline(p,QRectF(left+span+9,y,63,28),model.format_value(key,r["value"]),c.ink,12,QFont.DemiBold)
            self.add_rect(area,i)

    def pie(self,p):
        total=sum(r["value"] or 0 for r in self.rows);c=theme()
        if not total:self.empty(p,"各组计数均为 0，没有可分配的占比");return
        area_w=min(320,self.width()*.4);side=min(area_w-24,self.height()-22,224)
        legend_w=min(435,self.width()-area_w-18)
        offset=max(0,(self.width()-area_w-legend_w-12)/2) if self.category_axis else 0
        body_h=max(side,min(self.height()-20,26*len(self.rows)))
        y0=max(10,(self.height()-body_h)/2)
        wheel=QRectF(offset+(area_w-side)/2,y0,side,side);angle=90.
        hole=wheel.adjusted(side*.21,side*.21,-side*.21,-side*.21)
        cut=QPainterPath();cut.addEllipse(hole)
        legend_y=y0+max(0,(side-26*len(self.rows))/2)
        for i,r in enumerate(self.rows):
            share=(r["value"] or 0)/total;color=c.series[i%len(c.series)];sweep=360*share
            if sweep:
                path=QPainterPath();path.moveTo(wheel.center());path.arcTo(wheel,angle,-sweep);path.closeSubpath()
                path=path.subtracted(cut)
                p.setBrush(QColor(color));p.setPen(QPen(QColor(c.ink if self.hot==i else c.panel),2));p.drawPath(path)
                self.shapes.append((path,i));angle-=sweep
            x=offset+area_w+9;y=legend_y+i*26;item=QRectF(x,y,legend_w,24)
            if self.hot==i:rounded(p,item,4,c.hover)
            rounded(p,QRectF(x+3,y+8,8,8),4,color);room=max(20,item.width()-113)
            textline(p,QRectF(x+16,y,room,24),r["label"],c.ink,12)
            textline(p,QRectF(x+17+room,y,91,24),f'{r["value"]}  ·  {share:.1%}',c.muted,11,align=Qt.AlignRight|Qt.AlignVCenter)
            self.add_rect(item,i)
        cx,cy=hole.center().x(),hole.center().y()
        textline(p,QRectF(cx-hole.width()/2,cy-22,hole.width(),31),str(total),c.ink,25,QFont.DemiBold,Qt.AlignCenter)
        caption={"n":"分组张数合计","rolls":"分组卷数合计"}.get(self.spec["metric"],"分组计数合计")
        textline(p,QRectF(cx-hole.width()/2,cy+9,hole.width(),18),caption,c.muted,10,align=Qt.AlignCenter)

    def line(self,p):
        key=self.spec["metric"];dim=self.spec["dimension"];c=theme()
        entries=[(i,r) for i,r in enumerate(self.rows) if self.category_axis or r["key"]]
        if not any(r["value"] is not None for _,r in entries):self.empty(p,"没有可定位的数值，详细分组见下表");return
        def coord(i,r):
            if self.category_axis:return i
            v=r["key"]
            if dim=="rating":return int(v)
            y,m=map(int,v.split("-"));return y*12+m-1
        lo=coord(*entries[0]);hi=coord(*entries[-1])
        top=25;bottom=self.height()-37;left=43;right=self.width()-(16 if self.category_axis else 36)
        slot=(right-left)/len(entries)
        mx=self.axis(p,[r for _,r in entries],left,right,top,bottom)
        last=None;last_coord=None;last_label=-100
        for i,r in entries:
            n=coord(i,r);x=left+slot*(i+.5) if self.category_axis else (left+right)/2 if hi==lo else left+(right-left)*(n-lo)/(hi-lo)
            if self.category_axis or x-last_label>65:
                width=slot-4 if self.category_axis else 76
                textline(p,QRectF(x-width/2,bottom+4,width,24),self.axis_label(r),c.muted,11,align=Qt.AlignCenter);last_label=x
            if r["value"] is None:last=None;continue
            pt=QPointF(x,bottom-(bottom-top)*r["value"]/mx)
            if last is not None:
                p.setPen(QPen(QColor(c.accent),2,Qt.DashLine if n-last_coord>1 else Qt.SolidLine));p.drawLine(last,pt)
            p.setPen(QPen(QColor(c.accent),2));p.setBrush(QColor(c.accent if i==self.hot else c.panel));p.drawEllipse(pt,5,5)
            if len(entries)<=10:textline(p,QRectF(x-32,pt.y()-20,64,18),model.format_value(key,r["value"]),c.ink,11,QFont.Medium,Qt.AlignCenter)
            path=QPainterPath();path.addEllipse(pt,12,12);self.shapes.append((path,i));last=pt;last_coord=n

    def which(self,point):return next((i for path,i in reversed(self.shapes) if path.contains(point)),-1)

    def mouseMoveEvent(self,e):
        i=self.which(e.position())
        if i!=self.hot:
            self.hot=i;self.setCursor(Qt.PointingHandCursor if self.interactive and i>=0 else Qt.ArrowCursor);self.update()
            self.setToolTip((self.rows[i]["label"]+"  ·  "+model.format_value(self.spec["metric"],self.rows[i]["value"])+("  ·  点击看片" if self.interactive else "")) if i>=0 else "")

    def leaveEvent(self,e):self.hot=-1;self.update();super().leaveEvent(e)
    def mouseReleaseEvent(self,e):
        i=self.which(e.position())
        if self.interactive and e.button()==Qt.LeftButton and i>=0:self.drill.emit(self.rows[i]["label"]+" · "+model.METRICS[self.spec["metric"]],self.rows[i]["plot_ids"])


def chart_scroll(chart):
    scroll=QScrollArea();scroll.setFrameShape(QFrame.NoFrame);scroll.setWidgetResizable(True)
    scroll.setObjectName("panelScroll");scroll.setWidget(chart)
    return scroll


class DetailData(QAbstractTableModel):
    names={"label":"分组","n":"张数","rolls":"卷数","rated":"已评","average":"均分","five":"五星","rate":"出片率",
           "month":"拍摄月份",0:"未评",**{i:f"{i} 星" for i in range(1,6)}}
    layouts={"quantity":("label","n","rolls"),"score":("label","average","rated",0,1,2,3,4,5,"rate"),
             "panel":("label","n","rolls","rated","average","five","rate")}

    def __init__(self,kind,parent):
        super().__init__(parent);self.kind=kind;self.rows=[];self.months=None;self.keys=self.layouts[kind]

    def replace(self,rows,months):
        self.beginResetModel();self.rows=rows;self.months=months
        self.keys=self.layouts[self.kind]+(("month",) if months is not None else ());self.endResetModel()

    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.keys)

    def headerData(self,section,orientation,role):
        if orientation==Qt.Horizontal and role==Qt.DisplayRole:return self.names[self.keys[section]]
        return super().headerData(section,orientation,role)

    def data(self,index,role=Qt.DisplayRole):
        if not index.isValid():return None
        row=self.rows[index.row()];key=self.keys[index.column()]
        if role==Qt.DecorationRole and key=="label":return stock_icon(row["icon"])
        if role==Qt.ToolTipRole and key=="label":return row["label"]
        if role!=Qt.DisplayRole:return None
        if key=="label":return row["label"]
        if key=="month":return self.months[int(row["key"])] or "未确认"
        if isinstance(key,int):return str(len(row["scores"][key]))
        return model.format_value(key,row["m"][key])

    def photos_at(self,index):
        row=self.rows[index.row()];key=self.keys[index.column()]
        if self.kind=="score":
            if isinstance(key,int):return row["label"]+" · "+self.names[key],row["scores"][key]
            if key in ("rated","average") or key=="rate" and row["m"]["denom"]!=row["m"]["n"]:
                return row["label"]+" · "+self.names[key],[pid for bucket in row["scores"][1:] for pid in bucket]
        return row["label"],row["ids"]


class GroupDetails(QTableView):
    drill=Signal(str,object)

    def __init__(self,kind="panel"):
        super().__init__();self.source=DetailData(kind,self);self.setModel(self.source)
        self.setShowGrid(False);self.setAlternatingRowColors(True);self.verticalHeader().hide();self.verticalHeader().setDefaultSectionSize(29)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers);self.setSelectionBehavior(QAbstractItemView.SelectRows)
        header=self.horizontalHeader();header.setDefaultAlignment(Qt.AlignLeft|Qt.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.Fixed);header.setSectionResizeMode(0,QHeaderView.Stretch)
        if kind!="panel":self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.activated.connect(lambda ix:self.drill.emit(*self.source.photos_at(ix)))

    def populate(self,rows,months=None):
        self.source.replace(rows,months);header=self.horizontalHeader();other=0
        for i,key in enumerate(self.source.keys[1:],1):
            w=124 if key=="month" else 86 if key=="rate" else 68
            self.setColumnWidth(i,w);other+=w
        if self.source.kind!="panel":
            names=max((self.fontMetrics().horizontalAdvance(r["label"])+44 for r in rows),default=0)
            self.content_width=max(176,min(350,names))+other+self.verticalScrollBar().sizeHint().width()+4
            self.setFixedHeight(header.sizeHint().height()+self.verticalHeader().defaultSectionSize()*max(1,min(len(rows),6))+2*self.frameWidth())

    def wheelEvent(self,event):
        delta=event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta()
        if self.source.kind!="panel" and (abs(delta.x())>abs(delta.y()) or event.modifiers()&Qt.ShiftModifier):
            event.ignore();return
        super().wheelEvent(event)


class PanelView(QWidget):
    drill=Signal(str,object)
    select_rolls=Signal()
    select_metric=Signal(str)

    def __init__(self):
        super().__init__();self.rows=[];box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(8)
        scope=QHBoxLayout();self.roll_btn=action("",self.select_rolls.emit,"film");scope.addWidget(self.roll_btn)
        self.summary=label("","subtle");self.summary.setWordWrap(True);scope.addWidget(self.summary,1);box.addLayout(scope)
        frame=QWidget();frame.setObjectName("chartBox");chart_box=QVBoxLayout(frame);chart_box.setContentsMargins(13,10,13,9)
        head=QHBoxLayout();self.title_label=label("","sectionTitle");head.addWidget(self.title_label);head.addStretch()
        self.measure=Choice();self.measure.setAccessibleName("面板指标")
        for key,name in model.METRICS.items():self.measure.addItem(name,key)
        self.measure.currentIndexChanged.connect(lambda _:self.select_metric.emit(self.measure.currentData()))
        head.addWidget(self.measure);self.switch=ChartSwitch();head.addWidget(self.switch);chart_box.addLayout(head)
        self.conditions=label("","muted");self.conditions.setWordWrap(True);chart_box.addWidget(self.conditions)
        self.chart=GroupChart();self.chart.drill.connect(self.drill.emit)
        chart_box.addWidget(chart_scroll(self.chart),1);box.addWidget(frame,4)
        self.detail=GroupDetails();self.detail.drill.connect(self.drill.emit)
        box.addWidget(self.detail,3);self.note=label("","muted");self.note.setWordWrap(True);box.addWidget(self.note)

    def populate(self,panel,rolls,photos,options):
        base=panel["spec"];spec=model.chart_spec(base);key=spec["metric"];dim=spec["dimension"]
        self.measure.blockSignals(True);self.measure.setCurrentIndex(self.measure.findData(key));self.measure.blockSignals(False)
        self.roll_btn.setText("参与胶卷："+scope_text(base.get("roll_ids")));self.switch.show_spec(base)
        totals,self.rows=model.compute(spec,rolls,photos,*options);self.totals=totals
        self.title_label.setText(f'按{model.DIMENSIONS[dim]}看{model.METRICS[key]}')
        conditions="条件："+model.describe(spec,rolls)
        self.conditions.setText(conditions if len(conditions)<=92 else conditions[:90]+"…");self.conditions.setToolTip(conditions)
        stocks=f' · {sum(bool(r["key"]) for r in self.rows)} 种型号' if dim=="model" else ""
        self.summary.setText(f'匹配 {totals["rolls"]} 卷{stocks} · {totals["n"]} 张照片　 /　均分 {model.format_value("average",totals["average"])}　 /　五星 {totals["five"]} 张')
        self.chart.populate(spec,self.rows);self.detail.populate(self.rows)
        notes=[{"five":"点击图表只看该组五星照片","average":"点击图表只看参与均分的照片","rate":"点击图表查看出片率分母中的照片"}.get(key,"点击图表查看该组照片"),
               "双击明细查看整组"]
        if dim in model.TAG:notes.append("多标签照片可进入多个组")
        if spec["chart"]=="pie":notes.append("百分比以各组计数之和为分母")
        if dim=="month":notes.append("月份包含目录推测" if options[2] else "仅使用已确认月份")
        if spec["chart"]=="line":notes.append("虚线跨过没有记录的间隔")
        if key=="rate":notes.append(f'出片 ≥ {options[0]} 星，分母为'+("全部照片" if options[1] else "已评分照片"))
        self.note.setText(" · ".join(notes))
