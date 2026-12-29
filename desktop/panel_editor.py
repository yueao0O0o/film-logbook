from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QDialog,QFrame,QGridLayout,QHBoxLayout,QLineEdit,QScrollArea,
                               QSizePolicy,QVBoxLayout,QWidget)
from . import panels as model
from .panel_chart import GroupChart,chart_scroll
from .stat_controls import ChartSwitch,RollPicker,scope_text
from .studio import Choice,action,label


def pick(values,current=None):
    w=Choice()
    for key,name in values.items():w.addItem(name,key)
    if current is not None:w.setCurrentIndex(max(0,w.findData(current)))
    return w


JOINS={"all":"全部满足（且）","any":"任意满足（或）"}


class RuleRow(QWidget):
    def __init__(self,group,rule):
        super().__init__();self.group=group;self.editor=group.editor
        row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(6)
        self.field=pick(model.FIELDS,rule["field"]);self.op=Choice();self.val=Choice()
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
        if self.val.isEditable():self.val.setInsertPolicy(Choice.NoInsert)
        for display,key in self.editor.values_for(field):self.val.addItem(display,key)
        if value:
            i=self.val.findData(value)
            if i<0:self.val.addItem(model.title(field,value,self.editor.rolls),value);i=self.val.count()-1
            self.val.setCurrentIndex(i)
        self.val.blockSignals(False);self.update_op()

    def update_op(self,*_):
        self.val.setEnabled(self.op.currentData()!="empty");self.editor.changed()

    def spec(self):
        i=self.val.currentIndex();text=self.val.currentText().strip()
        val=self.val.itemData(i) if i>=0 and self.val.itemText(i)==text else text
        return dict(field=self.field.currentData(),op=self.op.currentData(),value=str(val or ""))


class GroupBox(QFrame):
    def __init__(self,editor,group):
        super().__init__();self.editor=editor;self.rules=[];self.setObjectName("filterBox")
        box=QVBoxLayout(self);box.setContentsMargins(11,8,11,8);box.setSpacing(6)
        header=QHBoxLayout();self.caption=label("条件组","formCaption");header.addWidget(self.caption)
        self.join=pick(JOINS,group["join"]);header.addWidget(self.join);header.addStretch()
        header.addWidget(action("移除组",lambda:editor.remove_group(self),tone="quiet"));box.addLayout(header)
        self.rows=QVBoxLayout();box.addLayout(self.rows)
        for rule in group["rules"]:self.add_rule(rule)
        add=action("加条件",self.add_rule,"plus","quiet");box.addWidget(add,0,Qt.AlignLeft)
        self.join.currentIndexChanged.connect(editor.changed)

    def add_rule(self,rule=None):
        widget=RuleRow(self,rule or dict(field="model",op="eq",value=""));self.rules.append(widget);self.rows.addWidget(widget)
        self.editor.changed()

    def remove_rule(self,row):
        self.rules.remove(row);self.rows.removeWidget(row);row.hide();row.deleteLater();self.editor.changed()

    def spec(self):return dict(join=self.join.currentData(),rules=[r.spec() for r in self.rules])


class PanelEditor(QDialog):
    def __init__(self,parent,library,rolls,photos,options,current=None):
        super().__init__(parent);self.lib=library;self.rolls=rolls;self.photos=photos;self.options=options;self.available={}
        self.panel_id=current["id"] if current else None;spec=current["spec"] if current else model.fresh()
        self.roll_ids=spec.get("roll_ids");self.chart_key=spec["chart"]
        self.groups=[];self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.preview)
        self.setWindowTitle("编辑统计面板" if current else "新建统计面板");self.resize(720,670)
        box=QVBoxLayout(self);box.setContentsMargins(20,17,20,16);box.setSpacing(8)
        box.addWidget(label("FIELD NOTES   /   自定义统计","kicker"))
        self.name=QLineEdit(current["name"] if current else "");self.name.setPlaceholderText("给这个面板起个名字，例如：香港的五星街景")
        self.name.setAccessibleName("面板名称");box.addWidget(self.name)
        form=QGridLayout();box.addLayout(form);self.dim=pick(model.DIMENSIONS,spec["dimension"]);self.measure=pick(model.METRICS,spec["metric"])
        self.roll_btn=action(scope_text(self.roll_ids),self.choose_rolls,"film")
        for i,(s,w) in enumerate((("参与统计的胶卷",self.roll_btn),("按什么分组",self.dim),("看什么指标",self.measure))):
            form.addWidget(label(s,"muted"),0,i);form.addWidget(w,1,i)
        self.dim.currentIndexChanged.connect(self.changed);self.measure.currentIndexChanged.connect(self.changed)
        line=QHBoxLayout();line.addWidget(label("条件组之间","formCaption"));self.join=pick(JOINS,spec["join"]);line.addWidget(self.join)
        line.addStretch();line.addWidget(action("添加条件组",self.add_group,"plus"));box.addLayout(line)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.scroll.setFrameShape(QFrame.NoFrame)
        body=QWidget();self.stack=QVBoxLayout(body);self.stack.setContentsMargins(0,2,2,2);self.stack.setAlignment(Qt.AlignTop)
        self.empty=label("不添加条件，将统计当前筛选范围内的所有照片。","muted");self.stack.addWidget(self.empty)
        self.scroll.setWidget(body);box.addWidget(self.scroll,1)
        preview=QHBoxLayout();preview.addWidget(label("图表预览","formCaption"));preview.addStretch()
        self.switch=ChartSwitch();self.switch.chosen.connect(self.set_chart);preview.addWidget(self.switch);box.addLayout(preview)
        self.preview_chart=GroupChart(interactive=False);viewport=chart_scroll(self.preview_chart);viewport.setMinimumHeight(110);box.addWidget(viewport,1)
        self.message=label("","muted");box.addWidget(self.message)
        footer=QHBoxLayout();footer.addStretch();footer.addWidget(action("取消",self.reject));self.save_btn=action("保存面板",self.save,"check","primary","#ffffff")
        footer.addWidget(self.save_btn);box.addLayout(footer)
        for group in spec["groups"]:self.add_group(group)
        self.join.currentIndexChanged.connect(self.changed);self.preview();self.name.setFocus()

    def values_for(self,field):
        if field not in self.available:self.available[field]=model.options(field,self.rolls,self.photos,self.options[2])
        return self.available[field]

    def choose_rolls(self):
        d=RollPicker(self,self.rolls,self.roll_ids)
        if d.exec()==QDialog.Accepted:
            self.roll_ids=d.selection();self.roll_btn.setText(scope_text(self.roll_ids));self.preview()
        d.deleteLater()

    def set_chart(self,key):
        self.chart_key=key;self.preview()

    def add_group(self,group=None):
        widget=GroupBox(self,group or dict(join="all",rules=[dict(field="model",op="eq",value="")]))
        self.groups.append(widget);self.stack.addWidget(widget);self.renumber();self.scroll.ensureWidgetVisible(widget);self.changed()

    def remove_group(self,g):
        self.groups.remove(g);self.stack.removeWidget(g);g.hide();g.deleteLater();self.renumber();self.changed()

    def renumber(self):
        self.empty.setVisible(not self.groups)
        for i,g in enumerate(self.groups,1):g.caption.setText(f"第 {i} 组")

    def spec(self):
        return dict(chart=self.chart_key,dimension=self.dim.currentData(),metric=self.measure.currentData(),roll_ids=self.roll_ids,
                    join=self.join.currentData(),groups=[g.spec() for g in self.groups])

    def changed(self,*_):self.timer.start(100)

    def preview(self):
        self.timer.stop();base=model.stock_fields(self.spec());spec=model.chart_spec(base);self.switch.show_spec(base)
        try:
            model.validate(base);totals,rows=model.compute(spec,self.rolls,self.photos,*self.options)
            self.preview_chart.populate(spec,rows)
            self.message.setText(f'当前匹配 {totals["rolls"]} 卷 · {totals["n"]} 张照片　 /　按{model.DIMENSIONS[spec["dimension"]]}看{model.METRICS[spec["metric"]]}')
        except ValueError as err:self.preview_chart.populate(spec,[]);self.message.setText(str(err))

    def save(self):
        self.timer.stop()
        try:self.panel_id=self.lib.save_panel(self.panel_id,self.name.text(),self.spec())
        except ValueError as err:self.message.setText(str(err));return
        self.accept()
