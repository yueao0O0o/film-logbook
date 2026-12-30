"""Local stock badges and the two editable price lists share one staged settings dialog."""
import base64
from copy import deepcopy
from decimal import Decimal
from io import BytesIO

from PIL import Image,ImageOps
from PySide6.QtCore import QRegularExpression,Qt
from PySide6.QtGui import QColor,QRegularExpressionValidator
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QColorDialog,QDialog,QDoubleSpinBox,
    QFileDialog,QFormLayout,QFrame,QHBoxLayout,QHeaderView,QInputDialog,QLineEdit,QMessageBox,
    QStyledItemDelegate,QTableWidget,QTableWidgetItem,QTabWidget,QVBoxLayout,QWidget)

from .costs import (DOUBLE_X,FILM_YUAN,FORMATS,KIND_YUAN,MAX_CENTS,PROCESSES,SCANNERS,estimate,film_rate,lab_rate,money,stock_process)
from .stocks import BY_NAME,KINDS,REMOVED_SUFFIX,resolve
from .studio import Choice,action,label,render_stock_icon


def imported_badge(path):
    with Image.open(path) as im:
        if im.width*im.height>32_000_000:raise ValueError("请选择不超过 3200 万像素的图片")
        im.draft("RGB",(384,304));img=ImageOps.exif_transpose(im).convert("RGBA")
        img.thumbnail((192,152),Image.Resampling.LANCZOS)
    out=BytesIO();img.save(out,"PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


class BadgeEditor(QWidget):
    def __init__(self,cfg,models):
        super().__init__();self.cfg=cfg;self.loading=False
        box=QVBoxLayout(self);box.setSpacing(12)
        box.addWidget(label("为胶卷选一个一眼能认出的标识","sectionTitle"))
        box.addWidget(label("按型号应用到片库封面、照片详情、筛选器和统计图表。","muted"))
        self.model=Choice();self.model.setAccessibleName("标识对应的胶卷型号");self.model.addItems(models)
        self.model.setCurrentText("Kodak Gold 200");box.addWidget(self.model)
        card=QFrame();card.setObjectName("savingStrip");sample=QHBoxLayout(card);sample.setContentsMargins(18,16,18,16)
        self.preview=label();self.preview.setFixedSize(100,80);self.preview.setAlignment(Qt.AlignCenter);sample.addWidget(self.preview)
        meta=QVBoxLayout();self.title=label("","sectionTitle");meta.addWidget(self.title);self.state=label("","muted");meta.addWidget(self.state)
        sample.addLayout(meta);sample.addStretch();box.addWidget(card)
        form=QFormLayout();form.setVerticalSpacing(10);box.addLayout(form)
        self.mode=Choice();self.mode.addItems(["颜色 + 文字","使用图片"]);form.addRow("标识样式",self.mode)
        self.text=QLineEdit();self.text.setMaxLength(8);self.text.setAccessibleName("标识文字");form.addRow("短文字",self.text)
        self.color=action("",self.pick_color);self.color.setAccessibleName("选择标识颜色");form.addRow("底色",self.color)
        self.upload=action("选择图片…",self.pick_image,"folder");form.addRow("本地图片",self.upload)
        self.note=label("可选 PNG、JPEG、WebP 或 BMP；图片保存在本地片库，移动原文件也能显示。","muted")
        self.note.setWordWrap(True);box.addWidget(self.note)
        box.addWidget(action("恢复这个型号的默认标识",self.reset,tone="quiet"),0,Qt.AlignLeft);box.addStretch()
        self.model.currentTextChanged.connect(self.load);self.mode.currentIndexChanged.connect(self.change_mode)
        self.text.textEdited.connect(self.set_text);self.load()

    def style(self):
        key=self.model.currentText();badges=self.cfg["badges"]
        return dict(badges.get(key) or badges.get(key.removesuffix(REMOVED_SUFFIX),{}))

    def load(self,*_):
        key=self.model.currentText();style=self.style();base=BY_NAME.get(key.removesuffix(REMOVED_SUFFIX))
        self.loading=True;self.mode.setCurrentIndex(int(bool(style.get("image"))))
        self.text.setText(style.get("text") or (base.badge if base else key[:5]))
        self.tint=style.get("color") or (base.color if base else "#617462")
        self.loading=False;self.repaint_sample()

    def repaint_sample(self):
        key=self.model.currentText();s=self.style();image=bool(s.get("image"))
        self.preview.setPixmap(render_stock_icon(key,s).pixmap(96,76))
        self.title.setText(key);self.state.setText("自定义图片" if image else "自定义标识" if s else "内置标识" if key.removesuffix(REMOVED_SUFFIX) in BY_NAME else "尚未设置标识")
        self.text.setEnabled(not image);self.color.setEnabled(not image);self.upload.setText("更换图片…" if image else "选择图片…")
        ink="#20251f" if QColor(self.tint).lightnessF()>.64 else "white"
        self.color.setText(self.tint.upper());self.color.setStyleSheet(f"background:{self.tint};color:{ink};font-weight:600")

    def set_text(self,*_):
        if self.loading:return
        self.cfg["badges"][self.model.currentText()]={"text":self.text.text().strip(),"color":self.tint}
        self.repaint_sample()

    def pick_color(self):
        color=QColorDialog.getColor(QColor(self.tint),self,"选择胶卷底色")
        if color.isValid():self.tint=color.name();self.set_text()

    def pick_image(self):
        path,_=QFileDialog.getOpenFileName(self,"选择胶卷标识图片","","图片 (*.png *.jpg *.jpeg *.webp *.bmp *.PNG *.JPG *.JPEG *.WEBP *.BMP)")
        if path:
            try:data=imported_badge(path)
            except (OSError,ValueError,Image.DecompressionBombError) as e:
                QMessageBox.warning(self,"无法读取标识图片",str(e));self.load();return
            self.cfg["badges"][self.model.currentText()]={"image":data,"text":self.text.text(),"color":self.tint}
        self.load()

    def change_mode(self,index):
        if self.loading:return
        if index and not self.style().get("image"):self.pick_image()
        elif not index:self.set_text()

    def reset(self):
        self.cfg["badges"].pop(self.model.currentText(),None);self.load()


class PriceDelegate(QStyledItemDelegate):
    def createEditor(self,parent,opt,index):
        edit=QLineEdit(parent);edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,6}(?:\.\d{0,2})?"),edit))
        edit.setPlaceholderText("留空恢复参考价");return edit

    def setEditorData(self,edit,index):
        value=index.data(Qt.UserRole);edit.setText("" if value is None else f"{value/100:.2f}");edit.selectAll()

    def setModelData(self,edit,model,index):
        raw=edit.text().strip()
        if raw!=".":model.setData(index,raw,Qt.EditRole)


class ProcessDelegate(QStyledItemDelegate):
    def createEditor(self,parent,opt,index):
        box=Choice(parent);key=index.siblingAtColumn(0).data(Qt.UserRole)
        box.addItem("自动","")
        for proc in PROCESSES:
            if proc!="D96" or key.removesuffix(REMOVED_SUFFIX)==DOUBLE_X:box.addItem(proc,proc)
        box.activated.connect(lambda _:self.commitData.emit(box));return box

    def setEditorData(self,box,index):box.setCurrentIndex(max(0,box.findData(index.data(Qt.UserRole) or "")))

    def setModelData(self,box,model,index):model.setData(index,box.currentData(),Qt.EditRole)


class RatePage(QWidget):
    def __init__(self,cfg,models,lab=False):
        super().__init__();self.cfg=cfg;self.lab=lab;self.keys=list(PROCESSES) if lab else [*KINDS,*models]
        self.columns=list(SCANNERS) if lab else list(FORMATS)
        box=QVBoxLayout(self);box.setSpacing(8)
        box.addWidget(label("工艺 × 数字化设备" if lab else "每卷胶片多少钱","sectionTitle"))
        text=("单位：元 / 卷。扫描仪列已含冲洗；翻拍列只含冲洗。D96 专用于 5222。"
              if lab else "单位：元 / 卷，135 通常按 36 张。型号优先；只识别到大类时使用大类参考价。")
        box.addWidget(label(text,"muted"))
        if lab:
            row=QHBoxLayout();row.addWidget(label("卷名未写设备时","formCaption"));self.scanner=Choice()
            for k in ("noritsu","sp","x5",""):self.scanner.addItem(SCANNERS.get(k,"留待确认"),k)
            self.scanner.setCurrentIndex(self.scanner.findData(cfg["default_scanner"]));row.addWidget(self.scanner);row.addStretch();box.addLayout(row)
            self.scanner.currentIndexChanged.connect(lambda _:self.cfg.update(default_scanner=self.scanner.currentData()))
        else:
            self.search=QLineEdit();self.search.setPlaceholderText("查找型号或大类，例如 5219、Portra、黑白");box.addWidget(self.search)
            self.search.textChanged.connect(self.filter)
        self.table=QTableWidget(0,1+len(self.columns)+int(not lab));table=self.table;box.addWidget(table,1)
        table.setAccessibleName("冲扫组合价目表" if lab else "胶卷默认价目表");table.setAlternatingRowColors(True)
        table.verticalHeader().hide();table.setShowGrid(False);table.setItemDelegate(PriceDelegate(table))
        table.setSelectionBehavior(QAbstractItemView.SelectItems)
        table.setHorizontalHeaderLabels(["工艺" if lab else "胶卷大类 / 型号",*([SCANNERS[k] for k in self.columns] if lab else [*FORMATS,"默认工艺"])])
        for i in range(table.columnCount()):
            table.horizontalHeaderItem(i).setTextAlignment((Qt.AlignRight if 1<=i<=len(self.columns) else Qt.AlignLeft)|Qt.AlignVCenter)
        if not lab:table.setItemDelegateForColumn(3,ProcessDelegate(table))
        header=table.horizontalHeader();header.setSectionResizeMode(0,QHeaderView.Stretch)
        for i,k in enumerate(self.columns,1):header.setSectionResizeMode(i,QHeaderView.ResizeToContents if lab else QHeaderView.Interactive)
        self.fill()
        table.itemChanged.connect(self.change)
        caption=label("双击金额编辑；留空恢复内置参考价。修改默认价会更新所有跟随默认的胶卷，单卷指定价保留。","muted")
        caption.setWordWrap(True);box.addWidget(caption)

    def rate(self,cfg,key,col):
        return (lab_rate if self.lab else film_rate)(cfg,key,col)

    def fill(self):
        t=self.table;t.blockSignals(True);t.setRowCount(len(self.keys))
        for row,key in enumerate(self.keys):
            name=QTableWidgetItem(key+("（5222）" if self.lab and key=="D96" else " · 大类参考" if key in KIND_YUAN else ""))
            name.setData(Qt.UserRole,key);name.setFlags(name.flags()&~Qt.ItemIsEditable);t.setItem(row,0,name)
            for i,col in enumerate(self.columns,1):
                it=QTableWidgetItem();it.setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
                self.show_price(it,key,col);t.setItem(row,i,it)
            if not self.lab:
                it=QTableWidgetItem();self.show_process(it,key);t.setItem(row,3,it)
        t.blockSignals(False)

    def show_process(self,it,key):
        kind=key if key in KINDS else resolve("",key)["film_kind"]
        proc,_=stock_process("" if key in KINDS else key,kind,self.cfg)
        saved=self.cfg["processes"].get(key,"");it.setData(Qt.UserRole,saved)
        it.setText(proc or "待确认");it.setToolTip("自定义默认工艺" if saved else "自动识别 · 双击可更改")

    def show_price(self,it,key,col):
        value=self.rate(self.cfg,key,col);it.setData(Qt.UserRole,value)
        it.setText("待核价" if value is None else f"{value/100:.2f}")
        custom=col in self.cfg["lab" if self.lab else "film"].get(key,{})
        it.setToolTip(("自定义默认价" if custom else "参考预算 · 待复核") if value is not None else "暂无此规格参考价，可双击填写")

    def change(self,it):
        if it.column()==0:return
        key=self.keys[it.row()];raw=it.text().strip()
        if not self.lab and it.column()==3:
            if raw in PROCESSES:self.cfg["processes"][key]=raw
            else:self.cfg["processes"].pop(key,None)
            self.table.blockSignals(True)
            for i,k in enumerate(self.keys):self.show_process(self.table.item(i,3),k)
            self.table.blockSignals(False);return
        col=self.columns[it.column()-1]
        value=int(Decimal(raw)*100) if raw else None
        group="lab" if self.lab else "film";records=self.cfg[group];default=self.rate({group:{}},key,col)
        if value is None or value==default:
            if key in records:
                records[key].pop(col,None)
                if not records[key]:records.pop(key)
        else:records.setdefault(key,{})[col]=value
        self.table.blockSignals(True);self.show_price(it,key,col);self.table.blockSignals(False)

    def filter(self,text):
        for row,key in enumerate(self.keys):self.table.setRowHidden(row,text.strip().casefold() not in key.casefold())


class LibrarySettings(QDialog):
    def __init__(self,parent,cfg,rolls,tab=0):
        super().__init__(parent);self.cfg=deepcopy(cfg);self.setWindowTitle("片库设置");self.resize(720,590)
        models=sorted(set(FILM_YUAN)|set(cfg["badges"])|(set(cfg["film"])-set(KINDS))|{r["film_model"] for r in rolls if r["film_model"]})
        box=QVBoxLayout(self);box.setContentsMargins(20,16,20,14);box.setSpacing(8)
        box.addWidget(label("FILM LOGBOOK   /   PREFERENCES","kicker"));box.addWidget(label("片库设置","sheetTitle"))
        self.tabs=QTabWidget();box.addWidget(self.tabs,1)
        self.badges=BadgeEditor(self.cfg,models);self.films=RatePage(self.cfg,models);self.lab=RatePage(self.cfg,models,True)
        for page,title in ((self.badges,"胶卷标识"),(self.films,"胶卷价格"),(self.lab,"冲扫价格")):self.tabs.addTab(page,title)
        self.tabs.setCurrentIndex(tab)
        row=QHBoxLayout();row.addWidget(action("新增自定义型号…",self.add_model,"plus","quiet"));row.addStretch()
        row.addWidget(action("取消",self.reject));self.save=action("保存设置",self.accept,"check","primary");row.addWidget(self.save);box.addLayout(row)

    def accept(self):
        # Save the active cell even when the platform's default button does not take focus.
        for t in (self.films.table,self.lab.table):
            if t.state()==QAbstractItemView.EditingState:
                editor=t.indexWidget(t.currentIndex())
                if editor is not None:t.commitData(editor)
        super().accept()

    def add_model(self):
        name,ok=QInputDialog.getText(self,"新增自定义型号","胶卷型号")
        if not ok or not name.strip():return
        name=resolve("",name.strip())["film_model"]
        if not name or name in KINDS:return
        if self.badges.model.findText(name)<0:
            self.badges.model.addItem(name);self.films.keys.append(name);self.films.fill()
            self.cfg["badges"][name]={"color":"#617462","text":name[:5]}
        self.tabs.setCurrentIndex(0);self.badges.model.setCurrentText(name)


class RollPrices(QWidget):
    """Blank/automatic and a deliberate zero receipt are different states."""
    def __init__(self,roll,cfg):
        super().__init__();self.cfg=cfg;self.row=roll;self.inputs={}
        box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0)
        self.rule=label("","muted");self.rule.setWordWrap(True);box.addWidget(self.rule)
        for key,title in (("film","胶卷成本"),("lab","冲扫 / 翻拍")):
            row=QHBoxLayout();row.addWidget(label(title,"formCaption"))
            spin=QDoubleSpinBox();spin.setDecimals(2);spin.setRange(0,MAX_CENTS/100);spin.setPrefix("¥ ");spin.setAccessibleName(title+"指定价格")
            manual=QCheckBox("单卷指定");manual.setAccessibleName(title+"单卷指定");v=roll.get(key+"_cents")
            manual.setChecked(v is not None);spin.setValue((v or 0)/100);row.addWidget(manual);row.addWidget(spin)
            note=label("","muted");row.addWidget(note);row.addStretch();box.addLayout(row)
            self.inputs[key]=(manual,spin,note);manual.toggled.connect(self.refresh)
        self.refresh()

    def refresh(self,*_):
        quote=estimate(self.row,self.cfg)
        self.rule.setText(f'本卷计价：{quote["process"] or "工艺待确认"}（{quote["process_source"]}） · '
                          f'{SCANNERS.get(quote["scanner"],"设备待确认")}（{quote["scanner_source"]}）')
        for key,(manual,spin,note) in self.inputs.items():
            auto=quote[key+"_default"];spin.setEnabled(manual.isChecked())
            if not manual.isChecked():spin.setValue((auto or 0)/100)
            spin.setVisible(manual.isChecked());note.setText("默认："+money(auto))

    def overrides(self):
        return tuple(round(s.value()*100) if c.isChecked() else None for c,s,_ in self.inputs.values())
