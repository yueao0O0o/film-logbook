"""Resolve film names, lab spellings and photographer aliases without guessing from ISO alone."""
import re
import unicodedata
from dataclasses import dataclass

NEG,CINE,BW,SLIDE="彩色负片","分装电影卷","黑白胶卷","彩色反转片"
KINDS=(NEG,CINE,BW,SLIDE)


@dataclass(frozen=True)
class Stock:
    name:str
    kind:str
    badge:str
    color:str
    pattern:str


FUJI=r"(?:fuji(?:film|color)?|富士)"
ILFORD=r"(?:ilford|伊尔福)"
FOMA=r"(?:foma(?:pan)?|福马)"
BRANDS={"Kodak":r"(?:kodak|柯达)","Fujifilm":FUJI,"Ilford":ILFORD,"AgfaPhoto":r"agfa(?:photo)?"}


def stock(name,kind,badge,color,pattern):
    brand=BRANDS.get(name.split()[0])
    prefix=r"(?:"+brand+r"\s*)?" if brand else ""
    return Stock(name,kind,badge,color,r"(?<![a-z0-9])"+prefix+r"(?:"+pattern+r")(?![a-z0-9])")


STOCKS=[
    stock("Kodak VISION3 500T / 5219",CINE,"5219","#8f5637",r"5219|(?:vision\s*3|柯达电影卷)\s*500t"),
    stock("Kodak VISION3 250D / 5207",CINE,"5207","#617343",r"5207|(?:vision\s*3|柯达电影卷)\s*250d"),
    stock("Kodak VISION3 200T / 5213",CINE,"5213","#496883",r"5213|(?:vision\s*3|柯达电影卷)\s*200t"),
    stock("Kodak VISION3 50D / 5203",CINE,"5203","#976b2d",r"5203|(?:vision\s*3|柯达电影卷)\s*50d"),
    stock("Kodak Gold 200",NEG,"G200","#b98123",r"gold\s*200|金\s*200"),
    stock("Kodak ColorPlus 200",NEG,"CP200","#ad572e",r"colou?r\s*plus(?:\s*200)?|金彩\s*200"),
    stock("Kodak UltraMax 400",NEG,"U400","#426c8c",r"ultra\s*max(?:\s*400)?|(?:全能|奥创)\s*400"),
    stock("Kodak Ektar 100",NEG,"E100","#9c3d35",r"ektar\s*100|爱克塔\s*100"),
    stock("Kodak Pro Image 100",NEG,"PI100","#86783c",r"pro\s*image\s*100"),
    stock("Fujifilm C200",NEG,"C200","#44764d",rf"c\s*200|{FUJI}\s*200"),
    stock("Fujifilm C400",NEG,"C400","#428052",rf"c\s*400|{FUJI}\s*400(?!\s*h)"),
    stock("Fujifilm Superia Premium 400",NEG,"PR400","#945677",r"(?:superia\s*)?premium\s*400|花卉(?:卷)?\s*400"),
    stock("Fujifilm Superia X-TRA 400",NEG,"X400","#45815e",r"superia\s*(?:x[\s-]*tra\s*)?400|x[\s-]*tra\s*400"),
    stock("Fujifilm Pro 400H",NEG,"400H","#688d73",r"(?:pro\s*)?400h"),
    stock("Ilford HP5 Plus",BW,"HP5+","#42724b",r"hp\s*5(?:\s*(?:plus|\+))?(?:\s*400)?"),
    stock("Ilford FP4 Plus",BW,"FP4+","#525d68",r"fp\s*4(?:\s*(?:plus|\+))?(?:\s*125)?"),
    stock("Kodak Tri-X 400",BW,"400TX","#524a42",r"tri[\s-]*x(?:\s*400)?|400\s*tx"),
    stock("Kodak Double-X 5222",BW,"5222","#505756",r"5222|double[\s-]*x"),
    stock("Kodak T-MAX 100",BW,"TMX","#5d6559",r"t[\s-]*max\s*100|100\s*tmx"),
    stock("Kodak T-MAX 400",BW,"TMY","#494e49",r"t[\s-]*max\s*400|400\s*tmy(?:\s*2)?"),
    stock("Kodak T-MAX P3200",BW,"P3200","#464c59",r"t[\s-]*max\s*p?\s*3200|p3200tmz"),
    stock("Ilford XP2 Super",BW,"XP2","#6f675a",r"xp\s*2(?:\s*super)?(?:\s*400)?"),
    stock("Fujifilm Neopan Acros 100",BW,"ACROS","#535954",r"acros\s*100"),
    stock("Fujifilm Neopan Acros II 100",BW,"ACRⅡ","#546456",r"acros\s*(?:ii|2)\s*(?:100)?|acros\s*100\s*(?:ii|2)"),
    stock("Shanghai GP3 100",BW,"GP3","#53616a",r"(?:上海|申光|shanghai)?\s*gp\s*3\s*100|(?:上海|申光|shanghai)\s*gp\s*3"),
    stock("Lucky SHD 100",BW,"SHD","#5b6849",r"(?:乐凯|lucky)?\s*shd\s*100"),
    stock("Lucky Color 200",NEG,"L200","#984e44",r"(?:乐凯|lucky)\s*(?:colou?r\s*|c\s*)?200"),
    stock("Fomapan R 100",BW,"R100","#586487",rf"{FOMA}\s*r\s*100"),
    stock("Fujifilm 業務用 100",NEG,"F100","#438055",r"(?:业务|業務)用?\s*100"),
    stock("Kodak Ektachrome E100",SLIDE,"E100","#465b87",r"ektachrome(?:\s*e100)?|e100"),
    stock("Kodak Ektachrome 100D / 5294",SLIDE,"5294","#405989",r"5294|ektachrome\s*100\s*d"),
    stock("Fujifilm Provia 100F",SLIDE,"100F","#486f7b",r"provia\s*100f|rdp\s*(?:iii|3)"),
]
for speed in (160,400,800):
    STOCKS.append(stock(f"Kodak Portra {speed}",NEG,f"P{speed}","#a47c4e",rf"(?:portra|炮塔|波特拉)\s*{speed}"))
for speed in (100,400):
    STOCKS.append(stock(f"AgfaPhoto APX {speed}",BW,f"A{speed}","#59677a",rf"apx\s*{speed}"))
    STOCKS.append(stock(f"Ilford PAN {speed}",BW,f"PAN{speed}","#506456",rf"{ILFORD}\s*pan\s*{speed}"))
for name,speeds,kind,code,color in (
        ("Ilford Delta",(100,400,3200),BW,"D","#4a515e"),
        ("Kentmere",(100,400),BW,"K","#626569"),
        ("Fomapan",(100,200,400),BW,"F","#365e73"),
        ("Fujifilm Velvia",(50,100),SLIDE,"V","#7a4672")):
    family=FOMA if name=="Fomapan" else name.split()[-1].lower()
    for speed in speeds:
        STOCKS.append(stock(f"{name} {speed}",kind,f"{code}{speed}",color,rf"{family}\s*(?:pan\s*)?{speed}"))
for speed,code in [(800,"T"),(400,"D"),(50,"D")]:
    family=r"(?:cine\s*still\s*)?" if speed==800 else r"cine\s*still\s*"
    STOCKS.append(stock(f"CineStill {speed}{code}",NEG,f"{speed}{code}","#875342",rf"{family}{speed}\s*{code}"))
BY_NAME={s.name:s for s in STOCKS}
MATCHERS=[(s,re.compile(s.pattern,re.I)) for s in STOCKS]
CLASS_WORDS=((NEG,r"彩色负片|彩负|colou?r negative"),(CINE,r"电影分装|分装电影|电影卷|电影负片|cine(?:ma)? film"),
             (BW,r"黑白|black\s*(?:and|&)\s*white|b&w"),(SLIDE,r"反转片|正片|slide film"))
REMOVED_SUFFIX=" · 除碳"
CINESTILL_800T="CineStill 800T"
CARBON=r"(?:去除?|除)\s*[碳炭](?:层)?"
REMJET=r"rem[\s_-]*jet"
PROCESS=re.compile(r"(?P<plain>(?:未(?:经)?|不|非|没(?:有)?)\s*(?:进行|做|作)?\s*"+CARBON+
                   r"|(?:保留|带)[碳炭]层|(?:no|not)[\s_-]+"+REMJET+r"[\s_-]+(?:removed|free)|"+REMJET+r"[\s_-]+(?:not[\s_-]+removed|intact))"
                   r"|(?P<removed>(?:已(?:经)?\s*)?"+CARBON+"|"+REMJET+r"[\s_-]+(?:removed|free))",re.I)
EDGES=" \t·_-/,，:：()（）[]【】"
FAMILIES=("cinestill","portra","premium","fomapan","ektar","ektachrome","ultramax","proimage","velvia","provia","acros")
FAMILY_TOKEN=re.compile(r"(?<![a-z0-9])(kodak|fujifilm|fujicolor|fuji|ilford)?([a-z]{4,})(?=\s*\d{2,4}(?!\d))")


def near_family(a,b):
    """One missing/extra/changed letter or one adjacent transposition; never edit a number."""
    if len(a)>len(b):a,b=b,a
    if len(b)-len(a)>1:return False
    i=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y),len(a))
    if len(a)<len(b):return a[i:]==b[i+1:]
    return a[i+1:]==b[i+1:] or (i+1<len(a) and a[i:i+2]==b[i:i+2][::-1] and a[i+2:]==b[i+2:])


def correct_family(m):
    word=m[2]
    if word in FAMILIES:return m[0]
    names=[name for name in FAMILIES if near_family(word,name)]
    return (m[1] or "")+names[0] if len(names)==1 else m[0]


def normalize(name):
    return re.sub(r"[_‐‑–—-]+"," ",unicodedata.normalize("NFKC",name).casefold())


def classify(text):
    # Labs also join dates and scanner names directly to the stock, e.g. 202410Kodak5222SP3000.
    text=re.sub(r"^((?:19|20)\d\d(?:0[1-9]|1[0-2]))(?=[a-z])",r"\1 ",text)
    text=re.sub(r"(?<=[a-z0-9])(?=(?:sp\s*3000|h[ns]\s*1800|x5|noritsu|hasselblad|frontier|nikon|sony)(?![a-z]))"," ",text)
    text=FAMILY_TOKEN.sub(correct_family,text)
    spans=[(s,m.start(),m.end()) for s,pat in MATCHERS for m in pat.finditer(text)]
    # In "乐凯 C200" the full brand/model wins over bare "C200". Two separate stocks stay ambiguous.
    matches=list(dict.fromkeys(s for s,a,b in spans if not any(
        other!=s and lo<=a and b<=hi and hi-lo>b-a for other,lo,hi in spans)))
    kinds={s.kind for s in matches} or {k for k,pat in CLASS_WORDS if re.search(pat,text)}
    return matches, (kinds.pop() if len(kinds)==1 else "")


def named_before_marker(raw,marker):
    # An unknown folder model is only taken from the token the photographer marked.
    left=raw[:marker.start()].rstrip(EDGES)
    words=re.split(r"[\s_/·,，:：()（）\[\]【】]+",left);token=words[-1]
    if len(words)>1 and re.fullmatch(r"(?:\d{1,3}|1600|3200)[dt]?",token,re.I):
        family=words[-2]
        if re.fullmatch(r"[a-z][a-z0-9.-]+",family,re.I) and family.casefold() not in ("iso","asa"):
            token=family+" "+token
    token=re.sub(r"^(?:柯达|kodak|富士|fujifilm)(?=\d{4}$)","",token,flags=re.I)
    if not token or re.fullmatch(r"\d{1,3}|(?:19|20)\d{2}(?:[-.]?\d{2}){0,2}|ISO\s*\d+",token,re.I):return ""
    if token in ("胶片","胶卷","分装","型号","未知") or any(re.fullmatch(p,normalize(token)) for _,p in CLASS_WORDS):return ""
    return token


def resolve(folder,override="",kind_override="",aliases=()):
    raw=unicodedata.normalize("NFKC",override.strip() or folder)
    text=normalize(raw);marker=PROCESS.search(raw)
    if marker and marker.lastgroup=="removed":
        # This archive uses 320T as a nickname for 5203 only when marked as remjet-removed.
        before=normalize(raw[:marker.start()]).rstrip(EDGES)
        before,n=re.subn(r"(?<![a-z0-9])(?:kodak\s*)?320\s*t$","5203",before)
        if n:text=before+" "+normalize(raw[marker.start():])
    matches,kind=classify(text)
    known=matches[0] if len(matches)==1 else None
    if known:base=known.name
    elif override:base=PROCESS.sub("",raw).strip(EDGES)
    elif matches:base=""  # Multiple explicitly named models: do not pick one.
    elif marker:base=named_before_marker(raw,marker)
    else:
        names=[name for name,pattern in aliases if pattern.search(text)]
        base=names[0] if len(names)==1 else ""
    if base and not known:
        base=next((name for name,pattern in aliases if pattern.fullmatch(normalize(base))),base)
    removed=bool(marker and marker.lastgroup=="removed")
    model=base+REMOVED_SUFFIX if base and removed and base!=CINESTILL_800T else base
    return dict(film_model=model,film_kind=kind_override or kind,film_icon=model if known else "")


def marked_aliases(rolls):
    """An explicitly named, unlisted stock can identify the same token in another roll."""
    names={}
    for r in rolls:
        if not PROCESS.search(r["model_override"] or r["name"]):continue
        roll=resolve(r["name"],r["model_override"])
        if not roll["film_icon"] and roll["film_model"].endswith(REMOVED_SUFFIX):
            base=roll["film_model"].removesuffix(REMOVED_SUFFIX);names.setdefault(normalize(base),base)
    return [(name,re.compile(r"(?<![a-z0-9])"+re.escape(key)+r"(?![a-z0-9])")) for key,name in names.items()]


def compact_model(model):
    base=model.removesuffix(REMOVED_SUFFIX)
    return model.rsplit(" / ",1)[-1] if base in BY_NAME else model


def inherited_model(folder,old_override):
    """Prior to separate stock identities, a base-only override inherited the folder marker."""
    if PROCESS.search(unicodedata.normalize("NFKC",old_override)):return None
    marked=resolve(folder)["film_model"];base=resolve("",old_override)["film_model"]
    if base and normalize(marked)==normalize(base+REMOVED_SUFFIX):return marked
