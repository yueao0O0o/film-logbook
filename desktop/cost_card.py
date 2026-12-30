from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QAbstractItemView,QBoxLayout,QFrame,QGridLayout,QHBoxLayout,QHeaderView,QTableWidget,
                               QTableWidgetItem,QVBoxLayout,QWidget)

from .costs import PLANS,SCANNERS,grouped,ledger,money,savings,totals
from .panel_chart import GroupChart
from .panels import DIMENSIONS
from .stat_controls import ChartSwitch,DetailSection,PageBar
from .studio import Choice,action,label,stock_icon


class CostCard(DetailSection):
    drill=Signal(str,object)
    changed=Signal(str,object)
    page_turned=Signal(QWidget)
    rates=Signal()
    edit_roll=Signal(int)
    PAGE_SIZE=30

    def __init__(self,view):
        super().__init__();self.page=0;self.rows=[];self.entries=[]
        self.setAccessibleName("成本明细，可整体横向滚动")
        head=QHBoxLayout();head.addWidget(label("成本明细","sectionTitle"))
        head.addStretch()
        head.addWidget(action("默认价目表",self.rates.emit,"ledger","quiet"));self.box.addLayout(head)
        self.summary=label("","muted");self.box.addWidget(self.summary)
        self.band=QWidget();self.cards=QBoxLayout(QBoxLayout.LeftToRight,self.band)
        self.cards.setContentsMargins(0,0,0,0);self.cards.setSpacing(9);self.box.addWidget(self.band,0,Qt.AlignLeft)
        parts=QFrame();parts.setObjectName("chartBox");p=QVBoxLayout(parts);p.setContentsMargins(12,9,12,7);p.setSpacing(0)
        p.addWidget(label("花费构成","sectionTitle"))
        self.composition=GroupChart();p.addWidget(self.composition,1);self.composition.drill.connect(self.drill.emit)
        self.cards.addWidget(parts,6)
        self.saving_card=QFrame();self.saving_card.setObjectName("savingStrip");s=QVBoxLayout(self.saving_card)
        s.setContentsMargins(14,9,14,10);s.setSpacing(4);self.cards.addWidget(self.saving_card,4)
        row=QHBoxLayout();row.addWidget(label("翻拍省了多少","sectionTitle"));row.addStretch()
        self.open_copies=action("查看照片",lambda:self.drill.emit("翻拍对照 · 照片",self.saving["ids"]),"arrow","quiet")
        self.open_copies.setAccessibleName("查看参与翻拍对照的照片");row.addWidget(self.open_copies);s.addLayout(row)
        row=QHBoxLayout();self.delta=label("","savingValue");row.addWidget(self.delta)
        self.copy_count=label("","muted");row.addWidget(self.copy_count);row.addStretch();s.addLayout(row)
        self.comparison_rows=QWidget();numbers=QGridLayout(self.comparison_rows)
        numbers.setContentsMargins(0,0,0,0);numbers.setVerticalSpacing(2);numbers.setColumnStretch(0,1)
        self.actual=label();self.alternative=label()
        for i,(title,value) in enumerate((("本卷冲洗 / 翻拍",self.actual),("同工艺送扫估价",self.alternative))):
            numbers.addWidget(label(title,"muted"),i,0);numbers.addWidget(value,i,1,Qt.AlignRight)
        s.addWidget(self.comparison_rows)
        self.comparison=label("","muted");self.comparison.setWordWrap(True);s.addWidget(self.comparison)
        s.addStretch();row=QHBoxLayout();row.addWidget(label("对照方案","formCaption"))
        self.plan=Choice();self.plan.setAccessibleName("翻拍对照扫描方案")
        for k,title in PLANS.items():self.plan.addItem(title,k)
        self.plan.setCurrentIndex(self.plan.findData(view["cost_plan"]))
        self.plan.currentIndexChanged.connect(lambda _:self.changed.emit("cost_plan",self.plan.currentData()))
        row.addWidget(self.plan,1);s.addLayout(row);self.box.addSpacing(7)
        tools=QHBoxLayout();tools.addWidget(label("分组明细","sectionTitle"));self.dimension=Choice()
        self.dimension.setAccessibleName("成本分组")
        for key,title in (("kind","按胶片大类"),("model","按胶卷型号"),("roll","按单卷")):self.dimension.addItem(title,key)
        self.dimension.setCurrentIndex(self.dimension.findData(view["cost_dimension"]))
        self.dimension.currentIndexChanged.connect(lambda _:self.changed.emit("cost_dimension",self.dimension.currentData()))
        tools.addWidget(self.dimension);self.switch=ChartSwitch(("bar","pie"),fixed_axes=True)
        self.switch.chosen.connect(lambda k:self.changed.emit("cost_chart",k));tools.addWidget(self.switch);tools.addStretch()
        self.edit=action("编辑本卷成本",self.edit_current,"draft","quiet");tools.addWidget(self.edit);self.box.addLayout(tools)
        self.plot=GroupChart(category_axis=True);self.plot.drill.connect(self.drill.emit);self.box.addWidget(self.plot,0,Qt.AlignLeft)
        self.top_pages=PageBar("成本明细");self.box.addWidget(self.top_pages)
        self.table=QTableWidget();t=self.table;t.setAccessibleName("成本明细数据表");t.setAlternatingRowColors(True);t.setShowGrid(False)
        t.setSelectionBehavior(QAbstractItemView.SelectRows);t.setSelectionMode(QAbstractItemView.SingleSelection);t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.verticalHeader().hide();t.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff);t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        t.itemChanged.connect(self.check);t.itemActivated.connect(self.open_row);t.itemSelectionChanged.connect(self.update_edit)
        self.box.addWidget(t,0,Qt.AlignLeft);self.bottom_pages=PageBar("成本明细");self.box.addWidget(self.bottom_pages)
        for bar in (self.top_pages,self.bottom_pages):bar.turn.connect(self.turn)
        self.box.addWidget(label("点击图表或双击表格查看照片；勾选只影响分组图，切到「按单卷」可改价。","muted"))

    def populate(self,view,rolls,photos,cfg):
        self.cfg=cfg;self.entries=ledger(rolls,photos,cfg);self.page=0
        self.total=totals(self.entries);t=self.total
        self.summary.setText(f'当前范围 {t["count"]} 卷 · 每卷计一次，金额单位为人民币'
                             +(f' · {t["missing"]} 卷待核价，合计仅含已知金额' if t["missing"] else "")
                             +(" · 含未加照片的胶卷" if any(not r["ids"] for r in self.entries) else ""))
        self.show_composition()
        self.display(view)

    def show_composition(self):
        total=self.total["total"];rows=[]
        for key,title in (("film","胶卷成本"),("lab","冲洗 + 扫描 / 翻拍")):
            priced=[r for r in self.entries if r[key] is not None]
            value=self.total[key] if priced else None
            ids=[pid for r in priced if r[key]>0 for pid in r["ids"]]
            legend=money(value) if self.entries else "—"
            if total and value is not None:legend+=f"  ·  {value/total:.1%}"
            rows.append(dict(label=title,value=value/100 if value is not None else None,legend_value=legend,plot_ids=ids,drillable=bool(ids)))
        known=any(r["value"] is not None for r in rows)
        center=money(total) if known or not self.entries else "待核价"
        caption="已计总花费" if known else "当前无胶卷" if not self.entries else "暂无已核金额"
        self.composition.populate(dict(dimension="cost_part",metric="cost",chart="pie",title="花费构成",
                                       pie_center=center,pie_caption=caption,legend_columns=1),rows)
        self.composition.setAccessibleDescription("；".join([caption+" "+center]+[r["label"]+" "+r["legend_value"] for r in rows]))

    def display(self,view):
        dim=view["cost_dimension"]
        if getattr(self,"dim",None)!=dim:self.page=0
        self.dim=dim;self.view=view;self.hidden=set(view["cost_hidden"].get(dim,[]))
        self.rows=grouped(self.entries,dim);self.saving=savings(self.entries,self.cfg,view["cost_plan"]);a=self.saving
        self.delta.setText(("多花 "+money(-a["saved"]) if a["saved"]<0 else money(a["saved"])) if a["compared"] else "—")
        tone="overBudget" if a["saved"]<0 else "savingValue"
        if self.delta.objectName()!=tone:
            self.delta.setObjectName(tone);self.delta.style().unpolish(self.delta);self.delta.style().polish(self.delta)
        self.copy_count.setText(f'{a["compared"]} 卷参与对照'+(f' · {a["pending"]} 卷待核价' if a["pending"] else ""))
        self.comparison_rows.setVisible(bool(a["compared"]));self.comparison.setVisible(not a["compared"])
        self.actual.setText(money(a["actual"]));self.alternative.setText(money(a["alternative"]))
        self.comparison.setText("补齐工艺和费用后可对照" if a["pending"] else "当前范围没有标为翻拍的胶卷")
        self.open_copies.setEnabled(bool(a["ids"]));self.edit.setVisible(dim=="roll")
        self.fill_page();self.draw()

    def draw(self):
        spec=dict(dimension=self.dim,metric="cost",chart=self.view["cost_chart"])
        self.switch.show_spec(spec);shown=[r for r in self.rows if r["key"] not in self.hidden]
        self.plot.populate(spec,shown,bool(self.rows and not shown));self.fit_table();self.fit_height()

    def fill_page(self):
        t=self.table;t.blockSignals(True);t.clear();single=self.dim=="roll"
        headers=[DIMENSIONS[self.dim]+"（勾选上图）",*(["工艺 · 设备"] if single else ["卷数"]),"胶卷成本","冲扫 / 翻拍","已计小计","核价"]
        t.setColumnCount(len(headers));t.setHorizontalHeaderLabels(headers)
        for j in range(len(headers)):
            t.horizontalHeaderItem(j).setTextAlignment((Qt.AlignRight if 2<=j<=4 else Qt.AlignLeft)|Qt.AlignVCenter)
        page=self.rows[self.page*self.PAGE_SIZE:(self.page+1)*self.PAGE_SIZE];t.setRowCount(len(page))
        for i,r in enumerate(page):
            item=r["items"][0]
            detail=(item["process"] or "待确认")+" · "+SCANNERS.get(item["scanner"],"设备待确认") if single else str(r["count"])
            amounts=[money(r[k] if any(x[k] is not None for x in r["items"]) else None) for k in ("film","lab")]
            values=[r["label"],detail,*amounts,money(r["total"]) if amounts!=["待核价","待核价"] else "待核价",
                    f'{r["missing"]} 卷待补' if r["missing"] else "已计齐"]
            tip=(f'{r["label"]}\n工艺：{item["process_source"]} / 设备：{item["scanner_source"]}\n'
                 f'胶卷：{item["film_source"]} / 冲扫：{item["lab_source"]}' if single else r["label"]+" · 合计仅含已知金额")
            for j,value in enumerate(values):
                cell=QTableWidgetItem(value);cell.setToolTip(tip)
                if j==0:
                    cell.setIcon(stock_icon(r["icon"]));cell.setFlags(cell.flags()|Qt.ItemIsUserCheckable)
                    cell.setCheckState(Qt.Unchecked if r["key"] in self.hidden else Qt.Checked)
                elif 2<=j<=4:cell.setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
                t.setItem(i,j,cell)
        t.horizontalHeader().setStretchLastSection(False);t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        t.resizeColumnsToContents();t.setColumnWidth(0,max(150,min(330,t.columnWidth(0))))
        self.table_width=sum(t.columnWidth(i) for i in range(t.columnCount()))+3
        rh=max(30,t.fontMetrics().height()+12);t.verticalHeader().setDefaultSectionSize(rh)
        t.setFixedHeight(t.horizontalHeader().sizeHint().height()+rh*len(page)+4);t.blockSignals(False)
        pages=(len(self.rows)+self.PAGE_SIZE-1)//self.PAGE_SIZE
        for bar in (self.top_pages,self.bottom_pages):bar.show_page(self.page,pages,len(self.rows),self.PAGE_SIZE)
        self.update_edit()

    def fit_table(self):
        w=max(1,self.viewport().width()-30)
        # Leave room for the entire plan picker and for two legible legend rows next to the ring.
        spacing=self.cards.spacing();savings_width=self.saving_card.minimumSizeHint().width()
        side_by_side=w>=savings_width+spacing+self.fontMetrics().horizontalAdvance("胶")*31+24
        self.cards.setDirection(QBoxLayout.LeftToRight if side_by_side else QBoxLayout.TopToBottom)
        self.band.setFixedWidth(max(w,savings_width))
        parts_width=min(round((w-spacing)*.6),w-spacing-savings_width) if side_by_side else self.band.width()
        self.composition.setFixedHeight(self.composition.preferred_height(max(1,parts_width-24)))
        self.plot.setFixedSize(w,self.plot.preferred_height(w))
        if hasattr(self,"table_width"):
            self.table.setFixedWidth(max(w,self.table_width));self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if event.size().width()!=event.oldSize().width():self.fit_height()

    def refresh_type(self):
        self.fill_page();self.draw()

    def turn(self,delta):
        self.page+=delta;self.fill_page();self.fit_table();self.fit_height();self.page_turned.emit(self.top_pages)

    def check(self,it):
        if it.column():return
        key=self.rows[self.page*self.PAGE_SIZE+it.row()]["key"]
        hidden=set(self.hidden)
        if it.checkState()==Qt.Checked:hidden.discard(key)
        else:hidden.add(key)
        self.changed.emit("cost_hidden",{**self.view["cost_hidden"],self.dim:sorted(hidden)})

    def open_row(self,it):
        r=self.rows[self.page*self.PAGE_SIZE+it.row()]
        if r["plot_ids"]:self.drill.emit(r["label"]+" · 成本明细",r["plot_ids"])
        elif self.dim=="roll":self.edit_roll.emit(r["key"])

    def update_edit(self):
        self.edit.setEnabled(self.table.currentRow()>=0)

    def edit_current(self):
        if self.dim=="roll" and self.table.currentRow()>=0:
            self.edit_roll.emit(self.rows[self.page*self.PAGE_SIZE+self.table.currentRow()]["key"])
