import json
import os
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtCore import QPoint,QTimer,Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QDialog,QFileDialog,QLineEdit,QMessageBox
from desktop.catalog import Catalog,effective_tags,labels
from desktop.chart_scale import axis_range,month_num
from desktop.preview_profile import preview_root
from desktop.studio import Choice,META
from desktop.window import Window
from film_desktop import application


class MigrationTests(unittest.TestCase):
    def test_preview_migrates_v2_copy_and_keeps_ids_drafts_and_offline_frames(self):
        with tempfile.TemporaryDirectory() as td:
            live=Path(td)/"FilmLogbook";previews=live/"previews";previews.mkdir(parents=True);(previews/"8.jpg").write_bytes(b"old preview")
            db=live/"catalog.sqlite3"
            with closing(sqlite3.connect(db)) as c,c:
                c.executescript("""CREATE TABLE roll(id INTEGER PRIMARY KEY,path TEXT UNIQUE,name TEXT,month TEXT DEFAULT '',process TEXT DEFAULT '',
                  method TEXT DEFAULT '',device TEXT DEFAULT '',shooting_camera TEXT NOT NULL DEFAULT '');
                  CREATE TABLE photo(id INTEGER PRIMARY KEY,rid INTEGER NOT NULL,name TEXT NOT NULL,size INTEGER,stamp INTEGER,
                  rating INTEGER DEFAULT 0,shot TEXT,hier TEXT,flat TEXT,pending TEXT DEFAULT '[]',pending_rating INTEGER DEFAULT -1,
                  listed INTEGER DEFAULT 1, UNIQUE(rid,name));
                  CREATE TABLE roll_display(rid INTEGER PRIMARY KEY,cover_pid INTEGER,model_override TEXT DEFAULT '',kind_override TEXT DEFAULT '');
                  PRAGMA user_version=2;""")
                c.execute("INSERT INTO roll(id,path,name) VALUES(3,?,'旧卷')",(str(Path(td)/"not here"),))
                c.execute("INSERT INTO photo(id,rid,name,hier,flat,pending,listed) VALUES(8,3,'01.jpg','[]','[]',?,0)",(json.dumps(["主题|街头"]),))
                c.execute("INSERT INTO roll_display(rid,cover_pid) VALUES(3,8)")
            untouched=db.read_bytes();dest=preview_root(live);lib=Catalog(dest)
            rolls,photos=lib.snapshot();self.assertEqual((rolls[0]["id"],rolls[0]["cover_pid"],rolls[0]["film_format"]),(3,8,"135"))
            self.assertEqual((photos[0]["id"],photos[0]["offline"],photos[0]["pending"]),(8,True,["主题|街头"]))
            lib.rename("roll",3,"副本");self.assertEqual(preview_root(live),dest);self.assertEqual(db.read_bytes(),untouched)
            with lib.db() as c:self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            new=dest/"new";new.write_bytes(b"new preview");os.replace(new,lib.thumb(8))
            self.assertEqual((previews/"8.jpg").read_bytes(),b"old preview")


@unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"),"requires ExifTool")
class ManagementDataTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.base=Path(temp.name).resolve()
        self.lib=Catalog(self.base/"cat",os.environ.get("FILMLOG_TEST_EXIF"))

    def jpg(self,rel,color="blue"):
        p=self.base/rel;p.parent.mkdir(exist_ok=True,parents=True);Image.new("RGB",(80,54),color).save(p);return p

    def test_virtual_roll_same_basename_local_labels_and_explicit_removal(self):
        lib=self.lib;a=self.jpg("one/01.jpg");b=self.jpg("two/01.jpg","red");original=[p.read_bytes() for p in (a,b)]
        rid=lib.create_roll("自选照片","120");self.assertEqual(lib.snapshot()[0][0]["film_format"],"120")
        self.assertEqual(lib.add_photos(rid,[a,b,a]),(rid,2,2))
        photos=lib.snapshot()[1];self.assertEqual(len(photos),2);pid=next(p["id"] for p in photos if p["source_path"]==str(a))
        lib.rename("roll",rid,"改名");lib.rename("photo",pid,"封面");lib.set_cover(rid,pid)
        lib.remove_photos([pid]);lib.refresh_roll(rid);self.assertEqual(len(lib.snapshot()[1]),1)
        lib.add_photos(rid,[a]);p=next(p for p in lib.snapshot()[1] if p["id"]==pid)
        self.assertEqual((p["name"],Path(p["source_path"])),("封面",a))
        imported=lib.scan(b.parent)[0];lib.remove_photos([next(p["id"] for p in lib.snapshot()[1] if p["rid"]==imported)])
        lib.scan(b.parent);self.assertFalse(any(p["rid"]==imported for p in lib.snapshot()[1]))
        lib.remove_rolls([rid,imported]);self.assertEqual(lib.snapshot(),([],[]));self.assertEqual([p.read_bytes() for p in (a,b)],original)
        self.assertNotIn(lib.scan(a.parent)[0],(rid,imported))

    def test_missing_and_rediscovered_file_merges_with_old_draft_and_only_writes_on_save(self):
        lib=self.lib;path=self.jpg("roll/a.jpg")
        lib.exif_run(["-overwrite_original","-IPTC:CodedCharacterSet=UTF8","-XMP-lr:HierarchicalSubject=主题|旧主题",
                      "-XMP-lr:HierarchicalSubject+=地点|旧主题","-XMP-lr:HierarchicalSubject+=主题|删掉",
                      "-XMP-lr:HierarchicalSubject+=胶片规格|120","-XMP-dc:Subject=旧主题","-XMP-dc:Subject+=删掉",
                      "-IPTC:Keywords=旧主题","-IPTC:Keywords+=独立词","-XMP-dc:Rights=版权不变",str(path)])
        original=path.read_bytes();rid=lib.scan(path.parent)[0];rs,ps=lib.snapshot();pid=ps[0]["id"]
        self.assertEqual(rs[0]["film_format"],"120");lib.set_cover(rid,pid)
        lib.stage_many({pid:(["主题|夜景","主题|人像"],5,["主题|旧主题","主题|删掉"])})
        self.assertEqual(labels(lib.snapshot()[1][0],"主题",True),["人像","夜景"]);self.assertEqual(path.read_bytes(),original)
        new=path.with_name("renamed.jpg");path.rename(new);lib.refresh_roll(rid);rs,ps=lib.snapshot()
        self.assertEqual(len(ps),2);self.assertTrue(next(p for p in ps if p["id"]==pid)["offline"])
        with self.assertRaisesRegex(ValueError,"丢失"):lib.write_one(pid)
        self.assertTrue(lib.thumb(pid).is_file());lib.relink(pid,new);rs,ps=lib.snapshot()
        self.assertEqual((len(ps),ps[0]["id"],rs[0]["cover_pid"],ps[0]["offline"]),(1,pid,pid,False))
        self.assertEqual(new.read_bytes(),original);self.assertEqual(ps[0]["pending_rating"],5)
        lib.write_one(pid);m=lib.read(new)[0]
        self.assertEqual(set(m["XMP-lr:HierarchicalSubject"]),{"主题|夜景","主题|人像","地点|旧主题","胶片规格|120"})
        self.assertEqual(m["XMP-xmp:Rating"],5)
        self.assertEqual(lib.exif_run(["-s3","-XMP-dc:Rights",str(new)]).decode().strip(),"版权不变")
        self.assertNotIn("删掉",m["XMP-dc:Subject"]);self.assertIn("旧主题",m["XMP-dc:Subject"]);self.assertIn("独立词",m["IPTC:Keywords"])
        self.assertFalse(path.exists());self.assertEqual(next((lib.root/"backups").rglob("*.jpg")).read_bytes(),original)

    def test_folder_relink_keeps_external_attachments_exclusions_and_temporarily_absent_files(self):
        lib=self.lib;a=self.jpg("roll/a.jpg");b=self.jpg("roll/b.jpg");c=self.jpg("roll/c.jpg");external=self.jpg("extra/d.jpg")
        rid=lib.scan(a.parent)[0];lib.add_photos(rid,[external]);byname={p["name"]:p for p in lib.snapshot()[1]}
        lib.remove_photos([byname["c.jpg"]["id"]]);lib.stage([byname["b.jpg"]["id"]],rating=4)
        moved=self.base/"elsewhere";a.parent.rename(moved);(moved/b.name).rename(self.base/"hold.jpg")
        wrong=self.jpg("wrong/a.jpg","yellow")
        with self.assertRaisesRegex(ValueError,"同名文件与原片不一致"):lib.relink_folder(rid,wrong.parent)
        rs,ps=lib.snapshot();self.assertEqual(rs[0]["path"],str(a.parent))
        self.assertEqual(next(p["source_path"] for p in ps if p["id"]==byname["a.jpg"]["id"]),str(a))
        self.assertEqual(lib.relink_folder(rid,moved),1);lib.refresh_roll(rid)
        rs,ps=lib.snapshot();self.assertEqual(rs[0]["path"],str(moved));self.assertEqual(len(ps),3)
        offline=next(p for p in ps if p["offline"]);self.assertEqual((offline["id"],offline["source_path"]),(byname[b.name]["id"],str(moved/b.name)))
        (self.base/"hold.jpg").rename(moved/b.name);lib.refresh_roll(rid)
        _,ps=lib.snapshot();self.assertEqual({p["name"] for p in ps},{"a.jpg","b.jpg","d.jpg"})
        self.assertFalse(any(p["offline"] for p in ps));self.assertEqual(next(p["pending_rating"] for p in ps if p["name"]=="b.jpg"),4)
        self.assertTrue((moved/c.name).is_file());self.assertTrue(external.is_file())


class ManagerUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=application()

    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.base=Path(temp.name).resolve()
        self.lib=Catalog(self.base/"catalog",os.environ.get("FILMLOG_TEST_EXIF"));self.w=Window(self.lib)
        self.w.show();self.w.activateWindow();self.app.processEvents()
        self.motion=self.app.property("reduceMotion");self.app.setProperty("reduceMotion",True)

    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.app.setProperty("reduceMotion",self.motion)

    def wait(self,fn):
        end=time.monotonic()+8
        while not fn():
            if time.monotonic()>end:self.fail("UI did not receive the update")
            QTest.qWait(25)

    def test_create_multi_select_rename_and_batch_remove_do_not_touch_disk(self):
        w=self.w;lib=self.lib;self.assertEqual([a.text() for a in w.add_btn.menu().actions()],["从文件夹导入…","新建空白胶卷…"])
        def create():
            d=QApplication.activeModalWidget();d.findChild(QLineEdit).setText("手建卷");d.findChild(Choice).setCurrentText("120");d.accept()
        QTimer.singleShot(0,create);w.add_btn.menu().actions()[1].trigger()
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertTrue(w.add_photo_btn.isVisible());rid=w.scope
        path=self.base/"outside.jpg";Image.new("RGB",(80,60),"red").save(path);original=path.read_bytes()
        with patch.object(QFileDialog,"getOpenFileNames",return_value=([str(path)],"")),patch.object(lib,"read",lambda f:[{"SourceFile":str(f)}]):
            w.add_photo_btn.click();self.wait(lambda:w.job is None)
        self.assertEqual(w.wall.count(),1)
        with patch("desktop.management.QInputDialog.getText",return_value=("新显示名",True)):w.rename_entry("photo",w.photos[0]["id"])
        self.assertTrue(path.is_file());self.assertEqual(w.photos[0]["name"],"新显示名")
        lib.create_roll("空卷");w.reload();w.home();self.app.processEvents();v=w.folders
        for i in range(2):QTest.mouseClick(v.viewport(),Qt.LeftButton,Qt.ControlModifier if i else Qt.NoModifier,pos=v.visualItemRect(v.item(i)).center())
        self.assertIs(w.pages.currentWidget(),w.overview);self.assertEqual(len(w.selected_rolls()),2);self.assertTrue(w.manage_rolls_btn.isEnabled())
        self.assertEqual(w.rollmap[rid]["film_format"],"120")
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):w.remove_entries("roll",w.selected_rolls())
        self.assertEqual(v.count(),0);self.assertEqual(path.read_bytes(),original)

    def test_missing_badge_and_multiselect_themes_with_draft_removal(self):
        w=self.w;lib=self.lib;folder=self.base/"roll";folder.mkdir();path=folder/"a.jpg"
        Image.new("RGB",(72,38)).save(path)
        with patch.object(lib,"read",lambda f:[{"SourceFile":str(path),"XMP-lr:HierarchicalSubject":["主题|旧","地点|保留"]}]):
            rid=lib.scan(folder)[0]
        w.reload();pid=w.photos[0]["id"];preview=lib.thumb(pid).read_bytes();elsewhere=self.base/"moved.jpg";path.rename(elsewhere)
        self.wait(lambda:w.byid[pid]["offline"]);self.assertTrue(w.folders.item(0).data(META)["offline"])
        w.open_gallery(rid);self.assertTrue(w.wall.index(0).data(META)["offline"])
        with patch.object(QFileDialog,"getOpenFileName",return_value=(str(elsewhere),"")),patch.object(lib,"read",lambda f:[{"SourceFile":str(f),"XMP-lr:HierarchicalSubject":["主题|旧","地点|保留"]}]):
            w.locate_photo(pid);self.wait(lambda:w.job is None)
        self.assertFalse(w.byid[pid]["offline"]);self.assertEqual(lib.thumb(pid).read_bytes(),preview)
        data=elsewhere.read_bytes();w.edit([pid]);sheet=w.sheet
        def select():
            d=QApplication.activeModalWidget()
            d.list.item(0).setCheckState(Qt.Unchecked);d.text.setText("街头");QTest.keyClick(d.text,Qt.Key_Return)
            d.text.setText("夜景");d.accept()
        QTimer.singleShot(0,select);sheet.multi.click();sheet.save.click()
        self.assertEqual(set(effective_tags(w.byid[pid])),{"主题|街头","主题|夜景","地点|保留"})
        self.assertEqual(labels(w.byid[pid],"主题"),["旧"]);self.assertEqual(elsewhere.read_bytes(),data)
        lib.stage([pid],["胶卷|自装试片"]);w.reload();w.detail(pid)
        self.assertIn("135",w.loupe.stock_name.text());self.assertIn("自装试片",w.loupe.stock_name.text())

    def test_dense_charts_fit_then_zoom_and_camera_filter_uses_photo_before_roll(self):
        lib=self.lib;w=self.w
        with lib.db() as c:
            for i in range(72):
                rid=i+1;month=f"{2019+i//12}-{i%12+1:02}"
                c.execute("INSERT INTO roll(id,name,path,month,shooting_camera) VALUES(?,?,?,?,?)",(rid,month,f"test/{rid}",month,"Leica M6"))
                for j in range(2):
                    tags=["拍摄机器|尼康","拍摄机器|尼康|F2"] if j==0 else []
                    c.execute("INSERT INTO photo(rid,name,rating,hier,flat) VALUES(?,?,?,?, '[]')",(rid,f"{j}.jpg",4+(i%9==0 and j==1),json.dumps(tags)))
        w.reload();w.resize(880,690);w.show_stats();self.app.processEvents();s=w.stats;t=s.plot;t.grab()
        for step,groups in ((0,72),(1,72),(3,24),(12,6)):
            s.grain.setCurrentIndex(s.grain.findData(step));t.grab()
            self.assertEqual(t.step,step);self.assertLessEqual(t.calendar_edges()[-1],t.width());self.assertLess(t.width(),w.width())
            self.assertEqual(len(t.markers),groups);self.assertEqual(len({r.center().x() for r,_,_ in t.markers}),groups)
            self.assertEqual(sum(r["rolls"] for g in t.periods for r in g.rows),72)
            self.assertEqual(len(t.points),groups)
            self.assertEqual(sum(len(ids) for _,k,_,ids in t.bars if k=="n"),144)
            self.assertEqual(lib.overview_view()["timeline_step"],step)
        for card in (s.quantity,s.scores):
            card.dimension.setCurrentIndex(card.dimension.findData("camera"));self.assertEqual({r["key"] for r in card.rows},{"尼康|F2","Leica M6"})
            card.camera.setCurrentIndex(card.camera.findData("尼康|F2"));self.assertEqual([r["m"]["n"] for r in card.rows],[72])
            self.assertTrue(card.table.isVisible());card.dimension.setCurrentIndex(card.dimension.findData("month"))
            card.plot.grab();self.assertLess(len(card.plot.draw_rows),72)
            self.assertEqual((len(card.rows),card.table.source.rowCount(),card.page_count),(72,30,3))
            self.assertLessEqual(card.plot.width(),card.viewport().width());self.assertEqual(sum(len(r["plot_ids"]) for r in card.plot.draw_rows),144)
        end=month_num("2024-12");s.set_range((end-2,end));t.grab();self.assertEqual((t.lo,t.hi,t.step),(end-2,end,12))
        self.assertEqual(len(t.markers),1);self.assertEqual(t.periods[0].rows[0]["rolls"],3)
        self.assertEqual(len(s.quantity.rows),3);self.assertEqual(len(s.visible_photos),6)
        lo,hi,_=axis_range([4.12,4.38],"average");self.assertTrue(3.5<lo<=4.12<4.38<=hi<5)
        self.assertEqual(axis_range([41,43],"n",True)[0],0)
