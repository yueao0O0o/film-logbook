import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop.catalog import Catalog
from desktop.roll_picker import RollFolderPicker
from desktop.window import Window
from film_desktop import application


class RollImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = application()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.scans = base / "胶片扫描"
        self.scans.mkdir()
        self.a, self.empty, self.b = (self.scans / n for n in ("01 春游", "02 空卷", "03 夜景"))
        for folder in (self.a, self.empty, self.b):
            folder.mkdir()
        for folder in (self.a, self.b):
            Image.new("RGB", (48, 36), "blue").save(folder / "底片01.JPG")
        nested = self.empty / "不应递归"
        nested.mkdir()
        Image.new("RGB", (48, 36), "red").save(nested / "nested.jpg")
        self.lib = Catalog(base / "library", os.environ.get("FILMLOG_TEST_EXIF"))
        self.w = Window(self.lib)
        self.w.import_directory = base
        self.w.show()
        self.addCleanup(self.close_window)

    def close_window(self):
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def until(self, condition):
        end = time.monotonic() + 12
        while not condition():
            if time.monotonic() >= end:
                self.fail("Qt operation did not complete")
            QTest.qWait(20)

    def click_folders(self, picker, paths, modifier):
        for i, folder in enumerate(paths):
            index = picker.model.index(folder.as_posix())
            self.assertTrue(index.isValid(), folder)
            def visible():
                picker.tree.scrollTo(index)
                rect = picker.tree.visualRect(index)
                return not rect.isEmpty() and picker.tree.indexAt(rect.center()) == index
            self.until(visible)
            QTest.mouseClick(picker.tree.viewport(), Qt.LeftButton, modifier if i else Qt.NoModifier,
                             pos=picker.tree.visualRect(index).center())

    def pick(self, paths, modifier=Qt.ControlModifier, expected=None, cancel=False):
        # Open the actual modal from the sidebar; return assertion failures to the test thread.
        errors = []
        def interact():
            picker = QApplication.activeModalWidget()
            try:
                self.assertIsInstance(picker, RollFolderPicker)
                self.assertFalse(picker.confirm.isEnabled())
                picker.address.setFocus()
                picker.address.setText(str(self.scans))
                QTest.keyClick(picker.address, Qt.Key_Return)
                parent = picker.model.index(self.scans.as_posix())
                self.until(lambda: [picker.model.fileName(picker.model.index(i,0,parent)) for i in range(picker.model.rowCount(parent))]
                           == [self.a.name,self.empty.name,self.b.name])
                self.click_folders(picker, paths, modifier)
                self.assertEqual(set(picker.folders()), set(expected or paths))
                self.assertTrue(picker.confirm.isEnabled())
                if cancel:
                    # Navigating with Return must not confirm the current selection.
                    picker.address.setFocus()
                    QTest.keyClick(picker.address, Qt.Key_Return)
                    self.assertTrue(picker.isVisible())
                    QTest.keyClick(picker, Qt.Key_Escape)
                else:
                    QTest.mouseClick(picker.confirm, Qt.LeftButton)
            except Exception as exc:
                errors.append(exc)
                if picker:picker.reject()
        QTimer.singleShot(0, interact)
        QTest.mouseClick(self.w.add_btn, Qt.LeftButton)
        if errors:raise errors[0]
        self.until(lambda: self.w.job is None)

    def test_cancel_keeps_library_empty(self):
        self.pick([self.a, self.b], cancel=True)
        self.assertEqual(self.lib.snapshot(), ([], []))

    @unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"), "requires ExifTool")
    def test_ctrl_multiselect_separates_same_name_frames_and_reimport_updates_original_roll(self):
        self.pick([self.a, self.b])
        self.assertIs(self.w.pages.currentWidget(), self.w.overview)
        self.assertEqual(self.w.folders.count(), 2)
        rolls = {Path(r["path"]): r["id"] for r in self.w.rolls}
        self.assertEqual(set(rolls), {self.a, self.b})
        self.assertCountEqual([(p["rid"], p["name"]) for p in self.w.photos],
                              [(rolls[self.a], "底片01.JPG"), (rolls[self.b], "底片01.JPG")])
        orig = next(p["id"] for p in self.w.photos if p["rid"] == rolls[self.a])
        self.lib.stage([orig], ["主题|春游"], 4)
        Image.new("RGB", (48, 36), "green").save(self.a / "02.jpeg")
        self.pick([self.a])
        self.assertIs(self.w.pages.currentWidget(), self.w.gallery)
        self.assertEqual((len(self.w.rolls), self.w.scope, self.w.wall.count()), (2, rolls[self.a], 2))
        self.assertEqual(self.w.byid[orig]["pending_rating"], 4)
        QTest.mouseClick(self.w.refresh_btn, Qt.LeftButton)
        self.until(lambda: self.w.job is None)
        self.assertEqual((self.w.scope, len(self.w.photos)), (rolls[self.a], 3))
        self.assertIn("新增或更新 0 张", self.w.statusBar().currentMessage())

    @unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"), "requires ExifTool")
    def test_shift_range_skips_folder_with_only_nested_photos_and_reports_reason(self):
        self.pick([self.a, self.b], Qt.ShiftModifier, [self.a, self.empty, self.b])
        alerts=[m for m in self.w.findChildren(QMessageBox) if m.isVisible()]
        self.assertEqual(len(alerts),1);self.assertFalse(alerts[0].isModal())
        warnings=[(m.text(),m.informativeText()) for m in alerts];alerts[0].close()
        self.assertEqual({r["name"] for r in self.w.rolls}, {self.a.name, self.b.name})
        self.assertEqual(len(self.w.photos), 2)
        self.assertEqual(len(warnings), 1)
        self.assertIn("1 个文件夹未导入", warnings[0][0])
        self.assertIn(self.empty.name, warnings[0][1])
        self.assertIn("JPG/JPEG", warnings[0][1])

    def test_slow_decode_and_index_allow_navigation_and_writes_without_stealing_the_page(self):
        from desktop import catalog,window
        main=threading.get_ident();started=threading.Event();release=threading.Event()
        preview=catalog.preview_bytes;snapshot=self.lib.snapshot;index=window.tag_index;threads=[]
        meta=lambda folder:[{"SourceFile":str(p)} for p in folder.glob("*.JPG")]
        def slow_preview(path):
            started.set()
            if not release.wait(5):raise RuntimeError("Timed out waiting for foreground interaction")
            return preview(path)
        def record(fn):
            def wrapped(*args):threads.append(threading.get_ident());return fn(*args)
            return wrapped
        with patch.object(self.lib,"read",meta):
            self.lib.scan(self.a);self.w.reload();old=self.w.photos[0]["id"]
            with patch.object(catalog,"preview_bytes",slow_preview),patch.object(self.lib,"snapshot",record(snapshot)),patch.object(window,"tag_index",record(index)):
                self.w.scan_folders([self.b])
                try:
                    self.until(started.is_set);self.assertTrue(self.w.centralWidget().isEnabled());self.assertFalse(self.w.add_btn.isEnabled())
                    ticks=[];QTimer.singleShot(0,lambda:ticks.append(True))
                    self.w.open_gallery(self.w.rolls[0]["id"]);self.assertEqual(self.w.wall.count(),1)
                    self.w.show_stats();start=time.monotonic()
                    self.w.stats.quantity.measure.buttons["rolls"].click()
                    self.lib.stage([old],["地点|途中"],4)
                    self.assertLess(time.monotonic()-start,2);self.until(lambda:bool(ticks))
                    self.assertIsNotNone(self.w.job)
                finally:release.set();self.until(lambda:self.w.job is None)
        self.assertTrue(threads and main not in threads)
        self.assertIs(self.w.pages.currentWidget(),self.w.stats);self.assertTrue(self.w.add_btn.isEnabled())
        self.assertEqual((len(self.w.photos),self.w.byid[old]["pending_rating"]),(2,4))
        self.assertEqual(self.lib.overview_view()["detail_metric"],"rolls")

    def test_edit_during_final_snapshot_is_not_overwritten(self):
        main=threading.get_ident();taken=threading.Event();resume=threading.Event();calls=[]
        original=self.lib.snapshot
        def overlap():
            value=original()
            if threading.get_ident()!=main:
                calls.append(True)
                if len(calls)==1:taken.set();resume.wait(5)
            return value
        with patch.object(self.lib,"read",lambda folder:[{"SourceFile":str(p)} for p in folder.glob("*.JPG")]):
            self.lib.scan(self.a);self.w.reload();pid=self.w.photos[0]["id"]
            with patch.object(self.lib,"snapshot",overlap):
                self.w.scan_folders([self.b])
                try:
                    self.until(taken.is_set);self.lib.stage([pid],["地点|京都"],5);self.w.reload()
                finally:resume.set();self.until(lambda:self.w.job is None)
        self.assertEqual(len(calls),2);self.assertEqual(len(self.w.rolls),2);self.assertEqual(self.w.byid[pid]["pending_rating"],5)
        self.assertEqual(self.w.all_tags["地点"]["京都"],{pid})

    @unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"),"requires ExifTool")
    def test_imported_aliases_keep_rolls_separate_but_group_in_filters_and_statistics(self):
        from desktop.stocks import BW,SLIDE
        names=("202601 A 富士400 诺日士","202602 B 富士C400 索尼翻拍","202603 C 富士花卉400 诺日士",
               "202404 夜景 320T除碳卷 哈苏","202405 夜景 5203除碳 哈苏","202409 山间 柯达5294 尼康翻拍",
               "202610 车展 柯达5222 尼康翻拍")
        for name in names:
            roll=self.scans/name;roll.mkdir();shutil.copyfile(self.a/"底片01.JPG",roll/"01.jpg");self.lib.scan(roll)
        self.w.reload();w=self.w;self.assertEqual(w.folders.count(),7)
        rolls={r["name"]:r for r in w.rolls}
        self.assertEqual(rolls[names[5]]["film_kind"],SLIDE);self.assertEqual(rolls[names[6]]["film_kind"],BW)
        w.show_stats();actual={r["key"]:r["m"]["rolls"] for r in w.stats.quantity.rows}
        self.assertEqual((actual["Fujifilm C400"],actual["Fujifilm Superia Premium 400"],actual["Kodak VISION3 50D / 5203 · 除碳"]),(2,1,2))
        model=w.filters["型号"];model.setCurrentIndex(model.findData("Fujifilm C400"))
        self.assertEqual({p["rid"] for p in w.stats.visible_photos},{rolls[names[0]]["id"],rolls[names[1]]["id"]})
        # Existing manual choices remain authoritative when reopening with new recognition rules.
        rid=rolls[names[0]]["id"];self.lib.roll_notes(rid,"","","","","HP5")
        reopened=Catalog(self.lib.root).snapshot()[0];self.assertEqual(next(r["film_model"] for r in reopened if r["id"]==rid),"Ilford HP5 Plus")


if __name__ == "__main__":
    unittest.main()
