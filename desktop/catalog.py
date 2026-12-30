import json
import hashlib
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

from tools.make_trial import META, folder_clues, preview_bytes, strings
from .stocks import CINESTILL_800T,inherited_model,marked_aliases,resolve
from .preview_cache import PreviewDisk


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


def source_path(photo,roll_path):
    return Path(photo["source_path"] or Path(roll_path)/photo["name"])


def effective_tags(photo):
    removed=photo.get("pending_remove",())
    return [s for s in photo["hier"] if s not in removed]+photo["pending"]


def is_pending(photo):
    return bool(photo["pending"] or photo.get("pending_remove") or photo["pending_rating"]>=0)


def labels(photo, category, draft=False):
    entries = effective_tags(photo) if draft else photo["hier"]
    prefix = category + "|"
    return sorted({value for s in entries if s.startswith(prefix) and (value := s[len(prefix):].strip().strip("|").strip())})


DETAIL_TAGS = {"主题":"主题", "胶片类型":"胶卷", "拍摄相机":"相机", "地点":"地点"}
DETAIL_FIELDS = (*DETAIL_TAGS, "评分")
TAG_FIELDS = {tag:field for field,tag in DETAIL_TAGS.items()}
FORMAT_PREFIXES=("胶片规格|","胶卷规格|","胶片大小|","胶片尺寸|")


def detail_values(photo, roll, field):
    if field == "评分":
        score = display_rating(photo)
        return [f"{score} 星"] if score else []
    if field == "胶片类型":
        stock = roll["film_model"] or roll["film_kind"]
        if stock:return [stock]
    if field=="拍摄相机":return shooting_cameras(photo,roll,True)
    values = labels(photo, DETAIL_TAGS[field], True)
    return values


def missing_fields(photo,roll):
    return tuple(field for field in DETAIL_FIELDS if not detail_values(photo,roll,field))


def shooting_cameras(photo,roll,draft=False):
    values=labels(photo,"相机",draft) or labels(photo,"拍摄相机",draft) or labels(photo,"拍摄机器",draft)
    # Lightroom may include both a parent (尼康) and its more precise leaf (尼康|F2).
    return [v for v in values if not any(w.startswith(v+"|") for w in values)] or ([roll["shooting_camera"]] if roll.get("shooting_camera") else [])


def photo_edits(photos, tags, rating, only_missing,remove=()):
    """Prepare each frame's changes separately so a batch can fill just its empty fields."""
    changes = {}
    if not tags and not remove and rating is None:return changes
    for p in photos:
        additions = []
        for tag in tags:
            category = tag.partition("|")[0]
            if only_missing:
                field = TAG_FIELDS.get(category)
                if field and field not in p["missing"]:continue
                if not field and labels(p,category,True):continue
            if tag not in effective_tags(p):additions.append(tag)
        score = None
        if rating is not None and rating != display_rating(p) and (not only_missing or "评分" in p["missing"]):
            score = rating
        drops=[t for t in remove if t in effective_tags(p) and not only_missing]
        if additions or score is not None or drops:changes[p["id"]] = (additions, score, drops)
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


PHOTO_SCHEMA="""CREATE TABLE IF NOT EXISTS photo(
    id INTEGER PRIMARY KEY, rid INTEGER NOT NULL, name TEXT NOT NULL,
    size INTEGER, stamp INTEGER, rating INTEGER DEFAULT 0, shot TEXT, hier TEXT, flat TEXT,
    pending TEXT DEFAULT '[]', pending_rating INTEGER DEFAULT -1, listed INTEGER DEFAULT 1,
    source_path TEXT, display_name TEXT DEFAULT '', pending_remove TEXT DEFAULT '[]', UNIQUE(rid,source_path))"""


class Catalog:
    def __init__(self, root=None, exif=None):
        self.root = Path(root or default_root()).resolve()
        self.thumbs = self.root / "previews"
        self.thumbs.mkdir(parents=True, exist_ok=True)
        self.preview_cache=PreviewDisk(self)
        bundled = resource("exiftool.exe" if os.name == "nt" else "exiftool")
        self.exif = exif or (str(bundled) if bundled.is_file() else shutil.which("exiftool"))
        with self.db() as c:
            c.executescript(f"""
              CREATE TABLE IF NOT EXISTS roll(
                id INTEGER PRIMARY KEY, path TEXT UNIQUE, name TEXT, month TEXT DEFAULT '',
                process TEXT DEFAULT '', method TEXT DEFAULT '', device TEXT DEFAULT '',
                shooting_camera TEXT NOT NULL DEFAULT '', film_format TEXT NOT NULL DEFAULT '', display_name TEXT DEFAULT '', removed INTEGER DEFAULT 0);
              {PHOTO_SCHEMA};
              CREATE TABLE IF NOT EXISTS feature(
                pid INTEGER PRIMARY KEY, revision TEXT, stamp INTEGER, vector BLOB);
              CREATE TABLE IF NOT EXISTS preview_proof(pid INTEGER PRIMARY KEY,digest BLOB NOT NULL);
              CREATE TABLE IF NOT EXISTS roll_display(
                rid INTEGER PRIMARY KEY, cover_pid INTEGER, model_override TEXT DEFAULT '', kind_override TEXT DEFAULT '');
              CREATE TABLE IF NOT EXISTS stat_panel(
                id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, spec TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS stat_overview(
                id INTEGER PRIMARY KEY CHECK(id=1), spec TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS studio_settings(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS roll_cost(rid INTEGER PRIMARY KEY, film_cents INTEGER, lab_cents INTEGER);
            """)
            c.execute("BEGIN")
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
            if version<3:
                cols={r["name"] for r in c.execute("PRAGMA table_info(roll)")}
                if "film_format" not in cols:c.execute("ALTER TABLE roll ADD COLUMN film_format TEXT NOT NULL DEFAULT ''")
                if "display_name" not in cols:c.execute("ALTER TABLE roll ADD COLUMN display_name TEXT DEFAULT ''")
                if "removed" not in cols:c.execute("ALTER TABLE roll ADD COLUMN removed INTEGER DEFAULT 0")
                if "source_path" not in {r["name"] for r in c.execute("PRAGMA table_info(photo)")}:
                    c.execute("ALTER TABLE photo RENAME TO old_photo")
                    columns=[r["name"] for r in c.execute("PRAGMA table_info(old_photo)")]
                    c.execute(PHOTO_SCHEMA)
                    fields=",".join(columns);c.execute(f"INSERT INTO photo({fields}) SELECT {fields} FROM old_photo")
                    for row in c.execute("SELECT p.id,p.name,r.path FROM photo p JOIN roll r ON r.id=p.rid").fetchall():
                        c.execute("UPDATE photo SET source_path=?,listed=1 WHERE id=?",(str(Path(row["path"])/row["name"]),row["id"]))
                    c.execute("DROP TABLE old_photo")
                c.execute("PRAGMA user_version=3")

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

    def scan(self,folder,progress=None):
        folder=Path(folder).expanduser().resolve(strict=True)
        with self.db() as c:
            row=c.execute("SELECT id FROM roll WHERE path=?",(str(folder),)).fetchone()
        paths=self.folder_files(folder)
        if not row and not paths:raise ValueError("请选择直接包含 JPG/JPEG 的胶卷文件夹")
        return self.index_files(row[0] if row else None,paths,folder,progress,folder)

    @staticmethod
    def folder_files(folder):
        return sorted(p for p in folder.iterdir() if p.suffix.lower() in (".jpg",".jpeg") and p.is_file())

    def index_files(self,rid,paths,folder=None,progress=None,metadata_folder=None,restore=False):
        paths=list(dict.fromkeys(paths))
        with self.db() as c:
            old={source_path(r,folder):r for r in c.execute("SELECT * FROM photo WHERE rid=?",(rid,))}
            evicted={r[0] for r in c.execute("SELECT pid FROM preview_proof JOIN photo ON pid=id WHERE rid=?",(rid,))}
        paths=[p for p in paths if restore or p not in old or old[p]["listed"]]
        stamps={p:sig(p) for p in paths}
        changed=[p for p in paths if p not in old or stamps[p]!=(old[p]["size"],old[p]["stamp"])
                 or old[p]["id"] not in evicted and not self.thumb(old[p]["id"]).is_file()]
        with tempfile.TemporaryDirectory(dir=self.thumbs,prefix=".import-") as td:
            prepared=[]
            if changed:
                metadata={Path(r["SourceFile"]):r for r in self.read(metadata_folder)} if metadata_folder else {}
                last=0.
                for i,path in enumerate(changed,1):
                    m=metadata.get(path) or self.read(path)[0]
                    values=self.from_meta(m);preview=Path(td)/str(i);preview.write_bytes(preview_bytes(path))
                    if sig(path)!=stamps[path]:raise ValueError(f"读取期间原片发生变化：{path.name}")
                    prepared.append((path,values,preview))
                    if progress and (time.monotonic()-last>=.15 or i==len(changed)):
                        progress(i,len(changed));last=time.monotonic()
            with self.db() as c:
                if rid is None:
                    rid=c.execute("INSERT INTO roll(path,name) VALUES(?,?)",(str(folder),folder.name)).lastrowid
                elif not c.execute("SELECT 1 FROM roll WHERE id=? AND removed=0",(rid,)).fetchone():raise ValueError("胶卷已从片库移除")
                for path,values,preview in prepared:
                    if path in old:
                        pid=old[path]["id"]
                        c.execute("UPDATE photo SET size=?,stamp=?,rating=?,shot=?,hier=?,flat=?,source_path=? WHERE id=?",
                                  (*stamps[path],*values,str(path),pid))
                    else:
                        pid=c.execute("""INSERT INTO photo(rid,name,source_path,size,stamp,rating,shot,hier,flat)
                            VALUES(?,?,?,?,?,?,?,?,?)""",(rid,path.name,str(path),*stamps[path],*values)).lastrowid
                    self.preview_cache.install(pid,preview)
                    c.execute("DELETE FROM preview_proof WHERE pid=?",(pid,))
                if restore:c.executemany("UPDATE photo SET listed=1 WHERE id=?",((old[p]["id"],) for p in paths if p in old and not old[p]["listed"]))
        if changed:self.preview_cache.after_import()
        return rid,len(paths),len(changed)

    def create_roll(self,name,film_format="135"):
        if not name.strip():raise ValueError("请输入胶卷名称")
        if film_format not in ("135","120"):raise ValueError("请选择 135 或 120")
        with self.db() as c:return c.execute("INSERT INTO roll(name,film_format) VALUES(?,?)",(name.strip(),film_format)).lastrowid

    def rename(self,table,row_id,name):
        if table not in ("roll","photo") or not name.strip():raise ValueError("名称不能为空")
        with self.db() as c:c.execute(f"UPDATE {table} SET display_name=? WHERE id=?",(name.strip(),row_id))

    def add_photos(self,rid,paths,progress=None):
        paths=[Path(p).expanduser().resolve(strict=True) for p in paths]
        if any(p.suffix.lower() not in (".jpg",".jpeg") or not p.is_file() for p in paths):raise ValueError("请选择 JPG/JPEG 文件")
        with self.db() as c:folder=c.execute("SELECT path FROM roll WHERE id=?",(rid,)).fetchone()[0]
        return self.index_files(rid,paths,folder,progress,restore=True)

    def refresh_roll(self,rid,progress=None):
        with self.db() as c:
            folder=c.execute("SELECT path FROM roll WHERE id=?",(rid,)).fetchone()[0]
            paths=[source_path(r,folder) for r in c.execute("SELECT * FROM photo WHERE listed=1 AND rid=?",(rid,))]
        folder=Path(folder) if folder else None
        # Missing originals stay in the catalog with their preview and draft intact.
        discovered=self.folder_files(folder) if folder and folder.is_dir() else []
        return self.index_files(rid,discovered+[p for p in paths if p.is_file()],folder,progress,
                                folder if discovered and all(p.parent==folder for p in paths if p.is_file()) else None)

    def remove_photos(self,ids):
        with self.db() as c:c.executemany("UPDATE photo SET listed=0 WHERE id=?",((i,) for i in ids))

    def remove_rolls(self,ids):
        with self.db() as c:
            for rid in ids:
                c.execute("UPDATE photo SET listed=0 WHERE rid=?",(rid,))
                c.execute("UPDATE roll SET path=NULL,removed=1 WHERE id=?",(rid,))
            # Saved scopes use stable IDs. Never let a later roll inherit a removed roll's scope.
            for row in c.execute("SELECT id,spec FROM stat_panel UNION ALL SELECT -1,spec FROM stat_overview").fetchall():
                spec=json.loads(row["spec"]);selection=spec.get("roll_ids")
                if selection is not None and set(selection).intersection(ids):
                    spec["roll_ids"]=[i for i in selection if i not in ids]
                    if row["id"]<0:c.execute("UPDATE stat_overview SET spec=?",(json.dumps(spec,ensure_ascii=False),))
                    else:c.execute("UPDATE stat_panel SET spec=? WHERE id=?",(json.dumps(spec,ensure_ascii=False),row["id"]))

    def rebind(self,rid,bindings,new_folder=None):
        """Prepare replacement previews first; move the whole set of references in one transaction."""
        completed=[]
        with tempfile.TemporaryDirectory(dir=self.thumbs,prefix=".relink-") as td:
            for row,path in bindings:
                if not row["listed"] or not path.is_file():continue
                if path.suffix.lower() not in (".jpg",".jpeg"):raise ValueError("请选择 JPG/JPEG 原片")
                stamp=sig(path);values=self.from_meta(self.read(path)[0])
                preview=Path(td)/str(row["id"]);preview.write_bytes(preview_bytes(path))
                if new_folder:
                    prior=self.thumb(row["id"])
                    if prior.is_file():matches=prior.read_bytes()==preview.read_bytes()
                    else:
                        digest=row["preview_digest"]
                        matches=hashlib.sha256(preview.read_bytes()).digest()==digest if digest else stamp==(row["size"],row["stamp"])
                    if not matches:raise ValueError(f"同名文件与原片不一致：{path.name}。请核对目录，或在照片上单独更改关联。")
                if sig(path)!=stamp:raise ValueError("读取期间原片发生变化")
                completed.append((row["id"],stamp,values,preview))
            if not completed:raise ValueError("未找到可重新关联的原片")
            with self.db() as c:
                previous_folder=c.execute("SELECT path FROM roll WHERE id=?",(rid,)).fetchone()[0]
                for row,path in bindings:
                    pid=row["id"]
                    other=c.execute("SELECT * FROM photo WHERE rid=? AND source_path=? AND id<>?",(rid,str(path),pid)).fetchone()
                    if other:
                        if json.loads(other["pending"]) or json.loads(other["pending_remove"]) or other["pending_rating"]>=0 or other["display_name"]:
                            raise ValueError("新路径已有独立编辑记录，请先处理那张照片的草稿或显示名称")
                        c.execute("UPDATE roll_display SET cover_pid=? WHERE rid=? AND cover_pid=?",(pid,rid,other["id"]))
                        c.execute("DELETE FROM feature WHERE pid=?",(other["id"],));c.execute("DELETE FROM photo WHERE id=?",(other["id"],))
                        c.execute("DELETE FROM preview_proof WHERE pid=?",(other["id"],))
                    c.execute("UPDATE photo SET source_path=?,name=? WHERE id=?",(str(path),path.name,pid))
                    old=source_path(row,previous_folder)
                    if not new_folder and previous_folder and old.parent==Path(previous_folder) and old!=path:
                        # A later folder scan must not add the replaced source back as a new photo.
                        c.execute("INSERT OR IGNORE INTO photo(rid,name,source_path,listed,hier,flat) VALUES(?,?,?,0,'[]','[]')",(rid,old.name,str(old)))
                for pid,stamp,values,preview in completed:
                    c.execute("UPDATE photo SET size=?,stamp=?,rating=?,shot=?,hier=?,flat=? WHERE id=?",(*stamp,*values,pid))
                    c.execute("DELETE FROM feature WHERE pid=?",(pid,))
                if new_folder:c.execute("UPDATE roll SET path=? WHERE id=?",(str(new_folder),rid))
                for pid,_,_,preview in completed:
                    self.preview_cache.install(pid,preview);c.execute("DELETE FROM preview_proof WHERE pid=?",(pid,))
        self.preview_cache.after_import()
        return len(completed)

    def relink(self,pid,path):
        path=Path(path).expanduser().resolve(strict=True)
        with self.db() as c:row=c.execute("SELECT * FROM photo WHERE id=? AND listed=1",(pid,)).fetchone()
        if not row:raise ValueError("照片已从片库移除")
        return self.rebind(row["rid"],[(row,path)])

    def relink_folder(self,rid,new_folder):
        folder=Path(new_folder).expanduser().resolve(strict=True)
        with self.db() as c:
            old=c.execute("SELECT path FROM roll WHERE id=?",(rid,)).fetchone()[0]
            if not old:raise ValueError("新建胶卷请在照片上选择「重新定位原片」")
            rows=c.execute("SELECT p.*,proof.digest preview_digest FROM photo p LEFT JOIN preview_proof proof ON p.id=proof.pid WHERE p.rid=?",(rid,)).fetchall()
            if c.execute("SELECT 1 FROM roll WHERE path=? AND id<>?",(str(folder),rid)).fetchone():raise ValueError("该目录已绑定其他胶卷")
        bound=[]
        for row in rows:
            src=source_path(row,old);target=folder/src.name
            if src.parent==Path(old) and (not row["listed"] or target.is_file() or not src.is_file()):bound.append((row,target))
        return self.rebind(rid,bound,folder)

    def thumb(self,pid):
        return self.thumbs / f"{pid}.jpg"

    def snapshot(self):
        with self.db() as c:
            c.execute("BEGIN")  # Rolls and frames belong to the same committed revision.
            rolls = [dict(r) for r in c.execute("""SELECT r.*,cover.id cover_pid,coalesce(d.model_override,'') model_override,
                coalesce(d.kind_override,'') kind_override,rc.film_cents,rc.lab_cents
                FROM roll r LEFT JOIN roll_display d ON r.id=d.rid LEFT JOIN roll_cost rc ON rc.rid=r.id
                LEFT JOIN photo cover ON cover.id=d.cover_pid AND cover.rid=r.id AND cover.listed=1 WHERE r.removed=0 ORDER BY coalesce(nullif(r.display_name,''),r.name),r.id""")]
            photos = [dict(r) for r in c.execute("SELECT * FROM photo WHERE listed=1 ORDER BY rid,name")]
        aliases=marked_aliases(rolls)
        for r in rolls:
            r["hint"], r["hint_end"], r["device_hint"] = folder_clues(r["name"])
            r.update(resolve(r["name"],r["model_override"],r["kind_override"],aliases))
            if r["model_override"] and r["film_model"]==CINESTILL_800T:r["model_override"]=CINESTILL_800T
            r["source_name"]=r["name"];r["name"]=r["display_name"] or r["name"]
            r["folder_missing"]=bool(r["path"] and not Path(r["path"]).is_dir())
        by_roll = {r["id"]:r for r in rolls}
        formats={}
        for p in photos:
            for k in ("hier","flat","pending","pending_remove"):
                p[k] = json.loads(p[k])
            path=source_path(p,by_roll[p["rid"]]["path"]);p["source_path"]=str(path)
            p["offline"]=not path.is_file();p["name"]=p["display_name"] or p["name"]
            if not by_roll[p["rid"]]["film_format"]:
                for t in p["hier"]:
                    if t.startswith(FORMAT_PREFIXES) and t.partition("|")[2] in ("135","120"):
                        formats.setdefault(p["rid"],set()).add(t.partition("|")[2])
            p["missing"] = missing_fields(p,by_roll[p["rid"]])
        for r in rolls:
            tagged=formats.get(r["id"],set())
            r["film_format"]=r["film_format"] or (next(iter(tagged)) if len(tagged)==1 else "待确认" if tagged else "135")
        return rolls, photos

    def set_cover(self,rid,pid):
        with self.db() as c:
            if pid is not None and not c.execute("SELECT 1 FROM photo WHERE id=? AND rid=? AND listed=1",(pid,rid)).fetchone():
                raise ValueError("只能选择这一卷中仍在片库的照片")
            c.execute("INSERT INTO roll_display(rid,cover_pid) VALUES(?,?) ON CONFLICT(rid) DO UPDATE SET cover_pid=excluded.cover_pid",(rid,pid))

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

    def studio_settings(self):
        from .costs import settings
        with self.db() as c:row=c.execute("SELECT data FROM studio_settings WHERE id=1").fetchone()
        return settings(json.loads(row[0]) if row else None)

    def save_studio_settings(self,cfg):
        with self.db() as c:
            c.execute("INSERT INTO studio_settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                      (json.dumps(cfg,ensure_ascii=False),))

    def roll_notes(self,rid,month,process,method,device,model_override=None,kind_override="",shooting_camera=None,film_format=None,costs=None):
        if month and not re.fullmatch(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])",month):
            raise ValueError("月份格式为 YYYY-MM，可以留空")
        if film_format is not None and film_format not in ("135","120"):raise ValueError("请选择 135 或 120")
        if costs is not None:
            from .costs import MAX_CENTS
            if any(v is not None and (type(v) is not int or not 0<=v<=MAX_CENTS) for v in costs):
                raise ValueError("单卷金额须为非负金额，最多两位小数")
        with self.db() as c:
            c.execute("UPDATE roll SET month=?,process=?,method=?,device=?,shooting_camera=coalesce(?,shooting_camera),film_format=coalesce(?,film_format) WHERE id=?",
                      (month,process,method,device,shooting_camera.strip() if shooting_camera is not None else None,film_format,rid))
            if model_override is not None:
                c.execute("""INSERT INTO roll_display(rid,model_override,kind_override) VALUES(?,?,?)
                    ON CONFLICT(rid) DO UPDATE SET model_override=excluded.model_override,kind_override=excluded.kind_override""",
                          (rid,model_override.strip(),kind_override))
            if costs is not None:
                if all(v is None for v in costs):c.execute("DELETE FROM roll_cost WHERE rid=?",(rid,))
                else:c.execute("""INSERT INTO roll_cost VALUES(?,?,?) ON CONFLICT(rid)
                    DO UPDATE SET film_cents=excluded.film_cents,lab_cents=excluded.lab_cents""",(rid,*costs))

    def stage(self,ids,tags=(),rating=None):
        tags = tuple(tags)
        self.stage_many({pid:(tags,rating) for pid in ids})

    def stage_many(self,changes):
        scores={}
        with self.db() as c:
            for pid,change in changes.items():
                tags,rating=change[:2];drops=set(change[2]) if len(change)>2 else set()
                tags = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
                if any(any(not part.strip() for part in t.split("|")) or "\n" in t or "\r" in t for t in [*tags,*drops]):
                    raise ValueError("标签的各层都需要有名字")
                if rating is not None and rating not in range(6):
                    raise ValueError("星级应为 0–5")
                row = c.execute("SELECT * FROM photo WHERE id=? AND listed=1", (pid,)).fetchone()
                if not row:raise ValueError("照片已从片库移除")
                source=json.loads(row["hier"]);prior=json.loads(row["pending"]);removed=set(json.loads(row["pending_remove"]))
                want=list(dict.fromkeys([t for t in source if t not in removed and t not in drops]+[t for t in prior if t not in drops]+tags))
                pending=[t for t in want if t not in source];removed=[t for t in source if t not in want]
                score = row["pending_rating"] if rating is None else (-1 if rating == row["rating"] else rating)
                c.execute("UPDATE photo SET pending=?,pending_rating=?,pending_remove=? WHERE id=?",(json.dumps(pending,ensure_ascii=False),score,json.dumps(removed,ensure_ascii=False),pid))
                if rating is not None:scores[pid]=score
        return scores

    def discard(self,ids):
        with self.db() as c:
            c.executemany("UPDATE photo SET pending='[]',pending_remove='[]',pending_rating=-1 WHERE id=?", ((i,) for i in ids))

    def write_one(self,pid):
        with self.db() as c:
            p = c.execute("SELECT p.*,r.path FROM photo p JOIN roll r ON r.id=p.rid WHERE p.id=? AND p.listed=1", (pid,)).fetchone()
        if not p:raise ValueError("照片已从片库移除")
        tags, drops,score = json.loads(p["pending"]),json.loads(p["pending_remove"]),p["pending_rating"]
        if not tags and not drops and score < 0:
            return False
        path=source_path(p,p["path"])
        if not path.is_file():raise ValueError("原片丢失，请先重新定位；草稿已保留")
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
            target_hier=list(dict.fromkeys([t for t in hierarchy if t not in drops]+tags))
            words=lambda entries:{part for tag in entries for part in tag.split("|")}
            remove_words=words(t for t in drops if t in hierarchy)-words(target_hier)
            add_words=list(dict.fromkeys(part for tag in tags for part in tag.split("|")))
            target_xmp=(set(xmp)-remove_words)|set(add_words);target_iptc=(set(iptc)-remove_words)|set(add_words)
            if tags or drops:
                raw_charset = original.get("IPTC:CodedCharacterSet")
                if "IPTC:ApplicationRecordVersion" in original and raw_charset not in ("UTF8","\x1b%G"):
                    raise ValueError("原片使用其他或未声明的 IPTC 编码，草稿保留")
                args.append("-IPTC:CodedCharacterSet=UTF8")
                for key,before,want in (("XMP-lr:HierarchicalSubject",hierarchy,set(target_hier)),("XMP-dc:Subject",xmp,target_xmp),("IPTC:Keywords",iptc,target_iptc)):
                    args += [f"-{key}-="+v for v in before if v not in want]
                    args += [f"-{key}+="+v for v in sorted(want-set(before))]
            if score >= 0:
                args.append(f"-XMP-xmp:Rating={score}")
            self.exif_run(["-overwrite_original",*args,"-XMP-xmp:MetadataDate=now",str(stage)])
            after = self.read(stage)[0]
            checks=[(set(target_hier),"XMP-lr:HierarchicalSubject"),(target_xmp,"XMP-dc:Subject"),(target_iptc,"IPTC:Keywords")]
            if any(want!=set(strings(after.get(key))) for want,key in checks) or (
                    after.get("XMP-xmp:Rating",0) != (score if score>=0 else original.get("XMP-xmp:Rating",0))):
                raise ValueError("写后回读不一致，原片未替换")
            if sig(path) != recorded:
                raise ValueError("原片在写入期间已变化，草稿保留")
            backup = self.root/"backups"/str(pid)/f"{time.time_ns()}-{path.name}"
            backup.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,backup)
            os.replace(stage,path)
        with self.db() as c:
            c.execute("UPDATE photo SET size=?,stamp=?,rating=?,shot=?,hier=?,flat=?,pending='[]',pending_remove='[]',pending_rating=-1 WHERE id=?",
                      (*sig(path),*self.from_meta(after),pid))
        return True
