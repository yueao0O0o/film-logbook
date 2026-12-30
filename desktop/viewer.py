from PySide6.QtCore import QEvent,QPointF,QRectF,QTimer, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFrame, QGraphicsOpacityEffect,
                               QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget)
import re

from .catalog import DETAIL_FIELDS, DETAIL_TAGS, detail_values, display_rating, effective_tags, is_pending, labels, photo_edits
from .appearance import theme
from .shortcuts import ZOOM_GESTURE
from .stocks import BY_NAME, KINDS
from .studio import Choice, Tween, action, fit, label, picture, stock_icon,textline


class Overlay(QWidget):
    def __init__(self,parent):
        super().__init__(parent)
        self.escape=QShortcut(QKeySequence(Qt.Key_Escape),self)
        self.escape.setContext(Qt.WidgetWithChildrenShortcut);self.escape.activated.connect(lambda:self.leave())

    def focusNextPrevChild(self,forward):
        target=QApplication.focusWidget() or self
        for _ in range(len(self.window().findChildren(QWidget))+1):
            target=target.nextInFocusChain() if forward else target.previousInFocusChain()
            if self.isAncestorOf(target) and target.isVisible() and target.isEnabled() and target.focusPolicy()&Qt.TabFocus:
                target.setFocus(Qt.TabFocusReason if forward else Qt.BacktabFocusReason);return True
        return False


class TagSelection(QDialog):
    def __init__(self,parent,title,values,chosen,allow_new=True):
        super().__init__(parent);self.setWindowTitle(title);self.resize(355,365)
        box=QVBoxLayout(self);box.addWidget(label(title,"sectionTitle"))
        self.list=QListWidget();self.list.setAccessibleName(title);box.addWidget(self.list,1)
        for value in sorted(set(values)|set(chosen)):self.add(value,value in chosen)
        if allow_new:
            line=QHBoxLayout();self.text=QLineEdit();self.text.setPlaceholderText("输入新主题，回车添加");line.addWidget(self.text,1)
            add=action("添加",self.new_value,"plus");add.setAutoDefault(False);line.addWidget(add);box.addLayout(line)
            self.text.installEventFilter(self)
        end=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);end.button(QDialogButtonBox.Ok).setText("应用")
        end.accepted.connect(self.accept);end.rejected.connect(self.reject);box.addWidget(end)

    def add(self,value,on):
        matches=self.list.findItems(value,Qt.MatchExactly);item=matches[0] if matches else QListWidgetItem(value,self.list)
        item.setFlags(item.flags()|Qt.ItemIsUserCheckable);item.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def new_value(self):
        for v in re.split("[,，;；、]",self.text.text()):
            if v.strip():self.add(v.strip(),True)
        self.text.clear()

    def eventFilter(self,obj,event):
        if obj is getattr(self,"text",None) and event.type()==QEvent.KeyPress and event.key() in (Qt.Key_Return,Qt.Key_Enter):
            self.new_value();return True
        return super().eventFilter(obj,event)

    def accept(self):
        if hasattr(self,"text"):self.new_value()
        super().accept()

    def selection(self):return {i.text() for i in (self.list.item(n) for n in range(self.list.count())) if i.checkState()==Qt.Checked}


class TagSheet(Overlay):
    apply_requested=Signal(object)
    roll_requested=Signal(int,str)
    revealed=Signal(float)

    def __init__(self,parent):
        super().__init__(parent);self.setFocusPolicy(Qt.StrongFocus);self.targets=();self.records=[];self.value=0.;self.loading=False
        self.anim=Tween(self,self._step);self.panel=QFrame(self);self.panel.setObjectName("sheet")
        box=QVBoxLayout(self.panel);box.setContentsMargins(21,18,19,18);box.setSpacing(8)
        head=QHBoxLayout();head.addWidget(label("PHOTO NOTES","kicker"));head.addStretch()
        self.dismiss=action("",self.leave,"close","quiet");self.dismiss.setAccessibleName("关闭编辑面板")
        self.dismiss.setToolTip("关闭  Esc");head.addWidget(self.dismiss);box.addLayout(head)
        box.addWidget(label("补充照片资料","sheetTitle"))
        self.subject=label("","subtle");self.subject.setWordWrap(True);box.addWidget(self.subject)
        self.roll_btn=action("整卷填写胶片 / 相机…",lambda:self.roll_requested.emit(self.rid,"拍摄相机" if self.focus_field=="拍摄相机" else "胶片类型"),"film","quiet")
        box.addWidget(self.roll_btn)
        self.only_missing=QCheckBox("只补空项，保留每张照片已有的资料");box.addWidget(self.only_missing)
        self.scroll=QScrollArea();self.scroll.setFrameShape(QFrame.NoFrame);self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setObjectName("panelScroll")
        body=QWidget();body.setObjectName("noteFields");form=QVBoxLayout(body);form.setContentsMargins(0,3,7,3);form.setSpacing(6)
        self.scroll.setWidget(body);box.addWidget(self.scroll,1)
        self.inputs={};self.states={};self.themes=set();self.initial_themes=set();self.removed=set()
        for field in DETAIL_FIELDS:
            row=QHBoxLayout();row.addWidget(label(field,"formCaption"));row.addStretch()
            self.states[field]=label("","muted");row.addWidget(self.states[field]);form.addLayout(row)
            w=Choice();w.setAccessibleName(field);self.inputs[field]=w;form.addWidget(w)
            if field in DETAIL_TAGS:
                w.setEditable(True);w.setInsertPolicy(Choice.NoInsert)
                w.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon);w.setMinimumContentsLength(9)
                w.editTextChanged.connect(self.can_apply)
            if field=="主题":
                self.multi=action("选择多个主题…",self.choose_themes,"tag","quiet");form.addWidget(self.multi)
                w.activated.connect(self.add_theme)
                self.theme_note=label("","muted");self.theme_note.setWordWrap(True);form.addWidget(self.theme_note)
            form.addSpacing(3)
        self.stars=self.inputs["评分"];self.stars.addItem("保留原评分",None);self.stars.addItem("设为未评分",0)
        for n in range(1,6):self.stars.addItem(f'{"★"*n}   {n} 星',n)
        self.extra_btn=action("其他标签…",self.toggle_extra,tone="quiet");self.extra_btn.setCheckable(True);form.addWidget(self.extra_btn)
        self.extra=QWidget();ex=QHBoxLayout(self.extra);ex.setContentsMargins(0,0,0,0)
        self.extra_category=Choice();self.extra_category.addItems(["天气","人物","瑕疵"]);ex.addWidget(self.extra_category)
        self.extra_value=Choice();self.extra_value.setEditable(True);self.extra_value.setInsertPolicy(Choice.NoInsert)
        self.extra_value.setAccessibleName("其他标签值");ex.addWidget(self.extra_value,1);form.addWidget(self.extra);self.extra.hide();form.addStretch()
        self.remove_btn=action("管理此照片已有标签…",self.manage_tags,tone="quiet");box.addWidget(self.remove_btn)
        note=label("暂存只改照片草稿；到「待写入」确认后才会修改原片。","muted");note.setWordWrap(True);box.addWidget(note)
        self.save=action("暂存草稿",self.submit,"check","primary");box.addWidget(self.save)
        self.extra_category.currentIndexChanged.connect(self.extra_choices);self.extra_value.editTextChanged.connect(self.can_apply)
        self.only_missing.toggled.connect(self.can_apply)
        self.stars.currentIndexChanged.connect(self.can_apply);self.hide()

    @staticmethod
    def choices(w,values):
        w.clear();w.addItem("");w.addItems(sorted(values));w.setCurrentIndex(0);w.setEditText("")

    def extra_choices(self,*_):
        self.choices(self.extra_value,{v for p in self.pool for v in labels(p,self.extra_category.currentText(),True)})
        self.extra_value.lineEdit().setPlaceholderText("选择或输入标签")

    def toggle_extra(self):
        on=self.extra_btn.isChecked();self.extra.setVisible(on)
        if on:self.scroll.ensureWidgetVisible(self.extra);self.extra_value.setFocus()
        self.can_apply()

    def changes(self):
        selected=self.themes|{v.strip() for v in re.split("[,，;；、]",self.inputs["主题"].currentText()) if v.strip()}
        tags=["主题|"+v for v in sorted(selected-self.initial_themes)]
        tags+=[DETAIL_TAGS[field]+"|"+text for field in DETAIL_TAGS if field!="主题" and (text:=self.inputs[field].currentText().strip())]
        drops=self.removed|({"主题|"+v for v in self.initial_themes-selected} if len(self.records)==1 else set())
        extra=self.extra_value.currentText().strip()
        if self.extra_btn.isChecked() and extra:tags.append(self.extra_category.currentText()+"|"+extra)
        return photo_edits(self.records,tags,self.stars.currentData(),self.only_missing.isChecked(),drops)

    def show_themes(self):
        self.theme_note.setText("已选："+"、".join(sorted(self.themes)) if self.themes else "可勾选多个主题，也可用逗号分隔输入")
        self.can_apply()

    def add_theme(self,*_):
        v=self.inputs["主题"].currentText().strip()
        if v:self.themes.add(v)
        self.inputs["主题"].setEditText("");self.show_themes()

    def choose_themes(self):
        w=self.inputs["主题"];current=self.themes|{v.strip() for v in re.split("[,，;；、]",w.currentText()) if v.strip()}
        d=TagSelection(self,"多选主题" if len(self.records)==1 else "向所选照片追加主题",
                       {v for p in self.pool for v in labels(p,"主题",True)},current)
        if d.exec()==QDialog.Accepted:self.themes=d.selection();w.setEditText("");self.show_themes()
        d.deleteLater()

    def manage_tags(self):
        values={t for t in effective_tags(self.records[0]) if not t.startswith("主题|")}
        d=TagSelection(self,"勾选要保留的标签（主题在上方调整）",values,values-self.removed,False)
        if d.exec()==QDialog.Accepted:self.removed=values-d.selection();self.can_apply()
        d.deleteLater()

    def can_apply(self,*_):
        if self.loading:return
        count=len(self.changes());self.save.setEnabled(bool(count))
        self.save.setText(f"暂存草稿 · {count} 张" if count and len(self.records)>1 else "暂存草稿")

    def open_for(self,ids,byid,photos,rolls,field=None,completion=False):
        if not ids:return
        self.prior_focus=QApplication.focusWidget();self.targets=tuple(ids);self.pool=photos;self.loading=True
        self.initial_themes=set(labels(byid[ids[0]],"主题",True)) if len(ids)==1 else set()
        self.themes=set(self.initial_themes);self.removed=set();self.remove_btn.setVisible(len(ids)==1);self.show_themes()
        self.focus_field=field or (next((f for f in DETAIL_FIELDS if any(f in byid[i]["missing"] for i in ids)),"主题") if completion else "主题")
        self.only_missing.setVisible(len(ids)>1);self.only_missing.setChecked(len(ids)>1 and completion)
        self.subject.setText(byid[ids[0]]["name"] if len(ids)==1 else f"为选中的 {len(ids)} 张照片同时补录")
        for f,cat in DETAIL_TAGS.items():
            values={v for p in photos for v in labels(p,cat,True)}
            if f=="胶片类型":values.update(BY_NAME);values.update(KINDS);values.update(r["film_model"] for r in rolls.values() if r["film_model"])
            if f=="拍摄相机":values.update(r["shooting_camera"] for r in rolls.values() if r["shooting_camera"])
            self.choices(self.inputs[f],values)
        self.extra_btn.setChecked(False);self.extra.hide();self.extra_category.setCurrentIndex(0);self.extra_choices()
        self.stars.setCurrentIndex(0);self.update_context(byid,rolls);self.loading=False;self.can_apply()
        self.setGeometry(self.parentWidget().rect());self.show();self.raise_()
        target=self.inputs[self.focus_field];target.setFocus();self.scroll.ensureWidgetVisible(target)
        self.anim.run(self.value,1,205)

    def update_context(self,byid,rolls):
        self.records=[byid[i] for i in self.targets]
        ids={p["rid"] for p in self.records};self.rid=next(iter(ids)) if len(ids)==1 else None
        self.roll_btn.setVisible(self.rid is not None)
        if self.rid is not None:self.roll_btn.setToolTip("编辑整卷的本地档案："+rolls[self.rid]["name"])
        one=self.records[0];single=len(self.records)==1;roll=rolls[one["rid"]]
        prompts={"主题":"例如：街头","胶片类型":"型号或大类，例如：5219 除碳","拍摄相机":"例如：Nikon F2","地点":"例如：香港"}
        for field in DETAIL_FIELDS:
            n=sum(field in p["missing"] for p in self.records)
            state="待补" if single and n else "已填" if single else f"{n} 张待补" if n else "均已填"
            if single and (field=="胶片类型" and (roll["film_model"] or roll["film_kind"]) or
                           field=="拍摄相机" and roll["shooting_camera"] and not labels(one,"相机",True)):state="卷档案"
            self.states[field].setText(state)
            values=detail_values(one,roll,field) if single else []
            if field=="评分":self.stars.setItemText(0,"保留原评分"+(f"（{values[0]}）" if values else ""))
            else:
                prompt=(state+"："+"、".join(values)) if values else prompts[field]
                self.inputs[field].lineEdit().setPlaceholderText(prompt)
                self.inputs[field].setToolTip(prompt+("；此处追加单张标签，整卷的分类在卷档案中设置" if field=="胶片类型" else ""))
        self.can_apply()

    def submit(self):
        changes=self.changes()
        if changes:self.apply_requested.emit(changes)

    def _step(self,t):
        self.value=t;width=min(376,max(210,self.width()-18))
        self.panel.setGeometry(self.width()-round(width*t),0,width,self.height());self.revealed.emit(width*t);self.update()

    def resizeEvent(self,e):self._step(self.value)

    def paintEvent(self,e):
        p=QPainter(self);p.fillRect(self.rect(),QColor(18,23,21,round(45*self.value)));p.end()

    def mousePressEvent(self,e):
        if not self.panel.geometry().contains(e.position().toPoint()):self.leave()

    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape:self.leave()
        else:super().keyPressEvent(e)

    def leave(self,immediate=False):
        if not self.isVisible():return
        def finish():
            self.hide();self.targets=()
            if self.prior_focus and self.prior_focus.isVisible():self.prior_focus.setFocus()
        self.anim.run(self.value,0,0 if immediate else 145,finish)


class Loupe(Overlay):
    edit_requested=Signal(int)
    locate_requested=Signal(int)
    grid_requested=Signal()
    rate_requested=Signal(int,int)
    MAX_ZOOM=8.
    MAX_PIXELS=16_000_000

    def __init__(self,parent,pictures):
        super().__init__(parent);self.pictures=pictures;self.amount=0.;self.mix=1.;self.seq=[];self.index=0
        self.old=QPixmap();self.pix=QPixmap();self.origin=QRectF();self.info_open=False;self.info_amount=0.;self.sheet_width=0.
        self.setAttribute(Qt.WA_OpaquePaintEvent);self.image_key=None;self.image_token=0;self.original=False
        self.zoom_factor=1.;self.last_zoom=2.;self.pan=QPointF();self.drag_from=None;self.at_native=False;self.hints=True
        self.image_resize=QTimer(self);self.image_resize.setSingleShot(True);self.image_resize.setInterval(75)
        self.image_resize.timeout.connect(self.request_image);pictures.detail_ready.connect(self.receive_image)
        self.move_anim=Tween(self,self.set_amount);self.swap_anim=Tween(self,self.set_mix)
        self.info_anim=Tween(self,self.set_info_amount)
        self.setFocusPolicy(Qt.StrongFocus);self.hide()
        self.top=QWidget(self);self.top.setObjectName("loupeChrome");top=QHBoxLayout(self.top);top.setContentsMargins(0,0,0,0)
        self.back=action("返回",self.leave,"back");top.addWidget(self.back)
        top.addSpacing(9);self.title=label();top.addWidget(self.title);top.addStretch();self.position=label("","small");top.addWidget(self.position)
        self.bottom=QWidget(self);self.bottom.setObjectName("loupeChrome");bar=QHBoxLayout(self.bottom);bar.setContentsMargins(0,0,0,0)
        self.prev=action("",lambda:self.advance(-1),"left");self.prev.setAccessibleName("上一张")
        self.next=action("",lambda:self.advance(1),"chevron");self.next.setAccessibleName("下一张")
        bar.addWidget(self.prev);bar.addWidget(self.next);bar.addSpacing(7);self.stars=label();bar.addWidget(self.stars);bar.addStretch()
        self.zoom_hint=label(ZOOM_GESTURE+" 缩放","muted");bar.addWidget(self.zoom_hint)
        self.zoom_btn=action("适合窗口",self.toggle_zoom);self.zoom_btn.setAccessibleName("切换照片缩放");bar.addWidget(self.zoom_btn)
        self.info_btn=action("资料",self.toggle_info,"info");self.info_btn.setCheckable(True);bar.addWidget(self.info_btn)
        self.locate_btn=action("找回原片…",lambda:self.locate_requested.emit(self.seq[self.index]),"film");bar.addWidget(self.locate_btn)
        bar.addWidget(action("补资料",self.start_edit,"tag"))
        self.info=QFrame(self);self.info.setObjectName("loupeInfo");ib=QVBoxLayout(self.info);ib.setContentsMargins(16,18,16,15)
        ib.addWidget(label("照片资料","sectionTitle"))
        film=QHBoxLayout();self.stock_mark=label();film.addWidget(self.stock_mark)
        self.stock_name=label();self.stock_name.setWordWrap(True);film.addWidget(self.stock_name,1);ib.addLayout(film)
        self.details=label();self.details.setWordWrap(True);ib.addWidget(self.details)
        ib.addStretch();self.info.hide()
        self.chrome_effects=[]
        for bar in (self.top,self.bottom):
            opacity=QGraphicsOpacityEffect(bar);bar.setGraphicsEffect(opacity);self.chrome_effects.append(opacity)

    def set_hints(self,on):
        self.hints=on
        for button,name,key in ((self.back,"返回","Esc"),(self.prev,"上一张","←"),(self.next,"下一张","→"),
                                (self.info_btn,"照片资料","I"),(self.zoom_btn,"切换适合窗口与放大","Z"),(self.stars,"设置评分","0–5")):
            button.setToolTip(name+("  ·  "+key if on else ""))
        self.zoom_hint.setVisible(on and self.width()>=820)

    def reset_zoom(self):
        self.image_resize.stop();self.zoom_factor=1.;self.pan=QPointF();self.drag_from=None;self.unsetCursor()
        self.zoom_btn.setText("适合窗口")

    def show_photo(self,ids,pid,byid,rolls,anchor):
        if pid not in ids:return
        self.prior=QApplication.focusWidget();self.byid=byid;self.rolls=rolls;self.seq=list(ids);self.index=self.seq.index(pid);self.anchor=anchor
        self.setGeometry(self.parentWidget().rect());self.origin=QRectF(anchor(pid,False))
        self.info_open=False;self.info_amount=0.;self.sheet_width=0.;self.info_anim.stop();self.info_btn.setChecked(False)
        self.old=QPixmap();self.swap_anim.stop();self.mix=1.;self.reset_zoom();self.load()
        self.show();self.raise_();self.setFocus();self.move_anim.run(0,1,210)

    def load(self):
        p=self.byid[self.seq[self.index]];self.title.setText(p["name"]);self.request_image();self.update_position()
        rating=display_rating(p)
        self.locate_btn.setVisible(p["offline"])
        self.stars.setText(("★"*rating if rating else "未评分")+("   ·   待写入" if is_pending(p) else "")+("   ·   原片丢失" if p["offline"] else ""))
        self.prev.setEnabled(self.index>0);self.next.setEnabled(self.index<len(self.seq)-1)
        roll=self.rolls[p["rid"]];badge=stock_icon(roll["film_icon"])
        self.stock_mark.setPixmap(badge.pixmap(37,29));self.stock_mark.setVisible(not badge.isNull())
        stock="\n".join(v for v in (roll["film_kind"],roll["film_model"]) if v)
        model=stock or "、".join(detail_values(p,roll,"胶片类型")) or "胶片类型待补"
        self.stock_name.setText(roll["film_format"]+" 规格\n"+model)
        self.stock_name.setToolTip("卷档案："+roll["name"] if stock else "照片胶卷标签")
        pieces={piece for tag in p["hier"] for piece in tag.split("|")}
        tags=[tag.replace("|"," › ") for tag in p["hier"] if not any(v.startswith(tag+"|") for v in p["hier"])]
        tags.extend(tag for tag in p["flat"] if tag not in pieces)
        camera="、".join(detail_values(p,roll,"拍摄相机")) or "待补"
        detail=("待补："+"、".join(p["missing"]) if p["missing"] else "五项资料已齐全")
        detail+=f'\n拍摄相机：{camera}\n原片评分：{p["rating"] if p["rating"] else "未评"}\n拍摄时间：{p["shot"] or "未知"}\n\n'+"\n".join(tags)
        if p["pending"]:detail+="\n\n待写入\n"+"\n".join(p["pending"])
        if p["pending_remove"]:detail+="\n\n待移除\n"+"\n".join(p["pending_remove"])
        if p["pending_rating"]>=0:detail+=f'\n待写入评分：{p["pending_rating"]} 星'
        self.details.setText(detail);self.place_controls()

    def update_position(self):
        state="原片" if self.original else "离线预览" if self.byid[self.seq[self.index]]["offline"] else "预览"
        self.position.setText(f"{self.index+1:02d}   /   {len(self.seq):02d}   ·   {state}")

    def request_image(self):
        p=self.byid[self.seq[self.index]];source=(*self.pictures.identity(p),p["offline"])
        same=self.image_key is not None and self.image_key[0]==source
        if not same:
            self.pix=self.pictures.get(p["id"]);self.original=False;self.at_native=False
            self.zoom_btn.setEnabled(not self.pix.isNull())
        if p["offline"]:bounds=(960,960)
        else:
            frame=fit(self.image_room(),self.pix);scale=self.devicePixelRatioF()*self.zoom_factor
            w,h=max(1,frame.width()*scale),max(1,frame.height()*scale)
            limit=min(1.,8192/max(w,h),(self.MAX_PIXELS/(w*h))**.5)
            bounds=(max(1,int(w*limit)),max(1,int(h*limit)))
        if same and (self.at_native or all(need<=have+1 for need,have in zip(bounds,self.image_key[1]))):return
        self.image_key=(source,bounds);self.image_token=self.pictures.request_detail(p,bounds,with_preview=not self.original)

    def receive_image(self,token,pix,original):
        if token!=self.image_token or self.original and not original:return
        self.pix=pix;self.original=original;self.zoom_btn.setEnabled(True)
        if original:
            w,h=self.image_key[1]
            self.at_native=pix.width()+1<w and pix.height()+1<h
        self.update_position();self.update()

    def image_room(self):
        return QRectF(22,65,max(10,self.width()-44-max(self.sheet_width,265*self.info_amount)),max(10,self.height()-138))

    def image_rect(self):
        room=self.image_room();rect=fit(room,self.pix);rect.setSize(rect.size()*self.zoom_factor)
        # Center a letterboxed axis; on a cropped axis stop at the edge of the photo.
        dx=max(0.,(rect.width()-room.width())/2);dy=max(0.,(rect.height()-room.height())/2)
        self.pan=QPointF(max(-dx,min(dx,self.pan.x())),max(-dy,min(dy,self.pan.y())))
        rect.moveCenter(room.center()+self.pan);return rect

    def zoom_at(self,factor,point):
        if self.pix.isNull() or self.image_key is None:return
        factor=max(1.,min(self.MAX_ZOOM,factor))
        if factor==self.zoom_factor:return
        rect=self.image_rect()
        anchor=QPointF(max(rect.left(),min(rect.right(),point.x())),max(rect.top(),min(rect.bottom(),point.y())))
        center=anchor+(rect.center()-anchor)*(factor/self.zoom_factor)
        self.zoom_factor=factor;self.pan=center-self.image_room().center();self.image_rect()
        self.zoom_btn.setText("适合窗口" if factor==1 else f"{factor:.2f}".rstrip("0").rstrip(".")+"×")
        if factor>1:self.setCursor(Qt.OpenHandCursor)
        else:self.drag_from=None;self.unsetCursor()
        self.image_resize.start();self.update()

    def toggle_zoom(self):
        if self.zoom_factor>1:self.last_zoom=self.zoom_factor;factor=1.
        else:factor=self.last_zoom
        self.zoom_at(factor,self.image_room().center());self.setFocus()

    def wheelEvent(self,e):
        if e.modifiers()&Qt.ControlModifier and self.image_room().contains(e.position()):
            steps=e.pixelDelta().y()/65 if e.pixelDelta().y() else e.angleDelta().y()/120
            if steps and not self.pix.isNull():
                self.zoom_at(self.zoom_factor*1.25**max(-12,min(12,steps)),e.position());e.accept();return
        e.ignore()

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton and self.zoom_factor>1 and self.image_room().intersected(self.image_rect()).contains(e.position()):
            self.drag_from=e.position();self.setFocus();self.setCursor(Qt.ClosedHandCursor);e.accept();return
        super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self.drag_from is not None:
            self.pan+=e.position()-self.drag_from;self.drag_from=e.position();self.image_rect();self.update();e.accept();return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self,e):
        if self.drag_from is not None and e.button()==Qt.LeftButton:
            self.drag_from=None;self.setCursor(Qt.OpenHandCursor);e.accept();return
        super().mouseReleaseEvent(e)

    def place_controls(self):
        if not hasattr(self,"chrome_effects"):return
        self.top.setGeometry(24,13,self.width()-48,42);self.bottom.setGeometry(24,self.height()-60,self.width()-48,42)
        self.info.setGeometry(self.width()-round(272*self.info_amount),74,246,max(100,self.height()-155))
        self.zoom_hint.setVisible(self.hints and self.width()>=820)
        opacity=max(0.,min(1.,(self.amount-.38)/.62))
        for fx in self.chrome_effects:fx.setOpacity(opacity)
        visible=opacity>0;self.top.setVisible(visible);self.bottom.setVisible(visible);self.info.setVisible(visible and self.info_amount>.01 and self.sheet_width<2)
        self.update()

    def set_amount(self,t):self.amount=t;self.place_controls()
    def set_mix(self,t):self.mix=t;self.update()
    def set_info_amount(self,t):
        self.info_amount=t;self.place_controls()
        if t==0 and self.image_key:self.image_resize.start()
    def reserve_for_sheet(self,width):
        if self.isVisible():
            self.sheet_width=width;self.place_controls()
            if width==0 and self.image_key:self.image_resize.start()
    def resizeEvent(self,e):
        self.place_controls()
        if self.isVisible() and self.image_key:self.image_resize.start()

    def event(self,e):
        if e.type()==QEvent.DevicePixelRatioChange and self.isVisible() and getattr(self,"image_key",None):self.image_resize.start()
        return super().event(e)

    def toggle_info(self):
        self.info_open=not self.info_open;self.info_btn.setChecked(self.info_open)
        self.info_anim.run(self.info_amount,float(self.info_open),165);self.setFocus()

    def advance(self,step):
        pos=self.index+step
        if not 0<=pos<len(self.seq):return
        self.old=self.pix;self.index=pos;self.reset_zoom();self.load()
        self.swap_anim.run(0,1,125,lambda:setattr(self,"old",QPixmap()));self.setFocus()

    def paintEvent(self,e):
        p=QPainter(self);t=self.amount;canvas=QColor(theme().canvas)
        p.fillRect(e.rect(),canvas)
        room=self.image_room();target=self.image_rect();start=self.origin
        if start.isEmpty():start=QRectF(target.center().x()-12,target.center().y()-12,24,24)
        dest=QRectF(*(a+(b-a)*t for a,b in zip(start.getRect(),target.getRect())))
        p.setOpacity(min(1,.32+t*1.4))
        if self.mix<1 and not self.old.isNull():
            picture(p,room,self.old);p.setOpacity(self.mix);p.fillRect(room,canvas)
        if self.pix.isNull() and self.seq:
            text="原片丢失，暂无可用预览" if self.byid[self.seq[self.index]]["offline"] else "正在读取照片…"
            textline(p,room,text,theme().muted,13,align=Qt.AlignCenter)
        else:
            if t>=.999 or self.zoom_factor>1:p.setClipRect(room)
            p.setRenderHint(QPainter.SmoothPixmapTransform);p.drawPixmap(fit(dest,self.pix),self.pix,QRectF(self.pix.rect()))
        p.end()

    def keyPressEvent(self,e):
        key=e.key()
        if e.modifiers() not in (Qt.NoModifier,Qt.KeypadModifier):return super().keyPressEvent(e)
        if e.isAutoRepeat() and key in (Qt.Key_G,Qt.Key_I,Qt.Key_Z):return
        if key==Qt.Key_Escape:self.leave()
        elif key==Qt.Key_Left:self.advance(-1)
        elif key==Qt.Key_Right:self.advance(1)
        elif key==Qt.Key_I:self.toggle_info()
        elif key==Qt.Key_Z:self.toggle_zoom()
        elif key==Qt.Key_G:self.grid_requested.emit()
        elif Qt.Key_0<=key<=Qt.Key_5:
            if not e.isAutoRepeat():self.rate_requested.emit(self.seq[self.index],key-Qt.Key_0)
        else:super().keyPressEvent(e)

    def start_edit(self):
        self.setFocus();self.edit_requested.emit(self.seq[self.index])

    def leave(self,after=None,immediate=False):
        if not self.isVisible():return
        self.image_resize.stop();self.pictures.cancel_detail();self.image_key=None;self.image_token=0
        self.origin=QRectF(self.anchor(self.seq[self.index],True))
        def finish():
            self.hide();self.swap_anim.stop();self.old=QPixmap();self.pix=QPixmap()
            if self.prior and self.prior.isVisible():self.prior.setFocus()
            if after:after()
        self.move_anim.run(self.amount,0,0 if immediate else 155,finish)
