"""Decode visible images off the UI thread; only the UI thread owns pixmaps and view indexes."""
from collections import OrderedDict
from pathlib import Path
from threading import Event

from PySide6.QtCore import (QBuffer,QIODevice,QModelIndex,QObject,QPersistentModelIndex,QRunnable,QSize,
                            Qt,QThreadPool,Signal)
from PySide6.QtGui import QColorSpace,QImage,QImageReader,QPixmap

from . import appearance
from .preview_cache import DISK_MIB,MEMORY_MIB,MIB


def read_image(source,bounds):
    buffer=None
    if isinstance(source,bytes):
        buffer=QBuffer();buffer.setData(source);buffer.open(QIODevice.ReadOnly);reader=QImageReader(buffer)
    else:reader=QImageReader(str(source))
    reader.setAutoTransform(True);size=reader.size()
    if not size.isValid():return QImage()
    target=QSize(*bounds)
    if reader.transformation().value&4:target.transpose()
    if size.width()>target.width() or size.height()>target.height():reader.setScaledSize(size.scaled(target,Qt.KeepAspectRatio))
    image=reader.read();color=image.colorSpace();srgb=QColorSpace(QColorSpace.SRgb)
    return image.convertedToColorSpace(srgb) if color.isValid() and color!=srgb else image


class Work(QRunnable):
    def __init__(self,fn):super().__init__();self.fn=fn
    def run(self):self.fn()


class Results(QObject):
    tile=Signal(object,QImage)
    detail=Signal(int,QImage,bool)
    space=Signal(object)


class Pictures(QObject):
    detail_ready=Signal(int,QPixmap,bool)
    cache_status=Signal(object)

    def __init__(self,library,parent=None):
        super().__init__(parent);self.library=library;self.records={};self.aspects={}
        prefs=appearance.preferences()
        self.limit=prefs.value("thumbnailMemoryMiB",MEMORY_MIB,type=int)*MIB
        library.preview_cache.limit=prefs.value("thumbnailDiskMiB",DISK_MIB,type=int)*MIB
        self.items=OrderedDict();self.cost=0;self.epoch=0;self.failed=set()
        self.queue=OrderedDict();self.pending={};self.active=set()
        self.pool=QThreadPool(self);self.pool.setMaxThreadCount(2)
        self.detail_pool=QThreadPool(self);self.detail_pool.setMaxThreadCount(1)
        self.service_pool=QThreadPool(self);self.service_pool.setMaxThreadCount(1)
        self.detail_token=0;self.cancelled=Event()
        self.mail=Results();self.mail.tile.connect(self.finish_tile,Qt.QueuedConnection)
        self.mail.detail.connect(self.finish_detail,Qt.QueuedConnection);self.mail.space.connect(self.cache_status,Qt.QueuedConnection)

    def bind(self,records):
        self.records=records;self.failed.clear()

    def aspect(self,pid,photo=None):
        path=self.library.thumb(pid)
        if not path.is_file() and photo and not photo["offline"]:path=Path(photo["source_path"])
        try:stamp=(path,path.stat().st_mtime_ns)
        except OSError:return 1.
        cached=self.aspects.get(pid)
        if cached and cached[0]==stamp:return cached[1]
        reader=QImageReader(str(path));size=reader.size()
        if reader.transformation().value&4:size.transpose()
        ratio=size.width()/size.height() if size.isValid() and size.height()>0 else 1.
        self.aspects[pid]=(stamp,ratio);return ratio

    @staticmethod
    def identity(p):return p["id"],p["source_path"],p["stamp"],p["size"]

    def get(self,pid):
        """Immediate placeholder for the loupe, without disk I/O."""
        if pid not in self.records:return QPixmap()
        identity=self.identity(self.records[pid])
        return next((pix for k,pix in reversed(self.items.items()) if k[:4]==identity),QPixmap())

    def tile(self,pid,rect,view,index):
        p=self.records.get(pid)
        if not p:return QPixmap()
        dpr=view.devicePixelRatioF()
        bounds=tuple(min(960,max(1,round(n*dpr))) for n in (rect.width(),rect.height()))
        key=(*self.identity(p),*bounds)
        if key in self.items:self.items.move_to_end(key);return self.items[key]
        if key not in self.failed:
            if key not in self.pending:self.pending[key]=set();self.queue[key]=p
            self.pending[key].add((view,QPersistentModelIndex(index)))
            self.dispatch()
        return QPixmap()

    @staticmethod
    def visible(view,ix):
        return ix.isValid() and view.isVisible() and view.viewport().rect().intersects(view.visualRect(QModelIndex(ix)))

    def dispatch(self):
        while self.queue and len(self.active)<2:
            key,p=self.queue.popitem(last=False)
            if not any(self.visible(v,i) for v,i in self.pending[key]):
                del self.pending[key];continue
            job=(self.epoch,key);self.active.add(job)
            self.pool.start(Work(lambda j=job,photo=p:self.decode_tile(j,photo)))

    def decode_tile(self,job,p):
        bounds=job[1][-2:];image=QImage()
        try:
            image=read_image(self.library.preview_cache.material(p),bounds)
            if image.isNull() and not p["offline"]:image=read_image(p["source_path"],bounds)
        except (OSError,ValueError):pass
        self.mail.tile.emit(job,image)

    def trim_memory(self):
        while self.cost>self.limit and self.items:
            _,old=self.items.popitem(last=False);self.cost-=old.width()*old.height()*4

    def finish_tile(self,job,image):
        self.active.discard(job);epoch,key=job
        if epoch==self.epoch:
            targets=self.pending.pop(key,())
            if image.isNull():self.failed.add(key)
            else:
                pix=QPixmap.fromImage(image);self.items[key]=pix;self.cost+=pix.width()*pix.height()*4;self.trim_memory()
                for view,ix in targets:
                    if self.visible(view,ix):view.viewport().update(view.visualRect(QModelIndex(ix)))
        self.dispatch()

    def clear_memory(self):
        self.epoch+=1;self.items.clear();self.cost=0;self.aspects.clear();self.failed.clear();self.pending.clear();self.queue.clear()

    def cancel_detail(self):
        self.cancelled.set();self.detail_pool.clear();self.detail_token+=1

    def request_detail(self,p,bounds,with_preview=True):
        self.cancel_detail();token=self.detail_token;stop=self.cancelled=Event()
        def work():
            path=self.library.thumb(p["id"])
            if with_preview and not stop.is_set() and path.is_file():
                preview=read_image(path,(960,960))
                if not preview.isNull() and not stop.is_set():self.mail.detail.emit(token,preview,False)
            if not stop.is_set() and not p["offline"]:
                image=read_image(p["source_path"],bounds)
                if not image.isNull() and not stop.is_set():self.mail.detail.emit(token,image,True)
        self.detail_pool.start(Work(work));return token

    def finish_detail(self,token,image,original):
        if token==self.detail_token:self.detail_ready.emit(token,QPixmap.fromImage(image),original)

    def set_limits(self,memory,disk):
        self.limit=memory*MIB;self.trim_memory();self.library.preview_cache.limit=disk*MIB
        prefs=appearance.preferences();prefs.setValue("thumbnailMemoryMiB",memory);prefs.setValue("thumbnailDiskMiB",disk)
        self.maintain("limit")

    def maintain(self,mode):
        if mode=="clear":self.clear_memory()
        def work():
            try:result=self.library.preview_cache.maintain(mode)
            except Exception as exc:result=dict(error=str(exc),mode=mode)
            self.mail.space.emit(result)
        self.service_pool.start(Work(work))
