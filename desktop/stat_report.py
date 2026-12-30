"""A printable view of the current statistics. Only figures and their data go on the sheet."""
from math import ceil

from PySide6.QtCore import QPointF,QRectF,Qt
from PySide6.QtGui import QColor,QFont,QFontMetrics,QImage,QPainter,QPen,QTextLayout,QTextOption

from .appearance import theme
from .catalog import measures
from .chart_scale import SINGLE_ROLL,TIMELINE_GRAINS,period_step
from .costs import PLANS,grouped,ledger,money,savings,totals
from .panel_chart import GroupChart
from .panels import CHART_METRICS,DIMENSIONS,describe,detail_results,detail_spec,format_value
from .stat_scope import period_text
from .stocks import compact_model
from .studio import font,icon,rounded,textline
from .timeline import LAYERS,Timeline,calendar_data


MODULES={"quantity":"数量","score":"分数","cost":"花费"}
WIDTH,MARGIN,PAD,SCALE=720,30,20,2
INNER=WIDTH-2*(MARGIN+PAD)
PLOT_SCALE=1.20
LEFT=Qt.AlignLeft|Qt.AlignVCenter
RIGHT=Qt.AlignRight|Qt.AlignVCenter


class Report:
    def __init__(self,stats):
        view=stats.overview_view;panel=stats.saved.get(stats.panel_select.currentData())
        frames=stats.visible_photos;self.policy=stats.policy();self.charts={};self.cameras={}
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
            self.charts[self.panel_module]=(dict(plot.spec),list(plot.rows),plot.category_axis)
            dim=view["cost_dimension"]
            visible=[r for r in grouped(entries,dim) if r["key"] not in view["cost_hidden"].get(dim,())]
            self.charts["cost"]=(dict(dimension=dim,metric="cost",chart=view["cost_chart"]),visible,True)
        else:
            entries=stats.cost.entries;self.cost=stats.cost.total;self.saving=stats.cost.saving
            self.months,self.undated=stats.plot.months,stats.plot.undated
            plot=stats.cost.plot
            self.charts["cost"]=(dict(plot.spec),list(plot.rows),True)
        for key,prefix,card in (("quantity","detail_",stats.quantity),("score","score_",stats.scores)):
            if key in self.charts:continue
            spec=detail_spec(view,prefix);dim=spec["dimension"];camera=view[prefix+"camera"]
            if dim=="camera" and camera is not None:self.cameras[key]=camera.replace("|"," › ") or "未填拍摄相机"
            if panel:
                _,rows=detail_results(spec,rolls,frames,self.policy,camera)
                rows=[r for r in rows if r["key"] not in view[prefix+"hidden"].get(dim,())]
            else:rows=card.plot.rows
            self.charts[key]=(spec,list(rows),True)
        self.summary=measures(frames,*self.policy[:2])
        self.empty_rolls=sum(not r["ids"] for r in entries)
        self.parts=[self.cost[key] if any(r[key] is not None for r in entries) else None for key in ("film","lab")]
        self.amount=money(self.cost["total"]) if not entries or any(v is not None for v in self.parts) else "待核价"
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


def wrap(value,width):
    if not value:return []
    face=font(14,scaled=False);layout=QTextLayout(value,face);option=QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere);layout.setTextOption(option);layout.beginLayout()
    lines=[];encoded=value.encode("utf-16-le")
    while len(lines)<3:
        line=layout.createLine()
        if not line.isValid():break
        line.setLineWidth(width);start=line.textStart();end=start+line.textLength()
        # QTextLayout offsets use UTF-16 (roll names can contain emoji).
        part=encoded[2*start:2*end].decode("utf-16-le")
        lines.append(part.strip())
        if len(lines)==3 and end*2<len(encoded):lines[-1]=lines[-1][:-1]+"…"
    layout.endLayout();return lines


class TimelineFigure:
    def __init__(self,report):
        self.plot=t=Timeline();t.resize(round(INNER/PLOT_SCALE),175)
        step=report.step;count=len(report.undated)+sum(map(len,report.months.values()))
        if report.months:
            a,b=report.span or (min(report.months),max(report.months))
            readable=period_step(range(a,b+1),INNER-60,36)
            if step!=SINGLE_ROLL or count>30 or readable>1:step=max(step,readable)
        elif step==SINGLE_ROLL and count>30:step=1
        t.set_data(report.months,report.undated,report.span);t.show_layers(report.layers,step)
        self.note=TIMELINE_GRAINS.get(step,"按半年" if step==6 else f"每 {step//12} 年")
        if step!=report.step:self.note+="汇总"
        self.single=step==SINGLE_ROLL
        if self.single:self.note+=" · 型号着色"
        score="average" in t.layers and any(r["rated"] for g in t.periods for r in g.rows)
        counts=tuple(k for k in ("n","rolls") if k in t.layers)
        self.empty="暂无照片" if not t.periods else "未显示时间线指标" if not t.layers else "暂无已评分照片" if not counts and not score else ""
        self.tracks=[]
        if score:self.tracks.append((("average",),96 if counts else 152,not counts))
        if counts:self.tracks.append((counts,(138 if self.single else 122) if score else 154,True))
        self.height=68 if self.empty else sum(20+ceil(h*PLOT_SCALE) for _,h,_ in self.tracks)

    def draw(self,p):
        c=theme()
        if self.empty:text(p,0,0,INNER,self.height,self.empty,15,c.muted,align=Qt.AlignCenter);return
        y=0;t=self.plot
        for keys,h,dates in self.tracks:
            x=0
            for k in keys:
                name,role=LAYERS[k]
                if not self.single:
                    color=QColor(getattr(c,role))
                    if k=="average":
                        p.setPen(QPen(color,2));p.drawLine(QPointF(x,y+8),QPointF(x+16,y+8))
                        p.setBrush(color);p.drawEllipse(QPointF(x+8,y+8),3,3)
                    else:rounded(p,QRectF(x,y+3,12,10),2,color)
                text(p,x+(0 if self.single else 21),y-4,72,24,"均分 / 星" if k=="average" else name,13,c.muted);x+=70
            t.setFixedSize(round(INNER/PLOT_SCALE),h);t.show_layers(keys,t.step)
            p.save();p.translate(0,y+20);p.scale(PLOT_SCALE,PLOT_SCALE);t.draw(p,dates=dates,axis_titles=False);p.restore()
            y+=20+ceil(h*PLOT_SCALE)


class GroupFigure:
    """Reuse the chart painters, with labelled horizontal bars in place of hover-only stock icons."""
    LIMIT=7

    def __init__(self,report,key):
        spec,rows,category=report.charts[key];dim=spec["dimension"];metric=spec["metric"];kind=spec["chart"]
        self.note="按"+DIMENSIONS[dim]+" · "+CHART_METRICS[metric]
        if key in report.cameras:self.note+=" · "+report.cameras[key]
        self.qualifier=""
        if metric=="rate":self.qualifier=f"≥ {report.policy[0]} 星 / "+("全部照片" if report.policy[1] else "已评照片")
        if dim in ("place","theme") and metric in ("n","rolls","five"):self.qualifier="按分组计数"
        self.rank=kind=="rank" or kind=="bar" and dim not in ("month","rating")
        self.metric=metric;self.dim=dim;self.plot=None
        if len(rows)>self.LIMIT and not (dim=="month" and kind in ("line","bar")):
            if kind=="pie":
                rest=rows[self.LIMIT-1:]
                rows=rows[:self.LIMIT-1]+[dict(label=f"其余 {len(rest)} 组",value=sum(r["value"] or 0 for r in rest),plot_ids=[])]
            else:
                self.qualifier=" · ".join(filter(None,(self.qualifier,f"前 {self.LIMIT} / {len(rows)} 组")))
                rows=rows[:self.LIMIT]
        self.rows=rows
        self.empty=("无显示分组" if not rows else "暂无已核金额" if metric=="cost" and all(r["value"] is None for r in rows)
                    else "暂无可计数值" if all(r["value"] is None for r in rows) else "")
        if kind=="pie" and rows and not any(r["value"] for r in rows):self.empty=self.empty or "合计为 0"
        if kind=="line" and not category and not any(r["key"] and r["value"] is not None for r in rows):self.empty="暂无可定位的数值"
        if self.empty:self.height=66
        elif self.rank:self.height=6+len(rows)*30
        else:
            t=self.plot=GroupChart(False,category_axis=category);w=round(INNER/PLOT_SCALE)
            t.resize(w,160);t.populate(spec,rows)
            h=t.preferred_height(w) if kind=="pie" else 162
            t.setFixedSize(w,h);t.fit_periods();self.height=ceil(h*PLOT_SCALE)

    def draw(self,p):
        c=theme()
        if self.empty:text(p,0,0,INNER,self.height,self.empty,15,c.muted,align=Qt.AlignCenter);return
        if self.plot:
            t=self.plot;p.save();p.scale(PLOT_SCALE,PLOT_SCALE)
            {"line":t.line,"bar":t.columns,"pie":t.pie}[t.spec["chart"]](p);p.restore();return
        peak={"average":5,"rate":100}.get(self.metric) or max([1]+[r["value"] or 0 for r in self.rows])
        names=[compact_model(r["label"]) if self.dim=="model" else r["label"] for r in self.rows]
        label_w=min(242,max(84,max(QFontMetrics(font(15,scaled=False)).horizontalAdvance(n) for n in names)+14))
        values=[format_value(self.metric,r["value"]) for r in self.rows]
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
        self.group=g=GroupFigure(report,"cost");self.note=g.note if g.rows else "花费构成";self.qualifier=g.qualifier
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
    hero_y=104+len(scope)*21;start=hero_y+112+20
    blocks=[("timeline","拍摄时间线",TimelineFigure(report))]
    for key in MODULES:
        if key in modules:blocks.append((key,{"quantity":"数量明细","score":"分数明细","cost":"花费明细"}[key],
                                         CostFigure(report) if key=="cost" else GroupFigure(report,key)))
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
        rounded(p,QRectF(MARGIN,hero_y,WIDTH-2*MARGIN,112),13,c.panel,c.line)
        s=report.summary;t=report.cost
        summaries=(("平均评分",format_value("average",s["average"]),"星",f'{s["rated"]:,} 张已评 · {s["five"]:,} 张五星',c.accent),
                   ("照片数量",f'{s["n"]:,}',"张",f'{t["count"]:,} 卷'+(f' · {report.empty_rolls} 卷无照片' if report.empty_rolls else ""),c.frames),
                   ("已计花费",report.amount,"",f'{t["missing"]} 卷待核价' if t["missing"] else
                    "平均每卷 "+money(round(t["total"]/t["count"])) if t["count"] else "0 卷",c.ink))
        width=(WIDTH-2*MARGIN)/3
        for i,(name,val,unit,sub,ink) in enumerate(summaries):
            x=MARGIN+i*width+18
            if i:
                p.setPen(QPen(QColor(c.line),1));p.drawLine(QPointF(x-18,hero_y+19),QPointF(x-18,hero_y+93))
            text(p,x,hero_y+11,width-32,23,name,15,c.muted,QFont.Medium)
            text(p,x,hero_y+32,width-32,46,val+(" "+unit if unit and val!="—" else ""),32,ink,QFont.DemiBold,fit=True)
            text(p,x,hero_y+77,width-32,24,sub,13,c.muted)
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
