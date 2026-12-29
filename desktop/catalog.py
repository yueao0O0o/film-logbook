import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from tools.make_trial import META, folder_hints, preview_bytes, strings
from .stocks import inherited_model,marked_aliases,resolve


def display_rating(p):
    return p["pending_rating"] if p["pending_rating"]>=0 else p["rating"]


def resource(name):
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "vendor" / name


def default_root():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/FilmLogbook"
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "FilmLogbook"


def sig(path):
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def labels(photo, category, draft=False):
    entries = photo["hier"] + (photo["pending"] if draft else [])
    prefix = category + "|"
    return sorted({value for s in entries if s.startswith(prefix) and (value := s[len(prefix):].strip().strip("|").strip())})


DETAIL_TAGS = {"主题":"主题", "胶片类型":"胶卷", "拍摄相机":"相机", "地点":"地点"}
DETAIL_FIELDS = (*DETAIL_TAGS, "评分")
TAG_FIELDS = {tag:field for field,tag in DETAIL_TAGS.items()}


def detail_values(photo, roll, field):
    if field == "评分":
        score = display_rating(photo)
        return [f"{score} 星"] if score else []
    if field == "胶片类型":
        stock = roll["film_model"] or roll["film_kind"]
        if stock:return [stock]
    values = labels(photo, DETAIL_TAGS[field], True)
    if field == "拍摄相机" and not values and roll["shooting_camera"]:
        return [roll["shooting_camera"]]
    return values


def photo_edits(photos, tags, rating, only_missing):
    """Prepare each frame's changes separately so a batch can fill just its empty fields."""
    changes = {}
    if not tags and rating is None:return changes
    for p in photos:
        additions = []
        for tag in tags:
            category = tag.partition("|")[0]
            if only_missing:
                field = TAG_FIELDS.get(category)
                if field and field not in p["missing"]:continue
                if not field and labels(p,category,True):continue
            if tag not in p["hier"] and tag not in p["pending"]:additions.append(tag)
        score = None
        if rating is not None and rating != display_rating(p) and (not only_missing or "评分" in p["missing"]):
            score = rating
        if additions or score is not None:changes[p["id"]] = (additions, score)
    return changes


def measures(photos, floor=4, all_frames=False):
    scores = [p["rating"] for p in photos if p["rating"] > 0]
    good = sum(s >= floor for s in scores)
    denom = len(photos) if all_frames else len(scores)
    return dict(n=len(photos), rated=len(scores), average=sum(scores)/len(scores) if scores else None,
                five=scores.count(5), good=good, denom=denom, rate=100*good/denom if denom else None)


def groups(photos, category):
    buckets = {}
    for p in photos:
        for tag in labels(p, category) or [None]:
            buckets.setdefault(tag, []).append(p)
    return buckets


class Catalog:
    def __init__(self, root=None, exif=None):
        self.root = Path(root or default_root()).resolve()
        self.thumbs = self.root / "previews"
        self.thumbs.mkdir(parents=True, exist_ok=True)
        bundled = resource("exiftool.exe" if os.name == "nt" else "exiftool")
        self.exif = exif or (str(bundled) if bundled.is_file() else shutil.which("exiftool"))
        with self.db() as c:
            c.executescript("""
              CREATE TABLE IF NOT EXISTS roll(
                id INTEGER PRIMARY KEY, path TEXT UNIQUE, name TEXT, month TEXT DEFAULT '',
                process TEXT DEFAULT '', method TEXT DEFAULT '', device TEXT DEFAULT '',
                shooting_camera TEXT NOT NULL DEFAULT '');
              CREATE TABLE IF NOT EXISTS photo(
                id INTEGER PRIMARY KEY, rid INTEGER NOT NULL, name TEXT NOT NULL,
                size INTEGER, stamp INTEGER, rating INTEGER DEFAULT 0, shot TEXT, hier TEXT, flat TEXT,
                pending TEXT DEFAULT '[]', pending_rating INTEGER DEFAULT -1, listed INTEGER DEFAULT 1,
                UNIQUE(rid,name));
              CREATE TABLE IF NOT EXISTS feature(
                pid INTEGER PRIMARY KEY, revision TEXT, stamp INTEGER, vector BLOB);
              CREATE TABLE IF NOT EXISTS roll_display(
                rid INTEGER PRIMARY KEY, cover_pid INTEGER, model_override TEXT DEFAULT '', kind_override TEXT DEFAULT '');
              CREATE TABLE IF NOT EXISTS library_display(
                id INTEGER PRIMARY KEY CHECK(id=1), five_star_pid INTEGER);
              CREATE TABLE IF NOT EXISTS stat_panel(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, spec TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS stat_overview(
                id INTEGER PRIMARY KEY CHECK(id=1), spec TEXT NOT NULL);
            """)
            version=c.execute("PRAGMA user_version").fetchone()[0]
            if version==0:
                rows=c.execute("""SELECT d.rid,r.name,d.model_override FROM roll_display d
                    JOIN roll r ON r.id=d.rid WHERE d.model_override<>''""").fetchall()
                for row in rows:
                    model=inherited_model(row["name"],row["model_override"])
                    if model:c.execute("UPDATE roll_display SET model_override=? WHERE rid=?",(model,row["rid"]))
            if version<2:
                if "shooting_camera" not in {r["name"] for r in c.execute("PRAGMA table_info(roll)")}:
                    c.execute("ALTER TABLE roll ADD COLUMN shooting_camera TEXT NOT NULL DEFAULT ''")
                c.execute("PRAGMA user_version=2")

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.root / "catalog.sqlite3", timeout=25)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def exif_run(self, args):
        if not self.exif:
            raise ValueError("找不到 ExifTool，请安装后重开应用。")
        if os.name == "nt":
            # ExifTool's Windows executable reads non-ASCII paths and tags through a UTF-8 argfile.
            if any("\n" in arg or "\r" in arg for arg in args):
                raise ValueError("照片路径和标签不能包含换行")
            p = subprocess.run([str(self.exif), "-charset", "filename=UTF8", "-@", "-"],
                               input=("\n".join(args)+"\n").encode("utf-8"),
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            p = subprocess.run(["perl", str(self.exif), "-charset", "filename=UTF8", *args], capture_output=True)
        if p.returncode:
            raise ValueError(p.stderr.decode("utf-8", "replace").strip() or "元数据工具读取失败")
        return p.stdout

    def read(self, target):
        return json.loads(self.exif_run(["-j", "-G1", "-n", "-s", "-ext", "jpg", "-ext", "jpeg",
            *["-"+s for s in META], "-IPTC:CodedCharacterSet", "-IPTC:ApplicationRecordVersion", str(target)]))

    @staticmethod
    def from_meta(m):
        if any(k.split(":")[-1] == "Error" for k in m):
            raise ValueError("照片的元数据不可读")
        rating = m.get("XMP-xmp:Rating", 0)
        return (rating if rating in (1,2,3,4,5) else 0,
                m.get("ExifIFD:DateTimeOriginal") or m.get("XMP-exif:DateTimeOriginal") or "",
                json.dumps(strings(m.get("XMP-lr:HierarchicalSubject")), ensure_ascii=False),
                json.dumps(list(dict.fromkeys(strings(m.get("XMP-dc:Subject")) +
                    strings(m.get("IPTC:Keywords")))), ensure_ascii=False))

    def scan(self, folder, progress=None):
        folder = Path(folder).expanduser().resolve(strict=True)
        files = {p.name: sig(p) for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in {".jpg",".jpeg"}}
        if not files:
            raise ValueError("请选择直接包含 JPG/JPEG 的胶卷文件夹")
        with self.db() as c:
            old = {r["name"]:r for r in c.execute("""SELECT p.id,p.name,p.size,p.stamp FROM photo p
                     JOIN roll r ON r.id=p.rid WHERE r.path=?""",(str(folder),))}
        changed = [n for n,v in files.items() if n not in old or v != (old[n]["size"],old[n]["stamp"])
                   or not self.thumb(old[n]["id"]).is_file()]
        # Decoding a whole roll may take minutes. Hold no SQLite transaction while doing it.
        with tempfile.TemporaryDirectory(dir=self.thumbs,prefix=".import-") as td:
            prepared=[]
            if changed:
                metadata = {Path(r["SourceFile"]).name:r for r in self.read(folder)}
                last=0.
                for i,name in enumerate(changed,1):
                    if name not in metadata:
                        raise ValueError("无法读取：" + name)
                    values = self.from_meta(metadata[name])
                    preview=Path(td)/str(i);preview.write_bytes(preview_bytes(folder/name))
                    prepared.append((name,values,preview))
                    if progress and (time.monotonic()-last>=.15 or i==len(changed)):
                        progress(i,len(changed));last=time.monotonic()
            with self.db() as c:
                c.execute("INSERT OR IGNORE INTO roll(path,name) VALUES(?,?)",(str(folder),folder.name))
                rid = c.execute("SELECT id FROM roll WHERE path=?",(str(folder),)).fetchone()[0]
                for name,values,preview in prepared:
                    c.execute("""INSERT INTO photo(rid,name,size,stamp,rating,shot,hier,flat) VALUES(?,?,?,?,?,?,?,?)
                      ON CONFLICT(rid,name) DO UPDATE SET size=excluded.size,stamp=excluded.stamp,
                      rating=excluded.rating,shot=excluded.shot,hier=excluded.hier,flat=excluded.flat""",
                      (rid,name,*files[name],*values))
                    pid = c.execute("SELECT id FROM photo WHERE rid=? AND name=?",(rid,name)).fetchone()[0]
                    os.replace(preview,self.thumb(pid))
                c.execute("UPDATE photo SET listed=0 WHERE rid=? AND listed=1", (rid,))
                c.executemany("UPDATE photo SET listed=1 WHERE rid=? AND name=?", ((rid,n) for n in files))
        return rid, len(files), len(changed)

    def thumb(self,pid):
        return self.thumbs / f"{pid}.jpg"

    def snapshot(self):
        with self.db() as c:
            c.execute("BEGIN")  # Rolls and frames belong to the same committed revision.
            rolls = [dict(r) for r in c.execute("""SELECT r.*,cover.id cover_pid,coalesce(d.model_override,'') model_override,
                coalesce(d.kind_override,'') kind_override FROM roll r LEFT JOIN roll_display d ON r.id=d.rid
                LEFT JOIN photo cover ON cover.id=d.cover_pid AND cover.rid=r.id AND cover.listed=1 ORDER BY r.name,r.id""")]
            photos = [dict(r) for r in c.execute("SELECT * FROM photo WHERE listed=1 ORDER BY rid,name")]
        aliases=marked_aliases(rolls)
        for r in rolls:
            r["hint"], r["device_hint"] = folder_hints(r["name"])
            r.update(resolve(r["name"],r["model_override"],r["kind_override"],aliases))
        by_roll = {r["id"]:r for r in rolls}
        for p in photos:
            for k in ("hier","flat","pending"):
                p[k] = json.loads(p[k])
            p["missing"] = tuple(field for field in DETAIL_FIELDS if not detail_values(p,by_roll[p["rid"]],field))
        return rolls, photos

    def set_cover(self,rid,pid):
        with self.db() as c:
            if pid is not None and not c.execute("SELECT 1 FROM photo WHERE id=? AND rid=? AND listed=1",(pid,rid)).fetchone():
                raise ValueError("只能选择这一卷中仍在片库的照片")
            c.execute("INSERT INTO roll_display(rid,cover_pid) VALUES(?,?) ON CONFLICT(rid) DO UPDATE SET cover_pid=excluded.cover_pid",(rid,pid))

    def first_favorite(self):
        with self.db() as c:
            row=c.execute("SELECT five_star_pid FROM library_display WHERE id=1").fetchone()
            return row[0] if row else None

    def set_first_favorite(self,pid):
        with self.db() as c:
            if pid is not None:
                p=c.execute("SELECT rating,pending_rating FROM photo WHERE id=? AND listed=1",(pid,)).fetchone()
                if not p or display_rating(p)!=5:raise ValueError("请选择片库中的五星照片")
            c.execute("INSERT INTO library_display(id,five_star_pid) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET five_star_pid=excluded.five_star_pid",(pid,))

    def panels(self):
        from .panels import load_spec
        with self.db() as c:
            return [dict(id=r["id"],name=r["name"],spec=load_spec(json.loads(r["spec"]))) for r in c.execute("SELECT * FROM stat_panel ORDER BY id")]

    def overview_view(self):
        from .panels import overview_spec
        with self.db() as c:
            row=c.execute("SELECT spec FROM stat_overview WHERE id=1").fetchone()
            return overview_spec(json.loads(row[0]) if row else None)

    def save_overview_view(self,view):
        with self.db() as c:
            c.execute("INSERT INTO stat_overview VALUES(1,?) ON CONFLICT(id) DO UPDATE SET spec=excluded.spec",
                      (json.dumps({"chart":"timeline","metric":"average",**view},ensure_ascii=False),))

    def save_panel(self,pid,name,spec):
        from .panels import stock_fields,stored_spec,validate
        name=name.strip()
        if not name:raise ValueError("请给面板起一个名字")
        if name=="内置总览":raise ValueError("「内置总览」已被使用，请换一个名字")
        spec=stock_fields(spec);validate(spec);body=json.dumps(stored_spec(spec),ensure_ascii=False)
        with self.db() as c:
            try:
                if pid is None:return c.execute("INSERT INTO stat_panel(name,spec) VALUES(?,?)",(name,body)).lastrowid
                c.execute("UPDATE stat_panel SET name=?,spec=? WHERE id=?",(name,body,pid))
            except sqlite3.IntegrityError:raise ValueError("已存在同名面板，请换一个名字") from None
        return pid

    def delete_panel(self,pid):
        with self.db() as c:c.execute("DELETE FROM stat_panel WHERE id=?",(pid,))

    def roll_notes(self,rid,month,process,method,device,model_override=None,kind_override="",shooting_camera=None):
        if month and not re.fullmatch(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])",month):
            raise ValueError("月份格式为 YYYY-MM，可以留空")
        with self.db() as c:
            c.execute("UPDATE roll SET month=?,process=?,method=?,device=?,shooting_camera=coalesce(?,shooting_camera) WHERE id=?",
                      (month,process,method,device,shooting_camera.strip() if shooting_camera is not None else None,rid))
            if model_override is not None:
                c.execute("""INSERT INTO roll_display(rid,model_override,kind_override) VALUES(?,?,?)
                    ON CONFLICT(rid) DO UPDATE SET model_override=excluded.model_override,kind_override=excluded.kind_override""",
                          (rid,model_override.strip(),kind_override))

    def stage(self,ids,tags=(),rating=None):
        tags = tuple(tags)
        self.stage_many({pid:(tags,rating) for pid in ids})

    def stage_many(self,changes):
        with self.db() as c:
            for pid,(tags,rating) in changes.items():
                tags = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
                if any(any(not part.strip() for part in t.split("|")) or "\n" in t for t in tags):
                    raise ValueError("标签的各层都需要有名字")
                if rating is not None and rating not in range(6):
                    raise ValueError("星级应为 0–5")
                row = c.execute("SELECT * FROM photo WHERE id=?", (pid,)).fetchone()
                prior = json.loads(row["pending"]); source = json.loads(row["hier"])
                pending = [t for t in dict.fromkeys(prior+tags) if t not in source]
                score = row["pending_rating"] if rating is None else (-1 if rating == row["rating"] else rating)
                c.execute("UPDATE photo SET pending=?,pending_rating=? WHERE id=?",(json.dumps(pending,ensure_ascii=False),score,pid))

    def discard(self,ids):
        with self.db() as c:
            c.executemany("UPDATE photo SET pending='[]',pending_rating=-1 WHERE id=?", ((i,) for i in ids))

    def write_one(self,pid):
        with self.db() as c:
            p = c.execute("SELECT p.*,r.path FROM photo p JOIN roll r ON r.id=p.rid WHERE p.id=?", (pid,)).fetchone()
        tags, score = json.loads(p["pending"]), p["pending_rating"]
        if not tags and score < 0:
            return False
        path = Path(p["path"])/p["name"]
        recorded = (p["size"],p["stamp"])
        if sig(path) != recorded:
            raise ValueError("原片已被外部修改，请刷新胶卷后重试")
        with tempfile.TemporaryDirectory(dir=path.parent,prefix=".film-write-") as td:
            stage = Path(td)/path.name
            shutil.copy2(path,stage)
            original = self.read(stage)[0]
            xmp = strings(original.get("XMP-dc:Subject")); iptc = strings(original.get("IPTC:Keywords"))
            hierarchy = strings(original.get("XMP-lr:HierarchicalSubject"))
            args = []
            if tags:
                raw_charset = original.get("IPTC:CodedCharacterSet")
                if "IPTC:ApplicationRecordVersion" in original and raw_charset not in ("UTF8","\x1b%G"):
                    raise ValueError("原片使用其他或未声明的 IPTC 编码，草稿保留")
                args.append("-IPTC:CodedCharacterSet=UTF8")
                words = list(dict.fromkeys(part for tag in tags for part in tag.split("|")))
                args += ["-XMP-lr:HierarchicalSubject+="+t for t in tags if t not in hierarchy]
                args += ["-XMP-dc:Subject+="+w for w in words if w not in xmp]
                args += ["-IPTC:Keywords+="+w for w in words if w not in iptc]
            if score >= 0:
                args.append(f"-XMP-xmp:Rating={score}")
            self.exif_run(["-overwrite_original",*args,"-XMP-xmp:MetadataDate=now",str(stage)])
            after = self.read(stage)[0]
            words = {part for tag in tags for part in tag.split("|")}
            checks = [(set(hierarchy+tags),"XMP-lr:HierarchicalSubject"),(set(xmp)|words,"XMP-dc:Subject"),
                      (set(iptc)|words,"IPTC:Keywords")]
            if any(not want.issubset(strings(after.get(key))) for want,key in checks) or (
                    after.get("XMP-xmp:Rating",0) != (score if score>=0 else original.get("XMP-xmp:Rating",0))):
                raise ValueError("写后回读不一致，原片未替换")
            if sig(path) != recorded:
                raise ValueError("原片在写入期间已变化，草稿保留")
            backup = self.root/"backups"/str(pid)/f"{time.time_ns()}-{path.name}"
            backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,backup)
            os.replace(stage,path)
        with self.db() as c:
            c.execute("UPDATE photo SET size=?,stamp=?,rating=?,shot=?,hier=?,flat=?,pending='[]',pending_rating=-1 WHERE id=?",
                      (*sig(path),*self.from_meta(after),pid))
        return True
