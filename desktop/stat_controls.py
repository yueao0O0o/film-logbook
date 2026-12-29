from PySide6.QtCore import QEvent,QRectF,Qt,Signal
from PySide6.QtWidgets import (QApplication,QButtonGroup,QCheckBox,QDialog,QDialogButtonBox,QHBoxLayout,QLineEdit,
                               QListWidget,QListWidgetItem,QStyle,QStyledItemDelegate,QStyleOptionViewItem,QVBoxLayout,QWidget)

from . import panels
from .appearance import theme
from .studio import action,icon,label,rounded,stock_icon


def scope_text(roll_ids):
    return "全部胶卷" if roll_ids is None else f"已选 {len(roll_ids)} 卷"


class RollChecks(QStyledItemDelegate):
    def paint(self,p,opt,index):
        opts=QStyleOptionViewItem(opt);self.initStyleOption(opts,index)
        style=opts.widget.style() if opts.widget else QApplication.style()
        box=style.subElementRect(QStyle.SE_ItemViewItemCheckIndicator,opts,opts.widget)
        opts.features &= ~QStyleOptionViewItem.HasCheckIndicator
        opts.rect=opts.rect.adjusted(box.right()-opts.rect.left()+4,0,0,0)
        style.drawControl(QStyle.CE_ItemViewItem,opts,p,opts.widget)
        checked=opts.checkState==Qt.Checked;p.save()
        c=theme();rounded(p,QRectF(box),3,c.primary if checked else c.panel,c.primary if checked else c.edge)
        if checked:icon("check",c.on_primary,14).paint(p,box)
        p.restore()

    def editorEvent(self,event,model,opt,index):
        if event.type()==QEvent.MouseButtonRelease and event.button()==Qt.LeftButton:
            checked=Qt.CheckState(index.data(Qt.CheckStateRole))==Qt.Checked
            return model.setData(index,(Qt.Unchecked if checked else Qt.Checked).value,Qt.CheckStateRole)
        return super().editorEvent(event,model,opt,index)


class RollPicker(QDialog):
    """All follows future imports; an explicit selection contains stable roll IDs."""
    def __init__(self,parent,rolls,roll_ids):
        super().__init__(parent);self.setWindowTitle("参与统计的胶卷");self.resize(505,423)
        box=QVBoxLayout(self);box.setContentsMargins(20,17,20,16);box.setSpacing(8)
        box.addWidget(label("参与统计的胶卷","sectionTitle"))
        box.addWidget(label("按整卷选择范围，顶部的照片筛选在这个范围内生效。","muted"))
        self.search=QLineEdit();self.search.setPlaceholderText("搜索胶卷名称");self.search.setClearButtonEnabled(True);box.addWidget(self.search)
        row=QHBoxLayout();self.all=QCheckBox("全部胶卷（包括以后导入的卷）");row.addWidget(self.all);row.addStretch()
        self.none=action("清空选择",lambda:self.set_all(False),tone="quiet");row.addWidget(self.none);box.addLayout(row)
        self.list=QListWidget();self.list.setAccessibleName("按卷勾选");self.list.setAlternatingRowColors(True);box.addWidget(self.list,1)
        self.list.setItemDelegate(RollChecks(self.list));self.list.setSpacing(2)
        chosen=set(roll_ids or ())
        for r in rolls:
            item=QListWidgetItem(stock_icon(r.get("film_icon","")),r["name"]);item.setData(Qt.UserRole,r["id"])
            item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if roll_ids is None or r["id"] in chosen else Qt.Unchecked)
            item.setToolTip(r.get("path") or r["name"]);self.list.addItem(item)
        self.all.setChecked(roll_ids is None)
        self.all.clicked.connect(self.set_all)
        self.list.itemChanged.connect(self.individual);self.search.textChanged.connect(self.search_rolls)
        footer=QHBoxLayout();self.count=label("","muted");footer.addWidget(self.count);footer.addStretch()
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.button(QDialogButtonBox.Ok).setText("应用")
        buttons.button(QDialogButtonBox.Cancel).setText("取消");buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject)
        footer.addWidget(buttons);box.addLayout(footer);self.update_count()

    def items(self):
        return (self.list.item(i) for i in range(self.list.count()))

    def selection(self):
        return None if self.all.isChecked() else sorted(i.data(Qt.UserRole) for i in self.items() if i.checkState()==Qt.Checked)

    def update_count(self):
        ids=self.selection();n=self.list.count()
        self.count.setText(f"全部 {n} 卷" if ids is None else f"已选 {len(ids)} / {n} 卷")

    def individual(self,*_):
        self.all.setChecked(False);self.update_count()

    def set_all(self,on):
        self.list.blockSignals(True)
        for i in self.items():i.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.list.blockSignals(False);self.all.setChecked(on);self.update_count()

    def search_rolls(self,text):
        text=text.strip().casefold()
        for i in self.items():i.setHidden(text not in i.text().casefold())


class ChartSwitch(QWidget):
    chosen=Signal(str)

    def __init__(self,keys=None,fixed_axes=False):
        super().__init__();self.buttons={};self.group=QButtonGroup(self)
        self.fixed_axes=fixed_axes
        box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(4)
        for key in keys or panels.CHARTS:
            b=action("",lambda k=key:self.chosen.emit(k),tone="segment");b.setCheckable(True);self.group.addButton(b)
            self.buttons[key]=b;box.addWidget(b)

    def show_spec(self,spec):
        for key,b in self.buttons.items():
            view=spec if self.fixed_axes else panels.chart_spec(spec,key)
            name={"bar":"柱状","line":"折线","pie":"饼图","rank":"横条"}[key]
            if view["dimension"]!=spec["dimension"]:name="按月折线"
            if view["metric"]!=spec["metric"]:name="张数饼图"
            tip=f'{panels.CHARTS[key]}：按{panels.DIMENSIONS[view["dimension"]]}看{panels.METRICS[view["metric"]]}'
            b.setText(name);b.setToolTip(tip);b.setAccessibleName(tip);b.setChecked(key==spec["chart"])


class UnitSwitch(QWidget):
    chosen=Signal(str)

    def __init__(self,value):
        super().__init__();self.setAccessibleName("数量单位");self.buttons={};self.group=QButtonGroup(self)
        box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(0)
        for key,text in (("n","张数"),("rolls","卷数")):
            b=action(text,lambda k=key:self.chosen.emit(k))
            b.setProperty("unit",key);b.setCheckable(True);b.setAccessibleName(panels.METRICS[key])
            b.setToolTip("按"+panels.METRICS[key]+"统计");self.group.addButton(b);box.addWidget(b);self.buttons[key]=b
            b.setChecked(key==value)
