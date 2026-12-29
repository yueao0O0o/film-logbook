import os
import shutil
import tempfile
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
                self.until(lambda: picker.model.rowCount(parent) == 3)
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
        warnings = []
        def dismiss(box):
            warnings.append((box.text(), box.informativeText()))
            return QMessageBox.Ok
        with patch.object(QMessageBox, "exec", new=dismiss):
            self.pick([self.a, self.b], Qt.ShiftModifier, [self.a, self.empty, self.b])
        self.assertEqual({r["name"] for r in self.w.rolls}, {self.a.name, self.b.name})
        self.assertEqual(len(self.w.photos), 2)
        self.assertEqual(len(warnings), 1)
        self.assertIn("1 个文件夹未导入", warnings[0][0])
        self.assertIn(self.empty.name, warnings[0][1])
        self.assertIn("JPG/JPEG", warnings[0][1])


if __name__ == "__main__":
    unittest.main()
