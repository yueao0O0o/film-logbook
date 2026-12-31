"""A printable view of the current statistics. Only figures and their data go on the sheet."""
from collections import Counter
from itertools import chain
from math import ceil
from typing import NamedTuple,Optional

from PySide6.QtCore import QPointF,QRectF,Qt
from PySide6.QtGui import QColor,QFont,QFontMetrics,QImage,QPainter,QPen,QTextLayout,QTextOption

from .appearance import theme
from .catalog import labels,measures,shooting_cameras
from .chart_scale import SINGLE_ROLL,TIMELINE_GRAINS,axis_range,period_step
from .costs import PLANS,grouped,ledger,money,savings,totals
from .panel_chart import GroupChart
from .panels import DIMENSIONS,compute,describe,format_value,fresh
from .stat_scope import period_text
from .stocks import compact_model
from .studio import font,icon,rounded,stock_icon,textline
from .timeline import LAYERS,Timeline,calendar_data


MODULES={"quantity":"数量","score":"分数","cost":"花费"}
WIDTH,MARGIN,PAD,SCALE=720,30,20,2
INNER=WIDTH-2*(MARGIN+PAD)
PLOT_SCALE=1.20
LEFT=Qt.AlignLeft|Qt.AlignVCenter
RIGHT=Qt.AlignRight|Qt.AlignVCenter


class Highlight(NamedTuple):
    title:str
    value:str
    detail:str
    badge:str=""


class BestRoll(NamedTuple):
    model:str
    kind:str
    period:str
    places:tuple
    average:float
    five:int
    ties:int


class Highlights(NamedTuple):
    stock:Highlight
    best:Optional[BestRoll]
    camera:Highlight


def featured_stats(stocks,calendar,frames,rollmap):
    def tie(n):return f" · 并列 {n}" if n>1 else ""
    known=[r for r in stocks if r["key"] and r["m"]["n"]]
    if known:
        winner=min(known,key=lambda r:(-r["m"]["n"],r["label"]))
        m=winner["m"];tied=sum(r["m"]["n"]==m["n"] for r in known)
        stock=Highlight("最爱的胶卷",winner["label"],f'{m["n"]:,} 张 · {m["rolls"]} 卷'+tie(tied),winner["key"])
    else:stock=Highlight("最爱的胶卷","—","无已识别型号")
    rated=[r for r in calendar if r["rated"]]
    best=None
    if rated:
        winner=min(rated,key=lambda r:(-r["average"],-len(r["rated"]),r["name"],r["id"]))
        roll=rollmap[winner["id"]];photos=[p for p in frames if p["rid"]==winner["id"]]
        places=sorted({place for p in photos for place in labels(p,"地点")})
        # Lightroom can record both a parent and its more specific location.
        leaves=tuple(place for place in places if not any(other.startswith(place+"|") for other in places))
        period=roll["month"]
        if winner["inferred"]:
            period=" 至 ".join(filter(None,(roll["hint"],roll["hint_end"])))+"（目录推测）"
        best=BestRoll(roll["film_model"],roll["film_kind"],period,leaves,winner["average"],
                      sum(p["rating"]==5 for p in photos),sum(r["average"]==winner["average"] for r in rated))
    cameras=Counter(v for p in frames for v in shooting_cameras(p,rollmap[p["rid"]]))
    if cameras:
        name=min(cameras,key=lambda k:(-cameras[k],k));n=cameras[name]
        camera=Highlight("最常用相机",name.replace("|"," › "),f"{n:,} 张照片"+tie(sum(v==n for v in cameras.values())))
    else:camera=Highlight("最常用相机","—","未记录")
    return Highlights(stock,best,camera)


class Report:
    def __init__(self,stats):
        view=stats.overview_view;panel=stats.saved.get(stats.panel_select.currentData())
        frames=stats.visible_photos;policy=stats.policy();self.cameras={}
        self.title=panel["name"] if panel else "拍摄统计"
        self.panel_module=None
        if panel:
            # Groups can overlap (places / themes). Even hidden chart groups still belong to the totals.
            ids={pid for r in stats.custom.rows for pid in r["ids"]}
            frames=[p for p in frames if p["id"] in ids];rids={p["rid"] for p in frames}
            rolls=[r for r in stats.rolls if r["id"] in rids]
            self.months,self.undated=calendar_data(rolls,frames,stats.dates)
            entries=ledger(rolls,frames,stats.cost_cfg);self.cost=totals(entries)
            self.saving=savings(entries,stats.cost_cfg,view["cost_plan"])
            plot=stats.custom.chart
            self.panel_module="score" if plot.spec["metric"] in ("five","rate","average") else "quantity"
            dim=view["cost_dimension"]
            visible=[r for r in grouped(entries,dim) if r["key"] not in view["cost_hidden"].get(dim,())]
            self.cost_chart=(dict(dimension=dim,metric="cost",chart=view["cost_chart"]),visible)
        else:
            entries=stats.cost.entries;self.cost=stats.cost.total;self.saving=stats.cost.saving
            self.months,self.undated=stats.plot.months,stats.plot.undated
            plot=stats.cost.plot
            self.cost_chart=(dict(plot.spec),list(plot.rows))
        rollmap={r["id"]:r for r in stats.rolls}
        spec=dict(fresh(),dimension="model",metric="n")
        self.summary,stocks=compute(spec,stats.rolls,frames,*policy)
        empty=[rollmap[e["rid"]] for e in entries if not e["ids"]];self.empty_rolls=len(empty)
        if empty:
            by_model={r["key"]:r for r in stocks}
            for roll in empty:
                model=roll["film_model"]
                if model not in by_model:
                    row=dict(key=model,label=model or "未识别型号",m=dict(measures(()),rolls=0))
                    stocks.append(row);by_model[model]=row
                by_model[model]["m"]["rolls"]+=1
        self.highlights=featured_stats(stocks,chain(chain.from_iterable(self.months.values()),self.undated),frames,rollmap)
        # Share the complete set of stocks, independently of the interactive charts' axes and hidden groups.
        # An explicitly selected camera still restricts that detail's source photos.
        self.stock_rows={}
        by_camera={None:stocks}
        for key,prefix in (("quantity","detail_"),("score","score_")):
            camera=view[prefix+"camera"] if view[prefix+"dimension"]=="camera" and key!=self.panel_module else None
            if camera is not None:self.cameras[key]=camera.replace("|"," › ") or "未填拍摄相机"
            if camera not in by_camera:
                rule=dict(field="camera",op="eq" if camera else "empty",value=camera)
                _,by_camera[camera]=compute(dict(spec,groups=[dict(join="all",rules=[rule])]),stats.rolls,frames,*policy)
            key_fn=(lambda r:(-r["m"]["n"],r["label"])) if key=="quantity" else (
                lambda r:(r["m"]["average"] is None,-(r["m"]["average"] or 0),-r["m"]["rated"],r["label"]))
            self.stock_rows[key]=sorted(by_camera[camera],key=key_fn)
        self.parts=[self.cost[key] if any(r[key] is not None for r in entries) else None for key in ("film","lab")]
        self.amount=money(self.cost["total"]) if not entries or any(v is not None for v in self.parts) else "待核价"
        n=self.summary["n"]
        self.frame_cents=(self.cost["total"]+n//2)//n if n and any(v is not None for v in self.parts) else None
        self.plan=PLANS[view["cost_plan"]];self.span=stats.span
        self.step=view["timeline_step"];self.layers=tuple(k for k in LAYERS if k in view["layers"])
        entry_dates=[stats.dates[r["rid"]] for r in entries];dates=[n for n in entry_dates if n is not None]
        self.period=period_text(self.span or ((min(dates),max(dates)) if dates else None))
        if entries and not dates and not self.span:self.period="月份未知"
        scope=[]
        selected=None if view["roll_ids"] is None else set(view["roll_ids"])
        if panel and panel["spec"].get("roll_ids") is not None:
            fixed=set(panel["spec"]["roll_ids"]);selected=fixed if selected is None else selected&fixed
        if selected is not None:
            names=[r["name"] for r in stats.rolls if r["id"] in selected]
            scope.append(names[0] if len(names)==1 else f"选定 {len(names)} 卷")
        scope.extend(stats.photo_conditions)
        if panel and panel["spec"]["groups"]:scope.append(describe(panel["spec"],stats.rolls))
        if dates and None in entry_dates:scope.append("含月份未知的胶卷")
        self.scope="  ·  ".join(scope)


def text(p,x,y,w,h,value,size,color,weight=QFont.Normal,align=LEFT,fit=False):
    if fit:
        while size>13 and QFontMetrics(font(size,weight,scaled=False)).horizontalAdvance(str(value))>w:size-=1
    textline(p,QRectF(x,y,w,h),value,color,size,weight,align,scaled=False)


def wrap(value,width,px=14,weight=QFont.Normal,limit=3):
    if not value:return []
    value=" ".join(str(value).splitlines())
    face=font(px,weight,scaled=False);layout=QTextLayout(value,face);option=QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere);layout.setTextOption(option);layout.beginLayout()
    lines=[];encoded=value.encode("utf-16-le")
    while limit is None or len(lines)<limit:
        line=layout.createLine()
        if not line.isValid():break
        line.setLineWidth(width);start=line.textStart();end=start+line.textLength()
        # QTextLayout offsets use UTF-16 (roll names can contain emoji).
        part=encoded[2*start:2*end].decode("utf-16-le")
        lines.append(part.strip())
        if len(lines)==limit and end*2<len(encoded):lines[-1]=lines[-1][:-1]+"…"
    layout.endLayout();return lines


def draw_badge(p,model,rect):
    badge=stock_icon(model)
    if badge.isNull():badge=icon("film","muted",32)
    badge.paint(p,rect.toRect())


class OverviewFigure:
    def __init__(self,report):
        self.report=report;self.width=WIDTH-2*MARGIN;self.items=[]
        for item in (report.highlights.stock,report.highlights.camera):
            room=self.width/2-36-(56 if item.badge else 0)
            size=next((n for n in (18,17,16) if QFontMetrics(font(n,QFont.DemiBold,scaled=False)).horizontalAdvance(item.value)<=room-2),18)
            lines=wrap(item.value,room-2,size,QFont.DemiBold,limit=None)
            self.items.append((item,lines,size))
        self.pair_height=58+23*max(len(lines) for _,lines,_ in self.items)
        best=report.highlights.best;best_height=61
        if best:
            self.best_x=85;self.best_w=self.width-self.best_x-18
            self.model_lines=wrap(best.model or "型号未记录",self.best_w-2,19,QFont.DemiBold,limit=None)
            locations="、".join(v.replace("|"," › ") for v in best.places) or "地点未记录"
            self.where_lines=wrap((best.period or "拍摄时间未记录")+"  ·  "+locations,self.best_w-2,14,limit=None)
            best_height=67+25*len(self.model_lines)+20*len(self.where_lines)
        self.height=101+self.pair_height+best_height

    def draw(self,p):
        c=theme();r=self.report;s=r.summary;t=r.cost
        rounded(p,QRectF(0,0,self.width,self.height),13,c.panel,c.line)
        metrics=(("平均评分",format_value("average",s["average"])+(" 星" if s["rated"] else ""),
                  f'已评 {s["rated"]:,} · 五星 {s["five"]:,}',c.accent),
                 ("照片数量",f'{s["n"]:,} 张',f'{t["count"]:,} 卷'+(f' · {r.empty_rolls} 卷无照片' if r.empty_rolls else ""),c.frames),
                 ("已计花费",r.amount,f'{t["missing"]} 卷待核价' if t["missing"] else "平均每卷 "+money(round(t["total"]/t["count"])) if t["count"] else "0 卷",c.ink),
                 ("单次快门成本",f"¥{r.frame_cents/100:,.2f}" if r.frame_cents is not None else "—","已计花费 ÷ 入库张数",c.ink))
        def rule(x1,y1,x2,y2):
            p.setPen(QPen(QColor(c.line),1));p.drawLine(QPointF(x1,y1),QPointF(x2,y2))
        w=self.width/4
        for i,(caption,value,detail,color) in enumerate(metrics):
            x=i*w+15
            if i:rule(i*w,16,i*w,84)
            text(p,x,10,w-25,23,caption,14,c.muted,QFont.Medium)
            text(p,x,31,w-25,39,value,28,color,QFont.DemiBold,fit=True)
            text(p,x,70,w-25,22,detail,12,c.muted,fit=True)
        y=101;w=self.width/2;rule(15,y,self.width-15,y);rule(w,y+12,w,y+self.pair_height-12)
        for j,(item,lines,size) in enumerate(self.items):
            x=w*j+16
            text(p,x,y+7,w-32,20,item.title,14,c.muted,QFont.Medium)
            offset=56 if item.badge else 0
            if item.badge:draw_badge(p,item.badge,QRectF(x,y+26,48,38))
            for k,line in enumerate(lines):text(p,x+offset,y+27+k*23,w-32-offset,24,line,size,c.ink,QFont.DemiBold)
            text(p,x+offset,y+28+23*len(lines),w-32-offset,21,item.detail,13,c.frames if item.badge else c.muted)

        y+=self.pair_height;rule(15,y,self.width-15,y);best=r.highlights.best
        title="最高分的卷"+(f" · 并列 {best.ties} 卷" if best and best.ties>1 else "")
        text(p,16,y+7,self.width/2,21,title,14,c.muted,QFont.Medium)
        if not best:
            text(p,16,y+29,self.width-32,23,"暂无评分",16,c.muted);return
        text(p,self.width/2,y+7,self.width/2-18,21,best.kind or "种类未记录",14,c.muted,align=RIGHT)
        draw_badge(p,best.model,QRectF(16,y+29,59,47))
        x=self.best_x;w=self.best_w;pos=y+29
        for line in self.model_lines:
            text(p,x,pos,w,25,line,19,c.ink,QFont.DemiBold);pos+=25
        for line in self.where_lines:
            text(p,x,pos+1,w,20,line,14,c.muted);pos+=20
        text(p,x,pos+5,w,24,f"均分 {best.average:.2f} 星  ·  {best.five:,} 张五星",16,c.accent,QFont.DemiBold)


class StockList:
    """A variable-height table: every in-scope stock and its complete name are printed."""
    def __init__(self,report,key):
        self.score=key=="score";self.rows=report.stock_rows[key]
        known=sum(bool(r["key"]) for r in self.rows)
        self.note=f'{known} 种型号'+(" + 未识别" if known<len(self.rows) else "")+" · "+("按均分降序" if self.score else "按张数降序")
        if key in report.cameras:self.note+=" · "+report.cameras[key]
        self.total=sum(r["m"]["n"] for r in self.rows)
        self.numbers=((INNER-220,64),(INNER-148,68),(INNER-74,74))
        self.name_x=65;self.name_width=self.numbers[0][0]-self.name_x-8
        self.layout=[];self.height=31
        for r in self.rows:
            lines=wrap(r["key"] or "未识别型号",self.name_width-2,15,limit=None)
            height=max(32,8+len(lines)*21)
            self.layout.append((lines,self.height,height));self.height+=height
        if not self.rows:self.height=59

    def draw(self,p):
        c=theme()
        if not self.rows:text(p,0,0,INNER,self.height,"暂无照片",15,c.muted,align=Qt.AlignCenter);return
        rounded(p,QRectF(0,0,INNER,27),5,c.alternate)
        text(p,5,0,26,27,"#",12,c.muted)
        text(p,self.name_x,0,self.name_width,27,"胶卷型号",13,c.muted,QFont.Medium)
        captions=("已评张数","五星张数","均分 ↓") if self.score else ("卷数","占比","张数 ↓")
        for (x,w),label in zip(self.numbers,captions):text(p,x,0,w-6,27,label,13,c.muted,QFont.Medium,RIGHT)
        for i,(r,(lines,y,h)) in enumerate(zip(self.rows,self.layout),1):
            if i>1:
                p.setPen(QPen(QColor(c.grid),.7));p.drawLine(QPointF(3,y),QPointF(INNER-3,y))
            text(p,4,y,26,h,f"{i:02}",12,c.accent if i==1 else c.muted)
            draw_badge(p,r["key"],QRectF(29,y+(h-24)/2,30,24))
            for j,line in enumerate(lines):
                text(p,self.name_x,y+(h-len(lines)*21)/2+j*21,self.name_width,21,line,15,c.ink)
            m=r["m"];values=((f'{m["rated"]:,}',f'{m["five"]:,}',format_value("average",m["average"]) if m["rated"] else "未评分")
                             if self.score else (str(m["rolls"]),f'{m["n"]/self.total:.1%}' if self.total else "—",f'{m["n"]:,}'))
            for j,((x,w),v) in enumerate(zip(self.numbers,values)):
                primary=j==2
                text(p,x,y,w-6,h,v,16 if primary else 14,(c.accent if self.score else c.frames) if primary else c.muted,
                     QFont.DemiBold if primary else QFont.Normal,RIGHT,fit=True)


class TimeBin(NamedTuple):
    label:str
    photos:int
    rolls:int
    average:Optional[float]
    inferred:bool
    dated:bool


class TimelineFigure:
    LEFT_GUTTER,RIGHT_GUTTER,SLOT=39,33,42

    def __init__(self,report):
        self.plot=t=Timeline()
        step=report.step;count=len(report.undated)+sum(map(len,report.months.values()))
        if report.months:
            a,b=report.span or (min(report.months),max(report.months))
            available=INNER-self.LEFT_GUTTER-self.RIGHT_GUTTER
            readable=period_step(range(a,b+1),available-(self.SLOT if report.undated else 0),self.SLOT)
            if step!=SINGLE_ROLL or count+b-a+1-len(report.months)>12 or readable>1:step=max(step,readable)
        elif step==SINGLE_ROLL and count>12:step=1
        self.photo_numbers="n" in report.layers
        t.set_data(report.months,report.undated,report.span);t.show_layers([k for k in ("average","rolls") if k in report.layers],step)
        self.note=TIMELINE_GRAINS.get(step,"按半年" if step==6 else f"每 {step//12} 年")
        if step!=report.step:self.note+="汇总"
        self.bins=[]
        for g in t.periods:
            name=g.label
            if g.start is not None:
                if step in (1,SINGLE_ROLL):name=f"{g.start%12+1}月" if t.lo//12==t.hi//12 else g.label[2:].replace("-",".")
                elif step==3:name=f"{g.start//12%100:02d} Q{g.start%12//3+1}"
            else:name="未知"
            if not g.rows:self.bins.append(TimeBin(name,0,0,None,False,g.start is not None))
            for r in g.rows:
                self.bins.append(TimeBin(r["name"] if step==SINGLE_ROLL else name,len(r["ids"]),r["rolls"],
                                         r["average"],r["inferred"],g.start is not None))
        self.scores="average" in t.layers and any(b.average is not None for b in self.bins)
        self.volumes="rolls" in t.layers
        self.empty="暂无照片" if not self.bins else "未显示时间线指标" if not report.layers else (
            "暂无已评分照片" if not (self.scores or self.volumes or self.photo_numbers) else "")
        self.number_rows=[]
        if self.volumes:self.number_rows.append(("卷数",[b.rolls for b in self.bins]))
        if self.photo_numbers:self.number_rows.append(("张数",[b.photos for b in self.bins]))
        self.height=64 if self.empty else (203 if self.scores or self.volumes else 28)+24*len(self.number_rows)

    def draw(self,p):
        c=theme()
        if self.empty:text(p,0,0,INNER,self.height,self.empty,15,c.muted,align=Qt.AlignCenter);return
        left,right,top=self.LEFT_GUTTER,INNER-self.RIGHT_GUTTER,37
        bottom=175 if self.scores or self.volumes else 0
        slot=(right-left)/len(self.bins);centers=[left+slot*(i+.5) for i in range(len(self.bins))]
        if self.scores:
            p.setPen(QPen(QColor(c.accent),2));p.drawLine(QPointF(0,9),QPointF(17,9))
            p.setBrush(QColor(c.panel));p.drawEllipse(QPointF(9,9),3,3)
            text(p,23,0,150,18,"均分（星）· 左轴",13,c.accent)
        if self.volumes:
            rounded(p,QRectF(INNER-85,3,12,11),2,c.rolls)
            text(p,INNER-71,0,71,18,"卷数 · 右轴",13,c.rolls,align=RIGHT)
        def axis(bounds,color,on_left,grid):
            low,high,ticks=bounds
            for value in ticks:
                y=bottom-(bottom-top)*(value-low)/(high-low)
                p.setPen(QPen(QColor(c.grid),1))
                p.drawLine(QPointF(left if grid else right-4,y),QPointF(right,y))
                text(p,0 if on_left else right+6,y-9,left-7 if on_left else 27,18,f"{value:g}",11,color,align=RIGHT if on_left else LEFT)
        if self.scores:
            score_axis=axis_range([b.average for b in self.bins],"average");axis(score_axis,c.accent,True,True)
        if self.volumes:
            roll_axis=axis_range([b.rolls for b in self.bins],"rolls",True);axis(roll_axis,c.rolls,False,not self.scores)
            ink=QColor(c.rolls);ink.setAlpha(106);bw=min(42,slot*.48)
            for x,b in zip(centers,self.bins):
                if b.rolls:
                    h=(bottom-top)*b.rolls/roll_axis[1];rounded(p,QRectF(x-bw/2,bottom-h,bw,h),min(3,h/2),ink)
        if self.scores:
            previous=None;points=[]
            for i,(x,b) in enumerate(zip(centers,self.bins)):
                if b.average is None:continue
                y=bottom-(bottom-top)*(b.average-score_axis[0])/(score_axis[1]-score_axis[0]);pt=QPointF(x,y)
                if previous and b.dated and self.bins[previous[0]].dated:
                    p.setPen(QPen(QColor(c.accent),2.1,Qt.DashLine if i>previous[0]+1 else Qt.SolidLine));p.drawLine(previous[1],pt)
                previous=(i,pt);points.append((pt,b))
            for j,(pt,b) in enumerate(points):
                p.setPen(QPen(QColor(c.accent),1.7));p.setBrush(QColor(c.panel if b.inferred else c.accent));p.drawEllipse(pt,3.6,3.6)
                if slot>=40:
                    valley=0<j<len(points)-1 and pt.y()>max(points[j-1][0].y(),points[j+1][0].y())
                    y=pt.y()+5 if valley and pt.y()+28<bottom else pt.y()-22
                    text(p,pt.x()-20,y,40,18,format_value("average",b.average),11,c.ink,QFont.DemiBold,Qt.AlignCenter)
        for x,b in zip(centers,self.bins):
            name=QFontMetrics(font(12,scaled=False)).elidedText(b.label,Qt.ElideMiddle,int(slot)-2)
            text(p,x-slot/2,bottom+2,slot,24,name,12,c.muted,align=Qt.AlignCenter)
        if self.number_rows:
            y=bottom+28;rounded(p,QRectF(0,y,INNER,24*len(self.number_rows)),5,c.alternate)
            for title,values in self.number_rows:
                text(p,5,y,34,24,title,12,c.muted,QFont.Medium)
                for x,n in zip(centers,values):text(p,x-slot/2,y,slot,24,f"{n:,}",13,c.ink,QFont.Medium,Qt.AlignCenter,fit=True)
                y+=24


class CostGroups:
    """The existing spending breakdown retains its chart choice and number of visible groups."""
    LIMIT=7

    def __init__(self,report):
        spec,rows=report.cost_chart;self.dim=spec["dimension"];kind=spec["chart"]
        self.note="按"+DIMENSIONS[self.dim]+" · 已计成本";self.qualifier="";self.plot=None
        if len(rows)>self.LIMIT:
            if kind=="pie":
                rest=rows[self.LIMIT-1:]
                rows=rows[:self.LIMIT-1]+[dict(label=f"其余 {len(rest)} 组",value=sum(r["value"] or 0 for r in rest),plot_ids=[])]
            else:
                self.qualifier=f"前 {self.LIMIT} / {len(rows)} 组"
                rows=rows[:self.LIMIT]
        self.rows=rows
        self.empty="无显示分组" if not rows else "暂无已核金额" if all(r["value"] is None for r in rows) else ""
        if kind=="pie" and rows and not any(r["value"] for r in rows):self.empty=self.empty or "合计为 0"
        if self.empty:self.height=66
        elif kind=="bar":self.height=6+len(rows)*30
        else:
            t=self.plot=GroupChart(False,category_axis=True);w=round(INNER/PLOT_SCALE)
            t.resize(w,160);t.populate(spec,rows)
            h=t.preferred_height(w);t.setFixedSize(w,h);self.height=ceil(h*PLOT_SCALE)

    def draw(self,p):
        c=theme()
        if self.empty:text(p,0,0,INNER,self.height,self.empty,15,c.muted,align=Qt.AlignCenter);return
        if self.plot:
            p.save();p.scale(PLOT_SCALE,PLOT_SCALE);self.plot.pie(p);p.restore();return
        peak=max([1]+[r["value"] or 0 for r in self.rows])
        names=[compact_model(r["label"]) if self.dim=="model" else r["label"] for r in self.rows]
        label_w=min(242,max(84,max(QFontMetrics(font(15,scaled=False)).horizontalAdvance(n) for n in names)+14))
        values=[format_value("cost",r["value"]) for r in self.rows]
        value_w=max(64,min(150,max(QFontMetrics(font(15,QFont.DemiBold,scaled=False)).horizontalAdvance(v) for v in values)+12))
        space=INNER-label_w-value_w
        for i,(r,name,value) in enumerate(zip(self.rows,names,values)):
            y=3+30*i
            text(p,0,y,label_w-9,26,name,15,c.ink)
            rounded(p,QRectF(label_w,y+10,space,7),3.5,c.grid)
            if r["value"]:rounded(p,QRectF(label_w,y+10,max(2,space*r["value"]/peak),7),3.5,c.series[i%len(c.series)])
            text(p,INNER-value_w,y,value_w,26,value,15,c.ink,QFont.DemiBold,RIGHT)


class CostFigure:
    def __init__(self,report):
        self.group=g=CostGroups(report);self.note=g.note if g.rows else "花费构成";self.qualifier=g.qualifier
        film,lab=report.parts;total=report.cost["total"]
        ratio=f"{film/total:.0%}" if total and film is not None else "—"
        rows=[dict(label=name,value=None if v is None else v/100,legend_value=money(v) if report.cost["count"] else "—")
              for name,v in (("胶卷费用",film),("冲洗 / 数字化",lab))]
        self.mix=t=GroupChart(False);w=round(INNER/PLOT_SCALE);t.resize(w,116)
        t.populate(dict(dimension="cost_part",metric="cost",chart="pie",title="花费构成",pie_center=ratio,
                        pie_caption="胶卷占比",legend_columns=1),rows)
        t.setFixedSize(w,t.preferred_height(w))
        self.mix_height=ceil(t.height()*PLOT_SCALE)+8;self.height=self.mix_height+(g.height if g.rows else 0)

    def draw(self,p):
        p.save();p.scale(PLOT_SCALE,PLOT_SCALE);self.mix.pie(p);p.restore()
        if self.group.rows:
            p.save();p.translate(0,self.mix_height);self.group.draw(p);p.restore()


def render_report(report,modules):
    """Render the full-resolution PNG source, independent of screen size, scroll offset and DPI."""
    c=theme();scope=wrap(report.scope,WIDTH-2*MARGIN)
    overview=OverviewFigure(report);hero_y=104+len(scope)*21;start=hero_y+overview.height+20
    blocks=[("timeline","拍摄时间线",TimelineFigure(report))]
    for key in MODULES:
        if key in modules:blocks.append((key,{"quantity":"数量明细","score":"分数明细","cost":"花费明细"}[key],
                                         CostFigure(report) if key=="cost" else StockList(report,key)))
    def block_height(key,fig):
        return 54+fig.height+17+(20 if getattr(fig,"qualifier","") else 0)+(43 if key=="cost" and report.saving["compared"] else 0)
    height=start+sum(block_height(key,f)+14 for key,_,f in blocks)+16
    image=QImage(WIDTH*SCALE,height*SCALE,QImage.Format_RGB32);image.fill(QColor(c.paper))
    p=QPainter(image)
    try:
        p.scale(SCALE,SCALE);p.setRenderHint(QPainter.Antialiasing);p.setRenderHint(QPainter.TextAntialiasing)
        icon("mark",size=24).paint(p,QRectF(MARGIN,24,21,21).toRect())
        text(p,MARGIN+30,20,270,28,"胶片手记   /   FILM LOGBOOK",13,c.muted,QFont.DemiBold)
        text(p,WIDTH-MARGIN-256,19,256,29,report.period,15,c.muted,align=RIGHT)
        text(p,MARGIN,51,WIDTH-2*MARGIN,46,report.title,33,c.ink,QFont.DemiBold)
        for i,s in enumerate(scope):text(p,MARGIN,96+21*i,WIDTH-2*MARGIN,21,s,14,c.muted)
        p.save();p.translate(MARGIN,hero_y);overview.draw(p);p.restore()
        y=start
        for key,name,fig in blocks:
            h=block_height(key,fig);x=MARGIN+PAD
            rounded(p,QRectF(MARGIN,y,WIDTH-2*MARGIN,h),13,c.panel,c.line)
            text(p,x,y+12,180,32,name,21,c.ink,QFont.DemiBold)
            text(p,x+174,y+14,INNER-174,30,fig.note,14,c.muted,align=RIGHT)
            pos=y+54
            p.save();p.translate(x,pos);p.setClipRect(QRectF(0,0,INNER,fig.height));fig.draw(p);p.restore()
            pos+=fig.height
            if getattr(fig,"qualifier",""):text(p,x,pos,INNER,20,fig.qualifier,13,c.muted);pos+=20
            if key=="cost" and report.saving["compared"]:
                a=report.saving;pos+=7;p.setPen(QPen(QColor(c.line),1));p.drawLine(QPointF(x,pos),QPointF(x+INNER,pos))
                text(p,x,pos+6,252,29,("翻拍节省  " if a["saved"]>=0 else "翻拍多花  ")+money(abs(a["saved"])),17,c.frames if a["saved"]>=0 else c.accent,QFont.DemiBold)
                text(p,x+250,pos+6,INNER-250,29,f'{a["compared"]} 卷 · 对照：{report.plan}',13,c.muted,align=RIGHT)
            y+=h+14
    finally:p.end()
    return image
