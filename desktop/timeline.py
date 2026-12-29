"""An elastic calendar: the axis groups dates, but each roll keeps its own slot."""
from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate
from zlib import crc32

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .appearance import theme
from .chart_scale import axis_range,month_num,month_text,period_name
from .stocks import BY_NAME,REMOVED_SUFFIX
from .studio import stock_icon,textline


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
        row=dict(id=r["id"],name=r["name"],model=r["film_model"],icon=r["film_icon"],
                 ids=[p["id"] for p in group],rated=[p["id"] for p in rated],stars=stars,
                 average=stars/len(rated) if rated else None,inferred=n is not None and not r["month"])
        (months[n] if n is not None else undated).append(row)
    return dict(sorted(months.items())),undated


def stock_color(model):
    if not model:return theme().muted
    seed=crc32(model.encode());night=theme().mode=="dark"
    hue=STOCK_HUES.get(model.removesuffix(REMOVED_SUFFIX),seed%360)+(53 if model.endswith(REMOVED_SUFFIX) else 0)
    return QColor.fromHsv(hue%360,(105 if night else 135)+(seed>>9)%45,(184 if night else 134)+(seed>>16)%45).name()


class Timeline(QWidget):
    brushed=Signal(object)
    drill=Signal(str,object)

    def __init__(self):
        super().__init__();self.setMouseTracking(True);self.setMinimumHeight(110)
        self.setAccessibleName("拍摄时间线：每卷一个位置，颜色代表胶卷型号")
        self.months={};self.undated=[];self.layers=set(LAYERS);self.monthly=False;self.span=None;self.step=1
        self.lo=self.hi=0;self.edges=[];self.points=[];self.bars=[];self.markers=[]
        self.start=None;self.cursor_x=0.;self.hot=None;self.layout_periods()

    def set_data(self,months,undated):
        self.months=months;self.undated=undated;self.layout_periods()

    def show_layers(self,layers,monthly,span,step):
        self.layers=set(layers);self.monthly=monthly;self.span=span;self.step=step
        self.layout_periods()

    def layout_periods(self):
        self.lo,self.hi=self.span or (min(self.months,default=0),max(self.months,default=0))
        self.display={n:rolls for n,rolls in self.months.items() if self.lo<=n<=self.hi}
        self.unknown_rolls=self.undated if self.span is None else []
        self.edges=[];self.points=[];self.bars=[];self.markers=[];self.hot=None;self.setToolTip("");self.update()

    def resizeEvent(self,e):
        self.edges=[];super().resizeEvent(e)

    def calendar_edges(self):
        if not self.edges:
            counts=[len(self.display.get(n,())) for n in range(self.lo,self.hi+1)] if self.display else []
            # Spend most of the width on actual rolls, while retaining selectable gaps in the calendar.
            empty_weight=min(.45,.20*sum(counts)/max(1,counts.count(0)))
            weights=[n or empty_weight for n in counts]
            available=max(1,self.width()-96)
            unknown=available*len(self.unknown_rolls)/max(1,sum(weights)+len(self.unknown_rolls))
            if self.unknown_rolls and counts:
                margin=min(64,available/3);unknown=max(margin,min(available-margin,unknown))
            unit=(available-unknown)/max(1,sum(weights))
            self.edges=list(accumulate((v*unit for v in weights),initial=47.))
            if self.unknown_rolls:self.edges.append(47.+available)
        return self.edges

    def project(self,n):
        edges=self.calendar_edges();i=n-self.lo
        return (edges[i]+edges[i+1])/2

    def inverse(self,x):
        return self.lo+max(0,min(self.hi-self.lo,bisect_right(self.calendar_edges(),x)-1))

    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        try:self.draw(p)
        finally:p.end()

    def draw(self,p):
        c=theme();self.points=[];self.bars=[];self.markers=[]
        if not self.display and not self.unknown_rolls:
            textline(p,self.rect(),"当前范围没有可展示的胶卷",c.muted,13,align=CENTER);return
        edges=self.calendar_edges();left,right=edges[0],edges[-1];top,bottom=27,self.height()-53
        if self.display and self.start is not None and abs(self.cursor_x-self.start)>5:
            first,last=sorted((self.inverse(self.start),self.inverse(self.cursor_x)))
            x=edges[first-self.lo];p.fillRect(QRectF(x,top,edges[last-self.lo+1]-x,bottom-top),QColor(c.brush))
        groups=[(n,rs,edges[n-self.lo],edges[n-self.lo+1]) for n,rs in self.display.items()]
        if self.unknown_rolls:groups.append((None,self.unknown_rolls,edges[-2],right))
        counts=[k for k in ("n","rolls") if k in self.layers];score="average" in self.layers
        values=[];monthly_points={}
        for n,rs,_,_ in groups:
            if self.monthly and n is not None:
                ids=[i for r in rs for i in r["rated"]];v=sum(r["stars"] for r in rs)/len(ids) if ids else None
                monthly_points[n]=(v,ids,any(r["inferred"] and r["rated"] for r in rs));values.append(v)
            else:values.extend(r["average"] for r in rs)
        base,limit,stars=axis_range(values,"average")
        peak=max((len(r["ids"]) for _,rs,_,_ in groups for r in rs),default=1) if "n" in counts else 1
        _,ceiling,ticks=axis_range([peak],"n",True)
        for is_score,enabled,numbers,low,high in ((True,score,stars,base,limit),(False,counts,ticks,0,ceiling)):
            if not enabled:continue
            title="均分 / 星" if is_score else "数量 / "+("张、卷" if len(counts)==2 else "张" if "n" in counts else "卷")
            align=Qt.AlignLeft if is_score else Qt.AlignRight
            textline(p,QRectF(left-40 if is_score else right-90,0,132,20),title,c.accent if is_score else c.muted,10,align=align|Qt.AlignVCenter)
            for v in numbers:
                y=bottom-(bottom-top)*(v-low)/(high-low)
                p.setPen(QPen(QColor(c.grid),1));p.drawLine(QPointF(left if is_score or not score else right-3,y),QPointF(right,y))
                rect=QRectF(0,y-9,left-7,18) if is_score else QRectF(right+6,y-9,40,18)
                textline(p,rect,f"{v:g}",c.muted,10,align=(Qt.AlignRight if is_score else Qt.AlignLeft)|Qt.AlignVCenter)

        # Label calendar periods. Skipping a crowded label never removes a roll.
        periods=[]
        if self.display:
            for start in range(self.lo//self.step*self.step,self.hi+1,self.step):
                a=edges[max(self.lo,start)-self.lo];b=edges[min(self.hi,start+self.step-1)-self.lo+1]
                periods.append((a,b,period_name(start,start+self.step-1,self.step)))
        if self.unknown_rolls:periods.append((edges[-2],right,"月份未知"))
        label_end=left-6;divider=left-10
        for a,b,title in periods:
            if a-divider>=5:
                p.setPen(QPen(QColor(c.grid),1));p.drawLine(QPointF(a,top),QPointF(a,bottom+24));divider=a
            width=min(right-left,self.fontMetrics().horizontalAdvance(title)+9)
            x=min(right-width,max(left,(a+b-width)/2))
            if x>=label_end+3 and (not self.unknown_rolls or title=="月份未知" or x+width<=edges[-2]-2):
                textline(p,QRectF(x,bottom+27,width,21),title,c.ink,11,QFont.DemiBold,CENTER);label_end=x+width

        last=None;last_month=None;gap=False;segments=[];annotations=[]
        def add_point(x,n,title,value,ids,inferred,room,point_color):
            nonlocal last,last_month,gap
            if value is None:gap=True;return
            pt=QPointF(x,bottom-(bottom-top)*(value-base)/(limit-base))
            if last is not None and last_month is not None and n is not None:
                segments.append((last,pt,gap or n-last_month>1))
            last,last_month,gap=pt,n,False
            mark=f"{value:.2f}";tip=f"{title} · 均分 {mark} 星 · {len(ids)} 张已评"+(" · 目录推测月份" if inferred else "")
            self.points.append((pt,tip,ids,inferred,room,mark,point_color))
        for n,rs,a,b in groups:
            slot=(b-a)/len(rs);month=month_text(n) if n is not None else "月份未知"
            for i,r in enumerate(rs):
                x=a+(i+.5)*slot;model=r["model"] or "未识别型号";color=stock_color(r["model"])
                title=f'{month} · {r["name"]} · {model}';tip=title+f' · {len(r["ids"])} 张'
                bw=min(33,slot*.82/max(1,len(counts)));space=bw*1.04
                for j,key in enumerate(counts):
                    value=len(r["ids"]) if key=="n" else 1;bx=x+(j-(len(counts)-1)/2)*space
                    height=(bottom-top)*value/ceiling;rect=QRectF(bx-bw/2,bottom-height,bw,height)
                    ink=color if key=="n" else QColor(color).lighter(136).name()
                    p.fillRect(rect,QColor(ink))
                    self.bars.append((rect,key,tip+(" · 张数" if key=="n" else " · 1 卷"),r["ids"]))
                    if bw>=23:annotations.append((QRectF(bx-bw/2,rect.top()-18,bw,17),str(value)+("张" if key=="n" else "卷"),ink))
                if self.layers:
                    band=QRectF(x-slot/2,bottom+3,slot,22);self.markers.append((band,tip,r["ids"]))
                    p.fillRect(QRectF(band.left()+slot*.06,bottom+4,slot*.88,3),QColor(color))
                    if slot>=19:
                        badge=stock_icon(r["icon"])
                        if not badge.isNull():badge.paint(p,QRectF(x-9,bottom+8,18,15).toRect())
                if score and (not self.monthly or n is None):
                    add_point(x,n,title,r["average"],r["rated"],r["inferred"],slot,color)
            if score and self.monthly and n is not None:
                value,ids,inferred=monthly_points[n];add_point((a+b)/2,n,month,value,ids,inferred,b-a,c.accent)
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
            if self.display and min(start,x)<self.calendar_edges()[self.hi-self.lo+1]:
                self.brushed.emit(tuple(sorted((self.inverse(start),self.inverse(x)))))
        else:
            hit=self.hit(e.position())
            if hit:self.drill.emit(*hit)
        self.update()
