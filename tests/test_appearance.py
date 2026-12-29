import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QFontDatabase,QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu

from desktop import appearance
from desktop.catalog import Catalog
from desktop.roll_picker import RollFolderPicker
from desktop.window import Window
from film_desktop import application


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        ini = str(self.root / "preferences.ini")
        prefs = patch.object(appearance, "preferences", lambda: QSettings(ini, QSettings.IniFormat))
        prefs.start()
        self.addCleanup(prefs.stop)
        # An existing installation has a motion preference but no appearance preference.
        appearance.preferences().setValue("reduceMotion", True)
        self.lib = Catalog(self.root / "library")
        with self.lib.db() as c:
            c.execute("INSERT INTO roll(id,path,name,month) VALUES(1,'roll','春游 5219','2025-04')")
            for i in (1, 2):
                c.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,1,?,5,'[]','[]')", (i, f"{i}.jpg"))
                Image.new("RGB", (120, 90), (44, 123, 166)).save(self.lib.thumb(i))
        self.open_window()

    def open_window(self):
        self.app = application()
        self.w = Window(self.lib)
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def items(self):
        return {a.text(): a for a in self.w.settings_btn.menu().actions() if a.isCheckable()}

    def choose(self, text):
        menu = self.w.settings_btn.menu()
        item = self.items()[text]
        opened = []
        def click_item():
            opened.append(menu.isVisible())
            QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(item).center())
            menu.close()
        QTimer.singleShot(0, click_item)
        QTest.mouseClick(self.w.settings_btn, Qt.LeftButton)
        self.app.processEvents()
        self.assertEqual(opened, [True])

    def test_menu_preserves_gallery_filters_and_selection_and_restores_both_preferences(self):
        w = self.w
        self.assertEqual(set(self.items()), {"日间模式", "夜间模式", "减少动态效果"})
        self.assertTrue(self.items()["日间模式"].isChecked() and self.items()["减少动态效果"].isChecked())
        w.open_gallery(1)
        w.stars.setCurrentIndex(w.stars.findData("high"))
        w.wall.setCurrentIndex(w.wall.index(1))
        selected = w.ids()
        self.assertEqual(len(selected), 1)
        w.resize(880, 680)  # The gear remains usable in the narrow, icon-only sidebar.
        self.choose("夜间模式")
        self.assertIs(w.pages.currentWidget(), w.gallery)
        self.assertEqual((w.ids(), w.stars.currentData(), w.scope), (selected, "high", 1))
        self.assertFalse(self.items()["日间模式"].isChecked())
        self.assertTrue(self.items()["夜间模式"].isChecked() and self.items()["减少动态效果"].isChecked())
        self.choose("减少动态效果")
        self.assertFalse(self.app.property("reduceMotion"))
        w.close(); w.deleteLater()
        self.open_window()
        self.assertTrue(self.items()["夜间模式"].isChecked())
        self.assertFalse(self.items()["减少动态效果"].isChecked())
        self.assertEqual(self.app.palette().color(QPalette.Window).name(), appearance.NIGHT.paper)
        self.choose("日间模式")
        self.assertEqual(appearance.preferences().value("appearance"), "light")
        self.assertFalse(appearance.preferences().value("reduceMotion", type=bool))

    def test_rendered_chart_viewer_and_picker_follow_theme_without_recoloring_photo(self):
        w = self.w
        sample = []
        for c in (appearance.DAY, appearance.NIGHT):
            if c is appearance.NIGHT:self.choose("夜间模式")
            w.show_stats()
            plot = w.stats.plot
            image = plot.grab().toImage()
            bar = next(rect for rect,key,*_ in plot.bars if key == "n")
            ratio = image.devicePixelRatio()
            from desktop.timeline import stock_color
            self.assertEqual(image.pixelColor(round(bar.center().x()*ratio), round((bar.bottom()-5)*ratio)).name(), stock_color(w.rolls[0]["film_model"]))
            glyph = w.stats.layers["n"].icon().pixmap(15, 15).toImage()
            self.assertTrue(glyph.hasAlphaChannel())
            self.assertEqual(glyph.pixelColor(0, 0).alpha(), 0)
            self.assertIn(c.frames, {glyph.pixelColor(x,y).name() for x in range(glyph.width()) for y in range(glyph.height())
                                     if glyph.pixelColor(x,y).alpha() == 255})
            w.open_gallery(1); w.detail(1)
            for _ in range(100):
                if not w.loupe.pix.isNull():break
                QTest.qWait(10)
            self.assertFalse(w.loupe.pix.isNull())
            photo = w.loupe.grab().toImage()
            self.assertEqual(photo.pixelColor(4,4).name(), c.canvas)
            sample.append(photo.pixelColor(photo.width()//2, photo.height()//2).name())
            w.loupe.leave(immediate=True)
            picker = RollFolderPicker(w, self.root)
            picker.show(); self.app.processEvents()
            self.assertEqual(picker.tree.palette().color(QPalette.Base).name(), c.panel)
            self.assertEqual(picker.tree.palette().color(QPalette.Text).name(), c.ink)
            picker.close(); picker.deleteLater()
        self.assertEqual(sample[0], sample[1])
        with Image.open(self.lib.thumb(1)) as original:
            self.assertEqual(sample[0], "#%02x%02x%02x" % original.getpixel((60,45)))

    def test_windows_size_choice_updates_widgets_and_chart_text_and_survives_restart(self):
        from desktop.studio import font
        try:
            with patch.object(appearance,"windows_ui",return_value=True):
                self.w.close();self.w.deleteLater();self.open_window();self.w.show_stats()
                def sizes():
                    menu=next(m for m in self.w.settings_btn.menu().findChildren(QMenu) if m.title()=="界面字号")
                    return {a.data():a for a in menu.actions()}
                self.assertTrue(sizes()["normal"].isChecked());self.assertEqual(self.app.font().pixelSize(),16)
                if "Microsoft YaHei UI" in QFontDatabase.families():self.assertEqual(self.app.font().family(),"Microsoft YaHei UI")
                q=self.w.stats.quantity;self.assertEqual((q.table.font().pixelSize(),q.summary.font().pixelSize(),font(10).pixelSize()),(16,15,13))
                sizes()["large"].trigger();self.app.processEvents();self.assertEqual((q.table.font().pixelSize(),font(10).pixelSize()),(18,15))
                self.assertGreaterEqual(q.table.rowHeight(0),q.table.fontMetrics().height()+10)
                self.w.counts["missing"]=2179;self.w.local_info.setText("本地片库  ·  121 卷 / 4328 张")
                self.w.layout_rail();self.app.processEvents()
                self.assertGreaterEqual(self.w.local_info.width(),self.w.local_info.fontMetrics().horizontalAdvance(self.w.local_info.text()))
                self.assertGreaterEqual(self.w.missing_btn.width(),self.w.missing_btn.sizeHint().width())
                self.choose("夜间模式");self.assertEqual(q.table.font().pixelSize(),18)
                self.w.close();self.w.deleteLater();self.open_window();self.assertTrue(sizes()["large"].isChecked())
                sizes()["compact"].trigger();self.assertEqual(font(11).pixelSize(),12)
        finally:
            appearance.configure_text(self.app);appearance.apply_theme(self.app,"light")


if __name__ == "__main__":
    unittest.main()
