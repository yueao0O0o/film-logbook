import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QPoint,QSettings,Qt,QTimer
from PySide6.QtGui import QImage,QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QCalendarWidget,QDateEdit,QFileDialog,QLabel,QSpinBox
from desktop import appearance,stat_report
from desktop.stat_report import MODULES,Report,StockList,TimelineFigure,render_report
from desktop.stat_share import ShareDialog
from desktop.studio import Choice
from desktop.stat_controls import ChartSwitch
from desktop.catalog import Catalog
from desktop.panel_editor import PanelEditor
from desktop.stat_controls import RollPicker
from desktop.stat_scope import MonthRangeDialog
from desktop.timeline import month_num
from desktop.window import Window
from film_desktop import application


class LiveStatsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=application()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.lib=Catalog(Path(self.tmp.name))
        with self.lib.db() as c:
            for i,name,month in ((1,"A 5219","2024-07"),(2,"B 5219","2024-08"),(3,"C HP5","")):
                c.execute("INSERT INTO roll(id,name,path,month) VALUES(?,?,?,?)",(i,name,str(i),month))
            for i,score,tags in (
                    (11,5,["拍摄机器|尼康|F2","拍摄机器|尼康","地点|香港","型号|机身"]),
                    (12,2,["拍摄机器|佳能|AE-1","地点|广州"]),(13,0,["拍摄机器|尼康|FM2","地点|香港"]),
                    (21,4,["拍摄机器|尼康|F2","地点|上海"]),(22,5,["拍摄机器|尼康特制","地点|香港"]),
                    (31,3,["拍摄机器|佳能|F2","镜头|尼康","地点|深圳"])):
                c.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,?,?,?,?,'[]')",
                          (i,i//10,str(i)+".jpg",score,json.dumps(tags)))
        self.motion=self.app.property("reduceMotion");self.app.setProperty("reduceMotion",True)
        self.w=Window(self.lib);self.w.resize(1030,750);self.w.show();self.w.show_stats();QTest.qWait(20)
        self.s=self.w.stats

    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents()
        self.app.setProperty("reduceMotion",self.motion);self.tmp.cleanup()

    def modal(self,button,kind,body):
        errors=[]
        def run():
            d=QApplication.activeModalWidget()
            try:self.assertIsInstance(d,kind);body(d)
            except BaseException as err:
                errors.append(err)
                if d:d.reject()
        QTimer.singleShot(0,run);QTest.mouseClick(button,Qt.LeftButton)
        if errors:raise errors[0]

    def select_rolls(self,button,ids,cancel=False):
        def edit(d):
            self.assertEqual(d.list.count(),3)
            d.set_all(ids is None)
            for i in d.items():
                if ids and i.data(Qt.UserRole) in ids:QTest.mouseClick(d.list.viewport(),Qt.LeftButton,pos=d.list.visualItemRect(i).center())
            d.search.setText("no matches")  # Searching must not uncheck hidden rolls.
            self.assertEqual(d.selection(),ids)
            d.reject() if cancel else d.accept()
        self.modal(button,RollPicker,edit)

    def test_share_button_renders_optional_modules_and_saves_the_same_full_size_image(self):
        s=self.s;dst=Path(self.tmp.name)/"拍摄统计.png";ini=str(Path(self.tmp.name)/"prefs.ini")
        s.set_range((month_num("2024-07"),)*2)
        def interact(d):
            self.assertEqual(d.modules(),[]);first=d.image.copy();self.assertEqual(first.width(),1440)
            self.assertEqual((d.report.summary["n"],d.report.summary["average"],d.report.cost["count"]),(3,3.5,1))
            heights=[first.height()]
            for k in MODULES:
                QTest.mouseClick(d.choices[k],Qt.LeftButton);heights.append(d.image.height())
            self.assertTrue(all(b>a for a,b in zip(heights,heights[1:])))
            full=d.image.copy();d.resize(510,410);self.app.processEvents()
            self.assertEqual(d.image,full);self.assertLessEqual(d.page.width(),d.scroll.viewport().width())
            d.copy.click();self.assertEqual(QApplication.clipboard().image(),full)
            with patch.object(QFileDialog,"exec",return_value=QFileDialog.Rejected):d.save.click()
            self.assertFalse(dst.exists())
            with patch.object(QFileDialog,"exec",return_value=QFileDialog.Accepted),patch.object(QFileDialog,"selectedFiles",return_value=[str(dst)]):
                d.save.click()
            self.assertTrue(dst.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"));self.assertEqual(QImage(str(dst)),full)
            d.reject()
        with patch.object(appearance,"preferences",lambda:QSettings(ini,QSettings.IniFormat)):
            self.modal(s.share_btn,ShareDialog,interact)
            again=ShareDialog(s);self.assertEqual(again.modules(),list(MODULES));again.deleteLater()
        self.assertEqual(s.span,(month_num("2024-07"),)*2);self.assertIs(self.w.pages.currentWidget(),s)

    def test_share_uses_written_scores_visible_groups_and_custom_panel_intersection(self):
        from desktop.panels import fresh
        s=self.s;self.lib.stage([11],rating=1)
        with self.lib.db() as c:c.execute("UPDATE photo SET hier=? WHERE id=11",(json.dumps(["地点|香港","地点|九龙","拍摄机器|尼康|F2"]),))
        self.w.reload();pid=self.lib.save_panel(None,"香港选片",dict(fresh(),roll_ids=[1,2],dimension="place",chart="pie",
            groups=[dict(join="all",rules=[dict(field="camera",op="eq",value="尼康|F2")])],hidden_groups={"place":["九龙"]}))
        s.set_overview(roll_ids=[1,3],month_range=[month_num("2024-07")]*2);s.load_panels(pid)
        r=Report(s);self.assertEqual((r.title,r.panel_module,r.summary["n"],r.summary["average"]),("香港选片","quantity",1,5))
        self.assertIn("A 5219",r.scope);self.assertIn("尼康",r.scope)
        self.assertEqual((r.cost["count"],r.cost["total"]),(1,9300))
        self.assertEqual([(i["key"],i["m"]["n"]) for i in r.stock_rows["quantity"]],[(self.w.rollmap[1]["film_model"],1)])
        best=r.highlights.best
        self.assertEqual((best.model,best.kind,best.period,best.average,best.five,r.frame_cents),
                         (self.w.rollmap[1]["film_model"],"分装电影卷","2024-07",5,1,9300))
        self.assertCountEqual(best.places,["香港","九龙"])  # Two tags on one frame do not count as two five-star photos.
        self.assertEqual(list(r.months),[month_num("2024-07")]);self.assertFalse(render_report(r,MODULES).isNull())
        s.load_panels();s.scores.dimension.setCurrentIndex(s.scores.dimension.findData("camera"))
        s.scores.camera.setCurrentIndex(s.scores.camera.findData("佳能|AE-1"));s.scores.switch.buttons["line"].click()
        overview=Report(s);self.assertEqual([v["m"]["average"] for v in overview.stock_rows["score"]],[2])
        self.assertEqual(overview.summary["average"],3.5)

    def test_share_distinguishes_unknown_costs_free_empty_rolls_and_no_results(self):
        s=self.s;rid=self.lib.create_roll("未登记型号");self.w.reload();s.set_overview(roll_ids=[rid])
        r=Report(s);self.assertEqual((r.amount,r.empty_rolls,r.summary["average"],r.cost["missing"]),("待核价",1,None,1))
        self.assertIsNone(r.frame_cents);self.assertIsNone(r.highlights.best)
        self.assertEqual((r.highlights.stock.value,r.highlights.camera.value),("—","—"))
        self.assertEqual([(i["m"]["n"],i["m"]["rolls"]) for i in r.stock_rows["quantity"]],[(0,1)])
        self.assertFalse(render_report(r,["quantity","score"]).isNull())
        with self.lib.db() as db:
            db.executemany("INSERT INTO photo(rid,name,source_path,hier,flat) VALUES(?,?,?,'[]','[]')",
                           [(rid,name,str(Path(self.tmp.name)/name)) for name in ("a.jpg","b.jpg")])
        self.lib.roll_notes(rid,"","","","",costs=(101,None));self.w.reload();r=Report(s)
        self.assertEqual((r.frame_cents,r.cost["missing"],r.cost["total"]),(51,1,101))  # 0.505 RMB rounds to 0.51.
        self.assertEqual((r.stock_rows["score"][0]["m"]["average"],r.highlights.stock.value),(None,"—"))
        self.lib.roll_notes(rid,"","","","",costs=(0,0));self.w.reload()
        self.assertEqual((Report(s).amount,Report(s).frame_cents),("¥0",0));s.set_overview(roll_ids=[],layers=[])
        r=Report(s);self.assertEqual((r.amount,r.empty_rolls,r.cost["count"]),("¥0",0,0))
        self.assertFalse(render_report(r,MODULES).isNull())

    def test_share_lists_every_model_including_unrated_and_preserves_full_names(self):
        s=self.s;long_name="独立实验型号 🎞️ "+("特殊涂层 / "*12)+"最后一段"
        expected={}
        with self.lib.db() as c:
            for i in range(16):
                rid=i+10;model=long_name if i==15 else f"实验型号 {i:02d}";expected[model]=i+1
                c.execute("INSERT INTO roll(id,name,path) VALUES(?,?,?)",(rid,f"卷 {rid}",str(Path(self.tmp.name)/str(rid))))
                c.execute("INSERT INTO roll_display(rid,model_override) VALUES(?,?)",(rid,model))
                c.executemany("INSERT INTO photo(rid,name,rating,hier,flat) VALUES(?,?,?,'[]','[]')",
                              [(rid,f"{n}.jpg",0 if i==15 else (i%5+1)) for n in range(i+1)])
        self.w.reload();s.set_overview(roll_ids=list(range(10,26)));s.quantity.switch.buttons["pie"].click()
        s.set_overview(detail_hidden={"model":[long_name]});s.set_overview(score_hidden={"model":[long_name]})
        r=Report(s);qty=StockList(r,"quantity");score=StockList(r,"score")
        self.assertEqual(len(qty.rows),16);self.assertEqual(len(score.rows),16)
        self.assertEqual({v["key"]:v["m"]["n"] for v in qty.rows},expected)
        self.assertEqual([v["m"]["n"] for v in qty.rows],list(range(16,0,-1)))
        self.assertEqual((score.rows[-1]["key"],score.rows[-1]["m"]["average"]),(long_name,None))
        self.assertEqual({v["key"] for v in score.rows},set(expected))
        avgs=[v["m"]["average"] for v in score.rows[:-1]];self.assertEqual(avgs,sorted(avgs,reverse=True))
        lines,y,h=qty.layout[0];self.assertGreater(len(lines),1);self.assertTrue(lines[-1].endswith("最后一段"))
        self.assertLessEqual(y+h,qty.layout[1][1]);self.assertFalse(render_report(r,["quantity","score"]).isNull())

    def test_share_highlights_distinguish_stock_and_single_roll_and_use_tagged_places_and_shooting_cameras(self):
        with self.lib.db() as c:
            c.execute("UPDATE roll SET shooting_camera='Rolleiflex',device='哈苏 X5'")
            c.execute("UPDATE photo SET hier=? WHERE id IN (11,13)",(json.dumps(["地点|香港","地点|香港|石澳","相机|Leica","相机|Leica|M6"]),))
            c.execute("UPDATE photo SET hier=? WHERE id=22",(json.dumps(["地点|香港|石澳","相机|Leica|M6"]),))
        self.lib.stage([11],["地点|仅在草稿中"],rating=1);self.w.reload()
        r=Report(self.s);stock,best,camera=r.highlights
        self.assertEqual(stock.badge,self.w.rollmap[1]["film_model"]);self.assertEqual(stock.detail,"5 张 · 2 卷")
        self.assertEqual((best.model,best.period,best.average,best.five),(self.w.rollmap[2]["film_model"],"2024-08",4.5,1))
        self.assertCountEqual(best.places,["上海","香港|石澳"])
        self.assertEqual((camera.value,camera.detail),("Leica › M6","3 张照片"))
        with self.lib.db() as c:c.execute("UPDATE photo SET hier='[]' WHERE rid=3")
        self.w.reload();self.s.set_overview(roll_ids=[3]);r=Report(self.s)
        self.assertEqual((r.highlights.best.places,r.highlights.camera.value),((),"Rolleiflex"))

    def test_share_best_roll_prints_metadata_and_written_fives_in_scope_instead_of_a_display_name(self):
        w,s=self.w,self.s
        with self.lib.db() as c:
            c.execute("UPDATE roll SET name='202408-202409 5207除碳',display_name='自定卷名',month='' WHERE id=2")
            c.execute("UPDATE photo SET hier=? WHERE id=21",(json.dumps(["地点|香港","地点|香港|石澳"]),))
        self.lib.stage([21],["地点|草稿地点"],rating=5)
        w.reload();s.set_overview(roll_ids=[2])
        r=Report(s);model=w.rollmap[2]["film_model"];best=r.highlights.best
        self.assertEqual((best.model,best.kind,best.average,best.five),(model,"分装电影卷",4.5,1))
        self.assertEqual(best.period,"2024-08 至 2024-09（目录推测）")
        self.assertCountEqual(best.places,["香港|石澳"])
        with patch.object(stat_report,"text",wraps=stat_report.text) as printed,patch.object(stat_report,"draw_badge",wraps=stat_report.draw_badge) as badges:
            figure=stat_report.OverviewFigure(r);image=QImage(720,figure.height,QImage.Format_RGB32)
            painter=QPainter(image)
            try:figure.draw(painter)
            finally:painter.end()
        words=[args.args[5] for args in printed.call_args_list]
        self.assertIn("最高分的卷",words);self.assertNotIn("最爱拍的地方",words)
        # Qt wraps Latin and CJK text at different positions depending on the installed fonts.
        card="".join(words[words.index("最高分的卷")+1:])
        expected=f"分装电影卷 {model} {best.period} · 香港 › 石澳 均分 4.50 星 · 1 张五星"
        self.assertEqual("".join(card.split()),"".join(expected.split()))
        self.assertFalse(any("自定卷名" in v or "张已评" in v for v in words))
        self.assertEqual([call.args[1] for call in badges.call_args_list],[r.highlights.stock.badge,model])
        w.stars.setCurrentIndex(w.stars.findData(4));s.hints.setChecked(False);best=Report(s).highlights.best
        self.assertEqual((best.period,best.places,best.average,best.five),("",("香港|石澳",),4,0))

    def test_share_timeline_uses_one_roll_axis_and_a_numeric_photo_row(self):
        s=self.s;s.set_range((month_num("2024-07"),month_num("2024-09")))
        r=Report(s);fig=TimelineFigure(r)
        self.assertEqual([(b.photos,b.rolls,b.average) for b in fig.bins],[(3,1,3.5),(2,1,4.5),(0,0,None)])
        self.assertEqual(fig.plot.layers,{"rolls","average"});self.assertTrue(fig.photo_numbers and fig.scores and fig.volumes)
        self.assertEqual(fig.number_rows,[("卷数",[1,1,0]),("张数",[3,2,0])])
        s.set_overview(layers=["n"]);r=Report(s);just_counts=TimelineFigure(r)
        self.assertTrue(just_counts.photo_numbers);self.assertFalse(just_counts.scores or just_counts.volumes)
        self.assertFalse(render_report(r,[]).isNull())

    def test_share_dense_timeline_preserves_weighted_scores_unknown_months_and_screen_grain(self):
        s=self.s
        # 36 calendar months are too dense for a portrait sheet; January has three times February's rated frames.
        with self.lib.db() as c:
            c.execute("UPDATE roll SET month='2024-01' WHERE id=1")
            c.execute("UPDATE roll SET month='2024-02' WHERE id=2")
            c.execute("UPDATE photo SET rating=5 WHERE rid=1")
            c.execute("UPDATE photo SET rating=CASE WHEN id=21 THEN 1 ELSE 0 END WHERE rid=2")
            c.execute("INSERT INTO roll(id,name,month,path) VALUES(4,'HP5','2026-12','4')")
            c.execute("INSERT INTO photo(rid,name,rating,hier,flat) VALUES(4,'late.jpg',4,'[]','[]')")
        self.w.reload();r=Report(s);figure=TimelineFigure(r);plot=figure.plot
        self.assertEqual((s.plot.step,plot.step),(1,3));self.assertEqual(figure.note,"按季度汇总")
        first=plot.periods[0].rows[0];self.assertEqual((first["average"],len(first["ids"]),first["rolls"]),(4,5,2))
        self.assertEqual(plot.periods[-1].label,"月份未知")
        self.assertEqual(sum(len(row["ids"]) for period in plot.periods for row in period.rows),r.summary["n"])

    def test_overview_scope_intersects_live_tag_ancestors_and_rolls_outside_scope_remain_selectable(self):
        w,s=self.w,self.s;self.assertIn("6 张照片 · 3 卷",s.quantity.summary.text())
        self.select_rolls(s.scope_bar.roll_btn,[1]);self.assertIn("3 张照片 · 1 卷",s.quantity.summary.text())
        w.filter_btn.click();camera=w.tag_filters.choices["拍摄机器"]
        self.assertIn("型号",w.tag_filters.choices);self.assertIsNot(w.tag_filters.choices["型号"],w.filters["型号"])
        camera.setCurrentIndex(camera.findData("尼康"))
        self.assertEqual([p["id"] for p in s.visible_photos],[11,13])
        self.select_rolls(s.scope_bar.roll_btn,[2],cancel=True);self.assertEqual(s.overview_view["roll_ids"],[1])
        camera.setCurrentIndex(camera.findData("尼康|F2"));self.assertEqual([p["id"] for p in s.visible_photos],[11])
        self.select_rolls(s.scope_bar.roll_btn,[2]);self.assertEqual([p["id"] for p in s.visible_photos],[21])
        camera.setCurrentIndex(camera.findData("佳能"));self.assertIn("0 张照片 · 0 卷",s.quantity.summary.text())
        self.select_rolls(s.scope_bar.roll_btn,None);self.assertEqual([p["id"] for p in s.visible_photos],[12,31])
        self.select_rolls(s.scope_bar.roll_btn,[]);w.clear_filters();self.assertIn("0 张照片 · 0 卷",s.quantity.summary.text())
        w.open_gallery();self.assertEqual(w.wall.count(),6)
        w.show_stats();self.assertEqual(Catalog(self.lib.root).overview_view()["roll_ids"],[])

    def test_detail_repaints_same_categories_and_drills_with_the_brushed_scope(self):
        w,s=self.w,self.s;s.set_range((month_num("2024-07"),)*2)
        card=s.quantity;card.dimension.setCurrentIndex(card.dimension.findData("place"));plot=card.plot;rows=plot.rows
        self.assertEqual([(r["key"],r["value"]) for r in rows],[("香港",2),("广州",1)])
        images=[]
        for chart in ("bar","line","pie"):
            QTest.mouseClick(card.switch.buttons[chart],Qt.LeftButton);QTest.qWait(5)
            images.append(plot.grab().toImage());self.assertIs(card.plot,plot);self.assertIs(plot.rows,rows)
            self.assertEqual((plot.spec["dimension"],plot.spec["metric"],plot.spec["chart"]),("place","n",chart))
            self.assertTrue(s.plot.isVisible() and plot.isVisible());self.assertTrue(s.scope_bar.reset.isVisible())
            path=next(path for path,i in reversed(plot.shapes) if i==0)
            QTest.mouseClick(plot,Qt.LeftButton,pos=path.boundingRect().center().toPoint())
            self.assertEqual(w.drill_ids,{11,13});w.go_back()
            self.assertEqual(s.span,(month_num("2024-07"),)*2);self.assertTrue(card.switch.buttons[chart].isChecked())
        self.assertTrue(all(images[i]!=images[j] for i,j in ((0,1),(1,2),(0,2))))
        card.measure.buttons["rolls"].click();self.assertTrue(all(r["value"]==1 for r in plot.rows))
        card.switch.buttons["line"].click();self.assertEqual([r["value"] for r in plot.rows],[1,1])

    def test_calendar_counts_stocks_rated_only_means_and_independent_layers(self):
        w,s=self.w,self.s
        with self.lib.db() as db:
            db.execute("UPDATE roll SET name='202407 B 5219除碳',month='' WHERE id=2")
            db.execute("UPDATE photo SET rating=0 WHERE id=22")
            db.execute("INSERT INTO roll(id,name,path,month) VALUES(4,'D 5219','4','2024-07')")
            db.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(41,4,'unrated.jpg',0,'[]','[]')")
        w.reload();plot=s.plot;plot.grab()
        self.assertEqual({r["id"]:len(r["ids"]) for r in plot.months[month_num("2024-07")]},{1:3,2:2,4:1})
        self.assertEqual([(p.label,len(p.rows[0]["ids"]),p.rows[0]["rolls"]) for p in plot.periods],[("2024-07",6,3),("月份未知",1,1)])
        self.assertEqual(set(plot.points[0][2]),{11,12,21});self.assertIn("3.67",plot.points[0][1]);self.assertTrue(plot.points[0][3])
        s.grain.setCurrentIndex(s.grain.findData(0));plot.grab()
        self.assertEqual({tuple(pt[2]) for pt in plot.points},{(11,12),(21,),(31,)})
        self.assertEqual([b[1] for b in plot.bars],["n","rolls"]*4)
        self.assertIn("7 张照片 · 4 卷",s.quantity.summary.text())
        s.grain.setCurrentIndex(s.grain.findData(1));plot.grab()
        self.assertEqual(set(plot.points[0][2]),{11,12,21});self.assertIn("3.67",plot.points[0][1])
        self.assertTrue(plot.points[0][3])
        for key,expected in (("n",["rolls"]*2),("average",["rolls"]*2),("rolls",[])):
            s.layers[key].click();plot.grab();self.assertEqual([b[1] for b in plot.bars],expected)
            self.assertEqual(len(plot.points),2*int(s.layers["average"].isChecked()));self.assertEqual(len(s.visible_photos),7)
        self.assertEqual(self.lib.overview_view()["layers"],[])
        s.layers["n"].click();plot.grab();hit=plot.bars[0]
        QTest.mouseClick(plot,Qt.LeftButton,pos=hit[0].center().toPoint());self.assertEqual(w.drill_ids,set(hit[3]));w.go_back()
        s.hints.setChecked(False);plot.grab();self.assertEqual(len(plot.bars),2)
        self.assertEqual([set(ids) for _,tip,ids in plot.markers if "月份未知" in tip],[{21,22,31}])
        card=s.quantity;card.dimension.setCurrentIndex(card.dimension.findData("month"));card.switch.buttons["line"].click();card.plot.grab()
        self.assertEqual([(r["key"],r["value"]) for r in card.plot.rows],[("2024-07",4),("",3)])
        self.assertEqual(len(card.plot.shapes),2)
        s.set_range((month_num("2024-07"),)*2);self.assertEqual([p["id"] for p in s.visible_photos],[11,12,13,41])

    def test_calendar_year_quarter_drill_and_brush_use_only_the_months_in_scope(self):
        w,s=self.w,self.s;plot=s.plot
        with self.lib.db() as db:
            db.execute("UPDATE roll SET month='2024-12' WHERE id=1")
            db.execute("UPDATE roll SET month='2025-01' WHERE id=2")
            for rid,month,ratings in ((4,"2025-01",[1,0,0]),(5,"2025-03",[5,5]),(6,"2025-04",[0]),(7,"2024-10",[1])):
                db.execute("INSERT INTO roll(id,path,name,month) VALUES(?,?,?,?)",(rid,str(rid),f"{rid} 800T",month))
                db.executemany("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,?,?,?,'[]','[]')",
                               [(rid*10+i,rid,f"{i}.jpg",v) for i,v in enumerate(ratings,1)])
        w.reload()
        def groups(step):
            s.grain.setCurrentIndex(s.grain.findData(step));plot.grab()
            return {p.label:(len(r["ids"]),r["rolls"],r["average"]) for p in plot.periods for r in p.rows}
        self.assertEqual(groups(12),{"2024":(4,2,8/3),"2025":(8,4,4),"月份未知":(1,1,3)})
        self.assertEqual(groups(3),{"2024 Q4":(4,2,8/3),"2025 Q1":(7,3,4),"2025 Q2":(1,1,None),"月份未知":(1,1,3)})
        self.assertEqual(len(plot.points),3)  # No score marker for the entirely unrated quarter.
        self.assertEqual(groups(1)["2025-01"],(5,2,10/3))
        s.set_range((month_num("2024-12"),month_num("2025-02")))
        self.assertEqual(groups(3),{"2024 Q4":(3,1,3.5),"2025 Q1":(5,2,10/3)})
        point=plot.points[1];QTest.mouseClick(plot,Qt.LeftButton,pos=point[0].toPoint())
        self.assertEqual(w.drill_ids,{21,22,41});w.go_back();plot.grab()
        rect=next(rect for rect,key,tip,_ in plot.bars if key=="rolls" and "2025 Q1" in tip)
        QTest.mouseClick(plot,Qt.LeftButton,pos=rect.center().toPoint())
        self.assertEqual(w.drill_ids,{21,22,41,42,43});w.go_back()
        edges=plot.calendar_edges()
        a,b=QPoint(round(edges[1])+5,45),QPoint(round(edges[2])-5,45)
        QTest.mousePress(plot,Qt.LeftButton,pos=a);QTest.mouseMove(plot,b);QTest.mouseRelease(plot,Qt.LeftButton,pos=b)
        self.assertEqual(s.span,(month_num("2025-01"),month_num("2025-02")))
        self.assertIn("5 张照片 · 2 卷",s.quantity.summary.text())
        s.scope_bar.reset.click();s.set_overview(roll_ids=[3]);plot.grab()
        self.assertEqual([(p.label,len(p.rows)) for p in plot.periods],[("月份未知",1)])
        self.assertIsNone(plot.brushed_indices(*plot.calendar_edges()))
        s.set_range((month_num("2025-01"),)*2);plot.grab()
        self.assertFalse(plot.periods or plot.points or plot.bars);self.assertIn("0 张照片 · 0 卷",s.quantity.summary.text())

    def test_both_detail_columns_draw_clickable_stock_icons_and_keep_nonfilm_labels(self):
        from desktop import panel_chart
        from desktop.stocks import BY_NAME
        w,s=self.w,self.s
        with self.lib.db() as db:db.execute("UPDATE roll SET name='未记录型号的长卷名' WHERE id=3")
        w.reload()
        for card in (s.quantity,s.scores):
            for dim in ("model","roll","place"):
                with self.subTest(card=card.prefix,dim=dim):
                    card.dimension.setCurrentIndex(card.dimension.findData(dim));plot=card.plot
                    s.overview_scroll.ensureWidgetVisible(plot);self.app.processEvents()
                    with patch.object(panel_chart,"textline",wraps=panel_chart.textline) as text:
                        image=plot.grab().toImage()
                    bottom=plot.height()-42;ratio=image.devicePixelRatio()
                    captions=[c.args[2] for c in text.call_args_list if c.args[1].top()>bottom]
                    if dim=="place":
                        self.assertIn("香港",captions);continue
                    self.assertEqual(captions,[]);self.assertTrue(any(not r["icon"] for r in plot.rows))
                    for shape,i in list(plot.shapes):
                        r=plot.rows[i];x=shape.boundingRect().center().x();pos=QPoint(round(x),bottom+19)
                        # Examine the actual axis below the bars, including the generic unknown-stock glyph.
                        colors={image.pixelColor(a,b).name() for a in range(round((x-18)*ratio),round((x+18)*ratio))
                                for b in range(round((bottom+4)*ratio),round((bottom+34)*ratio))}
                        self.assertGreater(len(colors),2)
                        if r["icon"]:self.assertIn(BY_NAME[r["icon"]].color,colors)
                        QTest.mouseMove(plot,pos);self.assertIn(r["label"],plot.toolTip())
                        QTest.mouseClick(plot,Qt.LeftButton,pos=pos);self.assertEqual(w.drill_ids,set(r["plot_ids"]))
                        w.go_back();s.overview_scroll.ensureWidgetVisible(plot);self.app.processEvents()

    def test_pie_reflows_the_card_and_keeps_sector_and_legend_drill_targets(self):
        from math import cos,pi,sin
        from PySide6.QtCore import QPointF
        w,s=self.w,self.s
        with self.lib.db() as db:
            db.execute("UPDATE photo SET listed=0")
            for i in range(29):
                rid=100+i
                db.execute("INSERT INTO roll(id,name,path,month) VALUES(?,?,?,'2025-01')",(rid,f"Kodak VISION3 500T / 5219 · 除碳 {rid}",str(rid)))
                db.executemany("INSERT INTO photo(rid,name,rating,hier,flat) VALUES(?,?,4,'[]','[]')",((rid,f"{j}.jpg") for j in range(i%3+1)))
        w.reload();card=s.quantity;card.dimension.setCurrentIndex(card.dimension.findData("roll"));card.switch.buttons["pie"].click()
        plot=card.plot;total=sum(r["value"] for r in card.rows);sizes=[]
        for width in (1960,800,1960):
            w.resize(width,830);self.app.processEvents();plot.grab()
            sectors=plot.shapes[::2];legend=plot.shapes[1::2];self.assertEqual(len(legend),29)
            wheel=sectors[0][0].boundingRect()
            for path,_ in sectors[1:]:wheel=wheel.united(path.boundingRect())
            rects=[path.boundingRect() for path,i in legend]
            for i,rect in enumerate(rects):
                self.assertTrue(plot.rect().contains(rect.toAlignedRect()));self.assertFalse(rect.intersects(wheel))
                self.assertFalse(any(rect.intersects(r) for r in rects[:i]));self.assertEqual(plot.which(rect.center()),i)
            self.assertEqual(card.verticalScrollBar().maximum(),0)
            if width==1960:
                self.assertGreater(wheel.width(),300);self.assertLess(plot.height(),29*26)
                self.assertGreaterEqual(len({r.left() for r in rects}),2)
            else:self.assertTrue(any(r.top()>wheel.bottom() for r in rects))
            sizes.append((wheel.width(),plot.height(),card.height()))
        self.assertEqual(sizes[0],sizes[-1]);self.assertLess(sizes[1][0],sizes[0][0]);self.assertGreater(sizes[1][2],sizes[0][2])
        angle=pi*plot.rows[0]["value"]/total;point=wheel.center()+QPointF(sin(angle),-cos(angle))*wheel.width()*.40
        for i,pos in ((0,point),(len(legend)-1,rects[-1].center())):
            QTest.mouseClick(plot,Qt.LeftButton,pos=pos.toPoint());self.assertEqual(w.drill_ids,set(card.rows[i]["plot_ids"]));w.go_back()

    def test_custom_pie_uses_available_height_and_keeps_last_group_reachable(self):
        from desktop.panel_chart import GroupChart,chart_scroll
        from desktop.panels import fresh
        chart=GroupChart();scroll=chart_scroll(chart);scroll.resize(1600,300);scroll.show()
        rows=[dict(key=str(i),label=f"胶卷型号 {i} · 长名称",value=i%5,plot_ids=[i]) for i in range(80)]
        spec=dict(fresh(),chart="pie")
        try:
            chart.populate(spec,rows[:5]);self.app.processEvents();chart.grab()
            self.assertEqual(scroll.verticalScrollBar().maximum(),0)
            scroll.resize(310,240);chart.populate(spec,rows);self.app.processEvents();chart.grab()
            bar=scroll.verticalScrollBar();self.assertGreater(bar.maximum(),0);bar.setValue(bar.maximum());self.app.processEvents()
            last=chart.shapes[-1][0].boundingRect().center().toPoint();self.assertTrue(scroll.viewport().rect().contains(chart.mapTo(scroll.viewport(),last)))
            emitted=[];chart.drill.connect(lambda title,ids:emitted.append(ids))
            QTest.mouseClick(chart,Qt.LeftButton,pos=last);self.assertEqual(emitted,[[79]])
            chart.populate(spec,[dict(r,value=0) for r in rows]);self.app.processEvents();chart.grab()
            self.assertFalse(chart.shapes);self.assertEqual(bar.maximum(),0)
        finally:scroll.close();scroll.deleteLater()

    def test_legacy_overview_preserves_roll_scope_and_converts_style_only_for_detail(self):
        from desktop.statistics import Stats
        with self.lib.db() as db:db.execute("INSERT OR REPLACE INTO stat_overview VALUES(1,?)",(json.dumps(dict(chart="pie",metric="five",detail_dimension="kind",roll_ids=[2],timeline_step=3,monthly_score=False)),))
        s=Stats(Catalog(self.lib.root));s.set_data(self.w.rolls,self.w.photos)
        card=s.quantity;self.assertEqual(card.dimension.currentData(),"model");self.assertEqual(card.dimension.findData("kind"),-1)
        self.assertTrue(all(w.isChecked() for w in s.layers.values()));self.assertTrue(card.switch.buttons["pie"].isChecked())
        self.assertEqual([p["id"] for p in s.visible_photos],[21,22]);self.assertEqual(card.plot.rows[0]["value"],2)
        self.assertEqual(s.grain.currentData(),3);self.assertNotIn("monthly_score",s.overview_view)
        s.grain.setCurrentIndex(s.grain.findData(0));s.layers["rolls"].click();card.switch.buttons["line"].click();card.measure.buttons["rolls"].click()
        reopened=Stats(Catalog(self.lib.root));reopened.set_data(self.w.rolls,self.w.photos)
        self.assertFalse(reopened.layers["rolls"].isChecked());self.assertTrue(reopened.quantity.switch.buttons["line"].isChecked())
        self.assertEqual((reopened.grain.currentText(),reopened.plot.step),("按单卷",0))
        self.assertEqual(reopened.quantity.plot.spec["metric"],"rolls");self.assertEqual(len(reopened.visible_photos),2)
        reopened.deleteLater();s.deleteLater()

    def test_new_panel_preview_live_switch_and_independent_saved_scope(self):
        w,s=self.w,self.s;self.select_rolls(s.scope_bar.roll_btn,[3])
        def create(d):
            self.assertIsNone(d.roll_ids);self.assertIn("1 卷 · 1 张",d.message.text())
            self.assertNotIn("看什么指标",[w.text() for w in d.findChildren(QLabel)])
            self.assertFalse(d.findChildren(ChartSwitch))
            d.name.setText("双卷相机");self.select_rolls(d.roll_btn,[1,2])
            self.assertIn("0 卷 · 0 张",d.message.text());self.assertEqual(d.dim.currentData(),"model");d.save()
        self.modal(s.new_btn,PanelEditor,create)
        pid=s.panel_select.currentData();self.assertIsNotNone(pid);v=s.custom
        self.assertEqual((v.chart.spec["chart"],v.measure.currentData()),("bar","n"))
        self.assertEqual(v.totals["n"],0);self.assertIn("面板限定 2 卷",v.conditions.text())
        self.select_rolls(s.scope_bar.roll_btn,None)
        v.measure.setCurrentIndex(v.measure.findData("average"))
        for style,dim,metric in (("pie","model","n"),("rank","model","average"),("bar","model","average"),("line","month","average")):
            v.switch.buttons[style].click();self.assertEqual((v.chart.spec["dimension"],v.chart.spec["metric"]),(dim,metric))
            self.assertEqual(v.measure.currentData(),metric)
            self.assertEqual((v.totals["n"],v.totals["rolls"]),(5,2))
        self.select_rolls(s.scope_bar.roll_btn,[2]);self.assertEqual(v.totals["n"],2)
        prior=Catalog(self.lib.root).panels()[0]["spec"]
        self.assertEqual((prior["chart"],prior["dimension"],prior["metric"],prior["roll_ids"]),("line","model","average",[1,2]))
        with self.lib.db() as c:
            raw=json.loads(c.execute("SELECT spec FROM stat_panel WHERE id=?",(pid,)).fetchone()[0])
        self.assertEqual((raw["chart"],raw["dimension"]),("line","month"))
        s.load_panels();self.assertIn("2 张照片 · 1 卷",s.quantity.summary.text())
        s.load_panels(pid);self.assertTrue(v.switch.buttons["line"].isChecked());self.assertEqual(v.totals["n"],2)
        v.switch.buttons["pie"].click();v.measure.setCurrentIndex(v.measure.findData("rate"))
        self.assertEqual((v.chart.spec["chart"],v.measure.currentData()),("bar","rate"))

    def test_score_table_shares_range_but_keeps_its_group_and_excludes_unrated_from_mean(self):
        w,s=self.w,self.s;card=s.scores;quantity=s.quantity
        self.assertTrue(quantity.table.isVisible() and card.table.isVisible())
        card.dimension.setCurrentIndex(card.dimension.findData("place"));s.set_range((month_num("2024-07"),)*2)
        self.lib.stage([13],rating=2);w.reload()
        table=card.table;src=table.source;row=next(i for i,r in enumerate(src.rows) if r["key"]=="香港")
        val=lambda k:src.index(row,src.keys.index(k))
        self.assertEqual([val(k).data() for k in ("average","rated",0,5)],["5.00","1","1","1"])
        self.assertEqual(src.photos_at(val("average"))[1],[11]);self.assertEqual(src.photos_at(val(0))[1],[13])
        w.stars.setCurrentIndex(w.stars.findData(0));self.assertEqual(card.rows[0]["value"],None)
        self.assertEqual(src.index(0,src.keys.index("average")).data(),"—");w.clear_filters()
        card.measure.setCurrentIndex(card.measure.findData("five"));card.switch.buttons["line"].click()
        self.assertEqual(quantity.dimension.currentData(),"model");self.assertEqual(self.lib.overview_view()["score_chart"],"line")
        self.select_rolls(s.scope_bar.roll_btn,[2]);self.assertEqual(card.rows,[]);s.set_range(None)
        tag=w.tag_filters.choices["地点"];tag.setCurrentIndex(tag.findData("香港"));self.assertEqual(card.rows[0]["plot_ids"],[22])
        card.plot.grab();QTest.mouseClick(card.plot,Qt.LeftButton,pos=card.plot.shapes[0][0].boundingRect().center().toPoint())
        self.assertEqual(w.drill_ids,{22})

    def test_narrow_detail_scroll_moves_controls_chart_and_table_together(self):
        s=self.s;self.w.resize(760,625);card=s.scores;self.app.processEvents()
        s.overview_scroll.ensureWidgetVisible(card)
        bar=card.horizontalScrollBar();self.assertGreater(bar.maximum(),0)
        pos=lambda:[w.mapToGlobal(QPoint(0,0)).x() for w in (card.dimension,card.plot,card.table)]
        before=pos();bar.setValue(bar.maximum());self.app.processEvents();after=pos()
        self.assertEqual([a-b for a,b in zip(before,after)],[bar.value()]*3)
        self.assertEqual(card.table.horizontalScrollBar().maximum(),0)
        self.assertLessEqual(card.table.columnViewportPosition(card.table.source.columnCount()-1)+card.table.columnWidth(card.table.source.columnCount()-1),
                             card.table.viewport().width()+1)

    def add_roll_groups(self):
        with self.lib.db() as c:
            c.execute("UPDATE photo SET listed=0")
            for i in range(121):
                rid=1000+i;month="2025-01" if i<30 else "2025-02" if i<61 else "2025-03"
                c.execute("INSERT INTO roll(id,path,name,month) VALUES(?,?,?,?)",(rid,str(rid),f"胶卷 {i+1:03}",month))
                c.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,?,?,5,'[]','[]')",(rid,rid,"01.jpg"))
        self.w.reload()
        for card in (self.s.quantity,self.s.scores):card.dimension.setCurrentIndex(card.dimension.findData("roll"))
        self.app.processEvents()

    def test_independent_pages_use_all_groups_for_chart_and_drill_into_correct_last_row(self):
        self.add_roll_groups();w,s=self.w,self.s;q,score=s.quantity,s.scores
        rows=q.plot.rows
        for card in (q,score):
            self.assertEqual((len(card.plot.rows),card.table.source.rowCount(),card.page_count),(121,30,5))
            self.assertTrue(card.top_pages.isVisible());self.assertFalse(card.top_pages.previous.isEnabled())
        q.top_pages.next.click()
        self.assertEqual((q.page,score.page),(1,0));self.assertEqual(q.table.source.rows,rows[30:60])
        q.switch.buttons["line"].click();self.assertIs(q.plot.rows,rows);self.assertEqual(q.page,1)
        for _ in range(4):score.bottom_pages.next.click()
        self.assertEqual((score.page,score.table.source.rowCount()),(4,1));self.assertFalse(score.top_pages.next.isEnabled())
        self.assertIn("第 121 组",score.top_pages.range_label.text())
        table=score.table;ix=table.source.index(0,table.source.keys.index(5))
        expected=score.rows[-1]["scores"][5];self.assertTrue(expected)
        s.overview_scroll.ensureWidgetVisible(table);self.app.processEvents()
        QTest.mouseClick(table.viewport(),Qt.LeftButton,pos=table.visualRect(ix).center())
        QTest.mouseDClick(table.viewport(),Qt.LeftButton,pos=table.visualRect(ix).center())
        self.assertIs(w.pages.currentWidget(),w.gallery);self.assertEqual(w.drill_ids,set(expected))
        w.go_back();self.assertEqual((q.page,score.page),(1,4));self.assertEqual(table.currentIndex().row(),0)
        for month,count,pages in (("2025-01",30,1),("2025-02",31,2),("2024-12",0,0)):
            s.set_range((month_num(month),)*2)
            for card in (q,score):
                self.assertEqual((card.page,card.page_count,card.table.source.rowCount()),(0,pages,min(30,count)))
                self.assertEqual(card.bottom_pages.isVisible(),count>30)

    def test_wheel_over_thirty_visible_rows_scrolls_only_the_overview(self):
        self.add_roll_groups();s=self.s;w=self.w;w.resize(780,660);self.app.processEvents()
        for card in (s.quantity,s.scores):
            t=card.table;outer=s.overview_scroll;index=t.source.index(12,0)
            pos=t.visualRect(index).topLeft()+QPoint(25,6)
            content=t.viewport().mapTo(outer.widget(),pos);outer.ensureVisible(content.x(),content.y(),12,45)
            self.app.processEvents();point=t.viewport().mapTo(w,pos)
            self.assertTrue(outer.viewport().rect().contains(t.viewport().mapTo(outer.viewport(),pos)))
            self.assertEqual((t.verticalScrollBar().maximum(),card.verticalScrollBar().maximum()),(0,0))
            self.assertLessEqual(t.rowViewportPosition(29)+t.rowHeight(29),t.viewport().height())
            for angle,pixel in ((QPoint(0,-120),QPoint()),(QPoint(0,120),QPoint(0,32))):
                before=outer.verticalScrollBar().value();x=card.horizontalScrollBar().value()
                QTest.wheelEvent(w.windowHandle(),point,angle,pixel);self.app.processEvents()
                after=outer.verticalScrollBar().value();self.assertTrue(after>before if angle.y()<0 else after<before)
                self.assertEqual((t.verticalScrollBar().value(),card.verticalScrollBar().value(),card.horizontalScrollBar().value()),(0,0,x))

    def test_checking_a_group_only_changes_its_chart_across_pages_and_reopen(self):
        self.add_roll_groups();s=self.s;q=s.quantity;score=s.scores;q.turn_page(1)
        table=q.table;src=table.source;ix=src.index(0,0);row=src.rows[0];summary=q.summary.text()
        s.overview_scroll.ensureWidgetVisible(table);self.app.processEvents()
        cell=table.visualRect(ix);pos=QPoint(cell.left()+10,cell.center().y())
        self.assertEqual(ix.data(Qt.CheckStateRole),Qt.Checked)
        QTest.mouseClick(table.viewport(),Qt.LeftButton,pos=pos)
        self.assertEqual(ix.data(Qt.CheckStateRole),Qt.Unchecked);self.assertEqual(q.page,1)
        self.assertEqual((len(q.rows),len(q.plot.rows),len(score.plot.rows)),(121,120,121))
        self.assertNotIn(row["key"],[r["key"] for r in q.plot.rows]);self.assertEqual(q.summary.text(),summary)
        self.assertEqual(src.photos_at(ix)[1],row["ids"])
        for kind in ("pie","line"):
            q.switch.buttons[kind].click();self.assertEqual(len(q.plot.rows),120)
        q.turn_page(-1);q.turn_page(1);self.assertEqual(src.index(0,0).data(Qt.CheckStateRole),Qt.Unchecked)
        reopened=type(s)(Catalog(self.lib.root));reopened.set_data(self.w.rolls,self.w.photos)
        self.assertEqual(len(reopened.quantity.plot.rows),120);reopened.deleteLater()
        q.dimension.setCurrentIndex(q.dimension.findData("month"));self.assertEqual(len(q.plot.rows),3)
        for i in range(3):self.assertTrue(src.setData(src.index(i,0),Qt.Unchecked,Qt.CheckStateRole))
        self.assertFalse(q.plot.rows);self.assertEqual(src.rowCount(),3);self.assertIn("隐藏",q.plot.empty_text)
        src.setData(src.index(0,0),Qt.Checked,Qt.CheckStateRole);self.assertEqual(len(q.plot.draw_rows),1)

    def test_custom_panel_hides_groups_by_effective_axis_and_panel(self):
        from desktop.panels import fresh
        s=self.s
        first=self.lib.save_panel(None,"A",fresh());second=self.lib.save_panel(None,"B",fresh())
        s.load_panels(first);panel=s.custom;src=panel.detail.source;all_rows=len(panel.rows)
        key=src.rows[0]["key"];src.setData(src.index(0,0),Qt.Unchecked,Qt.CheckStateRole)
        self.assertEqual(len(panel.chart.rows),all_rows-1)
        panel.switch.buttons["line"].click();self.assertEqual(panel.chart.spec["dimension"],"month")
        self.assertEqual(src.hidden,set());panel.switch.buttons["bar"].click();self.assertEqual(src.hidden,{key})
        s.load_panels(second);self.assertEqual(len(panel.chart.rows),all_rows)
        s.load_panels(first);self.assertEqual(src.hidden,{key});self.assertEqual(panel.totals["n"],6)

    def test_month_picker_brush_and_custom_panels_share_inclusive_range(self):
        from desktop.panels import fresh
        w,s=self.w,self.s
        with self.lib.db() as c:
            c.execute("UPDATE roll SET month='2024-12' WHERE id=1");c.execute("UPDATE roll SET month='2025-01' WHERE id=2")
            c.execute("INSERT INTO roll(id,path,name) VALUES(4,'test-4','202502 街拍 800T')")
            c.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(41,4,'1.jpg',5,'[]','[]')")
        def pick(d,year,month):
            d.year.setCurrentIndex(d.year.findData(year));QTest.mouseClick(d.months[month-1],Qt.LeftButton)
        w.reload();self.assertFalse(s.findChildren(QCalendarWidget));self.assertFalse(s.findChildren(QDateEdit))
        btn=s.scope_bar.month_btn;self.assertEqual(btn.text(),"全部月份")
        def invalid(d):
            pick(d,2025,2);pick(d,2024,12);self.assertFalse(d.apply_btn.isEnabled());self.assertIsNone(s.span);d.reject()
        self.modal(btn,MonthRangeDialog,invalid);self.assertEqual(btn.text(),"全部月份")
        def valid(d):
            self.assertIsNone(d.start);pick(d,2024,12);pick(d,2025,1);self.assertTrue(d.apply_btn.isEnabled());d.apply_btn.click()
        self.modal(btn,MonthRangeDialog,valid);self.assertEqual(btn.text(),"2024-12 至 2025-01")
        wanted={11,12,13,21,22}
        self.assertEqual({p["id"] for p in s.visible_photos},wanted)
        for card in (s.quantity,s.scores):self.assertEqual({i for r in card.rows for i in r["ids"]},wanted)
        s.plot.grab();self.assertEqual({i for _,_,ids in s.plot.markers for i in ids},wanted)
        pid=self.lib.save_panel(None,"按月",dict(fresh(),dimension="month"));s.load_panels(pid)
        self.assertTrue(btn.isVisible());self.assertEqual(s.custom.totals["n"],5)
        row=s.custom.rows[-1];s.custom.chart.drill.emit(row["label"],row["plot_ids"]);self.assertEqual(w.drill_ids,{21,22});w.go_back()
        def check_editor(d):
            self.assertIn("2 卷 · 5 张",d.message.text());d.reject()
        self.modal(s.new_btn,PanelEditor,check_editor)
        s.load_panels();n=month_num("2025-02");s.plot.brushed.emit((n,n))
        self.assertEqual(s.span,(n,n));self.assertEqual(btn.text(),"2025-02")
        s.load_panels(pid);self.assertEqual(s.custom.totals["n"],1);s.hints.setChecked(False);self.assertEqual(s.custom.totals["n"],0)
        reopened=type(s)(Catalog(self.lib.root));reopened.set_data(w.rolls,w.photos);self.assertEqual(reopened.span,(n,n));reopened.deleteLater()
        self.modal(btn,MonthRangeDialog,lambda d:d.presets["all"].click())
        self.assertEqual(s.custom.totals["n"],7);self.assertIsNone(self.lib.overview_view()["month_range"])

    def test_global_toolbar_search_presets_reset_and_photo_drill_share_one_scope(self):
        from desktop.panels import fresh
        w,s=self.w,self.s;bar=s.scope_bar
        self.assertTrue(bar.isAncestorOf(w.filter_btn));self.assertIs(w.filter_box.parentWidget(),bar)
        self.assertFalse(bar.reset.isEnabled())
        def match_stock(d):
            d.search.setText("VISION3");d.matches.click();self.assertEqual(d.selection(),[1,2]);d.accept()
        self.modal(bar.roll_btn,RollPicker,match_stock)
        w.filter_btn.click();tag=w.tag_filters.choices["地点"];tag.setCurrentIndex(tag.findData("香港"))
        self.modal(bar.month_btn,MonthRangeDialog,lambda d:d.presets["latest"].click())
        self.assertEqual((bar.month_btn.text(),bar.count.text()),("2024-08","命中 1 卷 · 1 张"))
        self.assertEqual(([p["id"] for p in s.visible_photos],s.cost.entries[0]["ids"]),([22],[22]))
        self.assertEqual({i for r in s.quantity.rows for i in r["ids"]},{22})
        self.assertEqual({i for r in s.scores.rows for i in r["ids"]},{22})
        s.cost.drill.emit("胶卷成本",[22]);self.assertEqual(w.drill_ids,{22});self.assertFalse(bar.isAncestorOf(w.filter_btn))
        w.go_back();self.assertTrue(w.filter_box.isVisible());self.assertTrue(bar.isAncestorOf(w.filter_btn));self.assertEqual(tag.currentData(),"香港")
        self.modal(bar.month_btn,MonthRangeDialog,lambda d:d.presets["three"].click())
        self.assertEqual(s.span,(month_num("2024-06"),month_num("2024-08")));self.assertEqual(bar.count.text(),"命中 2 卷 · 3 张")
        self.modal(bar.month_btn,MonthRangeDialog,lambda d:d.presets["all"].click())
        self.assertIsNone(s.span);self.assertEqual(self.lib.overview_view()["roll_ids"],[1,2]);self.assertEqual(tag.currentData(),"香港")
        panel=self.lib.save_panel(None,"仅第一卷",dict(fresh(),roll_ids=[1]));s.load_panels(panel)
        self.assertEqual(s.custom.totals["n"],2);bar.reset.click()
        self.assertIsNone(s.span);self.assertIsNone(s.overview_view["roll_ids"]);self.assertFalse(w.photo_conditions())
        self.assertEqual(bar.count.text(),"命中 3 卷 · 6 张");self.assertEqual(s.custom.totals["n"],3)
        self.assertEqual(self.lib.panels()[0]["spec"]["roll_ids"],[1]);self.assertFalse(bar.reset.isEnabled())
        w.home();self.assertTrue(w.filter_box.isVisible());self.assertFalse(bar.isAncestorOf(w.filter_btn))

    def test_manual_timeline_height_drag_minimum_reset_and_persistence(self):
        from desktop.panels import TIMELINE_MIN_HEIGHT
        from desktop.statistics import Stats
        s=self.s;self.assertGreaterEqual(s.plot.height(),TIMELINE_MIN_HEIGHT)
        self.assertFalse(s.findChildren(QSpinBox));initial=s.plot.height()
        grip=s.grip;s.overview_scroll.ensureWidgetVisible(grip);self.app.processEvents()
        pt=grip.rect().center();start=grip.mapToGlobal(pt);end=start+QPoint(0,70)
        with patch.object(self.lib,"save_overview_view",wraps=self.lib.save_overview_view) as save:
            QTest.mousePress(grip,Qt.LeftButton,pos=pt);QTest.mouseMove(grip,grip.mapFromGlobal(end))
            self.app.processEvents();self.assertEqual(s.plot.height(),initial+70);save.assert_not_called()
            QTest.mouseRelease(grip,Qt.LeftButton,pos=grip.mapFromGlobal(end));self.app.processEvents();save.assert_called_once()
        reopened=Stats(Catalog(self.lib.root));self.assertEqual(reopened.plot.height(),initial+70);reopened.deleteLater()
        s.set_range((month_num("2024-07"),)*2);self.assertEqual(s.plot.height(),initial+70)
        pt=grip.rect().center();end=grip.mapToGlobal(pt)-QPoint(0,600)
        QTest.mousePress(grip,Qt.LeftButton,pos=pt);QTest.mouseRelease(grip,Qt.LeftButton,pos=grip.mapFromGlobal(end))
        self.assertEqual(s.plot.height(),TIMELINE_MIN_HEIGHT)
        QTest.keyClick(grip,Qt.Key_Up);self.assertEqual(s.plot.height(),TIMELINE_MIN_HEIGHT)
        QTest.mouseDClick(grip,Qt.LeftButton,pos=grip.rect().center());self.assertIsNone(self.lib.overview_view()["timeline_height"])
        s.set_range(None);self.assertGreater(s.plot.height(),TIMELINE_MIN_HEIGHT)

    def test_rule_brackets_change_both_levels_and_preserve_existing_chart_on_edit(self):
        w,s=self.w,self.s
        def create(d):
            d.name.setText("地点与星级")
            rule=lambda field,value:dict(field=field,op="eq",value=value)
            d.add_group(dict(join="all",rules=[rule("place","香港"),rule("rating","5")]))
            d.add_group(dict(join="all",rules=[rule("place","广州")]))
            self.app.processEvents()
            a=d.tree.nodes[0];inner=a.tree.join;outer=d.tree.join
            self.assertTrue(inner.isVisible() and outer.isVisible());self.assertFalse(d.tree.nodes[1].tree.join.isVisible())
            d.preview();self.assertIn("0 张",d.message.text())
            QTest.mouseClick(outer,Qt.LeftButton);d.preview();self.assertIn("3 张",d.message.text())
            inner.setFocus();QTest.keyClick(inner,Qt.Key_Space);d.preview();self.assertIn("4 张",d.message.text())
            self.assertEqual((outer.text(),inner.text()),("或","或"));d.save()
        self.modal(s.new_btn,PanelEditor,create)
        v=s.custom;v.measure.setCurrentIndex(v.measure.findData("five"));v.switch.buttons["rank"].click()
        record=self.lib.panels()[0]
        d=PanelEditor(s,self.lib,w.rolls,w.photos,s.policy(),record)
        d.name.setText("改名");d.save();d.deleteLater()
        spec=self.lib.panels()[0]["spec"]
        self.assertEqual((spec["chart"],spec["metric"],spec["join"],spec["groups"][0]["join"]),("rank","five","any","any"))

    def test_popup_keyboard_and_typed_filter_value(self):
        choice=Choice(self.w);choice.addItem("短");choice.addItem("一个名字特别长的胶卷文件夹，点选后应看到完整名字")
        choice.setFixedWidth(102);choice.show();choice.showPopup();self.app.processEvents()
        self.assertTrue(choice.view().isVisible());self.assertGreater(choice.view().width(),choice.width())
        self.assertGreaterEqual(choice.view().sizeHintForRow(0),30)
        QTest.keyClick(choice.view(),Qt.Key_Down);QTest.keyClick(choice.view(),Qt.Key_Return)
        self.assertEqual(choice.currentIndex(),1)
        choice.setEditable(True);choice.setEditText("手工输入的地点");choice.showPopup();QTest.keyClick(choice.view(),Qt.Key_Escape)
        self.assertEqual(choice.currentText(),"手工输入的地点");choice.deleteLater()

    def test_reload_replaces_obsolete_branches_and_keeps_remaining_tag_filters(self):
        w,s=self.w,self.s
        c=w.tag_filters.choices["地点"];c.setCurrentIndex(c.findData("香港"))
        c=w.tag_filters.choices["拍摄机器"];c.setCurrentIndex(c.findData("尼康特制"))
        self.assertEqual([p["id"] for p in s.photos],[22])
        with self.lib.db() as db:db.execute("UPDATE photo SET hier=? WHERE id=22",(json.dumps(["镜头|佳能","天气|晴","地点|香港"]),))
        self.lib.stage([12],["仅草稿|未写入"]);w.reload()
        self.assertIn("天气",w.tag_filters.choices);self.assertNotIn("仅草稿",w.tag_filters.choices)
        self.assertEqual(w.tag_filters.choices["拍摄机器"].findData("尼康特制"),-1)
        self.assertEqual({p["id"] for p in s.photos},{11,13,22})
        w.home();self.assertIn("仅草稿",w.tag_filters.choices);w.show_stats();self.assertNotIn("仅草稿",w.tag_filters.choices)
