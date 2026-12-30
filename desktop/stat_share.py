"""Local preview, clipboard and PNG export of one statistics image."""
from pathlib import Path

from PySide6.QtCore import QDate,QEvent,QIODevice,QSaveFile,QStandardPaths,Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QApplication,QCheckBox,QDialog,QFileDialog,QFrame,QHBoxLayout,
                               QMessageBox,QScrollArea,QVBoxLayout,QWidget)

from . import appearance
from .stat_report import MODULES,WIDTH,Report,render_report
from .studio import action,label


class ImagePage(QWidget):
    def paintEvent(self,event):
        if not hasattr(self,"image"):return
        p=QPainter(self);p.setRenderHint(QPainter.SmoothPixmapTransform);p.drawImage(self.rect(),self.image);p.end()


class ShareDialog(QDialog):
    def __init__(self,stats):
        super().__init__(stats)
        self.setWindowTitle("分享拍摄统计");self.report=Report(stats)
        self.pref="statistics/share/"+(self.report.panel_module or "overview")
        selected=appearance.preferences().value(self.pref,self.report.panel_module or "",type=str).split(",")
        box=QVBoxLayout(self);box.setContentsMargins(16,13,16,13);box.setSpacing(9)
        options=QHBoxLayout();options.setSpacing(14);options.addWidget(label("总览 + 时间线","scopeTitle"))
        sep=QFrame();sep.setFrameShape(QFrame.VLine);options.addWidget(sep)
        self.choices={}
        for key,title in MODULES.items():
            check=QCheckBox(title);check.setAccessibleName("分享图包含"+title);check.setChecked(key in selected)
            self.choices[key]=check;options.addWidget(check);check.toggled.connect(self.change_modules)
        options.addStretch();box.addLayout(options)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(False);self.scroll.setAlignment(Qt.AlignHCenter|Qt.AlignTop)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.scroll.setFrameShape(QFrame.NoFrame)
        self.page=ImagePage();self.page.setAccessibleName("统计分享图预览");self.scroll.setWidget(self.page)
        self.scroll.viewport().installEventFilter(self);box.addWidget(self.scroll,1)
        bar=QHBoxLayout();self.status=label("","muted");bar.addWidget(self.status,1)
        self.copy=action("复制图片",self.copy_image);self.save=action("保存 PNG…",self.save_image,"share","primary")
        bar.addWidget(self.copy);bar.addWidget(self.save);box.addLayout(bar)
        screen=self.screen().availableGeometry();self.resize(min(780,screen.width()-40),min(830,screen.height()-65))
        self.refresh_image()

    def modules(self):return [key for key,b in self.choices.items() if b.isChecked()]

    def change_modules(self):
        appearance.preferences().setValue(self.pref,",".join(self.modules()));self.refresh_image()

    def refresh_image(self):
        self.image=render_report(self.report,self.modules())
        self.page.image=self.image;self.fit_page();self.page.update()
        self.status.setText(f"{self.image.width()} × {self.image.height()} px")

    def fit_page(self):
        w=max(1,min(WIDTH,self.scroll.viewport().width()))
        self.page.setFixedSize(w,round(w*self.image.height()/self.image.width()))

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Resize and hasattr(self,"image") and obj is self.scroll.viewport():self.fit_page()
        return super().eventFilter(obj,event)

    def copy_image(self):
        QApplication.clipboard().setImage(self.image);self.status.setText("图片已复制")

    def save_image(self):
        folder=QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or str(Path.home())
        dialog=QFileDialog(self,"保存统计图片",folder,"PNG 图片 (*.png)")
        dialog.setAcceptMode(QFileDialog.AcceptSave);dialog.setDefaultSuffix("png")
        dialog.selectFile("拍摄统计-"+QDate.currentDate().toString("yyyyMMdd")+".png")
        accepted=dialog.exec()==QDialog.Accepted;files=dialog.selectedFiles();dialog.deleteLater()
        if not accepted or not files:return
        path=files[0]
        if not path.lower().endswith(".png"):
            QMessageBox.warning(self,"无法保存图片","请选择 .png 扩展名");return
        file=QSaveFile(path)
        if not (file.open(QIODevice.WriteOnly) and self.image.save(file,"PNG") and file.commit()):
            QMessageBox.warning(self,"无法保存图片",file.errorString());return
        self.status.setText("已保存 "+Path(path).name)
