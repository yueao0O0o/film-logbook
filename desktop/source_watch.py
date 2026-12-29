"""Observe original directories; filesystem checks stay off the GUI thread."""
from pathlib import Path
from PySide6.QtCore import QFileSystemWatcher,QObject,QRunnable,QThreadPool,QTimer,Signal


def watch_paths(parents):
    paths=set()
    for p in parents:
        if not p.is_absolute():continue
        while p.parent!=p and not p.is_dir():p=p.parent
        paths.add(str(p))
    return paths


def watch_inputs(rolls,photos):
    files=[(p["id"],Path(p["source_path"])) for p in photos]
    folders=[(r["id"],Path(r["path"])) for r in rolls if r["path"]]
    parents={p.parent for _,p in files}|{p for _,p in folders}
    return files,folders,parents,watch_paths(parents)


class LinkCheck(QRunnable):
    class Result(QObject):
        available=Signal(object)

    def __init__(self,revision,files,folders,parents):
        super().__init__();self.inputs=revision,files,folders,parents;self.result=self.Result()

    def run(self):
        revision,files,folders,parents=self.inputs
        self.result.available.emit((revision,{i for i,p in files if not p.is_file()},{i for i,p in folders if not p.is_dir()},watch_paths(parents)))


class SourceWatch(QObject):
    changed=Signal(object,object)

    def __init__(self,parent):
        super().__init__(parent);self.revision=0;self.files=[];self.folders=[];self.running=False;self.again=False
        self.fs=QFileSystemWatcher(self);self.timer=QTimer(self);self.timer.setSingleShot(True)
        self.timer.setInterval(350);self.timer.timeout.connect(self.check);self.fs.directoryChanged.connect(lambda _:self.timer.start())

    def set_sources(self,inputs):
        self.revision+=1
        self.files,self.folders,self.parents,paths=inputs;self.watch_dirs(paths)

    def watch_dirs(self,paths):
        old=set(self.fs.directories())
        if old-paths:self.fs.removePaths(list(old-paths))
        if paths-old:self.fs.addPaths(list(paths-old))

    def check(self):
        if self.running:self.again=True;return
        if not self.files and not self.folders:return
        self.running=True;check=LinkCheck(self.revision,self.files,self.folders,self.parents)
        check.result.available.connect(self.receive);QThreadPool.globalInstance().start(check)

    def receive(self,result):
        self.running=False;revision,files,folders,paths=result
        if revision==self.revision:self.changed.emit(files,folders);self.watch_dirs(paths)
        if self.again:self.again=False;self.timer.start()
