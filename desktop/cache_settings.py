from PySide6.QtWidgets import QDialog,QFormLayout,QHBoxLayout,QSpinBox,QVBoxLayout
from .preview_cache import MIB
from .studio import action,label


class CacheSettings(QDialog):
    def __init__(self,parent,pictures):
        super().__init__(parent);self.pictures=pictures;self.setWindowTitle("缩略图缓存");self.resize(430,235)
        box=QVBoxLayout(self);box.addWidget(label("缩略图缓存","sectionTitle"))
        form=QFormLayout();box.addLayout(form);self.memory=QSpinBox();self.disk=QSpinBox()
        for name,spin,low,high,value in (("内存上限",self.memory,32,2048,pictures.limit),("磁盘上限",self.disk,64,65536,pictures.library.preview_cache.limit)):
            spin.setRange(low,high);spin.setSuffix(" MiB");spin.setValue(value//MIB);spin.setAccessibleName(name);form.addRow(name,spin)
        self.usage=label("正在计算占用…","subtle");box.addWidget(self.usage)
        note=label("清理会释放内存并移除可从原片重建的预览。原片丢失或已经变动的预览会保留，即使超过磁盘上限。","muted")
        note.setWordWrap(True);box.addWidget(note)
        self.status=label("","muted");self.status.setWordWrap(True);box.addWidget(self.status)
        row=QHBoxLayout();self.clear=action("清理缓存",lambda:self.perform("clear"),tone="quiet");row.addWidget(self.clear);row.addStretch()
        self.save=action("保存上限",lambda:self.perform("limit"),tone="primary");row.addWidget(self.save)
        row.addWidget(action("关闭",self.accept));box.addLayout(row)
        pictures.cache_status.connect(self.report);pictures.maintain("usage")

    def perform(self,mode):
        self.clear.setEnabled(False);self.save.setEnabled(False);self.status.setText("正在处理…")
        if mode=="clear":self.pictures.maintain(mode)
        else:self.pictures.set_limits(self.memory.value(),self.disk.value())

    def report(self,result):
        self.clear.setEnabled(True);self.save.setEnabled(True)
        if "error" in result:self.status.setText("未完成："+result["error"]);return
        self.usage.setText(f'当前占用：内存 {self.pictures.cost/MIB:.1f} MiB  ·  磁盘 {result["used"]/MIB:.1f} MiB')
        if result["mode"]=="clear":
            self.status.setText(f'已清理 {result["removed"]} 张预览（{result["freed"]/MIB:.1f} MiB），保留 {result["protected"]} 张受保护预览')
        elif result["mode"]=="limit":self.status.setText("上限已生效")
