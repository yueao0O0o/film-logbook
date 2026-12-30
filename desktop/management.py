from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QFileDialog,QFormLayout,QInputDialog,QLineEdit,QMenu,QMessageBox)
from .studio import Choice,icon


class LibraryManagement:
    def install_add_menu(self):
        menu=QMenu(self.add_btn);self.add_btn.setMenu(menu);menu.setMinimumWidth(207)
        self.import_action=menu.addAction(icon("folder","accent"),"从文件夹导入…",self.choose_folder)
        menu.addAction(icon("newroll","accent"),"新建空白胶卷…",self.create_roll)

    def create_roll(self):
        if self.busy_library():return
        d=QDialog(self);d.setWindowTitle("新建胶卷");f=QFormLayout(d)
        name=QLineEdit();name.setAccessibleName("胶卷名称");name.setPlaceholderText("例如：冬日街拍");f.addRow("胶卷名称",name)
        fmt=Choice();fmt.addItems(["135","120"]);fmt.setAccessibleName("胶片规格");f.addRow("胶片规格",fmt)
        end=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);end.button(QDialogButtonBox.Ok).setText("创建胶卷")
        end.button(QDialogButtonBox.Ok).setEnabled(False);name.textChanged.connect(lambda t:end.button(QDialogButtonBox.Ok).setEnabled(bool(t.strip())))
        end.accepted.connect(d.accept);end.rejected.connect(d.reject);f.addRow(end)
        if d.exec()==QDialog.Accepted:
            rid=self.lib.create_roll(name.text(),fmt.currentText());self.clear_filters(False);self.reload();self.open_gallery(rid)
        d.deleteLater()

    def busy_library(self):
        if self.job:self.toast.notify("请在当前读写任务完成后再管理原片");return True
        return False

    def selected_rolls(self):
        return [item.data(Qt.UserRole) for item in self.folders.selectedItems()]

    def selection_changed(self):
        ids=self.selected_rolls();self.manage_rolls_btn.setEnabled(bool(ids))
        self.manage_rolls_btn.setText(f"管理 {len(ids)} 卷" if ids else "管理所选")

    def open_roll_actions(self,ids,where):
        if not ids:return
        menu=QMenu(self)
        if len(ids)==1:
            rid=ids[0];r=self.rollmap[rid]
            menu.addAction("打开胶卷",lambda:self.open_gallery(rid))
            menu.addAction("编辑卷档案…",lambda:self.roll_notes(rid))
            menu.addAction("添加本地照片…",lambda:self.add_local_photos(rid))
            menu.addAction("重命名胶卷…",lambda:self.rename_entry("roll",rid))
            if self.by_roll.get(rid):
                menu.addAction("更换封面…",lambda:self.choose_cover(rid))
                if r["cover_pid"]:menu.addAction("恢复自动封面",lambda:self.change_cover(rid,None))
            if r["path"]:menu.addAction("重新定位原目录…",lambda:self.locate_roll(rid))
            menu.addSeparator()
        menu.addAction("刷新所选胶卷",lambda:self.refresh_rolls(ids))
        menu.addAction("从片库移除所选胶卷…",lambda:self.remove_entries("roll",ids))
        menu.exec(where);menu.deleteLater()

    def roll_menu(self,pos):
        item=self.folders.itemAt(pos)
        if not item:return
        if not item.isSelected():
            self.folders.clearSelection();self.folders.setCurrentItem(item);item.setSelected(True)
        self.open_roll_actions(self.selected_rolls(),self.folders.viewport().mapToGlobal(pos))

    def rename_entry(self,table,row_id):
        if self.busy_library():return
        roll=table=="roll";row=(self.rollmap if roll else self.byid)[row_id]
        name,ok=QInputDialog.getText(self,"重命名"+("胶卷" if roll else "照片"),"片库显示名称（不改动磁盘文件名）",text=row["name"])
        if ok and name.strip():
            self.lib.rename(table,row_id,name)
            if roll and self.scope==row_id:self.scope_title=name.strip()
            self.reload()

    def remove_entries(self,table,ids):
        if not ids or self.busy_library():return
        roll=table=="roll";what=f"{len(ids)} 卷胶卷及卷内记录" if roll else f"{len(ids)} 张照片"
        if QMessageBox.question(self,"从片库移除",f"从片库移除{what}？磁盘上的原文件不会被删除。",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        if roll:
            self.lib.remove_rolls(ids);self.stats.overview_view=self.lib.overview_view();self.stats.load_panels(self.stats.panel_select.currentData())
            if self.scope in ids:self.scope=None;self.home()
        else:self.lib.remove_photos(ids)
        self.reload();self.toast.notify("已从片库移除，磁盘原片保留")

    def add_local_photos(self,rid):
        if self.busy_library():return
        paths,_=QFileDialog.getOpenFileNames(self,"添加照片到「"+self.rollmap[rid]["name"]+"」",
            self.rollmap[rid]["path"] or str(self.import_directory or Path.home()),"JPEG 照片 (*.jpg *.jpeg *.JPG *.JPEG)")
        if paths:self.index_jobs([(self.rollmap[rid]["name"],lambda progress:self.lib.add_photos(rid,paths,progress))])

    def refresh_rolls(self,ids):
        if self.busy_library():return
        self.index_jobs([(self.rollmap[i]["name"],lambda progress,rid=i:self.lib.refresh_roll(rid,progress)) for i in ids])

    def locate_photo(self,pid):
        if self.busy_library():return
        p=self.byid[pid];old=Path(p["source_path"])
        path,_=QFileDialog.getOpenFileName(self,"重新定位原片："+old.name,str(old.parent),"JPEG 照片 (*.jpg *.jpeg *.JPG *.JPEG)")
        if path:
            candidate=Path(path).resolve()
            if any(q["id"]!=pid and Path(q["source_path"])==candidate for q in self.by_roll[p["rid"]]):
                if QMessageBox.question(self,"合并同一原片的记录","本卷中已收录所选文件。将保留当前照片的草稿与封面关联，合并重复记录。继续？",
                                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
            def work(progress):self.lib.relink(pid,path);return p["rid"],1,1
            self.index_jobs([(p["name"],work)])

    def locate_roll(self,rid):
        if self.busy_library():return
        r=self.rollmap[rid];folder=QFileDialog.getExistingDirectory(self,"选择移动后的原片目录："+r["name"],str(Path(r["path"]).parent))
        if folder:
            def work(progress):
                n=self.lib.relink_folder(rid,folder);return rid,n,n
            self.index_jobs([(r["name"],work)])
