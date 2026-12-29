"""One calendar canvas for roll scores and monthly quantities by film model."""
from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .stocks import compact_model
from .appearance import theme
from .studio import font,rounded, textline
from .chart_scale import axis_range,month_num,month_text,period_name,period_step


LAYERS={"average":("均分","accent"),"n":("张数","frames"),"rolls":("卷数","rolls")}
CENTER=Qt.AlignCenter


def calendar_data(rolls,photos,hints):
    by_roll=defaultdict(list)
    for p in photos:by_roll[p["rid"]].append(p)
    months={};dates={};unknown=0
    for r in rolls:
        frames=by_roll.get(r["id"])
        if not frames:continue
        date=r["month"] or (r["hint"] if hints else "")
        dates[r["id"]]=month_num(date) if date else None
        if not date:unknown+=1;continue
        n=dates[r["id"]];inferred=not r["month"]
        m=months.setdefault(n,dict(stocks={},rated=[],stars=0,inferred=False))
        model=r.get("film_model","")
        stock=m["stocks"].setdefault(model,dict(model=model,rolls=[],ids=[]))
        ids=[p["id"] for p in frames];rated=[p for p in frames if p["rating"]>0]
        scored=[p["id"] for p in rated];stars=sum(p["rating"] for p in rated)
        stock["ids"].extend(ids)
        stock["rolls"].append(dict(id=r["id"],name=r["name"],rated=scored,inferred=inferred,
                                  average=stars/len(scored) if scored else None))
        m["rated"].extend(scored);m["stars"]+=stars;m["inferred"]|=bool(scored) and inferred
    for m in months.values():
        m["average"]=m["stars"]/len(m["rated"]) if m["rated"] else None
        m["stocks"]=sorted(m["stocks"].values(),key=lambda s:(not s["model"],s["model"]))
        for stock in m["stocks"]:stock["rolls"].sort(key=lambda r:r["id"])
    return dict(sorted(months.items())),dates,unknown


class Timeline(QWidget):
    brushed=Signal(object)
    drill=Signal(str,object)

    def __init__(self):
        super().__init__();self.setMinimumHeight(110);self.setMouseTracking(True)
        self.setAccessibleName("拍摄时间线：每卷均分折线，各型号的照片张数和胶卷数并列柱")
        self.months={};self.layers=set(LAYERS);self.monthly=False;self.span=None
        self.lo=self.hi=0;self.required=[0];self.widths={};self.edges=[];self.points=[];self.bars=[]
        self.start=None;self.cursor_x=0.;self.hot=None;self.display={};self.step=1;self.ends={}

    def set_data(self,months):
        self.months=months;self.layout_periods()
        self.hot=None;self.setToolTip("");self.update()

    def layout_periods(self):
        self.lo,self.hi=self.span or (min(self.months,default=0),max(self.months,default=0))
        visible={n:m for n,m in self.months.items() if self.lo<=n<=self.hi}
        label_width=max(87,QFontMetrics(font(11,QFont.DemiBold)).horizontalAdvance("2024 下半年")+16)
        self.step=period_step(visible,max(1,self.width()-96),label_width);self.display={};self.ends={}
        bins=defaultdict(list)
        for n,m in visible.items():bins[n//self.step*self.step].append((n,m))
        for start,items in bins.items():
            n=max(self.lo,start);self.ends[n]=min(self.hi,start+self.step-1)
            if self.step==1:self.display[n]=items[0][1];continue
            stocks=[s for _,m in items for s in m["stocks"]]
            ids=[pid for s in stocks for pid in s["ids"]];rolls=[r for s in stocks for r in s["rolls"]]
            rated=[pid for _,m in items for pid in m["rated"]];stars=sum(m["stars"] for _,m in items)
            self.display[n]=dict(stocks=[dict(model="全部型号",ids=ids,rolls=rolls)],rated=rated,
                                 average=stars/len(rated) if rated else None,inferred=any(m["inferred"] for _,m in items))
        self.required=[0]*(self.hi-self.lo+1);self.widths={}
        for n,m in self.display.items():
            self.widths[n]=[max(89,min(160,self.fontMetrics().horizontalAdvance(compact_model(s["model"]))+12),
                                min(220,18*len(s["rolls"]))) for s in m["stocks"]]
            if self.step==1:self.required[n-self.lo]=sum(self.widths[n])
        self.edges=[]

    def show_layers(self,layers,monthly,span):
        self.layers=set(layers);self.monthly=monthly
        if span!=self.span:self.span=span;self.layout_periods()
        self.points=[];self.bars=[];self.hot=None;self.setToolTip("");self.update()

    def resizeEvent(self,e):
        if e.oldSize().width()!=e.size().width():self.layout_periods()
        super().resizeEvent(e)

    def calendar_edges(self):
        if not self.edges:
            # Give every model space for its bars. The remaining width follows elapsed months.
            left=47;available=max(1,self.width()-left-49)
            scale=min(1,available*.82/max(1,sum(self.required)))
            extra=(available-scale*sum(self.required))/len(self.required)
            self.edges=list(accumulate((v*scale+extra for v in self.required),initial=float(left)))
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
        self.points=[];self.bars=[];c=theme()
        if not self.display:
            textline(p,self.rect(),"暂无可定位的拍摄月份，仍可在下方查看数量和分数",c.muted,13,align=CENTER);return
        top,bottom=29,self.height()-47;edges=self.calendar_edges();left,right=edges[0],edges[-1]
        drag=self.start is not None and abs(self.start-self.cursor_x)>5
        span=tuple(sorted((self.inverse(self.start),self.inverse(self.cursor_x)))) if drag else self.span
        if span and span[0]<=self.hi and span[1]>=self.lo:
            a,b=edges[max(span[0],self.lo)-self.lo],edges[min(span[1],self.hi)-self.lo+1]
            p.fillRect(QRectF(a,top,b-a,bottom-top),QColor(c.brush))
            p.setPen(QPen(QColor(c.faded),1))
            for x in (a,b):p.drawLine(QPointF(x,top),QPointF(x,bottom))
        counts=[k for k in ("n","rolls") if k in self.layers];score="average" in self.layers
        peak=max((len(s["ids"] if key=="n" else s["rolls"]) for m in self.display.values() for s in m["stocks"] for key in counts),default=1)
        _,ceiling,ticks=axis_range([peak],"n",True)
        combined=self.monthly or self.step>1
        averages=[m["average"] for m in self.display.values()] if combined else [r["average"] for m in self.display.values() for s in m["stocks"] for r in s["rolls"]]
        base,limit,stars=axis_range(averages,"average")
        for is_score,enabled,values,minimum,maximum in ((True,score,stars,base,limit),(False,bool(counts),ticks,0,ceiling)):
            if not enabled:continue
            caption="均分 / 星" if is_score else "数量 / "+("张、卷" if len(counts)==2 else "张" if counts==["n"] else "卷")
            tx=left-39 if is_score else right-90
            align=Qt.AlignLeft|Qt.AlignVCenter if is_score else Qt.AlignRight|Qt.AlignVCenter
            textline(p,QRectF(tx,0,127,19),caption,c.accent if is_score else c.muted,10,align=align)
            for v in values:
                y=bottom-(bottom-top)*(v-minimum)/(maximum-minimum)
                grid=is_score or not score
                p.setPen(QPen(QColor(c.line if not v or not grid else c.grid),1))
                p.drawLine(QPointF(left if grid else right-3,y),QPointF(right+(0 if is_score else 4),y))
                rect=QRectF(0,y-9,left-8,18) if is_score else QRectF(right+8,y-9,40,18)
                textline(p,rect,f"{v:g}",c.muted,10,align=Qt.AlignRight|Qt.AlignVCenter if is_score else Qt.AlignLeft|Qt.AlignVCenter)
        last=None;last_month=None;unrated_gap=False;segments=[];labels=[];period_labels=[]
        value_metrics=QFontMetrics(font(10,QFont.Medium));score_metrics=QFontMetrics(font(11,QFont.DemiBold))
        # Label long gaps without inventing observations or crowding actual month labels.
        dated=list(self.display) if self.step==1 else []
        for a,b in zip(dated,dated[1:]):
            prev=self.project(a);end=self.project(b)
            for n in range(a+1,b):
                x=self.project(n)
                if x-prev<84 or end-x<84:continue
                textline(p,QRectF(x-38,bottom+23,76,21),month_text(n),c.muted,10,align=CENTER);prev=x
        for n,m in self.display.items():
            a,b=edges[n-self.lo],edges[self.ends[n]-self.lo+1];center=(a+b)/2
            active=not self.span or self.span[0]<=n<=self.span[1]
            period=period_name(n,self.ends[n],self.step)
            tw=min(right-left,score_metrics.horizontalAdvance(period)+5)
            px=max(left,min(right-tw,center-tw/2))
            period_labels.append((QRectF(px,bottom+23,tw,21),period,active))
            widths=self.widths[n]
            factor=min(2,(b-a)/sum(widths));pos=center-sum(widths)*factor/2
            scores=[]
            for s,needed in zip(m["stocks"],widths):
                slot=needed*factor;x=pos+slot/2;pos+=slot
                name=compact_model(s["model"]) or "未识别型号"
                p.save();p.setOpacity(1 if active else .35)
                if counts and slot>45:
                    textline(p,QRectF(x-slot/2+2,bottom+3,slot-4,19),name,c.muted,10,align=CENTER)
                bw=min(34,slot*.29);gap=min(6,bw*.25)
                quantities=f'{len(s["ids"])} 张 · {len(s["rolls"])} 卷'
                for j,key in enumerate(counts):
                    value=len(s["ids"] if key=="n" else s["rolls"])
                    bx=x+(j-(len(counts)-1)/2)*(bw+gap);height=(bottom-top)*value/ceiling
                    bar=QRectF(bx-bw/2,bottom-height,bw,height);unit="张" if key=="n" else "卷"
                    color=getattr(c,LAYERS[key][1]);rounded(p,bar,min(3,height/2),color)
                    # Include the value label in the target so a one-roll column is easy to open.
                    hit=bar.adjusted(-1,-value_metrics.height()-2,1,0)
                    if active:self.bars.append((hit,key,f'{period} · {name} · {quantities}',s["ids"]))
                    if bw>=15:
                        text=str(value)+unit;tw=value_metrics.horizontalAdvance(text)+4;th=value_metrics.height()+1
                        labels.append((QRectF(bx-tw/2,bar.top()-th-1,tw,th),text,color,active))
                p.restore()
                if not combined:
                    rolls=s["rolls"]
                    for j,r in enumerate(rolls):
                        dx=(j-(len(rolls)-1)/2)*min(39,slot*.86/len(rolls))
                        scores.append((x+dx,r,r["name"]))
            if combined:scores=[(center,m,period)]
            if score:
                for x,r,title in scores:
                    if r["average"] is None:unrated_gap=True;continue
                    pt=QPointF(x,bottom-(bottom-top)*(r["average"]-base)/(limit-base))
                    if last is not None:segments.append((last,pt,unrated_gap or n-self.ends[last_month]>1,active))
                    last,last_month,unrated_gap=pt,n,False
                    mark=f'{r["average"]:.2f}'
                    tip=f'{title} · 均分 {mark} 星 · {len(r["rated"])} 张已评'+(" · 目录推测月份" if r["inferred"] else "")
                    self.points.append((pt,tip,r["rated"],r["inferred"],active,mark))
        # Allow a partial final period to label its endpoint without overlapping its neighbor.
        last_right=-1000
        for i,(rect,period,active) in enumerate(period_labels):
            if rect.left()<last_right+4:continue
            if 0<i<len(period_labels)-1 and rect.right()+4>period_labels[-1][0].left():continue
            textline(p,rect,period,c.ink if active else c.muted,11,QFont.DemiBold,CENTER);last_right=rect.right()
        # Keep the score line above every bar, including the next month's columns.
        for a,b,gap,active in segments:
            p.setPen(QPen(QColor(c.accent if active else c.faded),2.1,Qt.DashLine if gap else Qt.SolidLine));p.drawLine(a,b)
        occupied=[QRectF(pt.x()-7,pt.y()-7,14,14) for pt,*_ in self.points]
        for rect,value,color,active in labels:
            if any(rect.intersects(other) for other in occupied):continue
            p.save();p.setOpacity(1 if active else .45);textline(p,rect,value,color,10,QFont.Medium,CENTER);p.restore()
            occupied.append(rect)
        for pt,tip,ids,inferred,active,mark in self.points:
            color=c.accent if active else c.faded
            p.setBrush(QColor(c.panel if inferred else color));p.setPen(QPen(QColor(color),2));p.drawEllipse(pt,4.6,4.6)
            tw=score_metrics.horizontalAdvance(mark)+4;th=score_metrics.height()+1
            for rect in (QRectF(pt.x()+7,pt.y()-th-3,tw,th),QRectF(pt.x()-tw-5,pt.y()-th-3,tw,th),QRectF(pt.x()+7,pt.y()+2,tw,th)):
                if rect.left()<left or rect.right()>right or any(rect.intersects(other) for other in occupied):continue
                textline(p,rect,mark,color,11,QFont.DemiBold,CENTER);occupied.append(rect);break
        if not self.layers or (score and not counts and not self.points):
            textline(p,QRectF(left,top,right-left,bottom-top),"勾选上方指标即可显示" if not self.layers else "当前时间线没有已评分照片",c.muted,13,align=CENTER)

    def hit(self,pos):
        for pt,tip,ids,_,active,_ in reversed(self.points):
            if active and (pt-pos).manhattanLength()<12:return tip,ids
        return next(((tip,ids) for rect,_,tip,ids in self.bars if rect.contains(pos)),None)

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton and self.months:self.start=self.cursor_x=e.position().x()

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
        if abs(x-start)>5:self.brushed.emit(tuple(sorted((self.inverse(start),self.inverse(x)))))
        else:
            hit=self.hit(e.position())
            if hit:self.drill.emit(*hit)
        self.update()
