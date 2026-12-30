import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtCore import QAbstractAnimation, QItemSelectionModel, QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QAbstractItemView, QApplication, QDialogButtonBox, QLabel, QListView, QMessageBox

from desktop import appearance
from desktop.catalog import Catalog, detail_values
from desktop.panels import fresh
from desktop.timeline import month_num
from desktop.studio import Choice, META
from desktop.shortcuts import HINT_PREF,ShortcutGuide
from desktop.window import Window
from film_desktop import application


def press(button):QTest.mouseClick(button,Qt.LeftButton)


def double(view,point):
    QTest.mouseClick(view.viewport(),Qt.LeftButton,pos=point)
    QTest.mouseDClick(view.viewport(),Qt.LeftButton,pos=point)


class StudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=application()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        prefs=patch.object(appearance,"preferences",lambda:QSettings(str(root/"test.ini"),QSettings.IniFormat))
        prefs.start();self.addCleanup(prefs.stop)
        self.lib=Catalog(root/"catalog")
        with self.lib.db() as db:
            for rid,(name,month) in enumerate((("A","2024-07"),("B","2025-01"),("C","")),1):
                db.execute("INSERT INTO roll(id,path,name,month) VALUES (?,?,?,?)",(rid,str(root/name),name,month))
                for i in range(26):
                    tags=["主题|主题 %02d"%i] if i else []
                    db.execute("INSERT INTO photo(rid,name,rating,hier,flat) VALUES (?,?,?,?,?)",
                               (rid,f"{i:02d}.jpg",[0,3,4,5][(i+rid)%4],json.dumps(tags),"[]"))
        self.before=self.app.property("reduceMotion");self.app.setProperty("reduceMotion",True)
        self.w=Window(self.lib);self.w.resize(932,680);self.w.show();self.w.activateWindow();QTest.qWait(25)

    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents()
        self.app.setProperty("reduceMotion",self.before);self.tmp.cleanup()

    def mixed_archive(self):
        with self.lib.db() as c:
            c.execute("UPDATE photo SET listed=0")
            c.execute("UPDATE roll SET name='A 5219除碳' WHERE id=1")
            c.execute("UPDATE roll SET device='哈苏',method='相机翻拍' WHERE id=2")
            for pid,score,tags in ((1,5,["主题|街景","地点|香港","相机|F2"]),(2,0,["地点|香港"]),
                    (3,0,["主题|夜景","相机|FM2"]),(27,4,["地点|上海","相机|F3"]),
                    (28,3,["胶卷|实验青","主题|建筑","地点|广州","相机|F4"])):
                c.execute("UPDATE photo SET listed=1,rating=?,hier=? WHERE id=?",(score,json.dumps(tags),pid))
        self.w.reload();press(self.w.missing_btn)

    def test_rating_keys_preserve_active_selection_and_use_existing_drafts(self):
        w=self.w;wall=w.wall
        self.lib.stage([1],["主题|保留的草稿"]);w.reload();w.folders.setCurrentRow(0)
        QTest.keyClick(w.folders,Qt.Key_Return);self.assertTrue(wall.hasFocus())
        w.choose_photo_view(1);wall.setCurrentIndex(wall.index(0))
        wall.selectionModel().select(wall.index(1),QItemSelectionModel.Select)
        with patch.object(self.lib,"snapshot",side_effect=AssertionError("rating should only update the affected records")):
            QTest.keyClick(wall,Qt.Key_5);self.assertEqual([w.byid[i]["pending_rating"] for i in (1,2)],[5,5])
            QTest.keyClick(wall,Qt.Key_E);v=w.loupe;self.assertTrue(v.isVisible());self.assertEqual(v.seq[v.index],1)
            QTest.keyClick(v,Qt.Key_Right);QTest.keyClick(v,Qt.Key_0);QTest.keyClick(v,Qt.Key_3,Qt.ControlModifier)
            self.assertEqual([w.byid[i]["pending_rating"] for i in (1,2)],[5,0]);self.assertIn("评分",w.byid[2]["missing"])
            QTest.keyClick(v,Qt.Key_4);self.assertNotIn("评分",w.byid[2]["missing"])
            QTest.keyClick(v,Qt.Key_G);self.assertTrue(w.grid_on and wall.hasFocus());self.assertFalse(v.isVisible())
        self.assertEqual(set(w.ids()),{1,2});self.assertEqual(wall.currentIndex().data(Qt.UserRole),2)
        saved=self.lib.snapshot()[1];self.assertEqual((saved[0]["rating"],saved[0]["pending_rating"],saved[0]["pending"]),(3,5,["主题|保留的草稿"]))
        self.assertEqual((saved[1]["rating"],saved[1]["pending_rating"]),(4,-1))
        self.assertEqual(w.counts,{"dirty":1,"missing":sum(bool(p["missing"]) for p in saved)})

    def test_filter_membership_and_text_focus_during_keyboard_culling(self):
        w=self.w;w.open_gallery(1);w.stars.setCurrentIndex(w.stars.findData(3))
        w.wall.setCurrentIndex(w.wall.index(0));QTest.keyClick(w.wall,Qt.Key_Return);v=w.loupe
        v.start_edit();line=w.sheet.inputs["主题"].lineEdit()
        QTest.keyClicks(line,"eg50iz");self.assertEqual(line.text(),"eg50iz")
        self.assertTrue(v.isVisible() and w.sheet.isVisible());self.assertEqual(w.byid[1]["pending_rating"],-1)
        w.sheet.leave(immediate=True);QTest.keyClick(v,Qt.Key_I);self.assertTrue(v.info_open)
        QTest.keyClick(v,Qt.Key_5);self.assertNotIn(1,[p["id"] for p in w.wall.source.frames])
        self.assertEqual(v.seq[v.index],1);QTest.keyClick(v,Qt.Key_Right);new=v.seq[v.index]
        QTest.keyClick(v,Qt.Key_G);self.assertEqual((w.scope,w.stars.currentData(),w.ids()),(1,3,[new]))
        w.show_stats();QTest.keyClick(w.stats,Qt.Key_E);self.assertFalse(v.isVisible())

    def test_settings_guide_toggles_only_hints_and_remembers_preference(self):
        w=self.w;w.open_gallery(1);w.wall.setCurrentIndex(w.wall.index(0));QTest.keyClick(w.wall,Qt.Key_E)
        v=w.loupe;self.assertTrue(v.zoom_hint.isVisible());seen=[]
        def switch():
            d=QApplication.activeModalWidget()
            if isinstance(d,ShortcutGuide):
                seen.append(d.hints.isChecked());d.hints.click();d.accept()
        QTimer.singleShot(0,switch);QTest.keyClick(v,Qt.Key_Slash,Qt.ControlModifier);self.app.processEvents()
        self.assertEqual(seen,[True]);self.assertFalse(v.zoom_hint.isVisible());self.assertNotIn("←",v.prev.toolTip())
        self.assertFalse(appearance.preferences().value(HINT_PREF,True,type=bool))
        QTest.keyClick(v,Qt.Key_5);self.assertEqual(w.byid[1]["pending_rating"],5)
        QTest.keyClick(v,Qt.Key_G);self.assertNotIn("E ",w.pickhint.text())
        QTimer.singleShot(0,switch);w.guide_action.trigger();self.assertEqual(seen,[True,False])

    def test_missing_queue_deduplicates_and_batch_fills_only_each_frames_gaps(self):
        self.mixed_archive();w=self.w;s=w.sheet
        ids=lambda:[w.wall.index(i).data(Qt.UserRole) for i in range(w.wall.count())]
        groups={None:[2,3,27],"主题":[2,27],"胶片类型":[27],"拍摄相机":[2],"地点":[3],"评分":[2,3]}
        for field,expected in groups.items():
            b=w.missing_buttons[field];press(b);self.assertEqual(ids(),expected)
            self.assertTrue(b.text().endswith(str(len(expected))))
        press(w.missing_buttons[None]);self.assertIn("主题、拍摄相机、评分",w.wall.index(0).data(Qt.ToolTipRole))
        w.wall.selectAll();press(w.edit_btn);self.assertTrue(s.only_missing.isChecked());self.assertFalse(s.roll_btn.isVisible())
        for field,value in (("主题","街头"),("胶片类型","5219"),("拍摄相机","F2"),("地点","广州")):
            s.inputs[field].setEditText(value)
        s.stars.setCurrentIndex(s.stars.findData(3));press(s.save)
        self.assertEqual(w.counts,{"missing":0,"dirty":3});self.assertTrue(w.gallery_empty.isVisible())
        self.assertEqual((w.byid[2]["pending"],w.byid[2]["pending_rating"]),(["主题|街头","相机|F2"],3))
        self.assertEqual((w.byid[3]["pending"],w.byid[3]["pending_rating"]),(["地点|广州"],3))
        self.assertEqual((w.byid[27]["pending"],w.byid[27]["pending_rating"]),(["主题|街头","胶卷|5219"],-1))
        self.assertEqual([w.byid[i]["rating"] for i in (2,3,27)],[0,0,4])
        press(w.dirty_btn);w.clear_filters();self.assertEqual(ids(),[2,3,27]);w.wall.selectAll()
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):press(w.discard_btn)
        self.assertEqual(w.counts,{"missing":3,"dirty":0});press(w.missing_btn);self.assertEqual(ids(),[2,3,27])

    def test_fill_shared_roll_from_queue_keeps_unsaved_photo_fields_and_other_roll_unchanged(self):
        self.mixed_archive();w=self.w;s=w.sheet;press(w.missing_buttons["胶片类型"])
        w.wall.selectAll();press(w.edit_btn);self.assertTrue(s.inputs["胶片类型"].hasFocus())
        s.inputs["主题"].setEditText("室内")
        def fill_dialog():
            d=QApplication.activeModalWidget()
            fields={v.accessibleName():v for v in d.findChildren(Choice)}
            try:
                fields["整卷胶卷型号"].setEditText("XQ-88 除碳");fields["整卷拍摄相机"].setEditText("Leica M6")
            finally:press(d.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok))
        QTimer.singleShot(0,fill_dialog);press(s.roll_btn)
        self.assertTrue(s.isVisible());self.assertEqual(s.inputs["主题"].currentText(),"室内")
        self.assertEqual(w.rollmap[2]["film_model"],"XQ-88 · 除碳");self.assertEqual(w.rollmap[1]["shooting_camera"],"")
        self.assertEqual(detail_values(w.byid[27],w.rollmap[2],"拍摄相机"),["F3"])
        self.assertEqual((w.byid[27]["missing"],w.counts["dirty"],w.wall.count()),(("主题",),0,0))
        press(s.save);self.assertEqual((w.byid[27]["missing"],w.byid[27]["pending"]),((),["主题|室内"]))
        press(w.missing_buttons["拍摄相机"]);self.assertEqual(w.wall.count(),1)
        self.assertEqual(w.wall.index(0).data(Qt.UserRole),2)

    def test_loupe_can_finish_a_field_and_return_to_the_remaining_queue(self):
        self.mixed_archive();w=self.w;press(w.missing_buttons["地点"])
        w.detail(3);w.loupe.start_edit();self.assertTrue(w.sheet.inputs["地点"].hasFocus())
        w.sheet.inputs["地点"].setEditText("厦门");press(w.sheet.save)
        self.assertEqual((w.wall.count(),w.byid[3]["missing"]),(0,("评分",)))
        self.assertTrue(w.loupe.isVisible());self.assertIn("待补：评分",w.loupe.details.text())
        self.assertTrue(w.loupe.anchor(3,True).isEmpty());QTest.keyClick(w.loupe,Qt.Key_Escape)
        self.assertFalse(w.loupe.isVisible());self.assertTrue(w.gallery_empty.isVisible())
        press(w.missing_buttons["评分"]);self.assertEqual(w.wall.count(),2)
        self.assertIn("待写入",w.wall.index(1).data(Qt.ToolTipRole));self.assertIn("待补：评分",w.wall.index(1).data(Qt.ToolTipRole))

    def test_home_covers_stay_stable_when_scrollbar_appears(self):
        with self.lib.db() as db:
            for rid in range(4,7):
                db.execute("INSERT INTO roll(id,path,name) VALUES(?,?,?)",(rid,str(rid),f"新卷 {rid}"))
                db.execute("INSERT INTO photo(rid,name,hier,flat) VALUES(?,'01.jpg','[]','[]')",(rid,))
        w=self.w;w.reload();bar=w.folders.verticalScrollBar()
        w.resize(1240,900);QTest.qWait(80)
        self.assertEqual(w.folders.count(),6);self.assertEqual(bar.maximum(),0)
        size=w.folders.gridSize()
        w.resize(1240,600);QTest.qWait(80)
        self.assertGreater(bar.maximum(),0)
        self.assertEqual(w.folders.gridSize(),size)
        w.resize(1240,810);QTest.qWait(100)
        changes=QSignalSpy(bar.rangeChanged);QTest.qWait(160)
        self.assertEqual(changes.count(),0)

    def test_cover_dates_use_roll_then_folder_and_five_star_filter_survives(self):
        w=self.w
        with self.lib.db() as c:
            c.execute("UPDATE photo SET rating=0");c.execute("UPDATE photo SET rating=5 WHERE id IN(1,2)")
            c.execute("UPDATE roll SET name='202312-202401 测试',month='' WHERE id=1")
        for pid,size in ((1,(100,150)),(2,(150,100))):
            Image.new("RGB",size,"blue").save(self.lib.thumb(pid))
        w.change_cover(1,2);covers=lambda:{w.folders.item(i).data(Qt.UserRole):w.folders.item(i).data(META) for i in range(w.folders.count())}
        self.assertNotIn("五星选片",[q.text() for q in w.overview.findChildren(QLabel)])
        self.assertEqual((covers()[1]["pid"],covers()[1]["date"],covers()[3]["date"]),(2,"135  /  2023-12 – 2024-01 · 目录","135  /  月份待补"))
        self.lib.roll_notes(1,"2023-11","","","");w.reload();self.assertEqual(covers()[1]["date"],"135  /  2023-11")
        press(w.cover_modes[False]);w.stars.setCurrentIndex(w.stars.findData(5));self.assertEqual(w.folders.count(),1)
        self.assertEqual(covers()[1]["pid"],2);self.assertIn("2 张",covers()[1]["caption"])
        double(w.folders,w.folders.visualItemRect(w.folders.item(0)).center())
        self.assertEqual((w.scope,w.wall.count()),(1,2));press(w.back_btn);self.assertEqual(w.folders.viewMode(),QListView.ListMode)
        self.assertEqual(w.stars.currentData(),5);w.change_cover(1,None);self.assertEqual(covers()[1]["pid"],1)

    def test_cover_wheel_zooms_grid_and_list_but_plain_wheel_scrolls(self):
        w=self.w;v=w.folders;bar=v.verticalScrollBar()
        with self.lib.db() as db:
            for rid in range(4,25):
                db.execute("INSERT INTO roll(id,path,name) VALUES(?,?,?)",(rid,str(rid),f"卷 {rid}"))
                db.execute("INSERT INTO photo(rid,name,hier,flat) VALUES(?,'01.jpg','[]','[]')",(rid,))
        w.reload();self.app.processEvents()
        def wheel(delta,modifier=Qt.NoModifier,pixels=0):
            pos=v.viewport().mapTo(w,QPoint(90,45))
            QTest.wheelEvent(w.windowHandle(),pos,QPoint(0,delta),QPoint(0,pixels),modifier);self.app.processEvents()
        start=v.tile;wheel(-120);self.assertGreater(bar.value(),0);self.assertEqual(v.tile,start)
        wheel(120,Qt.ControlModifier);self.assertGreater(v.tile.width(),start.width());self.assertEqual(v.cover_size,w.cover_zoom.value())
        v.setCurrentRow(4);selected=v.currentItem().data(Qt.UserRole);press(w.cover_modes[False])
        self.assertEqual(v.currentItem().data(Qt.UserRole),selected);self.assertEqual(v.viewMode(),QListView.ListMode)
        rect0,rect1=(v.visualItemRect(v.item(i)) for i in (0,1))
        self.assertEqual(rect0.left(),rect1.left());self.assertGreaterEqual(rect1.top(),rect0.bottom())
        height=v.tile.height();wheel(0,Qt.ControlModifier,24);self.assertGreater(v.tile.height(),height)
        remembered=v.cover_size;w.show_stats();w.home();self.assertEqual(v.cover_size,remembered)
        second=Window(self.lib)
        try:self.assertEqual((second.folders.grid_on,second.folders.cover_size),(False,remembered))
        finally:second.close();second.deleteLater()
        w.cover_zoom.setValue(v.MIN_SIZE);wheel(-120,Qt.ControlModifier);self.assertEqual(v.cover_size,v.MIN_SIZE)
        w.cover_zoom.setValue(v.MAX_SIZE);wheel(120,Qt.ControlModifier);self.assertEqual(v.cover_size,v.MAX_SIZE)

    def test_custom_line_opens_only_rated_frames_and_keeps_unknown_month_in_detail(self):
        w=self.w;s=w.stats;pid=self.lib.save_panel(None,"每月均分",dict(fresh(),chart="line",dimension="month",metric="average"))
        s.load_panels(pid);w.show_stats();QTest.qWait(80)
        plot=s.custom.chart;plot.grab();self.assertEqual(len(plot.shapes),2)
        self.assertEqual([r["key"] for r in s.custom.rows],["2024-07","2025-01",""])
        path,i=plot.shapes[0];QTest.mouseClick(plot,Qt.LeftButton,pos=path.boundingRect().center().toPoint())
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertGreater(w.wall.count(),0);self.assertLess(w.wall.count(),26)
        self.assertTrue(all(w.byid[pid]["rid"]==1 and w.byid[pid]["rating"]>0 for pid in w.drill_ids))
        press(w.back_btn);self.assertIs(w.pages.currentWidget(),s);self.assertEqual(s.panel_select.currentData(),pid)

    def test_brush_then_drill_returns_to_same_group_table_and_chart(self):
        w=self.w;s=w.stats;press(w.stats_btn);q=s.quantity;q.dimension.setCurrentIndex(q.dimension.findData("roll"))
        self.assertTrue(q.table.isVisible());press(q.switch.buttons["line"]);QTest.qWait(10)
        self.assertEqual(q.table.source.rowCount(),3)
        self.assertEqual([("月份未知" in point[1]) for point in s.plot.points],[False,False,True])
        x=round(s.plot.project(month_num("2024-07")));y=s.plot.height()-32
        QTest.mousePress(s.plot,Qt.LeftButton,pos=QPoint(x-12,y));QTest.mouseMove(s.plot,QPoint(x+12,y))
        QTest.mouseRelease(s.plot,Qt.LeftButton,pos=QPoint(x+12,y))
        self.assertEqual(s.span,(month_num("2024-07"),)*2);self.assertEqual(q.table.source.rowCount(),1)
        self.assertIn("26 张照片 · 1 卷",q.summary.text());self.assertEqual(q.table.source.index(0,3).data(),"2024-07")
        q.dimension.setCurrentIndex(q.dimension.findData("theme"));t=q.table;cell=t.source.index(19,0)
        s.overview_scroll.ensureWidgetVisible(t,10,10);t.scrollTo(cell,QAbstractItemView.PositionAtTop);QTest.qWait(8)
        double(t,t.visualRect(cell).center());self.app.processEvents()
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertEqual(w.wall.count(),1)
        old=t.verticalScrollBar().value();press(w.back_btn)
        self.assertIs(w.pages.currentWidget(),s);self.assertTrue(q.switch.buttons["line"].isChecked());self.assertTrue(t.isVisible())
        self.assertEqual(t.verticalScrollBar().value(),old);self.assertEqual(t.currentIndex().row(),19);self.assertEqual(s.span,(month_num("2024-07"),)*2)
        press(s.scope_bar.reset);q.dimension.setCurrentIndex(q.dimension.findData("roll"));self.assertEqual(q.table.source.rowCount(),3)

    def test_gallery_selection_drafts_and_loupe_survive_layout_changes(self):
        w=self.w;wall=w.wall
        double(w.folders,w.folders.visualItemRect(w.folders.item(0)).center())
        self.assertEqual(wall.count(),26);one=wall.index(0);two=wall.index(1)
        QTest.mouseClick(wall.viewport(),Qt.LeftButton,pos=wall.visualRect(one).center())
        QTest.mouseClick(wall.viewport(),Qt.LeftButton,Qt.ControlModifier,pos=wall.visualRect(two).center())
        targets=set(w.ids());self.assertEqual(len(targets),2)
        w.zoom.setValue(237);press(w.mode_buttons[1]);press(w.mode_buttons[0]);self.assertEqual(set(w.ids()),targets)
        press(w.edit_btn);w.sheet.inputs["主题"].setEditText("夜景");press(w.sheet.dismiss)
        self.assertFalse(w.sheet.isVisible());self.assertFalse(any(p["pending"] for p in self.lib.snapshot()[1]))
        press(w.edit_btn);w.sheet.inputs["主题"].setEditText("夜景");press(w.sheet.save)
        self.assertEqual({p["id"] for p in self.lib.snapshot()[1] if p["pending"]==["主题|夜景"]},targets)
        self.assertEqual(wall.index(0).data(META)["status"],"待写入");self.assertEqual(set(w.ids()),targets)
        w.toast.hide()
        double(wall,wall.visualRect(wall.index(0)).center());self.assertTrue(w.loupe.isVisible())
        QTest.keyClick(w.loupe,Qt.Key_Right);second=wall.index(1).data(Qt.UserRole)
        self.assertEqual(w.loupe.seq[w.loupe.index],second)
        w.loupe.start_edit();self.assertTrue(w.loupe.isVisible() and w.sheet.isVisible())
        w.sheet.stars.setCurrentIndex(w.sheet.stars.findData(5));press(w.sheet.save)
        self.assertFalse(w.sheet.isVisible());self.assertTrue(w.loupe.isVisible())
        self.assertIn("待写入",w.loupe.stars.text());self.assertEqual(w.loupe.byid[second]["pending_rating"],5)
        QTest.keyClick(QApplication.focusWidget(),Qt.Key_Escape)
        self.assertFalse(w.loupe.isVisible());self.assertEqual(wall.currentIndex().data(Qt.UserRole),second)

    def test_chart_redraw_stays_on_page_and_drill_respects_reduced_motion(self):
        w=self.w;press(w.stats_btn);s=w.stats
        s.plot.grab();QTest.mouseClick(s.plot,Qt.LeftButton,pos=s.plot.points[0][0].toPoint())
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertFalse(w.pages.veil.isVisible())
        w.go_back();self.app.setProperty("reduceMotion",False);press(s.quantity.switch.buttons["pie"])
        self.assertFalse(w.pages.veil.isVisible());s.plot.grab()
        QTest.mouseClick(s.plot,Qt.LeftButton,pos=s.plot.points[0][0].toPoint())
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertTrue(w.pages.veil.isVisible())
        self.assertEqual(w.pages.veil.anim.a.state(),QAbstractAnimation.Running)


if __name__=="__main__":unittest.main()
