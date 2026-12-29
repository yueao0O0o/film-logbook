import sys
from pathlib import Path

from PySide6.QtCore import QDir, QEvent, QStandardPaths, Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QFileSystemModel,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTreeView, QVBoxLayout)


class RollFolderPicker(QDialog):
    def __init__(self, parent=None, start=None):
        super().__init__(parent)
        self.setWindowTitle("选择胶卷文件夹")
        self.resize(640, 470)
        layout = QVBoxLayout(self)
        modifier = "⌘" if sys.platform == "darwin" else "Ctrl"
        layout.addWidget(QLabel(f"每个文件夹是一卷。按住 {modifier} 点选多个文件夹，或用 Shift 连选。"))

        bar = QHBoxLayout()
        self.address = QLineEdit()
        self.address.setAccessibleName("文件夹路径")
        self.address.setPlaceholderText("粘贴文件夹路径，按回车展开")
        self.address.installEventFilter(self)
        bar.addWidget(self.address)
        go = QPushButton("前往")
        go.setAutoDefault(False)
        bar.addWidget(go)
        layout.addLayout(bar)

        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.AllDirs | QDir.Drives | QDir.NoDotAndDotDot)
        self.model.setRootPath(QDir.rootPath())
        self.tree = QTreeView()
        self.tree.setAccessibleName("胶卷文件夹，可多选")
        self.tree.setModel(self.model)
        self.model.sort(0, Qt.AscendingOrder)
        self.tree.setHeaderHidden(True)
        for col in range(1, self.model.columnCount()):
            self.tree.hideColumn(col)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.count = QLabel()
        bottom.addWidget(self.count)
        bottom.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.Ok)
        self.confirm.setText("导入所选胶卷")
        self.confirm.setProperty("tone", "primary")
        self.confirm.setAutoDefault(False)
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)

        self.tree.selectionModel().selectionChanged.connect(self.update_count)
        go.clicked.connect(self.locate)
        pictures = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
        initial = next((p for p in (start, pictures) if p and Path(p).is_dir()), Path.home())
        self.address.setText(QDir.toNativeSeparators(str(initial)))
        self.locate()
        self.update_count()

    def eventFilter(self, obj, event):
        # Enter in the path field navigates even when the dialog's Import button is enabled.
        if obj is self.address and event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.locate()
            return True
        return super().eventFilter(obj, event)

    def locate(self):
        path = self.address.text()
        if not path or not QDir(path).isAbsolute() or not QDir(path).exists():
            self.count.setText("找不到这个文件夹，请检查路径")
            return
        index = self.model.setRootPath(QDir.fromNativeSeparators(path))
        self.tree.expand(index)
        self.tree.scrollTo(index, QAbstractItemView.PositionAtTop)
        self.tree.setFocus()
        self.update_count()

    def folders(self):
        return [Path(self.model.filePath(index)) for index in self.tree.selectionModel().selectedRows(0)]

    def update_count(self):
        n = len(self.folders())
        self.count.setText(f"已选 {n} 个文件夹" if n else "请选择直接存放 JPG/JPEG 的文件夹")
        self.confirm.setEnabled(n > 0)
