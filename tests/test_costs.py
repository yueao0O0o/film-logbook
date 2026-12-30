import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QColorDialog,QDialogButtonBox,QFileDialog,QLineEdit,QTabWidget

from desktop.catalog import Catalog
from desktop.chart_scale import month_num
from desktop.costs import estimate,grouped,ledger,savings,settings,totals
from desktop.stock_settings import LibrarySettings,RollPrices
from desktop.stocks import resolve
from desktop.studio import stock_icon
from desktop.window import Window
from film_desktop import application


def roll(i,name,**updates):
    return dict(dict(id=i,name=name,film_format="135",**resolve(name)),**updates)


class Pricing(unittest.TestCase):
    def test_process_and_equipment_are_independent_and_manual_choices_win(self):
        cfg=settings()
        samples=(("202409Kodak5222SP3000","D96","sp",3500),("HP5 D-67 HN1800","D67","noritsu",3800),
                 ("5219除碳 HS-1800","ECN2","noritsu",3800),("5219除碳 ECN-2 哈苏","ECN2","x5",14800),
                 ("Ilford XP2 Super 翻 拍","C41","copy",1200),("5294 日诺士1800N","E6","noritsu",6000),
                 ("5207HＮ1800","ECN2","noritsu",3800),("富士 C400 诺日土","C41","noritsu",2200),
                 ("CineStill800T 哈苏翻拍","C41","copy",1200),("Fomapan R100 翻拍","","copy",None),
                 ("HP5 D96 翻拍","","copy",None),("Gold200 哈苏x5 SP3000","C41","",None))
        for name,proc,scanner,lab in samples:
            with self.subTest(name=name):
                q=estimate(roll(1,name),cfg);self.assertEqual((q["process"],q["scanner"],q["lab"]),(proc,scanner,lab))
        q=estimate(roll(1,"5219 哈苏",method="相机翻拍",process="C-41",device="Hasselblad"),cfg)
        self.assertEqual((q["process"],q["scanner"],q["lab"]),("C41","copy",1200))
        self.assertEqual(estimate(roll(1,"HP5 翻拍",method="扫描",device="诺日士"),cfg)["scanner"],"noritsu")
        self.assertEqual(estimate(roll(1,"HP5",shooting_camera="Hasselblad"),cfg)["scanner_source"],"缺省设备")
        cfg["default_scanner"]="";self.assertIsNone(estimate(roll(1,"HP5"),cfg)["lab"])
        cfg["processes"]["Ilford HP5 Plus"]="D67"
        self.assertEqual(estimate(roll(1,"HP5 SP3000"),cfg)["lab"],3500)
        self.assertEqual(estimate(roll(1,"HP5 D-76 SP3000"),cfg)["lab"],3200)

    def test_remjet_removed_defaults_and_explicit_receipts(self):
        cfg=settings()
        for name in ("5219 除碳","5207去炭","5213 remjet removed","320T除碳","6198除碳"):
            with self.subTest(name=name):
                q=estimate(roll(1,name+" 翻拍"),cfg)
                self.assertEqual((q["process"],q["lab"],q["process_source"]),("ECN2",2200,"除碳卷默认"))
        for name in ("800T 除碳","CineStill 400D 去炭","Conestill50D除碳","CineStill 50D","Gold200","XP2 Super"):
            with self.subTest(name=name):
                q=estimate(roll(1,name+" 翻拍"),cfg);self.assertEqual((q["process"],q["lab"]),("C41",1200))
        self.assertEqual(estimate(roll(1,"5219除碳 C-41 翻拍"),cfg)["lab"],1200)
        r=roll(1,"5219除碳 翻拍",film_cents=3900,lab_cents=1350)
        self.assertEqual((estimate(r,cfg)["film"],estimate(r,cfg)["lab"],estimate(r,cfg)["lab_default"]),(3900,1350,2200))
        cfg["processes"][r["film_model"]]="C41"
        self.assertEqual((estimate(r,cfg)["process_source"],estimate(r,cfg)["lab_default"]),("型号设置",1200))

    def test_real_example_partial_costs_negative_savings_and_format(self):
        cfg=settings();rs=[roll(1,"5219 翻拍"),roll(2,"Gold 200 翻拍")]
        photos=[dict(id=11,rid=1),dict(id=12,rid=1),dict(id=21,rid=2)]
        lines=ledger(rs,photos,cfg)
        self.assertEqual(totals(lines),dict(film=12000,lab=3400,total=15400,count=2,missing=0))
        self.assertEqual(savings(lines,cfg,"all_x5"),dict(compared=2,pending=0,actual=3400,alternative=28600,saved=25200,ids=[11,12,21]))
        self.assertEqual(savings(lines,cfg,"cine_x5")["saved"],13600)
        rs+=[roll(3,"未知 翻拍",film_cents=1050),roll(4,"HP5 SP3000"),roll(5,"5222 翻拍",lab_cents=4200)]
        lines=ledger(rs,photos,cfg);s=savings(lines,cfg,"cine_x5")
        self.assertEqual((s["compared"],s["pending"],s["saved"]),(3,1,13200))
        self.assertEqual(savings(lines[-1:],cfg,"cine_x5")["saved"],-400)
        self.assertEqual(sum(r["total"] for r in grouped(lines,"kind")),totals(lines)["total"])
        self.assertIsNone(estimate(roll(1,"HP5",film_format="待确认"),cfg)["film"])
        self.assertEqual(estimate(roll(2,"Portra400",film_format="120"),cfg)["film"],12400)
        cfg["film"]["彩色负片"]={"135":7625}
        self.assertEqual(estimate(roll(3,"彩负"),cfg)["film"],7625)

    @unittest.skipUnless(os.getenv("FILMLOG_TEST_EXIF"),"requires ExifTool")
    def test_import_rescan_reopen_and_independent_zero_overrides(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work);folder=root/"202407 柯达5219 索尼翻拍";folder.mkdir()
            src=folder/"01.jpg";Image.new("RGB",(60,40),"#5d7d45").save(src);before=src.read_bytes()
            lib=Catalog(root/"catalog",os.getenv("FILMLOG_TEST_EXIF"));rid,_,_=lib.scan(folder)
            def quote():return estimate(lib.snapshot()[0][0],lib.studio_settings())
            self.assertEqual((quote()["film"],quote()["lab"]),(5500,2200))
            cfg=lib.studio_settings();cfg["film"]["Kodak VISION3 500T / 5219"]={"135":6325}
            cfg["lab"]["ECN2"]={"copy":1850};lib.save_studio_settings(cfg)
            lib.roll_notes(rid,"","","","",costs=(0,None));lib.scan(folder);lib=Catalog(lib.root)
            self.assertEqual((quote()["film"],quote()["lab"],quote()["film_source"]),(0,1850,"单卷指定"))
            lib.roll_notes(rid,"","","","",costs=(None,1234))
            self.assertEqual((quote()["film"],quote()["lab"]),(6325,1234));self.assertEqual(src.read_bytes(),before)


class LedgerUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=application()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.lib=Catalog(self.tmp.name)
        with self.lib.db() as c:
            c.executemany("INSERT INTO roll(id,name,month,path) VALUES(?1,?2,?3,'archive-' || ?1)",
                [(1,"一 · 5219 翻拍","2024-07"),(2,"二 · Gold 200 翻拍","2024-08"),
                 (3,"三 · HP5 SP3000","2024-07"),(4,"四 · Gold 200 翻拍","2024-07")])
            c.executemany("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,?,?,?, '[]','[]')",
                          [(11,1,"1.jpg",5),(12,1,"2.jpg",0),(21,2,"3.jpg",4),(31,3,"4.jpg",1)])
            c.execute("""UPDATE photo SET hier='["地点|香港"]' WHERE id IN (12,21)""")
        self.motion=self.app.property("reduceMotion");self.app.setProperty("reduceMotion",True)
        self.w=Window(self.lib);self.w.resize(1040,760);self.w.show();self.w.show_stats();self.c=self.w.stats.cost

    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.app.setProperty("reduceMotion",self.motion);self.tmp.cleanup()

    def modal(self,open_dialog,body):
        errors=[]
        def interact():
            d=QApplication.activeModalWidget()
            try:body(d)
            except BaseException as e:
                errors.append(e)
                if d:d.reject()
        QTimer.singleShot(0,interact);open_dialog()
        if errors:raise errors[0]

    def test_roll_month_tag_and_rating_scope_drills_and_empty_rolls(self):
        w=self.w;s=w.stats;c=self.c
        self.assertEqual(c.total["count"],4)
        s.set_overview(roll_ids=[1,2]);self.assertEqual(c.total["total"],15400)
        c.plan.setCurrentIndex(c.plan.findData("cine_x5"));self.assertEqual(c.saving["saved"],13600)
        c.open_copies.click();self.assertEqual(w.drill_ids,{11,12,21});w.go_back()
        w.stars.setCurrentIndex(w.stars.findData(5));self.assertEqual(c.total["total"],7700)
        c.open_copies.click();self.assertEqual(w.drill_ids,{11});w.go_back();w.clear_filters()
        s.set_range((month_num("2024-08"),)*2);self.assertEqual(c.total["total"],7700)
        s.set_overview(roll_ids=[]);self.assertEqual((c.total["count"],c.total["total"]),(0,0))
        s.set_range(None);s.set_overview(roll_ids=None);w.stars.setCurrentIndex(w.stars.findData(0))
        self.assertEqual(c.total["count"],1);self.assertEqual(c.entries[0]["ids"],[12])
        w.clear_filters();place=w.tag_filters.choices["地点"];place.setCurrentIndex(place.findData("香港"))
        self.assertEqual((c.total["count"],c.total["total"]),(2,15400))
        c.open_copies.click();self.assertEqual(w.drill_ids,{12,21})
        self.assertEqual(self.lib.overview_view()["cost_plan"],"cine_x5")

    def test_price_settings_and_editing_a_roll_refresh_both_cards(self):
        w=self.w;s=w.stats;c=self.c;s.set_overview(roll_ids=[1,2])
        def set_rates(d):
            self.assertIsInstance(d,LibrarySettings);t=d.lab.table;d.tabs.setCurrentWidget(d.lab)
            cell=t.item(d.lab.keys.index("ECN2"),4);t.setCurrentItem(cell);t.editItem(cell)
            edit=t.findChild(QLineEdit);edit.selectAll();QTest.keyClicks(edit,"18.55")
            QTest.mouseClick(d.save,Qt.LeftButton)
        self.modal(c.rates.emit,set_rates)
        self.assertEqual((c.total["lab"],c.saving["saved"]),(3055,25545))
        c.dimension.setCurrentIndex(c.dimension.findData("roll"))
        i=next(i for i,r in enumerate(c.rows) if r["key"]==1);c.table.selectRow(i)
        def edit_roll(d):
            self.assertEqual(d.findChild(QTabWidget).currentIndex(),1)
            prices=d.findChild(RollPrices);cb,spin,_=prices.inputs["lab"]
            cb.click();spin.setValue(0);d.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
        self.modal(c.edit.click,edit_roll);self.assertEqual((c.total["lab"],c.saving["saved"]),(1200,27400))
        self.assertEqual(next(r for r in self.lib.snapshot()[0] if r["id"]==1)["lab_cents"],0)
        c.table.item(0,0).setCheckState(Qt.Unchecked);self.assertEqual(len(c.plot.rows),1)
        c.switch.buttons["pie"].click();c.plot.grab();self.assertEqual(len(c.plot.rows),1);self.assertEqual(c.total["count"],2)

    def test_cost_composition_two_slices_center_and_independent_filters(self):
        w=self.w;s=w.stats;c=self.c
        self.lib.roll_notes(2,"2024-08","","","",costs=(None,10300));w.reload()
        s.set_overview(roll_ids=[1,2]);s.cost_link.click();self.app.processEvents()
        pie=c.composition;pie.grab()
        self.assertEqual((pie.spec["pie_center"],pie.pie_values),("¥245",["¥120  ·  49.0%","¥125  ·  51.0%"]))
        layout=pie.pie_layout(pie.width(),pie.height());ring=layout.wheel;pt=ring.center()
        self.assertEqual(pie.which(pt),-1)
        for sign,idx in ((1,0),(-1,1)):
            hit=type(pt)(pt.x()+sign*ring.width()*.4,pt.y())
            self.assertEqual(pie.which(hit),idx);self.assertEqual(pie.which(layout.legend_rect(idx).center()),idx)
        QTest.mouseClick(pie,Qt.LeftButton,pos=layout.legend_rect(1).center().toPoint())
        self.assertEqual(w.drill_ids,{11,12,21});w.go_back()
        c.table.item(0,0).setCheckState(Qt.Unchecked);self.assertEqual(len(c.plot.rows),1)
        self.assertEqual(pie.spec["pie_center"],"¥245")
        s.set_range((month_num("2024-07"),)*2);pie.grab()
        self.assertEqual((pie.spec["pie_center"],pie.rows[0]["plot_ids"]),("¥77",[11,12]))

    def test_composition_distinguishes_missing_zero_and_empty_scope(self):
        w=self.w;s=w.stats;pie=self.c.composition
        rid=self.lib.create_roll("待确认的新卷");w.reload();s.set_overview(roll_ids=[rid]);s.cost_link.click()
        def ring():
            pie.grab();layout=pie.pie_layout(pie.width(),pie.height())
            point=layout.wheel.center();point.setX(point.x()+.4*layout.wheel.width())
            return pie.which(point)
        self.assertEqual(ring(),-1);self.assertEqual((pie.spec["pie_center"],pie.pie_values),("待核价",["待核价","待核价"]))
        self.lib.roll_notes(rid,"","","","",costs=(0,0));w.reload()
        self.assertEqual(ring(),-1);self.assertEqual((pie.spec["pie_center"],pie.pie_values),("¥0",["¥0","¥0"]))
        self.lib.roll_notes(rid,"","","","",costs=(None,3650));w.reload()
        self.assertEqual(ring(),1);self.assertEqual((pie.spec["pie_center"],pie.pie_values),("¥36.50",["待核价","¥36.50  ·  100.0%"]))
        self.assertFalse(pie.can_drill(1))  # A newly purchased roll without photos still counts as spending.
        s.set_overview(roll_ids=[]);self.assertEqual(ring(),-1)
        self.assertEqual((pie.spec["pie_center"],pie.spec["pie_caption"]),("¥0","当前无胶卷"))

    def test_custom_badges_cancel_upload_restart_and_restore(self):
        w=self.w;stock="Kodak Gold 200";before=stock_icon(stock).pixmap(96,76).toImage()
        def custom(d):
            editor=d.badges;editor.model.setCurrentText(stock);editor.text.selectAll();QTest.keyClicks(editor.text,"NEW")
            with patch.object(QColorDialog,"getColor",return_value=QColor("#203fae")):editor.color.click()
        self.modal(w.library_settings,lambda d:(custom(d),d.reject()))
        self.assertEqual(before,stock_icon(stock).pixmap(96,76).toImage());self.assertFalse(self.lib.studio_settings()["badges"])
        self.modal(w.library_settings,lambda d:(custom(d),d.save.click()))
        self.assertEqual(self.lib.studio_settings()["badges"][stock],dict(text="NEW",color="#203fae"))
        self.assertEqual(stock_icon(stock).pixmap(96,76).toImage().pixelColor(12,22).name(),"#203fae")
        path=Path(self.tmp.name)/"badge.png";Image.new("RGBA",(240,140),"#8226a4").save(path)
        def upload(d):
            d.badges.model.setCurrentText(stock)
            with patch.object(QFileDialog,"getOpenFileName",return_value=(str(path),"")):d.badges.upload.click()
            d.save.click()
        self.modal(w.library_settings,upload);path.unlink();w.close();w.deleteLater()
        self.w=Window(Catalog(self.lib.root));self.w.show()
        pix=stock_icon(stock).pixmap(40,40).toImage();self.assertEqual(pix.pixelColor(12,12).name(),"#8226a4")
        self.modal(self.w.library_settings,lambda d:(d.badges.model.setCurrentText(stock),d.badges.reset(),d.save.click()))
        self.assertEqual(before,stock_icon(stock).pixmap(96,76).toImage())

    def test_change_stock_developer_by_default_without_changing_other_bw_rolls(self):
        w=self.w;c=self.c
        def edit(d):
            t=d.films.table;d.tabs.setCurrentWidget(d.films)
            cell=t.item(d.films.keys.index("Ilford HP5 Plus"),3);t.setCurrentItem(cell);t.editItem(cell)
            box=t.indexWidget(t.currentIndex());self.assertEqual(box.findData("D96"),-1)
            box.setCurrentIndex(box.findData("D67"));d.save.click()
        self.modal(w.library_settings,edit)
        self.assertEqual(self.lib.studio_settings()["processes"],{"Ilford HP5 Plus":"D67"})
        self.assertEqual(next(r["lab"] for r in c.entries if r["rid"]==3),3500)
