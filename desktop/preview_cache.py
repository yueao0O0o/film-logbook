"""Manage the catalog's 960px JPEG previews. Originals and metadata backups are never cache entries."""
import hashlib
import io
import os
import tempfile
import threading
from pathlib import Path

from tools.make_trial import preview_bytes

MIB=1024*1024
MEMORY_MIB=70
DISK_MIB=2048


class PreviewDisk:
    def __init__(self,library):
        self.lib=library;self.limit=DISK_MIB*MIB;self.used=None;self.generation=0
        self.lock=threading.Lock();self.maintenance=threading.Lock()

    def entries(self):
        rows=[]
        for path in self.lib.thumbs.glob("*.jpg"):
            if not path.stem.isdecimal() or path.is_symlink():continue
            try:st=path.stat()
            except FileNotFoundError:continue
            rows.append((st.st_atime_ns,int(path.stem),st.st_size,st.st_mtime_ns))
        self.used=sum(r[2] for r in rows);return rows

    def install(self,pid,prepared):
        path=self.lib.thumb(pid)
        with self.lock:
            before=path.stat().st_size if self.used is not None and path.exists() else 0
            os.replace(prepared,path)
            if self.used is not None:self.used+=path.stat().st_size-before

    def material(self,photo):
        """A Path or encoded bytes; only called from image/vision workers."""
        target=self.lib.thumb(photo["id"])
        if target.is_file():return target
        ticket=self.generation;source=Path(photo["source_path"]);st=source.stat()
        data=preview_bytes(source)
        with self.lock:
            if self.used is None:self.entries()
            if target.is_file():return target
            stamp=(st.st_size,st.st_mtime_ns)
            if ticket==self.generation and self.used+len(data)<=self.limit and stamp==(photo["size"],photo["stamp"]):
                tmp=None
                try:
                    current=source.stat()
                    if (current.st_size,current.st_mtime_ns)==stamp:
                        with tempfile.NamedTemporaryFile(dir=self.lib.thumbs,delete=False) as f:tmp=Path(f.name);f.write(data)
                        os.replace(tmp,target);self.used+=len(data)
                except OSError:pass  # A full disk need not prevent displaying the decoded photo.
                finally:
                    if tmp:tmp.unlink(missing_ok=True)
        return data

    def for_pillow(self,photo):
        value=self.material(photo)
        return io.BytesIO(value) if isinstance(value,bytes) else value

    def maintain(self,mode="limit"):
        """Oldest read first; commit an identity proof before deleting a regenerable preview."""
        with self.maintenance:
            with self.lock:
                if mode=="clear":self.generation+=1
                entries=self.entries();size=self.used
            target=0 if mode=="clear" else self.limit
            result=dict(used=size,freed=0,removed=0,protected=0,mode=mode)
            if mode=="usage" or size<=target:return result
            with self.lib.db() as db:
                rows=db.execute("SELECT p.id,p.name,p.source_path,p.size,p.stamp,r.path FROM photo p JOIN roll r ON r.id=p.rid").fetchall()
            sources={r["id"]:(Path(r["source_path"]) if r["source_path"] else Path(r["path"] or "")/r["name"],r["size"],r["stamp"]) for r in rows}
            originals={p for p,_,_ in sources.values()}
            candidates=[]
            for _,pid,n,stamp in sorted(entries):
                path=self.lib.thumb(pid);record=sources.get(pid)
                if not record or path in originals:
                    result["protected"]+=1;continue
                src,source_size,source_stamp=record
                try:
                    st=src.stat()
                    if (st.st_size,st.st_mtime_ns)!=(source_size,source_stamp) or not os.access(src,os.R_OK):
                        result["protected"]+=1;continue
                    proof=hashlib.sha256(path.read_bytes()).digest()
                except OSError:result["protected"]+=1;continue
                candidates.append((pid,n,stamp,src,source_size,source_stamp,proof));size-=n
                if size<=target:break
            with self.lib.db() as db:
                db.executemany("INSERT OR REPLACE INTO preview_proof(pid,digest) VALUES(?,?)",((r[0],r[-1]) for r in candidates))
            with self.lock:
                for pid,n,stamp,src,ss,ts,_ in candidates:
                    path=self.lib.thumb(pid)
                    try:
                        st=src.stat();old=path.stat()
                        if (st.st_size,st.st_mtime_ns)!=(ss,ts) or (old.st_size,old.st_mtime_ns)!=(n,stamp):continue
                        path.unlink()
                    except OSError:continue
                    self.used-=n;result["freed"]+=n;result["removed"]+=1
                result["used"]=self.used
            return result

    def after_import(self):
        if self.used is None or self.used>self.limit:self.maintain()
