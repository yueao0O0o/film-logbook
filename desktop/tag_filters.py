from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import QFrame,QGridLayout,QHBoxLayout,QScrollArea,QSizePolicy,QWidget

from .studio import Choice,action,label
from .catalog import effective_tags


def tag_index(photos,drafts=False):
    """Index every real branch as well as its leaves; identical leaves under different parents stay separate."""
    index={}
    for p in photos:
        for path in (effective_tags(p) if drafts else p["hier"]):
            parts=[s.strip() for s in path.split("|")]
            if len(parts)<2 or not all(parts):continue
            branch=index.setdefault(parts[0],{})
            for n in range(2,len(parts)+1):
                branch.setdefault("|".join(parts[1:n]),set()).add(p["id"])
    return index


class PhotoFilterFields(QWidget):
    """Keep each field label with its selector as the available width changes."""
    def __init__(self,fields,clear):
        super().__init__();self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);self.mode=None;self.cells=[]
        self.grid=QGridLayout(self);self.grid.setContentsMargins(0,0,0,0);self.grid.setSpacing(6)
        for name,choice in fields:
            cell=QWidget();row=QHBoxLayout(cell);row.setContentsMargins(0,0,0,0);row.setSpacing(5)
            row.addWidget(label(name,"muted"));row.addWidget(choice,1);self.cells.append(cell)
            choice.setAccessibleName("照片条件："+name);choice.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        self.clear=action("清除照片条件",clear,tone="quiet");self.arrange()

    def arrange(self):
        widths=[c.sizeHint().width() for c in self.cells];gap=self.grid.spacing();clear=self.clear.sizeHint().width()
        pair=max(widths[::2])+max(widths[1::2])+gap
        if self.width()>=sum(widths)+4*gap+clear:cols,beside=4,True
        elif self.width()>=pair:cols,beside=2,self.width()>=pair+gap+clear
        else:cols,beside=1,False
        if self.mode==(cols,beside):return
        self.mode=(cols,beside)
        for w in (*self.cells,self.clear):self.grid.removeWidget(w)
        for i in range(5):self.grid.setColumnStretch(i,int(i<cols))
        for i,w in enumerate(self.cells):self.grid.addWidget(w,i//cols,i%cols)
        rows=len(self.cells)//cols
        if beside:self.grid.addWidget(self.clear,0,cols,rows,1,Qt.AlignRight|Qt.AlignVCenter)
        else:self.grid.addWidget(self.clear,rows,0,1,cols,Qt.AlignRight)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.arrange()


class TagFilters(QScrollArea):
    changed=Signal()

    def __init__(self):
        super().__init__();self.index=None;self.choices={};self.cells=[];self.columns=0
        self.setFrameShape(QFrame.NoFrame);self.setWidgetResizable(True);self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAccessibleName("照片分层标签筛选")
        self.setObjectName("panelScroll")
        body=QWidget();body.setObjectName("tagFilterFields");self.grid=QGridLayout(body)
        self.grid.setContentsMargins(0,0,3,0);self.grid.setSpacing(4);self.setWidget(body)

    def selection(self):
        return tuple((cat,w.currentData()) for cat,w in self.choices.items() if w.currentIndex()>0)

    def matched_ids(self):
        sets=[self.index[cat][val] for cat,val in self.selection()]
        return set.intersection(*sets) if sets else None

    def clear(self):
        for w in self.choices.values():
            w.blockSignals(True);w.setCurrentIndex(0);w.blockSignals(False)

    def set_index(self,index):
        if index is self.index:return
        before=dict(self.selection());self.index=index
        for cell in self.cells:self.grid.removeWidget(cell);cell.hide();cell.deleteLater()
        self.cells=[];self.choices={}
        for cat in sorted(index,key=lambda c:({"主题":0,"地点":1}.get(c,2),c)):
            cell=QWidget();row=QHBoxLayout(cell);row.setContentsMargins(0,0,0,0);row.setSpacing(5)
            caption=label(cat,"muted");caption.setMaximumWidth(95);caption.setToolTip(cat);row.addWidget(caption)
            w=Choice();w.setAccessibleName("照片标签："+cat);w.setMinimumContentsLength(3)
            w.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon);w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            w.addItem("全部",None)
            for val in sorted(index[cat],key=lambda v:v.split("|")):
                w.addItem(val.replace("|"," › "),val);w.setItemData(w.count()-1,cat+" › "+w.itemText(w.count()-1),Qt.ToolTipRole)
            if cat in before:w.setCurrentIndex(max(0,w.findData(before[cat])))
            w.currentIndexChanged.connect(lambda _:self.changed.emit())
            row.addWidget(w,1);self.cells.append(cell);self.choices[cat]=w
        self.setVisible(bool(index));self.arrange(True)

    def arrange(self,force=False):
        width=self.width()-self.verticalScrollBar().sizeHint().width()-4
        cols=max(1,min(5,len(self.cells),width//175))
        if not force and cols==self.columns:return
        for c in range(self.columns):self.grid.setColumnStretch(c,0)
        self.columns=cols
        for i,cell in enumerate(self.cells):self.grid.addWidget(cell,i//cols,i%cols)
        for c in range(cols):self.grid.setColumnStretch(c,1)
        rows=min(3,(len(self.cells)+cols-1)//cols)
        h=max((c.sizeHint().height() for c in self.cells),default=0)
        self.setFixedHeight((h+4)*rows if rows else 0)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if e.size().width()!=e.oldSize().width():self.arrange()
