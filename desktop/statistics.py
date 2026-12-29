from PySide6.QtCore import QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLayout, QMenu, QMessageBox,
                               QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget, QWidgetAction)

from .panel_chart import GroupChart, GroupDetails, PanelView, chart_scroll
from .panel_editor import PanelEditor
from .panels import (DETAIL_DIMENSIONS, DIMENSIONS, METRICS, QUANTITY_CHARTS, SCORE_CHARTS, SCORE_METRICS,
                     TIMELINE_MAX_HEIGHT,TIMELINE_MIN_HEIGHT,compute, fresh, format_value, options, overview_spec, scoped_photos)
from .stat_controls import ChartSwitch,PageBar,RollPicker,TimelineGrip,UnitSwitch,scope_text
from .studio import Choice, action, icon, label
from .timeline import LAYERS, Timeline, calendar_data, month_text


def chart_card():
    card=QWidget();card.setObjectName("chartBox")
    box=QVBoxLayout(card);box.setContentsMargins(14,10,14,8);box.setSpacing(5)
    return card,box


class DetailCard(QScrollArea):
    drill=Signal(str,object)
    changed=Signal(str,str)
    page_turned=Signal(QWidget)
    PAGE_SIZE=30

    def __init__(self,kind,view):
        super().__init__();self.score=kind=="score";self.prefix="score_" if self.score else "detail_"
        self.rows=[];self.months=None;self.page=0
        self.setFrameShape(QFrame.NoFrame);self.setWidgetResizable(True);self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        card,box=chart_card();box.setSizeConstraint(QLayout.SetMinimumSize);self.setWidget(card)
        name="分数明细" if self.score else "数量明细";self.setAccessibleName(name+"，可整体横向滚动")
        head=QHBoxLayout();head.addWidget(label(name,"sectionTitle"));head.addSpacing(8)
        self.dimension=Choice();self.dimension.setAccessibleName(name+"分组")
        for k in DETAIL_DIMENSIONS:self.dimension.addItem(DIMENSIONS[k],k)
        self.dimension.setCurrentIndex(self.dimension.findData(view[self.prefix+"dimension"]));head.addWidget(self.dimension)
        self.camera=Choice();self.camera.setAccessibleName(name+"拍摄相机筛选");self.camera.setMaximumWidth(180);head.addWidget(self.camera)
        self.camera.currentIndexChanged.connect(lambda _:self.change("camera",self.camera.currentData()))
        if self.score:
            self.measure=Choice();self.measure.setAccessibleName("分数指标")
            for k in SCORE_METRICS:self.measure.addItem(METRICS[k],k)
            self.measure.setCurrentIndex(self.measure.findData(view["score_metric"]))
            self.measure.currentIndexChanged.connect(lambda _:self.change("metric",self.measure.currentData()))
        else:
            self.measure=UnitSwitch(view["detail_metric"]);self.measure.chosen.connect(lambda k:self.change("metric",k))
        head.addWidget(self.measure);head.addSpacing(10)
        self.switch=ChartSwitch(SCORE_CHARTS if self.score else QUANTITY_CHARTS,fixed_axes=True);head.addWidget(self.switch)
        head.addStretch();box.addLayout(head)
        self.summary=label("","muted");box.addWidget(self.summary)
        self.plot=GroupChart(category_axis=True);self.plot.drill.connect(self.drill.emit);box.addWidget(self.plot,0,Qt.AlignLeft)
        self.top_pages=PageBar(name);box.addWidget(self.top_pages)
        self.table=GroupDetails(kind);self.table.drill.connect(self.drill.emit);self.table.setAccessibleName(name+"数据表")
        box.addWidget(self.table,0,Qt.AlignLeft)
        self.bottom_pages=PageBar(name);box.addWidget(self.bottom_pages)
        for bar in (self.top_pages,self.bottom_pages):bar.turn.connect(self.turn_page)
        self.dimension.currentIndexChanged.connect(lambda _:self.change("dimension",self.dimension.currentData()))
        self.switch.chosen.connect(lambda k:self.change("chart",k))

    def change(self,key,value):self.changed.emit(self.prefix+key,value)

    def spec(self,view):return dict(fresh(),**{k:view[self.prefix+k] for k in ("dimension","metric","chart")})

    def populate(self,view,rolls,photos,policy):
        spec=self.spec(view);dim=spec["dimension"];self.camera.setVisible(dim=="camera")
        if dim=="camera":
            saved=view[self.prefix+"camera"];self.camera.blockSignals(True);self.camera.clear();self.camera.addItem("全部相机",None)
            self.camera.addItem("未填拍摄相机","")
            for text,key in options("camera",rolls,photos,policy[2]):self.camera.addItem(text,key)
            if saved is not None and self.camera.findData(saved)<0:self.camera.addItem(saved.replace("|"," › "),saved)
            self.camera.setCurrentIndex(0 if saved is None else self.camera.findData(saved));self.camera.blockSignals(False)
            if saved is not None:spec["groups"]=[dict(join="all",rules=[dict(field="camera",op="eq" if saved else "empty",value=saved)])]
        totals,self.rows=compute(spec,rolls,photos,*policy,score_bins=self.score)
        if dim=="camera" and saved is not None:self.rows=[r for r in self.rows if r["key"]==saved]
        if self.score:
            note=f'均分 {format_value("average",totals["average"])}  ·  已评 {totals["rated"]} 张，未评 {totals["n"]-totals["rated"]} 张'
        else:note=f'当前范围：{totals["n"]} 张照片 · {totals["rolls"]} 卷'
        if dim in ("place","theme"):note+="  ·  一张照片可计入多个分组"
        elif dim=="rating" and spec["metric"]=="rolls":note+="  ·  同一卷可计入多个星级"
        self.summary.setText(note)
        self.months=({r["id"]:(r["month"] or (r["hint"]+" · 目录" if policy[2] and r["hint"] else "")) for r in rolls} if dim=="roll" else None)
        self.page=0;self.group_width=self.table.label_width(self.rows);self.fill_page();self.draw(view)

    @property
    def page_count(self):return (len(self.rows)+self.PAGE_SIZE-1)//self.PAGE_SIZE

    def fill_page(self):
        start=self.page*self.PAGE_SIZE
        self.table.populate(self.rows[start:start+self.PAGE_SIZE],self.months,self.group_width)
        for bar in (self.top_pages,self.bottom_pages):bar.show_page(self.page,self.page_count,len(self.rows),self.PAGE_SIZE)

    def turn_page(self,delta):
        page=self.page+delta
        if not 0<=page<self.page_count:return
        self.page=page;self.fill_page();self.fit_table();self.fit_height();self.page_turned.emit(self.top_pages)

    def refresh_type(self):
        self.group_width=self.table.label_width(self.rows);self.table.fit_columns(self.group_width)
        self.fit_table();self.plot.fit_periods();self.plot.update();self.fit_height()

    def draw(self,view):
        spec=self.spec(view);self.switch.show_spec(spec);self.plot.populate(spec,self.rows)
        self.plot.setFixedHeight(self.plot.preferred_height());self.fit_table();self.fit_height()

    def fit_height(self):
        layout=self.widget().layout();layout.invalidate();layout.activate()
        self.setFixedHeight(layout.sizeHint().height()+self.horizontalScrollBar().sizeHint().height()+2)

    def fit_table(self):
        self.plot.setFixedWidth(max(1,self.viewport().width()-30))
        if hasattr(self.table,"content_width"):
            self.table.setFixedWidth(max(self.table.content_width,self.viewport().width()-28))

    def resizeEvent(self,event):
        super().resizeEvent(event);self.fit_table()

    def wheelEvent(self,event):
        delta=event.pixelDelta() if not event.pixelDelta().isNull() else event.angleDelta()
        if abs(delta.y())>=abs(delta.x()) and not event.modifiers()&Qt.ShiftModifier:event.ignore();return
        super().wheelEvent(event)


class HeightInput(QSpinBox):
    def wheelEvent(self,event):event.ignore()


class Stats(QWidget):
    drill=Signal(str,object)

    def __init__(self,library=None):
        super().__init__();self.rolls=[];self.photos=[];self.visible_photos=[];self.scoped=[];self.span=None
        self.library=library;self.saved={};self.dates={};self.unknown=0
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
        self.views=QStackedWidget();box.addWidget(self.views,1)
        self.overview_scroll=QScrollArea();self.overview_scroll.setWidgetResizable(True);self.overview_scroll.setFrameShape(QFrame.NoFrame)
        self.overview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.views.addWidget(self.overview_scroll)
        overview=QWidget();self.overview_scroll.setWidget(overview)
        layout=QVBoxLayout(overview);layout.setContentsMargins(0,0,0,0);layout.setSpacing(10)

        card,top=chart_card();card.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed);layout.addWidget(card)
        head=QHBoxLayout();head.addWidget(label("拍摄时间线","sectionTitle"))
        self.roll_btn=action("",self.choose_rolls,"film");self.roll_btn.setToolTip("按整卷选择参与统计的胶卷")
        head.addWidget(self.roll_btn);head.addStretch();self.layers={}
        for key,(name,color) in LAYERS.items():
            check=QCheckBox(name);check.setIcon(icon("chart" if key=="average" else "columns",color,15))
            tip="显示或隐藏"+("评分折线" if key=="average" else "各型号的"+name+"柱")
            check.setAccessibleName(tip);check.setToolTip(tip);check.setChecked(key in self.overview_view["layers"])
            self.layers[key]=check;head.addWidget(check);check.clicked.connect(self.change_layers)
        top.addLayout(head)
        self.plot=Timeline();top.addWidget(self.plot,1)
        self.plot.brushed.connect(self.set_range);self.plot.drill.connect(self.drill.emit)
        foot=QHBoxLayout();self.time_note=label("","muted");self.time_note.setWordWrap(True);foot.addWidget(self.time_note,1)
        foot.addWidget(label("图高","muted"));self.height_input=HeightInput()
        self.height_input.setRange(TIMELINE_MIN_HEIGHT,TIMELINE_MAX_HEIGHT);self.height_input.setSingleStep(20)
        self.height_input.setButtonSymbols(QSpinBox.NoButtons)
        self.height_input.setSuffix(" px");self.height_input.setKeyboardTracking(False);self.height_input.setAccessibleName("时间线绘图区高度")
        self.height_input.setToolTip("输入像素或拖动下方横条调整高度");foot.addWidget(self.height_input)
        self.height_auto=action("自动",lambda:self.set_overview(timeline_height=None),tone="quiet")
        self.height_auto.setToolTip("恢复按时间跨度自动调整图高");foot.addWidget(self.height_auto)
        self.period=label("全部月份","muted");foot.addWidget(self.period)
        self.reset=action("清除圈选",lambda:self.set_range(None),"close","quiet");foot.addWidget(self.reset);top.addLayout(foot)
        self.grip=TimelineGrip(self.plot);top.addWidget(self.grip)
        self.height_input.valueChanged.connect(lambda h:self.set_overview(timeline_height=h))
        self.grip.preview.connect(self.show_height);self.grip.commit.connect(lambda h:self.set_overview(timeline_height=h))
        self.grip.automatic.connect(lambda:self.set_overview(timeline_height=None))

        self.quantity=DetailCard("quantity",self.overview_view);self.scores=DetailCard("score",self.overview_view)
        for detail in (self.quantity,self.scores):
            layout.addWidget(detail);detail.drill.connect(self.drill.emit);detail.changed.connect(lambda k,v:self.set_overview(**{k:v}))
            detail.page_turned.connect(self.show_page_header)
        layout.addStretch()
        self.score_mode.currentIndexChanged.connect(lambda i:self.set_overview(monthly_score=bool(i)))

        self.custom=PanelView();self.views.addWidget(self.custom);self.custom.drill.connect(self.drill.emit)
        self.custom.select_rolls.connect(self.choose_rolls);self.custom.switch.chosen.connect(lambda k:self.set_custom(chart=k))
        self.custom.select_metric.connect(lambda k:self.set_custom(metric=k))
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

    def show_page_header(self,header):
        self.overview_scroll.widget().layout().activate()
        self.overview_scroll.ensureWidgetVisible(header,0,8)

    def show_height(self,height):
        self.plot.setFixedHeight(height)
        with QSignalBlocker(self.height_input):self.height_input.setValue(height)
        self.height_auto.setEnabled(self.overview_view["timeline_height"] is not None)

    def apply_height(self):
        automatic=min(440,TIMELINE_MIN_HEIGHT+4*min(40,self.plot.hi-self.plot.lo))
        self.show_height(self.overview_view["timeline_height"] or automatic)

    def refresh_type(self):
        for card in (self.quantity,self.scores):card.refresh_type()
        self.custom.detail.fit_columns();self.custom.chart.fit_periods();self.custom.chart.update()
        self.plot.layout_periods();self.plot.update()

    def set_overview(self,**changes):
        if all(self.overview_view[k]==v for k,v in changes.items()):return
        self.overview_view.update(changes)
        if self.library:self.library.save_overview_view(self.overview_view)
        if "timeline_height" in changes:self.apply_height()
        elif "roll_ids" in changes:self.refresh_chart()
        else:
            for card in (self.quantity,self.scores):
                if any(k.startswith(card.prefix) for k in changes):
                    if card.prefix+"chart" in changes:card.draw(self.overview_view)
                    else:card.populate(self.overview_view,self.rolls,self.visible_photos,self.policy())
                    return
            self.draw_timeline()

    def set_custom(self,**changes):
        panel=self.saved[self.panel_select.currentData()];view=panel["spec"]
        if view["chart"]=="pie" and changes.get("metric") in ("average","rate"):changes["chart"]="bar"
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
        menu=QMenu(self);edit=menu.addAction("编辑名称、分组与条件…");delete=menu.addAction("删除这个面板…")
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
        self.apply_height()
        note="横拖放大月份区间，点击图形查看照片；长跨度按时段汇总"
        if self.has_hints:note+=("  ·  空心点含推测月份" if "average" in v["layers"] else "  ·  含目录推测月份")
        if self.unknown:note+=f"  ·  {self.unknown} 卷月份未知"
        self.time_note.setText(note)

    def set_range(self,span):
        self.span=span;self.draw_timeline();self.reset.setVisible(span is not None)
        period="全部月份" if not span else month_text(span[0]) if span[0]==span[1] else f"{month_text(span[0])} – {month_text(span[1])}"
        self.period.setText(period)
        self.visible_photos=([p for p in self.scoped if (n:=self.dates[p["rid"]]) is not None and span[0]<=n<=span[1]] if span else self.scoped)
        self.refresh_detail()

    def refresh_detail(self):
        for card in (self.quantity,self.scores):card.populate(self.overview_view,self.rolls,self.visible_photos,self.policy())
