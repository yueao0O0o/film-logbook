"""The keyboard guide and platform-specific labels used in the library."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox,QDialog,QGridLayout,QHBoxLayout,QVBoxLayout

from .studio import action,label


COMMAND="⌘" if sys.platform=="darwin" else "Ctrl"
ZOOM_GESTURE=f"{COMMAND} + 滚轮"
HELP_KEY=f"{COMMAND} + /"
HINT_PREF="library/shortcutHints"


class ShortcutGuide(QDialog):
    def __init__(self,parent,hints):
        super().__init__(parent);self.setWindowTitle("片库快捷键");self.setMinimumWidth(430)
        box=QVBoxLayout(self);box.setContentsMargins(24,20,24,18);box.setSpacing(8)
        box.addWidget(label("LIBRARY   /   SHORTCUTS","kicker"))
        box.addWidget(label("片库快捷键","sheetTitle"))
        groups=(
            ("浏览与选片",(("方向键","在胶卷或照片之间移动"),("Enter","打开当前胶卷或照片"),
                       ("E","查看当前照片的大图"),("G","切换到网格，保留当前浏览范围"),
                       ("1 – 5  /  0","设为 1–5 星 / 清除评分"))),
            ("查看大图",(("←  /  →","上一张 / 下一张"),(ZOOM_GESTURE,"围绕指针缩放；放大后可拖动照片"),
                       ("Z","切换适合窗口与放大视图"),("I","显示或收起照片资料"),("Esc","返回上一级视图"))))
        for title,rows in groups:
            box.addSpacing(4);box.addWidget(label(title,"formCaption"));grid=QGridLayout()
            grid.setHorizontalSpacing(15);grid.setVerticalSpacing(4);grid.setColumnStretch(1,1)
            for i,(key,meaning) in enumerate(rows):
                cap=label(key,"shortcutKey");cap.setAlignment(Qt.AlignCenter)
                grid.addWidget(cap,i,0);grid.addWidget(label(meaning),i,1)
            box.addLayout(grid)
        note=label("网格中评分作用于所选照片，大图中只评当前一张。评分先存草稿。","muted")
        note.setWordWrap(True);box.addWidget(note)
        box.addSpacing(6);foot=QHBoxLayout();box.addLayout(foot)
        self.hints=QCheckBox("在片库和大图中显示快捷键提示");self.hints.setChecked(hints);foot.addWidget(self.hints)
        foot.addStretch();done=action("完成",self.accept,tone="primary");done.setDefault(True);foot.addWidget(done)
