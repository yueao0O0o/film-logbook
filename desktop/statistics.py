from PySide6.QtCore import QPoint, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QMenu, QMessageBox,
                               QStackedWidget, QVBoxLayout, QWidget, QWidgetAction)

from .panel_chart import GroupChart, GroupDetails, PanelView, chart_scroll
from .panel_editor import PanelEditor
from .panels import DIMENSIONS, METRICS, QUANTITY_CHARTS, compute, fresh, overview_spec, scoped_photos
from .stat_controls import ChartSwitch, RollPicker, scope_text
from .studio import Choice, action, icon, label
from .timeline import LAYERS, Timeline, calendar_data, month_text


def chart_card():
    card=QWidget();card.setObjectName("chartBox")
    box=QVBoxLayout(card);box.setContentsMargins(14,10,14,8);box.setSpacing(5)
    return card,box


class Stats(QWidget):
    drill=Signal(str,object)

    def __init__(self,library=None):
        super().__init__();self.rolls=[];self.photos=[];self.visible_photos=[];self.scoped=[];self.span=None
        self.library=library;self.saved={};self.detail_rows=[];self.dates={};self.unknown=0
        self.overview_view=library.overview_view() if library else overview_spec()
        box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(8)
        box.addWidget(label("FIELD NOTES   /   拍摄档案","kicker"))
        head=QHBoxLayout();head.addWidget(label("拍摄统计","title"));head.addStretch()
        self.panel_select=Choice();self.panel_select.setAccessibleName("统计面板");self.panel_select.setMaximumWidth(245)
        self.panel_select.setSizeAdjustPolicy(Choice.AdjustToContents);head.addWidget(self.panel_select)
        self.new_btn=action("新建面板",lambda:self.edit_panel(False),"plus");head.addWidget(self.new_btn)
        self.manage_btn=action("管理",self.manage_panel,tone="quiet");head.addWidget(self.manage_btn)
        self.options=action("统计口径",self.toggle_options,"filter","quiet");self.options.setCheckable(True);head.addWidget(self.options);box.addLayout(head)
        self.settings=QMenu(self);body=QWidget();controls=QVBoxLayout(body);controls.setContentsMargins(11,10,11,10)
        self.floor=Choice();self.floor.addItems(["出片 ≥ 4 星","出片 = 5 星","出片 ≥ 3 星"])
        self.den=Choice();self.den.addItems(["分母：已评分照片","分母：全部导入照片"])
        self.hints=QCheckBox("采用目录推测的月份");self.hints.setChecked(True)
        self.score_mode=Choice();self.score_mode.addItems(["每卷一个均分","每月一个均分"]);self.score_mode.setAccessibleName("时间线评分方式")
        self.score_mode.setCurrentIndex(int(self.overview_view["monthly_score"]))
        controls.addWidget(label("出片率","formCaption"));controls.addWidget(self.floor);controls.addWidget(self.den)
        controls.addSpacing(5);controls.addWidget(label("拍摄月份","formCaption"));controls.addWidget(self.hints);controls.addWidget(self.score_mode)
        slot=QWidgetAction(self.settings);slot.setDefaultWidget(body);self.settings.addAction(slot)
        self.settings.aboutToHide.connect(lambda:self.options.setChecked(False))
        self.views=QStackedWidget();box.addWidget(self.views,1);overview=QWidget();self.views.addWidget(overview)
        layout=QVBoxLayout(overview);layout.setContentsMargins(0,0,0,0);layout.setSpacing(10)

        card,top=chart_card();layout.addWidget(card,5)
        head=QHBoxLayout();head.addWidget(label("拍摄时间线","sectionTitle"))
        self.roll_btn=action("",self.choose_rolls,"film");self.roll_btn.setToolTip("按整卷选择参与统计的胶卷")
        head.addWidget(self.roll_btn);head.addStretch();self.layers={}
        for key,(name,color) in LAYERS.items():
            check=QCheckBox(name);check.setIcon(icon("chart" if key=="average" else "columns",color,15))
            tip="显示或隐藏"+("评分折线" if key=="average" else "各型号的"+name+"柱")
            check.setAccessibleName(tip);check.setToolTip(tip);check.setChecked(key in self.overview_view["layers"])
            self.layers[key]=check;head.addWidget(check);check.clicked.connect(self.change_layers)
        top.addLayout(head)
        self.plot=Timeline();top.addWidget(chart_scroll(self.plot),1)
        self.plot.brushed.connect(self.set_range);self.plot.drill.connect(self.drill.emit)
        foot=QHBoxLayout();self.time_note=label("","muted");self.time_note.setWordWrap(True);foot.addWidget(self.time_note,1)
        self.period=label("全部月份","muted");foot.addWidget(self.period)
        self.reset=action("清除圈选",lambda:self.set_range(None),"close","quiet");foot.addWidget(self.reset);top.addLayout(foot)

        card,detail=chart_card();layout.addWidget(card,5)
        head=QHBoxLayout();head.addWidget(label("数量明细","sectionTitle"))
        self.dimension=Choice();self.dimension.setAccessibleName("数量明细分组")
        for k in ("model","kind","roll","place","theme","month","rating"):self.dimension.addItem(DIMENSIONS[k],k)
        self.dimension.setCurrentIndex(self.dimension.findData(self.overview_view["detail_dimension"]));head.addWidget(self.dimension)
        self.measure=Choice();self.measure.addItem("照片张数","n");self.measure.addItem("胶卷数","rolls");self.measure.setAccessibleName("数量单位")
        self.measure.setCurrentIndex(self.measure.findData(self.overview_view["detail_metric"]));head.addWidget(self.measure);head.addStretch()
        self.switch=ChartSwitch(QUANTITY_CHARTS,fixed_axes=True);head.addWidget(self.switch)
        self.table_btn=action("数据表",tone="quiet");self.table_btn.setCheckable(True);self.table_btn.setToolTip("展开或收起当前分组的详细读数")
        head.addWidget(self.table_btn);detail.addLayout(head)
        self.summary=label("","muted");self.summary.setWordWrap(True);detail.addWidget(self.summary)
        self.group_plot=GroupChart(category_axis=True);self.group_plot.drill.connect(self.drill.emit)
        detail.addWidget(chart_scroll(self.group_plot),3)
        self.table=GroupDetails();self.table.setAccessibleName("分组明细，可打开对应照片");self.table.hide()
        self.table.drill.connect(self.drill.emit);detail.addWidget(self.table,2)
        self.table_btn.toggled.connect(self.show_table)
        self.switch.chosen.connect(lambda k:self.set_overview(detail_chart=k))
        self.dimension.currentIndexChanged.connect(lambda _:self.set_overview(detail_dimension=self.dimension.currentData()))
        self.measure.currentIndexChanged.connect(lambda _:self.set_overview(detail_metric=self.measure.currentData()))
        self.score_mode.currentIndexChanged.connect(lambda i:self.set_overview(monthly_score=bool(i)))

        self.custom=PanelView();self.views.addWidget(self.custom);self.custom.drill.connect(self.drill.emit)
        self.custom.select_rolls.connect(self.choose_rolls);self.custom.switch.chosen.connect(lambda k:self.set_custom(chart=k))
        for obj in (self.floor,self.den):obj.currentIndexChanged.connect(self.refresh_numbers)
        self.hints.toggled.connect(self.change_hints)
        self.panel_select.currentIndexChanged.connect(self.panel_changed);self.load_panels()

    def choose_rolls(self):
        panel=self.saved.get(self.panel_select.currentData());view=panel["spec"] if panel else self.overview_view
        d=RollPicker(self,self.rolls,view["roll_ids"])
        if d.exec()==QDialog.Accepted:(self.set_custom if panel else self.set_overview)(roll_ids=d.selection())
        d.deleteLater()

    def change_layers(self):
        self.set_overview(layers=[k for k,b in self.layers.items() if b.isChecked()])

    def set_overview(self,**changes):
        if all(self.overview_view[k]==v for k,v in changes.items()):return
        self.overview_view.update(changes)
        if self.library:self.library.save_overview_view(self.overview_view)
        if "roll_ids" in changes:self.refresh_chart()
        elif "detail_dimension" in changes or "detail_metric" in changes:self.refresh_detail()
        elif "detail_chart" in changes:self.draw_detail()
        else:self.draw_timeline()

    def set_custom(self,**changes):
        panel=self.saved[self.panel_select.currentData()];view=panel["spec"]
        if all(view[k]==v for k,v in changes.items()):return
        spec=dict(view,**changes);self.library.save_panel(panel["id"],panel["name"],spec);panel["spec"]=spec;self.refresh_chart()

    def load_panels(self,selected=None):
        self.saved={p["id"]:p for p in self.library.panels()} if self.library else {}
        self.panel_select.blockSignals(True);self.panel_select.clear();self.panel_select.addItem("内置总览",None)
        for pid,panel in self.saved.items():self.panel_select.addItem(panel["name"],pid)
        self.panel_select.setCurrentIndex(max(0,self.panel_select.findData(selected)));self.panel_select.blockSignals(False)
        self.new_btn.setEnabled(self.library is not None);self.panel_changed()

    def panel_changed(self,*_):
        custom=self.panel_select.currentData() in self.saved;self.manage_btn.setVisible(custom);self.score_mode.setVisible(not custom)
        self.panel_select.setToolTip("切换统计面板："+self.panel_select.currentText())
        self.views.setCurrentIndex(int(custom));self.refresh_chart()

    def policy(self):return [4,5,3][self.floor.currentIndex()],self.den.currentIndex()==1,self.hints.isChecked()

    def edit_panel(self,existing):
        current=self.saved.get(self.panel_select.currentData()) if existing else None
        d=PanelEditor(self,self.library,self.rolls,self.photos,self.policy(),current)
        if d.exec()==QDialog.Accepted:self.load_panels(d.panel_id)
        d.deleteLater()

    def manage_panel(self):
        pid=self.panel_select.currentData()
        if pid not in self.saved:return
        menu=QMenu(self);edit=menu.addAction("编辑名称、条件与图表…");delete=menu.addAction("删除这个面板…")
        result=menu.exec(self.manage_btn.mapToGlobal(QPoint(0,self.manage_btn.height())))
        if result==edit:self.edit_panel(True)
        elif result==delete and QMessageBox.question(self,"删除面板",f'删除「{self.saved[pid]["name"]}」？照片仍保留在片库。',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.library.delete_panel(pid);self.load_panels()

    def toggle_options(self):
        if not self.options.isChecked():self.settings.hide();return
        left=self.options.width()-self.settings.sizeHint().width()
        self.settings.popup(self.options.mapToGlobal(QPoint(left,self.options.height()+4)))

    def set_data(self,rolls,photos):
        self.rolls=rolls;self.photos=photos;self.refresh_chart()

    def change_hints(self):
        self.span=None;self.refresh_chart()

    def refresh_numbers(self):
        if self.panel_select.currentData() in self.saved:self.refresh_chart()
        else:self.refresh_detail()

    def refresh_chart(self):
        panel=self.saved.get(self.panel_select.currentData())
        if panel:self.custom.populate(panel,self.rolls,self.photos,self.policy());return
        ids=self.overview_view["roll_ids"];self.roll_btn.setText(scope_text(ids))
        self.scoped=scoped_photos(self.photos,ids)
        months,self.dates,self.unknown=calendar_data(self.rolls,self.scoped,self.hints.isChecked())
        self.has_hints=any(self.dates.get(r["id"]) is not None and not r["month"] for r in self.rolls)
        self.plot.set_data(months);self.set_range(self.span)

    def draw_timeline(self):
        v=self.overview_view;self.plot.show_layers(v["layers"],v["monthly_score"],self.span)
        note="横拖圈选月份，点击图形查看照片"
        if self.has_hints:note+=("  ·  空心点含推测月份" if "average" in v["layers"] else "  ·  含目录推测月份")
        if self.unknown:note+=f"  ·  {self.unknown} 卷月份未知"
        self.time_note.setText(note)

    def set_range(self,span):
        self.span=span;self.draw_timeline();self.reset.setVisible(span is not None)
        period="全部月份" if not span else month_text(span[0]) if span[0]==span[1] else f"{month_text(span[0])} – {month_text(span[1])}"
        self.period.setText(period)
        self.visible_photos=([p for p in self.scoped if (n:=self.dates[p["rid"]]) is not None and span[0]<=n<=span[1]] if span else self.scoped)
        self.refresh_detail()

    def detail_spec(self):
        v=self.overview_view
        return dict(fresh(),dimension=v["detail_dimension"],metric=v["detail_metric"],chart=v["detail_chart"])

    def refresh_detail(self):
        spec=self.detail_spec();totals,self.detail_rows=compute(spec,self.rolls,self.visible_photos,*self.policy())
        count=f'{totals["n"]} 张照片 · {totals["rolls"]} 卷'
        dim=spec["dimension"];note="同一照片或胶卷可计入多个分组" if dim in ("place","theme","rating") and (dim!="rating" or spec["metric"]=="rolls") else ""
        self.summary.setText("当前范围："+count+("  ·  "+note if note else ""))
        self.draw_detail()
        if self.table_btn.isChecked():self.fill_table()

    def draw_detail(self):
        spec=self.detail_spec();self.switch.show_spec(spec);self.group_plot.populate(spec,self.detail_rows)

    def fill_table(self):
        months=None
        if self.overview_view["detail_dimension"]=="roll":
            months={r["id"]:(r["month"] or (r["hint"]+" · 目录" if self.hints.isChecked() and r["hint"] else "")) for r in self.rolls}
        self.table.populate(self.detail_rows,months)

    def show_table(self,on):
        if on:self.fill_table()
        self.table.setVisible(on)
