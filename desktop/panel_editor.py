from PySide6.QtCore import QPointF,QRectF,Qt,QTimer
from PySide6.QtGui import QColor,QPainter,QPainterPath,QPen
from PySide6.QtWidgets import (QAbstractButton,QDialog,QFrame,QGridLayout,QHBoxLayout,QLineEdit,QScrollArea,
                               QSizePolicy,QVBoxLayout,QWidget)
from . import panels as model
from .appearance import theme
from .stat_controls import RollPicker,scope_text
from .studio import Choice,action,label,rounded


def pick(values,current=None):
    w=Choice()
    for key,name in values.items():w.addItem(name,key)
    if current is not None:w.setCurrentIndex(max(0,w.findData(current)))
    return w


class JoinRail(QAbstractButton):
    """The bracket is one keyboard-accessible button; its branches follow the actual rows."""
    def __init__(self,tree,join,caption):
        super().__init__(tree);self.tree=tree;self.caption=caption;self.setCheckable(True);self.setChecked(join=="any")
        self.setFocusPolicy(Qt.StrongFocus);self.setCursor(Qt.PointingHandCursor);self.setFixedWidth(44)
        self.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Expanding);self.toggled.connect(self.describe);self.describe()

    def key(self):return "any" if self.isChecked() else "all"

    def describe(self):
        name="或" if self.isChecked() else "且";self.setText(name);self.setAccessibleName(f"{self.caption}：{name}")
        self.setToolTip(("满足任意一项" if self.isChecked() else "须同时满足")+"，点击切换为"+("且" if self.isChecked() else "或"))
        self.update()

    def paintEvent(self,event):
        ys=[w.geometry().center().y()-self.y() for w in self.tree.nodes]
        if len(ys)<2:return
        c=theme();color=QColor(c.accent if self.isChecked() else c.rolls);left=17.;right=self.width()-1.
        a,b=ys[0],ys[-1];mid=(a+b)/2
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing)
        pen=QPen(color,1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin);p.setPen(pen)
        path=QPainterPath(QPointF(right,a));path.lineTo(left+6,a);path.quadTo(left,a,left,a+6)
        path.lineTo(left,b-6);path.quadTo(left,b,left+6,b);path.lineTo(right,b)
        for y in ys[1:-1]:path.moveTo(left,y);path.lineTo(right,y)
        p.drawPath(path)
        pill=QRectF(1,mid-12,32,24);rounded(p,pill,8,c.panel)
        fill=QColor(color);fill.setAlpha(58 if self.underMouse() or self.hasFocus() else 30)
        rounded(p,pill,8,fill,color,2 if self.hasFocus() else 1)
        f=self.font();f.setBold(True);p.setFont(f);p.setPen(color);p.drawText(pill,Qt.AlignCenter,self.text());p.end()


class RelationTree(QWidget):
    def __init__(self,join,caption,changed):
        super().__init__();self.nodes=[];box=QHBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(3)
        self.join=JoinRail(self,join,caption);box.addWidget(self.join);self.join.hide()
        self.rows=QVBoxLayout();self.rows.setSpacing(6);box.addLayout(self.rows,1);self.join.toggled.connect(changed)

    def append(self,w):
        self.nodes.append(w);self.rows.addWidget(w);w.show();self.join.setVisible(len(self.nodes)>1);self.join.update()

    def remove(self,w):
        self.nodes.remove(w);self.rows.removeWidget(w);w.hide();w.deleteLater()
        self.join.setVisible(len(self.nodes)>1);self.join.update()


class RuleRow(QWidget):
    def __init__(self,group,rule):
        super().__init__();self.group=group;self.editor=group.editor
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(6)
        self.field=pick(model.FIELDS,rule["field"]);self.op=Choice();self.val=Choice()
        for w,name in ((self.field,"条件字段"),(self.op,"比较方式"),(self.val,"条件值")):w.setAccessibleName(name)
        self.field.setMinimumWidth(102);self.op.setMinimumWidth(92)
        self.val.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed);self.val.setMinimumContentsLength(8)
        self.val.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
        for w in (self.field,self.op,self.val):row.addWidget(w)
        delete=action("",lambda:group.remove_rule(self),"close","quiet");delete.setToolTip("删除此条件");delete.setAccessibleName("删除条件");row.addWidget(delete)
        self.populate(rule["op"],rule["value"])
        self.field.currentIndexChanged.connect(lambda _:self.populate());self.op.currentIndexChanged.connect(self.update_op)
        self.val.currentTextChanged.connect(self.editor.changed)

    def populate(self,op="eq",value=None):
        field=self.field.currentData();self.op.blockSignals(True);self.op.clear()
        for k in model.operators(field):self.op.addItem(model.operator_label(field,k),k)
        self.op.setCurrentIndex(max(0,self.op.findData(op)));self.op.blockSignals(False)
        self.val.blockSignals(True);self.val.clear();self.val.setEditable(field not in ("roll","rating"))
        self.val.setPlaceholderText("选择值")
        if self.val.isEditable():self.val.setInsertPolicy(Choice.NoInsert);self.val.lineEdit().setPlaceholderText("选择或输入值")
        for display,key in self.editor.values_for(field):self.val.addItem(display,key)
        if value:
            i=self.val.findData(value)
            if i<0:self.val.addItem(model.title(field,value,self.editor.rolls),value);i=self.val.count()-1
            self.val.setCurrentIndex(i)
        else:self.val.setCurrentIndex(-1)
        self.val.blockSignals(False);self.update_op()

    def update_op(self,*_):
        self.val.setEnabled(self.op.currentData()!="empty");self.editor.changed()

    def spec(self):
        i=self.val.currentIndex();text=self.val.currentText().strip()
        val=self.val.itemData(i) if i>=0 and self.val.itemText(i)==text else text
        return dict(field=self.field.currentData(),op=self.op.currentData(),value=str(val or ""))


class GroupBox(QFrame):
    def __init__(self,editor,group):
        super().__init__();self.editor=editor;self.setObjectName("filterBox")
        box=QVBoxLayout(self);box.setContentsMargins(11,8,11,8);box.setSpacing(6)
        header=QHBoxLayout();self.caption=label("条件组","formCaption");header.addWidget(self.caption)
        header.addStretch();remove=action("",lambda:editor.remove_group(self),"close","quiet")
        remove.setAccessibleName("移除条件组");remove.setToolTip("移除这个条件组");header.addWidget(remove);box.addLayout(header)
        self.tree=RelationTree(group["join"],"组内条件",editor.changed);box.addWidget(self.tree)
        for rule in group["rules"]:self.add_rule(rule)
        add=action("加条件",self.add_rule,"plus","quiet");box.addWidget(add,0,Qt.AlignLeft)

    def add_rule(self,rule=None):
        widget=RuleRow(self,rule or dict(field="model",op="eq",value=""));self.tree.append(widget)
        self.editor.changed()

    def remove_rule(self,row):
        self.tree.remove(row);self.editor.changed()

    def spec(self):return dict(join=self.tree.join.key(),rules=[r.spec() for r in self.tree.nodes])


class PanelEditor(QDialog):
    def __init__(self,parent,library,rolls,photos,options,current=None):
        super().__init__(parent);self.lib=library;self.rolls=rolls;self.photos=photos;self.options=options;self.available={}
        self.panel_id=current["id"] if current else None;spec=current["spec"] if current else model.fresh()
        self.roll_ids=spec.get("roll_ids");self.base=spec;self.rollmap={r["id"]:r for r in rolls}
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.preview)
        self.setWindowTitle("编辑统计面板" if current else "新建统计面板");self.resize(695,588)
        box=QVBoxLayout(self);box.setContentsMargins(20,17,20,16);box.setSpacing(8)
        box.addWidget(label("FIELD NOTES   /   自定义统计","kicker"))
        self.name=QLineEdit(current["name"] if current else "");self.name.setPlaceholderText("给这个面板起个名字，例如：香港的五星街景")
        self.name.setAccessibleName("面板名称");box.addWidget(label("面板名称","muted"));box.addWidget(self.name)
        form=QGridLayout();box.addLayout(form);self.dim=pick(model.DIMENSIONS,spec["dimension"])
        self.roll_btn=action(scope_text(self.roll_ids),self.choose_rolls,"film")
        self.roll_btn.setToolTip("保存在这个面板中，与顶部统计范围取交集")
        for i,(s,w) in enumerate((("面板限定胶卷",self.roll_btn),("按什么分组",self.dim))):
            form.addWidget(label(s,"muted"),0,i);form.addWidget(w,1,i)
        line=QHBoxLayout();line.addWidget(label("过滤条件","sectionTitle"))
        line.addStretch();line.addWidget(action("添加条件组",self.add_group,"plus"));box.addLayout(line)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.scroll.setFrameShape(QFrame.NoFrame)
        body=QWidget();stack=QVBoxLayout(body);stack.setContentsMargins(0,2,2,2);stack.setAlignment(Qt.AlignTop)
        self.empty=label("当前包含所选范围内的全部照片。添加条件组可以缩小范围。","muted");stack.addWidget(self.empty)
        self.tree=RelationTree(spec["join"],"条件组之间",self.changed);stack.addWidget(self.tree)
        self.scroll.setWidget(body);box.addWidget(self.scroll,1)
        box.addWidget(label("两项以上会出现连线，点击「且」或「或」即可切换关系","muted"))
        self.message=label("","muted");box.addWidget(self.message)
        footer=QHBoxLayout();footer.addStretch();footer.addWidget(action("取消",self.reject));self.save_btn=action("保存面板",self.save,"check","primary")
        footer.addWidget(self.save_btn);box.addLayout(footer)
        for group in spec["groups"]:self.add_group(group)
        self.preview();self.name.setFocus()

    def values_for(self,field):
        if field not in self.available:self.available[field]=model.options(field,self.rolls,self.photos,self.options[2])
        return self.available[field]

    def choose_rolls(self):
        d=RollPicker(self,self.rolls,self.roll_ids,panel=True)
        if d.exec()==QDialog.Accepted:
            self.roll_ids=d.selection();self.roll_btn.setText(scope_text(self.roll_ids));self.preview()
        d.deleteLater()

    def add_group(self,group=None):
        widget=GroupBox(self,group or dict(join="all",rules=[dict(field="model",op="eq",value="")]))
        self.tree.append(widget);self.renumber();self.scroll.ensureWidgetVisible(widget);self.changed()

    def remove_group(self,g):
        self.tree.remove(g);self.renumber();self.changed()

    def renumber(self):
        self.empty.setVisible(not self.tree.nodes)
        for i,g in enumerate(self.tree.nodes,1):g.caption.setText(f"条件组 {i:02d}")

    def spec(self):
        return dict(self.base,dimension=self.dim.currentData(),roll_ids=self.roll_ids,
                    join=self.tree.join.key(),groups=[g.spec() for g in self.tree.nodes])

    def changed(self,*_):self.timer.start(100)

    def preview(self):
        self.timer.stop();spec=model.stock_fields(self.spec())
        try:
            model.validate(spec);ids=set();n=0
            for p in model.matched_photos(spec,self.rollmap,self.photos,self.options[2]):ids.add(p["rid"]);n+=1
            self.message.setText(f"在当前统计范围内匹配 {len(ids)} 卷 · {n} 张照片")
        except ValueError as err:self.message.setText(str(err))

    def save(self):
        self.timer.stop()
        try:self.panel_id=self.lib.save_panel(self.panel_id,self.name.text(),self.spec())
        except ValueError as err:self.message.setText(str(err));return
        self.accept()
