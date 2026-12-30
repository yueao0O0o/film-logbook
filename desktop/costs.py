"""Per-roll estimates. Stored amounts and all ledger sums are integer RMB cents."""
from collections import defaultdict
import re

from .stocks import BW,CINE,NEG,REMOVED_SUFFIX,SLIDE,normalize

PROCESSES=("C41","ECN2","E6","D76","D67","D96")
SCANNERS={"sp":"富士 SP3000","noritsu":"诺日士 HN1800","x5":"哈苏 X5","copy":"翻拍（仅冲洗）"}
PLANS={"all_x5":"全部用哈苏 X5","cine_x5":"电影卷用哈苏，其余用诺日士"}
FORMATS=("135","120")
DOUBLE_X="Kodak Double-X 5222"
# Reference budgets in yuan per roll, not historical receipts. None = no quote
# for this format. Review sources and the basis of estimates: docs/price-reference.md.
FILM_YUAN={
    "Kodak Gold 200":(65,65),"Kodak ColorPlus 200":(60,None),"Kodak UltraMax 400":(76,None),
    "Kodak Ektar 100":(115,105),"Kodak Pro Image 100":(78,None),
    "Kodak Portra 160":(110,108),"Kodak Portra 400":(126,124),"Kodak Portra 800":(150,148),
    "Fujifilm C200":(65,None),"Fujifilm C400":(78,None),"Fujifilm Superia Premium 400":(125,None),
    "Fujifilm Superia X-TRA 400":(108,None),"Fujifilm Pro 400H":(180,155),"Fujifilm 業務用 100":(130,None),
    "Lucky Color 200":(55,None),"CineStill 50D":(152,149),"CineStill 400D":(153,155),"CineStill 800T":(153,159),
    "Kodak VISION3 500T / 5219":(55,69),"Kodak VISION3 250D / 5207":(60,69),
    "Kodak VISION3 200T / 5213":(55,None),"Kodak VISION3 50D / 5203":(50,None),
    DOUBLE_X:(55,None),"Kodak Tri-X 400":(73,77),"Kodak T-MAX 100":(95,75),
    "Kodak T-MAX 400":(106,78),"Kodak T-MAX P3200":(108,None),
    "Ilford HP5 Plus":(71,62),"Ilford FP4 Plus":(70,62),"Ilford XP2 Super":(75,65),
    "Ilford PAN 100":(39,None),"Ilford PAN 400":(39,None),
    "Ilford Delta 100":(75,68),"Ilford Delta 400":(78,70),"Ilford Delta 3200":(95,84),
    "Kentmere 100":(42,35),"Kentmere 400":(42,35),"Fomapan 100":(29,29),
    "Fomapan 200":(32,32),"Fomapan 400":(30,30),"Fomapan R 100":(65,None),
    "AgfaPhoto APX 100":(46,None),"AgfaPhoto APX 400":(48,None),
    "Fujifilm Neopan Acros 100":(120,105),"Fujifilm Neopan Acros II 100":(105,92),
    "Shanghai GP3 100":(30,28),"Lucky SHD 100":(32,25),
    "Kodak Ektachrome E100":(190,155),"Kodak Ektachrome 100D / 5294":(148,None),
    "Fujifilm Provia 100F":(235,178),"Fujifilm Velvia 50":(245,188),"Fujifilm Velvia 100":(225,178),
}
for model,price in tuple(FILM_YUAN.items()):
    if model.startswith("Kodak VISION3"):FILM_YUAN[model+REMOVED_SUFFIX]=tuple(None if v is None else v+10 for v in price)
KIND_YUAN={NEG:(65,65),CINE:(55,69),BW:(42,38),SLIDE:(185,155)}
# Total service prices; the last column is develop-only, never added to another column.
LAB_YUAN={"C41":(20,22,138,12),"ECN2":(35,38,148,22),"E6":(55,60,168,40),
          "D76":(32,35,148,22),"D67":(35,38,152,25),"D96":(35,38,152,25)}
MAX_CENTS=99_999_999


def settings(raw=None):
    return dict({"film":{},"lab":{},"processes":{},"badges":{},"default_scanner":"noritsu"},**(raw or {}))


def money(cents):
    if cents is None:return "待核价"
    sign="−" if cents<0 else "";n=abs(cents)
    return f"{sign}¥{n//100:,}"+(f".{n%100:02d}" if n%100 else "")


def film_rate(cfg,key,fmt):
    if fmt not in FORMATS:return None
    custom=cfg["film"].get(key,{})
    if fmt in custom:return custom[fmt]
    prices=FILM_YUAN.get(key) or KIND_YUAN.get(key)
    yuan=prices[FORMATS.index(fmt)] if prices else None
    return None if yuan is None else yuan*100


def lab_rate(cfg,process,scanner):
    if process not in PROCESSES or scanner not in SCANNERS:return None
    return cfg["lab"].get(process,{}).get(scanner,100*LAB_YUAN[process][tuple(SCANNERS).index(scanner)])


def process_tokens(text):
    return {re.sub(r"\s","",m[0]).upper() for m in
            re.finditer(r"(?<![a-z])(?:c\s*41|ecn\s*2|e\s*6|d\s*(?:76|67|96))(?![0-9])",normalize(text))}


def scanner_tokens(text):
    t=normalize(text)
    # Spaces also occur inside Chinese words in transcribed archive names.
    compact=re.sub(r"\s+","",t)
    return {k for k,pattern in (("copy",r"(?<!未)(?<!非)(?<!不)翻拍|camerascan|dslrscan"),
            ("sp",r"sp3000|frontier"),("noritsu",r"[诺诸]日[士仕土]|日诺[士仕]|noritsu|(?:h[ns]|ls)1800|1800[nhs]"),
            ("x5",r"哈苏|hasselblad|flextight|x5(?!\d)")) if re.search(pattern,compact)}


def names(r):
    return tuple(dict.fromkeys(x for x in (r.get("name"),r.get("source_name")) if x))


def stock_process(model,kind,cfg):
    base=model.removesuffix(REMOVED_SUFFIX);rules=cfg["processes"]
    if model in rules:return rules[model],"型号设置"
    if base.partition(" ")[0].casefold()=="cinestill":return "C41","型号"
    if model.endswith(REMOVED_SUFFIX):return "ECN2","除碳卷默认"
    if base==DOUBLE_X:return "D96","型号"
    if base=="Ilford XP2 Super":return "C41","型号"
    if base=="Fomapan R 100":return "","黑白反转专用工艺"
    if kind in rules:return rules[kind],"大类设置"
    return {NEG:"C41",CINE:"ECN2",SLIDE:"E6",BW:"D76"}.get(kind,""),"型号 / 大类"


def process_for(r,cfg):
    model=r.get("film_model","");base=model.removesuffix(REMOVED_SUFFIX);manual=r.get("process","").strip()
    def explicit(tokens):
        if len(tokens)!=1:return ""
        val=next(iter(tokens))
        return "" if val=="D96" and base!=DOUBLE_X else val
    if manual:return explicit(process_tokens(manual)),"卷档案"
    for name in names(r):
        tokens=process_tokens(name)
        if tokens:return explicit(tokens),"卷名"
    return stock_process(model,r.get("film_kind",""),cfg)


def scanner_for(r,cfg):
    method=r.get("method","");device=r.get("device","").strip()
    if "翻拍" in method:return "copy","卷档案"
    if method=="其他":return "","卷档案"
    def pick(tokens):
        if method=="扫描":tokens=tokens-{"copy"}
        if "copy" in tokens:return "copy"
        return next(iter(tokens)) if len(tokens)==1 else ""
    if device:return pick(scanner_tokens(device)),"卷档案"
    for name in names(r):
        tokens=scanner_tokens(name)
        if method=="扫描":tokens.discard("copy")
        if tokens:return pick(tokens),"卷名"
    return cfg["default_scanner"],"缺省设备"


def estimate(r,cfg):
    model=r.get("film_model","");kind=r.get("film_kind","");fmt=r.get("film_format","135")
    key=model if model in FILM_YUAN or fmt in cfg["film"].get(model,{}) else model.removesuffix(REMOVED_SUFFIX)
    if key not in FILM_YUAN and fmt not in cfg["film"].get(key,{}):key=kind
    film=film_rate(cfg,key,fmt);film_source="型号默认" if key and key!=kind else "大类参考"
    proc,ps=process_for(r,cfg);scan,ss=scanner_for(r,cfg);lab=lab_rate(cfg,proc,scan)
    fs=r.get("film_cents");ls=r.get("lab_cents")
    return dict(film=film if fs is None else fs,lab=lab if ls is None else ls,
                film_default=film,lab_default=lab,film_source=film_source if fs is None else "单卷指定",
                lab_source="价目表" if ls is None else "单卷指定",process=proc,scanner=scan,
                process_source=ps,scanner_source=ss)


def ledger(rolls,photos,cfg):
    ids=defaultdict(list)
    for p in photos:ids[p["rid"]].append(p["id"])
    return [dict(estimate(r,cfg),rid=r["id"],name=r["name"],kind=r.get("film_kind") or "未分类",
                 model=r.get("film_model") or "未识别型号",icon=r.get("film_icon",""),ids=ids[r["id"]]) for r in rolls]


def totals(entries):
    film=sum(r["film"] for r in entries if r["film"] is not None)
    lab=sum(r["lab"] for r in entries if r["lab"] is not None)
    return dict(film=film,lab=lab,total=film+lab,count=len(entries),
                missing=sum(r["film"] is None or r["lab"] is None for r in entries))


def grouped(entries,dimension):
    bins=defaultdict(list)
    for r in entries:bins[r["rid"] if dimension=="roll" else r[dimension]].append(r)
    rows=[]
    for key,items in bins.items():
        t=totals(items);first=items[0];label=first["name"] if dimension=="roll" else key
        known=any(r["film"] is not None or r["lab"] is not None for r in items)
        rows.append(dict(t,key=key,label=label,items=items,value=t["total"]/100 if known else None,
                         icon=first["icon"] if dimension!="kind" else "",
                         plot_ids=[pid for r in items for pid in r["ids"]]))
    return sorted(rows,key=lambda r:(-r["total"],r["label"],r["key"]))


def savings(entries,cfg,plan):
    counterfactual=actual=compared=pending=0;ids=[]
    for r in entries:
        if r["scanner"]!="copy":continue
        scanner="x5" if plan=="all_x5" or r["kind"]==CINE else "noritsu"
        alt=lab_rate(cfg,r["process"],scanner)
        if alt is None or r["lab"] is None:pending+=1;continue
        counterfactual+=alt;actual+=r["lab"];compared+=1;ids.extend(r["ids"])
    return dict(compared=compared,pending=pending,actual=actual,alternative=counterfactual,
                saved=counterfactual-actual,ids=ids)
