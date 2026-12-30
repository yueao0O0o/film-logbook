from collections import defaultdict
from math import ceil
from PySide6.QtCore import QAbstractTableModel,QModelIndex,QPointF,QRectF,Qt,Signal
from PySide6.QtGui import QColor,QFont,QFontMetrics,QPainter,QPainterPath,QPen
from PySide6.QtWidgets import (QAbstractItemView,QFrame,QHBoxLayout,QHeaderView,QScrollArea,
                               QTableView,QVBoxLayout,QWidget)
from . import panels as model
from .stat_controls import ChartSwitch
from .stocks import compact_model
from .appearance import theme
from .studio import Choice,action,font,icon,label,rounded,stock_icon,textline
from .chart_scale import axis_range,month_num,month_text,period_name,period_step


class PieLayout:
    """Fit ranked legend columns beside the ring, then continue across the full width."""
    def __init__(self,width,height,count,col_width,row,max_columns=None):
        self.height=self.minimum_height=104
        if not count:return
        pad=min(12,width/4);space=max(1,width-2*pad);gap=row;self.gutter=row*.8
        def columns(room):return min(max_columns or count,count,max(0,int((room+self.gutter)//(col_width+self.gutter))))
        beside=columns(space-gap-max(row*5,space*.27))
        max_side=space
        if beside:
            rows=ceil(count/beside)
            max_side=space-gap-beside*col_width-(beside-1)*self.gutter
            floor=space*.22*min(1,(rows+3)/9)
            side=min(max_side,max(row*5,floor,min(space*.36,rows*row)))
            if rows*row>side+2*row:rows=max(1,int(side//row))
            self.top_count=min(count,beside*rows)
        else:
            rows=self.top_count=0;side=min(space,max(row*5,space*.57))
        rest=count-self.top_count
        lower_rows=ceil(rest/max(1,columns(space))) if rest else 0
        lower_h=(row*.6+lower_rows*row) if rest else 0
        top_h=max(side,rows*row);self.height=ceil(2*pad+top_h+lower_h)
        # In a custom panel, use its actual height and scroll only if readable rows cannot fit.
        self.minimum_height=ceil(2*pad+max(min(side,row*5),rows*row)+lower_h)
        if height:
            available=max(self.minimum_height,height)-2*pad-lower_h
            side=min(side if rest and beside else max_side,available)
        top_h=max(side,rows*row);y=pad+max(0,(height-2*pad-top_h-lower_h)/2)
        self.wheel=QRectF(pad if beside else (width-side)/2,y+(top_h-side)/2,side,side)
        def block(x,y,w,n,rows,step):
            cols=ceil(n/rows)
            return x,y,(w-(cols-1)*self.gutter)/cols,rows,step
        if self.top_count:
            x=self.wheel.right()+gap;step=min(row*1.25,top_h/rows)
            self.top=block(x,y+(top_h-rows*step)/2,width-pad-x,self.top_count,rows,step)
        if rest:self.lower=block(pad,y+top_h+row*.6,space,rest,lower_rows,row)

    def legend_rect(self,i):
        if i<self.top_count:x,y,w,rows,step=self.top
        else:x,y,w,rows,step=self.lower;i-=self.top_count
        col,line=divmod(i,rows)
        return QRectF(x+col*(w+self.gutter),y+line*step,w,step-2)


class GroupChart(QWidget):
    drill=Signal(str,object)

    def __init__(self,interactive=True,category_axis=False):
        super().__init__();self.interactive=interactive;self.setMouseTracking(True);self.rows=[];self.shapes=[];self.hot=-1;self.spec=model.fresh()
        self.category_axis=category_axis;self.draw_rows=[];self.empty_text="没有照片符合这些条件";self._pie_font=None

    def axis_label(self,row):
        return compact_model(row["label"]) if self.category_axis and self.spec["dimension"]=="model" else row["label"]

    def populate(self,spec,rows,all_hidden=False):
        self.spec=spec;self.rows=rows;self.hot=-1;self.shapes=[];self.setToolTip("")
        self.empty_text="所有分组均已隐藏，勾选下表中的分组可重新显示" if all_hidden else "没有照片符合这些条件"
        kind=spec["chart"];self._pie_font=None
        flexible=kind=="pie" and not self.category_axis
        policy=self.sizePolicy()
        if policy.hasHeightForWidth()!=flexible:policy.setHeightForWidth(flexible);self.setSizePolicy(policy)
        self.setMinimumHeight(0 if flexible else self.preferred_height());self.updateGeometry()
        self.fit_periods()
        self.setAccessibleName(spec.get("title") or f'{model.DIMENSIONS[spec["dimension"]]} · {model.CHART_METRICS[spec["metric"]]} · {model.CHARTS[kind]}')
        self.update()

    def preferred_height(self,width=None):
        kind=self.spec["chart"];n=len(self.rows)
        if kind=="rank":return max(104,24+34*n)
        if kind=="pie":return self.pie_layout(self.width() if width is None else width).height
        if self.spec["dimension"]=="month":
            dates=[month_num(r["key"]) for r in self.rows if r["key"]]
            if dates:n=max(dates)-min(dates)+1
        return min(295,186+4*min(n,28))

    def heightForWidth(self,width):
        if self.spec["chart"]=="pie":return self.pie_layout(width).minimum_height
        return super().heightForWidth(width)

    def fit_periods(self):
        self.draw_rows=self.rows
        if self.spec["dimension"]!="month" or self.spec["chart"] not in ("bar","line"):return
        dated=[(month_num(r["key"]),r) for r in self.rows if r["key"]]
        step=period_step([n for n,r in dated],self.width()-76,max(87,self.fontMetrics().horizontalAdvance("2024 下半年")+12))
        if step==1:return
        bins=defaultdict(list)
        for n,r in dated:bins[(n//step)*step].append(r)
        key=self.spec["metric"];self.draw_rows=[]
        for start,group in sorted(bins.items()):
            total=lambda k:sum(r["m"][k] for r in group)
            if key=="average":v=sum((r["m"]["average"] or 0)*r["m"]["rated"] for r in group)/total("rated") if total("rated") else None
            elif key=="rate":v=100*total("good")/total("denom") if total("denom") else None
            else:v=total(key)
            ids=[pid for r in group for pid in r["plot_ids"]]
            self.draw_rows.append(dict(key=month_text(start),end_month=start+step-1,label=period_name(start,start+step-1,step),value=v,plot_ids=ids))
        self.draw_rows.extend(r for r in self.rows if not r["key"])

    def resizeEvent(self,event):
        self.fit_periods();self.shapes=[];self.hot=-1;super().resizeEvent(event)

    def paintEvent(self,e):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);self.shapes=[]
        try:
            if not self.rows:self.empty(p,self.empty_text);return
            {"pie":self.pie,"line":self.line,"bar":self.columns,"rank":self.bars}[self.spec["chart"]](p)
        finally:p.end()

    def empty(self,p,msg):textline(p,self.rect(),msg,theme().muted,13,align=Qt.AlignCenter)

    def add_rect(self,r,i):
        path=QPainterPath();path.addRect(r);self.shapes.append((path,i))

    def axis(self,p,rows,left,right,top,bottom):
        key=self.spec["metric"];c=theme()
        lo,mx,ticks=axis_range([r["value"] for r in rows],key,self.spec["chart"]=="bar")
        for n in ticks:
            y=bottom-(bottom-top)*(n-lo)/(mx-lo);p.setPen(QPen(QColor(c.line),1));p.drawLine(QPointF(left,y),QPointF(right,y))
            textline(p,QRectF(0,y-10,left-6,20),f"{n:g}"+("%" if key=="rate" else ""),c.muted,11,align=Qt.AlignRight|Qt.AlignVCenter)
        return lo,mx

    def columns(self,p):
        key=self.spec["metric"];left,right,top,bottom=42,self.width()-15,26,self.height()-42;c=theme()
        rows=self.draw_rows;_,mx=self.axis(p,rows,left,right,top,bottom);slot=(right-left)/len(rows);bw=min(92,max(1,slot*.55))
        stride=max(1,ceil(78/max(1,slot)))
        film_axis=self.category_axis and self.spec["dimension"] in ("model","roll")
        for i,r in enumerate(rows):
            x=left+slot*(i+.5);v=r["value"];height=(v or 0)/mx*(bottom-top)
            if height:rounded(p,QRectF(x-bw/2,bottom-height,bw,height),4,c.series[i%len(c.series)],c.ink if self.hot==i else None)
            if slot>=32:textline(p,QRectF(x-slot/2,bottom-height-23,slot,21),model.format_value(key,v),c.ink,12,QFont.DemiBold,Qt.AlignCenter)
            if film_axis:
                badge=stock_icon(r["icon"]);width=min(40,max(1,slot*.9));height=width*76/96
                if badge.isNull():badge=icon("film","muted",28)
                badge.paint(p,QRectF(x-width/2,bottom+19-height/2,width,height).toRect())
            elif i%stride==0:
                room=max(slot,76);textline(p,QRectF(max(0,min(self.width()-room,x-room/2)),bottom+4,room-3,29),self.axis_label(r),c.muted,11,align=Qt.AlignCenter)
            self.add_rect(QRectF(x-slot/2,top-10,slot,self.height()-(top-10)),i)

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

    def pie_layout(self,width,height=0):
        face=font(13)
        if self._pie_font!=face:
            self._pie_font=face;labels=QFontMetrics(face,self);numbers=QFontMetrics(font(12,QFont.Medium),self)
            self.pie_total=sum(r["value"] or 0 for r in self.rows)
            self.pie_values=[]
            if self.pie_total or "pie_center" in self.spec:
                for r in self.rows:
                    v=model.format_value(self.spec["metric"],r["value"])
                    self.pie_values.append(r.get("legend_value") or (f'{v}  ·  {(r["value"] or 0)/self.pie_total:.1%}' if self.pie_total else v))
            self.value_width=max((numbers.horizontalAdvance(s) for s in self.pie_values),default=0)+5
            self.pie_name_widths=[labels.horizontalAdvance(r["label"]) for r in self.rows]
            longest=max(self.pie_name_widths,default=0)
            # A very long name may elide, but counts and percentages always have their own space.
            self.column_width=max(175,min(longest,labels.horizontalAdvance("胶")*20)+self.value_width+32)
            self.row_height=max(26,labels.height()+8,numbers.height()+8)
        return PieLayout(width,height,len(self.pie_values),self.column_width,self.row_height,self.spec.get("legend_columns"))

    def pie(self,p):
        layout=self.pie_layout(self.width(),self.height());total=self.pie_total;c=theme()
        if not self.pie_values:self.empty(p,"各组计数均为 0，没有可分配的占比");return
        wheel=layout.wheel;side=wheel.width();angle=90.
        hole=wheel.adjusted(side*.21,side*.21,-side*.21,-side*.21)
        cut=QPainterPath();cut.addEllipse(hole)
        if not total:
            outer=QPainterPath();outer.addEllipse(wheel);p.fillPath(outer.subtracted(cut),QColor(c.grid))
        for i,r in enumerate(self.rows):
            share=(r["value"] or 0)/total if total else 0;color=c.series[i%len(c.series)];sweep=360*share
            if sweep:
                path=QPainterPath();path.moveTo(wheel.center());path.arcTo(wheel,angle,-sweep);path.closeSubpath()
                path=path.subtracted(cut)
                p.setBrush(QColor(color));p.setPen(QPen(QColor(c.ink if self.hot==i else c.panel),2));p.drawPath(path)
                self.shapes.append((path,i));angle-=sweep
            item=layout.legend_rect(i)
            if self.hot==i:rounded(p,item,4,c.hover)
            rounded(p,QRectF(item.left()+3,item.center().y()-4,8,8),4,color)
            value_w=min(self.value_width,item.width())
            name=item.adjusted(18,0,-value_w-8,0)
            if name.width()>0:textline(p,name,r["label"],c.ink,13)
            leader=name.left()+self.pie_name_widths[i]+8
            if name.right()-leader>24:
                p.setPen(QPen(QColor(c.grid),1,Qt.DotLine))
                p.drawLine(QPointF(leader,item.center().y()),QPointF(name.right(),item.center().y()))
            textline(p,QRectF(item.right()-value_w,item.y(),value_w,item.height()),self.pie_values[i],c.muted,12,QFont.Medium,Qt.AlignRight|Qt.AlignVCenter)
            self.add_rect(item,i)
        cy=hole.center().y();number_px=max(18,min(56,round(side*.115)));caption_px=max(10,min(16,round(side*.043)))
        number_h=QFontMetrics(font(number_px,QFont.DemiBold),self).height();caption_h=QFontMetrics(font(caption_px),self).height()
        y=cy-(number_h+caption_h+2)/2
        center=self.spec.get("pie_center") or model.format_value(self.spec["metric"],total)
        while number_px>12 and QFontMetrics(font(number_px,QFont.DemiBold),self).horizontalAdvance(center)>hole.width():number_px-=1
        textline(p,QRectF(hole.x(),y,hole.width(),number_h),center,c.ink,number_px,QFont.DemiBold,Qt.AlignCenter)
        caption=self.spec.get("pie_caption") or {"n":"分组张数合计","rolls":"分组卷数合计","cost":"已计成本"}.get(self.spec["metric"],"分组计数合计")
        if QFontMetrics(font(caption_px),self).horizontalAdvance(caption)>hole.width():caption="合计"
        textline(p,QRectF(hole.x(),y+number_h+2,hole.width(),caption_h),caption,c.muted,caption_px,align=Qt.AlignCenter)

    def line(self,p):
        key=self.spec["metric"];dim=self.spec["dimension"];c=theme()
        entries=[(i,r) for i,r in enumerate(self.draw_rows) if self.category_axis or r["key"]]
        if not any(r["value"] is not None for _,r in entries):self.empty(p,"没有可定位的数值，详细分组见下表");return
        def coord(i,r):
            if self.category_axis:return i
            v=r["key"]
            if dim=="rating":return int(v)
            y,m=map(int,v.split("-"));return y*12+m-1
        lo=coord(*entries[0]);hi=coord(*entries[-1])
        top=25;bottom=self.height()-37;left=43;right=self.width()-(16 if self.category_axis else 36)
        slot=(right-left)/len(entries)
        base,mx=self.axis(p,[r for _,r in entries],left,right,top,bottom)
        last=None;last_coord=None;last_label=-100
        for i,r in entries:
            n=coord(i,r);x=left+slot*(i+.5) if self.category_axis else (left+right)/2 if hi==lo else left+(right-left)*(n-lo)/(hi-lo)
            if x-last_label>65 or len(entries)<=3:
                width=max(67,slot-4) if self.category_axis else 76
                textline(p,QRectF(max(0,min(self.width()-width,x-width/2)),bottom+4,width,24),self.axis_label(r),c.muted,11,align=Qt.AlignCenter);last_label=x
            if r["value"] is None:last=None;continue
            pt=QPointF(x,bottom-(bottom-top)*(r["value"]-base)/(mx-base))
            if last is not None:
                p.setPen(QPen(QColor(c.accent),2,Qt.DashLine if n-last_coord>1 else Qt.SolidLine));p.drawLine(last,pt)
            p.setPen(QPen(QColor(c.accent),2));p.setBrush(QColor(c.accent if i==self.hot else c.panel));p.drawEllipse(pt,5,5)
            if len(entries)<=10:textline(p,QRectF(x-32,pt.y()-20,64,18),model.format_value(key,r["value"]),c.ink,11,QFont.Medium,Qt.AlignCenter)
            path=QPainterPath();path.addEllipse(pt,12,12);self.shapes.append((path,i));last=pt
            last_coord=r.get("end_month",n) if dim=="month" and not self.category_axis else n

    def which(self,point):return next((i for path,i in reversed(self.shapes) if path.contains(point)),-1)

    def mouseMoveEvent(self,e):
        i=self.which(e.position())
        if i!=self.hot:
            enabled=self.can_drill(i);self.hot=i;self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor);self.update()
            if i>=0:
                r=self.draw_rows[i];v=r.get("legend_value") or model.format_value(self.spec["metric"],r["value"])
                self.setToolTip(r["label"]+"  ·  "+v+("  ·  点击看片" if enabled else ""))
            else:self.setToolTip("")

    def can_drill(self,i):
        return self.interactive and i>=0 and self.draw_rows[i].get("drillable",True)

    def leaveEvent(self,e):self.hot=-1;self.update();super().leaveEvent(e)
    def mouseReleaseEvent(self,e):
        i=self.which(e.position())
        if e.button()==Qt.LeftButton and self.can_drill(i):self.drill.emit(self.draw_rows[i]["label"]+" · "+model.CHART_METRICS[self.spec["metric"]],self.draw_rows[i]["plot_ids"])


def chart_scroll(chart):
    scroll=QScrollArea();scroll.setFrameShape(QFrame.NoFrame);scroll.setWidgetResizable(True)
    scroll.setObjectName("panelScroll");scroll.setWidget(chart)
    return scroll


class DetailData(QAbstractTableModel):
    hidden_changed=Signal(object)
    names={"label":"分组（勾选上图）","n":"张数","rolls":"卷数","rated":"已评","average":"均分","five":"五星","rate":"出片率",
           "month":"拍摄月份",0:"未评",**{i:f"{i} 星" for i in range(1,6)}}
    layouts={"quantity":("label","n","rolls"),"score":("label","average","rated",0,1,2,3,4,5,"rate"),
             "panel":("label","n","rolls","rated","average","five","rate")}

    def __init__(self,kind,parent):
        super().__init__(parent);self.kind=kind;self.rows=[];self.months=None;self.keys=self.layouts[kind];self.hidden=set()

    def flags(self,index):
        flags=super().flags(index)
        return flags|Qt.ItemIsUserCheckable if index.isValid() and index.column()==0 else flags

    def setData(self,index,value,role=Qt.EditRole):
        if role!=Qt.CheckStateRole or not index.isValid() or index.column()!=0:return False
        key=self.rows[index.row()]["key"]
        if Qt.CheckState(value)==Qt.Checked:self.hidden.discard(key)
        else:self.hidden.add(key)
        self.dataChanged.emit(index,index,[Qt.CheckStateRole])
        self.hidden_changed.emit(sorted(self.hidden));return True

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
        if role==Qt.CheckStateRole and key=="label":return Qt.Unchecked if row["key"] in self.hidden else Qt.Checked
        if role==Qt.DecorationRole and key=="label":return stock_icon(row["icon"])
        if role==Qt.ToolTipRole and key=="label":return row["label"]+"：勾选或取消只影响此图；双击名称查看照片"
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
        if kind!="panel":
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.activated.connect(lambda ix:self.drill.emit(*self.source.photos_at(ix)))

    def label_width(self,rows):
        return max(176,min(350,max((self.fontMetrics().horizontalAdvance(r["label"])+64 for r in rows),default=0)))

    def draw_chart(self,chart,spec,rows):
        hidden=self.source.hidden
        visible=[r for r in rows if r["key"] not in hidden] if hidden else rows
        chart.populate(spec,visible,all_hidden=bool(rows and not visible))

    def populate(self,rows,months=None,label_width=None):
        self.source.replace(rows,months);self.fit_columns(label_width)

    def fit_columns(self,label_width=None):
        self.ensurePolished();header=self.horizontalHeader();header.ensurePolished();other=0
        self.verticalHeader().setDefaultSectionSize(max(29,self.fontMetrics().height()+12))
        for i,key in enumerate(self.source.keys[1:],1):
            sample="2025-12 · 目录" if key=="month" else "100.0%" if key=="rate" else self.source.names[key]
            w=max(124 if key=="month" else 86 if key=="rate" else 68,self.fontMetrics().horizontalAdvance(sample)+22)
            self.setColumnWidth(i,w);other+=w
        if self.source.kind!="panel":
            first=self.label_width(self.source.rows) if label_width is None else label_width
            self.content_width=first+other+2*self.frameWidth()
            body=max(self.verticalHeader().defaultSectionSize(),self.verticalHeader().length())
            self.setFixedHeight(header.sizeHint().height()+body+2*self.frameWidth())

    def wheelEvent(self,event):
        if self.source.kind!="panel":event.ignore();return
        super().wheelEvent(event)


class PanelView(QWidget):
    drill=Signal(str,object)
    select_metric=Signal(str)

    def __init__(self):
        super().__init__();self.rows=[];box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(8)
        self.summary=label("","subtle");self.summary.setWordWrap(True);box.addWidget(self.summary)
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
        self.switch.show_spec(base)
        totals,self.rows=model.compute(spec,rolls,photos,*options);self.totals=totals
        self.title_label.setText(f'按{model.DIMENSIONS[dim]}看{model.METRICS[key]}')
        fixed=base.get("roll_ids")
        conditions=(f"面板限定 {len(fixed)} 卷 · " if fixed is not None else "")+"条件："+model.describe(spec,rolls)
        self.conditions.setText(conditions if len(conditions)<=92 else conditions[:90]+"…");self.conditions.setToolTip(conditions)
        stocks=f' · {sum(bool(r["key"]) for r in self.rows)} 种型号' if dim=="model" else ""
        self.summary.setText(f'面板匹配 {totals["rolls"]} 卷{stocks} · {totals["n"]} 张照片　 /　均分 {model.format_value("average",totals["average"])}　 /　五星 {totals["five"]} 张')
        self.detail.source.hidden=set(base.get("hidden_groups",{}).get(dim,()))
        self.detail.draw_chart(self.chart,spec,self.rows);self.detail.populate(self.rows)
        notes=[{"five":"点击图表只看该组五星照片","average":"点击图表只看参与均分的照片","rate":"点击图表查看出片率分母中的照片"}.get(key,"点击图表查看该组照片"),
               "双击明细查看整组"]
        if dim in model.TAG:notes.append("多标签照片可进入多个组")
        if spec["chart"]=="pie":notes.append("百分比以各组计数之和为分母")
        if dim=="month":notes.append("月份包含目录推测" if options[2] else "仅使用已确认月份")
        if spec["chart"]=="line":notes.append("虚线跨过没有记录的间隔")
        if key=="rate":notes.append(f'出片 ≥ {options[0]} 星，分母为'+("全部照片" if options[1] else "已评分照片"))
        self.note.setText(" · ".join(notes))
