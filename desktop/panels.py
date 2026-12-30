"""Saved statistical views: match unique frames, then group their original ratings/tags."""
import re
from collections import defaultdict

from .catalog import labels,measures,shooting_cameras
from .stocks import CINESTILL_800T,REMOVED_SUFFIX,resolve
from .chart_scale import TIMELINE_GRAINS

FIELDS={"model":"胶卷型号","kind":"胶片大类","theme":"主题","place":"地点",
        "camera":"拍摄相机","format":"胶片规格","rating":"星级","month":"拍摄月份","roll":"胶卷","raw_stock":"原片胶卷标签"}
DIMENSIONS={k:v for k,v in FIELDS.items() if k!="raw_stock"}
METRICS={"n":"照片张数","rolls":"胶卷数","five":"五星张数","average":"平均星级","rate":"出片率"}
CHART_METRICS={**METRICS,"cost":"已计成本"}
CHARTS={"bar":"柱状图","line":"折线图","pie":"饼图","rank":"横向条形图"}
OPS={"eq":"等于","ne":"不等于","ge":"至少 / 不早于","le":"至多 / 不晚于","empty":"未填写"}
TAG={"theme":"主题","place":"地点","raw_stock":"胶卷"}
ROLL={"kind":"film_kind","model":"film_model","format":"film_format"}


def fresh():
    return dict(chart="bar",dimension="model",metric="n",roll_ids=None,join="all",groups=[])


QUANTITY_CHARTS=("bar","line","pie")
DETAIL_DIMENSIONS=("model","camera","roll","format","place","theme","month","rating")
SCORE_METRICS=("average","five","rate")
SCORE_CHARTS=("bar","line")
TIMELINE_MIN_HEIGHT=280
TIMELINE_MAX_HEIGHT=1600


def hidden_groups(groups):
    keys=groups.get("model",())
    if CINESTILL_800T+REMOVED_SUFFIX not in keys:return groups
    return dict(groups,model=sorted((set(keys)-{CINESTILL_800T+REMOVED_SUFFIX})|{CINESTILL_800T}))


def overview_spec(raw=None):
    raw=raw or {}
    chart=raw.get("detail_chart",raw.get("chart"))
    def choice(key,options):
        value=raw.get(key)
        return value if value in options else options[0]
    height=raw.get("timeline_height")
    span=raw.get("month_range")
    if not (isinstance(span,(list,tuple)) and len(span)==2 and all(type(n) is int for n in span) and 1900*12<=span[0]<=span[1]<2100*12):span=None
    return dict(roll_ids=raw.get("roll_ids"),layers=raw.get("layers",["average","n","rolls"]),
                timeline_height=max(TIMELINE_MIN_HEIGHT,min(TIMELINE_MAX_HEIGHT,height)) if type(height) is int else None,
                timeline_step=choice("timeline_step",tuple(TIMELINE_GRAINS)),month_range=span,
                detail_hidden=hidden_groups(raw.get("detail_hidden",{})),score_hidden=hidden_groups(raw.get("score_hidden",{})),
                detail_chart=chart if chart in QUANTITY_CHARTS else "bar",
                detail_dimension=choice("detail_dimension",DETAIL_DIMENSIONS),detail_metric=choice("detail_metric",("n","rolls")),
                score_dimension=choice("score_dimension",DETAIL_DIMENSIONS),score_metric=choice("score_metric",SCORE_METRICS),
                score_chart=choice("score_chart",SCORE_CHARTS),detail_camera=raw.get("detail_camera"),score_camera=raw.get("score_camera"),
                cost_dimension=choice("cost_dimension",("kind","model","roll")),cost_chart=choice("cost_chart",("bar","pie")),
                cost_hidden=raw.get("cost_hidden",{}),cost_plan=choice("cost_plan",("all_x5","cine_x5")))


def stock_fields(spec):
    """Keep previously saved version groups/rules and accept typed stock aliases."""
    def stock_rule(r):
        if r["field"] not in ("model","version"):return r
        value=resolve("",r["value"])["film_model"] if r["op"]!="empty" else ""
        return dict(r,field="model",value=value)
    return dict(spec,roll_ids=spec.get("roll_ids"),dimension="model" if spec["dimension"]=="version" else spec["dimension"],
                groups=[dict(g,rules=[stock_rule(r) for r in g["rules"]]) for g in spec["groups"]])


def chart_spec(base,chart=None):
    """Adapt just the display. The panel keeps its chosen grouping, metric and scope."""
    view=dict(base,chart=chart or base["chart"])
    if view["chart"]=="line" and view["dimension"] not in ("month","rating"):view["dimension"]="month"
    if view["chart"]=="pie" and view["metric"] in ("average","rate"):view["metric"]="n"
    return view


def stored_spec(spec):
    # Older clients render the stored chart axes directly (e.g. parse line keys as months).
    view=chart_spec(spec)
    axes={k:spec[k] for k in ("dimension","metric") if spec[k]!=view[k]}
    if axes:view["preferred_axes"]=axes
    return view


def load_spec(raw):
    spec=raw.copy();axes=spec.pop("preferred_axes",{});spec.update(axes)
    if "hidden_groups" in spec:spec["hidden_groups"]=hidden_groups(spec["hidden_groups"])
    return stock_fields(spec)


def scoped_photos(photos,roll_ids):
    if roll_ids is None:return photos
    ids=set(roll_ids)
    return [p for p in photos if p["rid"] in ids]


def operators(field):
    return ("eq","ne","ge","le","empty") if field in ("month","rating") else ("eq","ne","empty")

def operator_label(field,op):
    if op in ("ge","le"):return ({"ge":"不早于","le":"不晚于"} if field=="month" else {"ge":"至少","le":"至多"})[op]
    return "未评分" if field=="rating" and op=="empty" else OPS[op]


def validate(spec):
    chart=spec["chart"];dim=spec["dimension"];metric=spec["metric"]
    if chart not in CHARTS or dim not in DIMENSIONS or metric not in METRICS:
        raise ValueError("图表、分组和指标的组合不可用")
    ids=spec.get("roll_ids")
    if ids is not None and (not isinstance(ids,list) or any(type(rid) is not int or rid<=0 for rid in ids)):
        raise ValueError("请选择参与统计的胶卷")
    if spec["join"] not in ("all","any"):raise ValueError("请选择条件组之间的关系")
    for group in spec["groups"]:
        if group["join"] not in ("all","any") or not group["rules"]:raise ValueError("请为条件组添加条件，或移除空组")
        for rule in group["rules"]:
            field,op,val=(rule[k] for k in ("field","op","value"))
            if field not in FIELDS or op not in operators(field):raise ValueError("条件字段或比较方式不可用")
            if op=="empty":continue
            if not val.strip():raise ValueError("有条件尚未选择值")
            if field=="rating" and val not in tuple("012345"):raise ValueError("星级应为 0–5")
            if field=="month" and not re.fullmatch(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])",val):raise ValueError("月份格式为 YYYY-MM")


def values(p,r,field,hints):
    if field=="camera":return shooting_cameras(p,r)
    if field in TAG:return labels(p,TAG[field])
    if field in ROLL:v=r.get(ROLL[field],"")
    elif field=="month":v=r["month"] or (r["hint"] if hints else "")
    elif field=="rating":v=str(p["rating"])
    else:v=str(r["id"])
    return [v] if v else []


def match(rule,vals):
    op=rule["op"];v=rule["value"]
    if op=="empty":return not vals or (rule["field"]=="rating" and vals==["0"])
    if op=="eq":return v in vals
    if op=="ne":return v not in vals
    return any(x>=v if op=="ge" else x<=v for x in vals)


def title(field,key,rolls):
    if field=="camera":return key.replace("|"," › ") if key else "未填拍摄相机"
    if not key:return "月份未知" if field=="month" else "未标"+FIELDS[field] if field in TAG else "未识别"
    if field=="roll":return next((r["name"] for r in rolls if str(r["id"])==key),key)
    if field=="rating":return "未评分" if key=="0" else key+" 星"
    return key


def describe(spec,rolls):
    join={"all":" 且 ","any":" 或 "};groups=[]
    for g in spec["groups"]:
        terms=[]
        for r in g["rules"]:
            field,op=r["field"],r["op"]
            if op=="empty":terms.append("未评分" if field=="rating" else FIELDS[field]+"未填写");continue
            op_text={"eq":"为","ne":"不为"}.get(op,operator_label(field,op))
            terms.append(FIELDS[field]+op_text+title(field,r["value"],rolls))
        s=join[g["join"]].join(terms);groups.append("（"+s+"）" if len(terms)>1 and len(spec["groups"])>1 else s)
    return join[spec["join"]].join(groups) or "当前范围内的所有照片"


def options(field,rolls,photos,hints):
    if field=="rating":return [(title(field,str(i),rolls),str(i)) for i in range(6)]
    rs={r["id"]:r for r in rolls}
    keys=sorted({v for p in photos for v in values(p,rs[p["rid"]],field,hints)})
    return [(title(field,k,rolls),k) for k in keys]


def matched_photos(spec,rs,photos,hints):
    outer=all if spec["join"]=="all" else any
    for p in scoped_photos(photos,spec.get("roll_ids")):
        r=rs[p["rid"]]
        def matches_group(g):
            inner=all if g["join"]=="all" else any
            return inner(match(rule,values(p,r,rule["field"],hints)) for rule in g["rules"])
        if not spec["groups"] or outer(matches_group(g) for g in spec["groups"]):yield p


def compute(spec,rolls,photos,threshold=4,all_frames=False,hints=True,score_bins=False):
    rs={r["id"]:r for r in rolls};buckets=defaultdict(list);selected=[]
    dim=spec["dimension"];metric=spec["metric"]
    for p in matched_photos(spec,rs,photos,hints):
        r=rs[p["rid"]]
        selected.append(p)
        for key in values(p,r,dim,hints) or [""]:buckets[key].append(p)
    rows=[]
    for key,frames in buckets.items():
        m=measures(frames,threshold,all_frames);m["rolls"]=len({p["rid"] for p in frames})
        icon=rs[frames[0]["rid"]].get("film_icon","") if dim in ("model","roll") else ""
        ids=[p["id"] for p in frames]
        if metric=="five":plot_ids=[p["id"] for p in frames if p["rating"]==5]
        elif metric=="average" or (metric=="rate" and not all_frames):plot_ids=[p["id"] for p in frames if p["rating"]>0]
        else:plot_ids=ids
        name=rs[frames[0]["rid"]]["name"] if dim=="roll" else title(dim,key,rolls)
        row=dict(key=key,label=name,value=m[metric],ids=ids,plot_ids=plot_ids,m=m,icon=icon)
        if score_bins:
            bins=[[] for _ in range(6)]
            for p in frames:bins[p["rating"]].append(p["id"])
            row["scores"]=bins
        rows.append(row)
    if dim in ("month","rating"):rows.sort(key=lambda r:(not r["key"],r["key"]))
    else:rows.sort(key=lambda r:(not r["key"],r["value"] is None,-(r["value"] or 0),r["label"]))
    totals=measures(selected,threshold,all_frames);totals["rolls"]=len({p["rid"] for p in selected})
    return totals,rows


def detail_spec(view,prefix):
    return dict(fresh(),**{key:view[prefix+key] for key in ("dimension","metric","chart")})


def detail_results(spec,rolls,photos,policy,camera=None,score_bins=False):
    if spec["dimension"]!="camera" or camera is None:return compute(spec,rolls,photos,*policy,score_bins=score_bins)
    rule=dict(field="camera",op="eq" if camera else "empty",value=camera)
    totals,rows=compute(dict(spec,groups=[dict(join="all",rules=[rule])]),rolls,photos,*policy,score_bins=score_bins)
    return totals,[r for r in rows if r["key"]==camera]


def format_value(metric,value):
    if value is None:return "—"
    if metric=="cost":
        from .costs import money
        return money(round(value*100))
    return f"{value:.2f}" if metric=="average" else f"{value:.1f}%" if metric=="rate" else str(value)
