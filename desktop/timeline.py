"""Calendar totals and photo-weighted scores, with a separate single-roll view."""
from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate
from typing import NamedTuple,Optional
from zlib import crc32

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .appearance import theme
from .chart_scale import SINGLE_ROLL,axis_range,month_num,month_text,period_name
from .stocks import BY_NAME,REMOVED_SUFFIX
from .studio import badge_style,stock_icon,textline


LAYERS={"average":("均分","accent"),"n":("张数","frames"),"rolls":("卷数","rolls")}
CENTER=Qt.AlignCenter
# Space neighboring catalogue stocks around the hue circle; colors do not move on filter or restart.
STOCK_HUES={name:(23+i*137)%360 for i,name in enumerate(BY_NAME)}


def calendar_data(rolls,photos,dates):
    frames=defaultdict(list)
    for p in photos:frames[p["rid"]].append(p)
    months=defaultdict(list);undated=[]
    for r in rolls:
        group=frames.get(r["id"])
        if not group:continue
        n=dates[r["id"]]
        rated=[p for p in group if p["rating"]>0];stars=sum(p["rating"] for p in rated)
        row=dict(id=r["id"],name=r["name"],model=r["film_model"],icon=r["film_icon"],rolls=1,
                 ids=[p["id"] for p in group],rated=[p["id"] for p in rated],stars=stars,
                 average=stars/len(rated) if rated else None,inferred=n is not None and not r["month"])
        (months[n] if n is not None else undated).append(row)
    return dict(sorted(months.items())),undated


class Period(NamedTuple):
    start:Optional[int]
    end:Optional[int]
    label:str
    rows:list


def period_rows(rolls,step):
    if step==SINGLE_ROLL or not rolls:return rolls
    ids=[i for r in rolls for i in r["ids"]];rated=[i for r in rolls for i in r["rated"]]
    return [dict(ids=ids,rated=rated,rolls=len(rolls),average=sum(r["stars"] for r in rolls)/len(rated) if rated else None,
                 inferred=any(r["inferred"] and r["rated"] for r in rolls))]


def stock_color(model):
    if not model:return theme().muted
    custom=badge_style(model).get("color")
    if custom:return custom
    seed=crc32(model.encode());night=theme().mode=="dark"
    hue=STOCK_HUES.get(model.removesuffix(REMOVED_SUFFIX),seed%360)+(53 if model.endswith(REMOVED_SUFFIX) else 0)
    return QColor.fromHsv(hue%360,(105 if night else 135)+(seed>>9)%45,(184 if night else 134)+(seed>>16)%45).name()


class Timeline(QWidget):
    brushed=Signal(object)
    drill=Signal(str,object)

    def __init__(self):
        super().__init__();self.setMouseTracking(True);self.setMinimumHeight(110)
        self.setAccessibleName("拍摄时间线：按所选粒度查看均分、张数和卷数")
        self.months={};self.undated=[];self.layers=set(LAYERS);self.span=None;self.step=1
        self.lo=self.hi=0;self.edges=[];self.points=[];self.bars=[];self.markers=[]
        self.start=None;self.cursor_x=0.;self.hot=None;self.layout_periods()

    def set_data(self,months,undated,span):
        self.months=months;self.undated=undated;self.span=span;self.layout_periods()

    def show_layers(self,layers,step):
        self.layers=set(layers)
        if self.step!=step:self.step=step;self.layout_periods()
        else:self.points=[];self.bars=[];self.markers=[];self.hot=None;self.setToolTip("");self.update()

    def layout_periods(self):
        self.lo,self.hi=self.span or (min(self.months,default=0),max(self.months,default=0))
        stride=self.step or 1;self.periods=[]
        if self.months:
            for start in range(self.lo//stride*stride,self.hi+1,stride):
                a,b=max(self.lo,start),min(self.hi,start+stride-1)
                rolls=[r for n in range(a,b+1) for r in self.months.get(n,())]
                self.periods.append(Period(a,b,period_name(start,start+stride-1,stride),period_rows(rolls,self.step)))
        self.dated_count=len(self.periods)
        if self.undated and self.span is None:self.periods.append(Period(None,None,"月份未知",period_rows(self.undated,self.step)))
        self.edges=[];self.points=[];self.bars=[];self.markers=[];self.start=None;self.hot=None;self.setToolTip("");self.update()

    def resizeEvent(self,e):
        self.edges=[];super().resizeEvent(e)

    def calendar_edges(self):
        if not self.edges:
            # Periods have equal weight. Only the single-roll view gives busy months more width.
            counts=[len(g.rows) for g in self.periods[:self.dated_count]]
            if self.step==SINGLE_ROLL:
                empty_weight=min(.45,.20*sum(counts)/max(1,counts.count(0)))
                weights=[n or empty_weight for n in counts]
            else:weights=[1]*len(counts)
            available=max(1,self.width()-96)
            unknown_count=len(self.periods[-1].rows) if len(self.periods)>self.dated_count else 0
            unknown=available*unknown_count/max(1,sum(weights)+unknown_count)
            if unknown_count and counts:
                margin=min(64,available/3);unknown=max(margin,min(available-margin,unknown))
            unit=(available-unknown)/max(1,sum(weights))
            self.edges=list(accumulate((v*unit for v in weights),initial=47.))
            if unknown_count:self.edges.append(47.+available)
        return self.edges

    def project(self,n):
        edges=self.calendar_edges();stride=self.step or 1;i=n//stride-self.lo//stride
        return (edges[i]+edges[i+1])/2

    def brushed_indices(self,x1,x2):
        edges=self.calendar_edges();left,right=sorted((x1,x2))
        if not self.dated_count or left>=edges[self.dated_count] or right<edges[0]:return None
        return tuple(max(0,min(self.dated_count-1,bisect_right(edges,x)-1)) for x in (left,right))

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        try:self.draw(p)
        finally:p.end()

    def draw(self,p,*,dates=True,axis_titles=True):
        c=theme();self.points=[];self.bars=[];self.markers=[]
        if not self.periods:
            textline(p,self.rect(),"当前范围没有可展示的胶卷",c.muted,13,align=CENTER);return
        single=self.step==SINGLE_ROLL
        edges=self.calendar_edges();left,right=edges[0],edges[-1]
        top=27 if axis_titles else 19;bottom=self.height()-((53 if single else 35) if dates else 10)
        if self.start is not None and abs(self.cursor_x-self.start)>5:
            selected=self.brushed_indices(self.start,self.cursor_x)
            if selected:
                first,last=selected;p.fillRect(QRectF(edges[first],top,edges[last+1]-edges[first],bottom-top),QColor(c.brush))
        counts=[k for k in ("n","rolls") if k in self.layers];score="average" in self.layers
        rows=[r for g in self.periods for r in g.rows]
        base,limit,stars=axis_range([r["average"] for r in rows],"average")
        peak=max((len(r["ids"]) if k=="n" else r["rolls"] for r in rows for k in counts),default=1)
        _,ceiling,ticks=axis_range([peak],"n",True)
        for is_score,enabled,numbers,low,high in ((True,score,stars,base,limit),(False,counts,ticks,0,ceiling)):
            if not enabled:continue
            title="均分 / 星" if is_score else "数量 / "+("张、卷" if len(counts)==2 else "张" if "n" in counts else "卷")
            align=Qt.AlignLeft if is_score else Qt.AlignRight
            if axis_titles:textline(p,QRectF(left-40 if is_score else right-90,0,132,20),title,c.accent if is_score else c.muted,10,align=align|Qt.AlignVCenter)
            for v in numbers:
                y=bottom-(bottom-top)*(v-low)/(high-low)
                p.setPen(QPen(QColor(c.grid),1));p.drawLine(QPointF(left if is_score or not score else right-3,y),QPointF(right,y))
                rect=QRectF(0,y-9,left-7,18) if is_score else QRectF(right+6,y-9,40,18)
                textline(p,rect,f"{v:g}",c.muted,10,align=(Qt.AlignRight if is_score else Qt.AlignLeft)|Qt.AlignVCenter)

        # Skip overlapping labels, never the underlying buckets or drill targets.
        label_end=left-6;divider=left-10
        for i,g in enumerate(self.periods):
            a,b,title=edges[i],edges[i+1],g.label
            if a-divider>=5:
                p.setPen(QPen(QColor(c.grid),1));p.drawLine(QPointF(a,top),QPointF(a,bottom+(24 if single and dates else 1)));divider=a
            width=min(right-left,self.fontMetrics().horizontalAdvance(title)+9)
            x=min(right-width,max(left,(a+b-width)/2))
            if dates and x>=label_end+3 and (len(self.periods)==self.dated_count or g.start is None or x+width<=edges[-2]-2):
                textline(p,QRectF(x,bottom+(27 if single else 5),width,21),title,c.ink,11,QFont.DemiBold,CENTER);label_end=x+width

        last=None;last_period=None;gap=False;segments=[];annotations=[]
        def add_point(x,index,title,value,ids,inferred,room,point_color):
            nonlocal last,last_period,gap
            if value is None:gap=True;return
            pt=QPointF(x,bottom-(bottom-top)*(value-base)/(limit-base))
            if last is not None and last_period is not None and index is not None:
                segments.append((last,pt,gap or index-last_period>1))
            last,last_period,gap=pt,index,False
            mark=f"{value:.2f}";tip=f"{title} · 均分 {mark} 星 · {len(ids)} 张已评"+(" · 目录推测月份" if inferred else "")
            self.points.append((pt,tip,ids,inferred,room,mark,point_color))
        for index,g in enumerate(self.periods):
            if not g.rows:continue
            a,b=edges[index],edges[index+1];slot=(b-a)/len(g.rows)
            for i,r in enumerate(g.rows):
                x=a+(i+.5)*slot;point_color=stock_color(r["model"]) if single else c.accent
                title=f'{g.label} · {r["name"]} · {r["model"] or "未识别型号"}' if single else g.label
                tip=title+f' · {len(r["ids"])} 张 · {r["rolls"]} 卷'
                bw=min(33 if single else 60,slot*.82/max(1,len(counts)));space=bw*1.04
                for j,key in enumerate(counts):
                    value=len(r["ids"]) if key=="n" else r["rolls"];bx=x+(j-(len(counts)-1)/2)*space
                    height=(bottom-top)*value/ceiling;rect=QRectF(bx-bw/2,bottom-height,bw,height)
                    ink=(point_color if key=="n" else QColor(point_color).lighter(136).name()) if single else getattr(c,LAYERS[key][1])
                    p.fillRect(rect,QColor(ink))
                    self.bars.append((rect,key,tip,r["ids"]))
                    if bw>=23:annotations.append((QRectF(bx-bw/2,rect.top()-18,bw,17),str(value)+("张" if key=="n" else "卷"),ink))
                if self.layers and dates:
                    band=QRectF(x-slot/2,bottom+3,slot,22);self.markers.append((band,tip,r["ids"]))
                    if single:p.fillRect(QRectF(band.left()+slot*.06,bottom+4,slot*.88,3),QColor(point_color))
                    if single and slot>=19:
                        badge=stock_icon(r["icon"])
                        if not badge.isNull():badge.paint(p,QRectF(x-9,bottom+8,18,15).toRect())
                if score:add_point(x,index if g.start is not None else None,title,r["average"],r["rated"],r["inferred"],slot,point_color)
        for rect,text,color in annotations:textline(p,rect,text,color,10,align=CENTER)
        for a,b,dashed in segments:
            p.setPen(QPen(QColor(c.accent),1.5,Qt.DashLine if dashed else Qt.SolidLine));p.drawLine(a,b)
        for pt,_,_,inferred,room,mark,color in self.points:
            radius=max(.55,min(4,room*.31));p.setPen(QPen(QColor(color),min(radius,1.6)))
            p.setBrush(QColor(c.panel if inferred else color));p.drawEllipse(pt,radius,radius)
            if room>=62:
                y=pt.y()+5 if pt.y()<top+19 else pt.y()-20
                textline(p,QRectF(pt.x()-25,y,50,17),mark,c.ink,10,QFont.DemiBold,CENTER)
        if not self.layers or (score and not counts and not self.points):
            textline(p,self.rect(),"勾选上方指标即可显示" if not self.layers else "当前范围还没有已评分的照片",c.muted,13,align=CENTER)

    def hit(self,pos):
        # Hit the actual bar/roll before considering neighboring score points at high density.
        for rect,tip,ids in self.markers:
            if rect.contains(pos):return tip,ids
        closest=min(self.points,key=lambda row:(row[0]-pos).manhattanLength(),default=None)
        if closest and (closest[0]-pos).manhattanLength()<min(10,max(2,closest[4]/2)):return closest[1],closest[2]
        return next(((tip,ids) for rect,_,tip,ids in self.bars if rect.contains(pos)),None)

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:self.start=self.cursor_x=e.position().x()

    def mouseMoveEvent(self,e):
        if self.start is not None:self.cursor_x=e.position().x();self.update();return
        hit=self.hit(e.position());tip=hit[0] if hit else ""
        if self.hot!=tip:
            self.hot=tip;self.setToolTip(tip+"\n点击查看对应照片" if tip else "横拖圈选月份")
            self.setCursor(Qt.PointingHandCursor if tip else Qt.CrossCursor)

    def leaveEvent(self,e):self.hot=None;self.setToolTip("");super().leaveEvent(e)

    def mouseReleaseEvent(self,e):
        if e.button()!=Qt.LeftButton or self.start is None:return
        x=e.position().x();start=self.start;self.start=None
        if abs(x-start)>5:
            selected=self.brushed_indices(start,x)
            if selected:
                first,last=selected;self.brushed.emit((self.periods[first].start,self.periods[last].end))
        else:
            hit=self.hit(e.position())
            if hit:self.drill.emit(*hit)
        self.update()
