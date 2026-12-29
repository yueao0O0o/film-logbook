import json
import tempfile
import unittest
from pathlib import Path

from desktop import panels
from desktop.catalog import Catalog
from desktop.stocks import BW,CINE,NEG,SLIDE,STOCKS,compact_model,marked_aliases,resolve


def rule(field,value="",op="eq"):
    return dict(field=field,op=op,value=value)


class StockTests(unittest.TestCase):
    def test_explicit_names_only_and_human_corrections(self):
        for s in STOCKS:
            with self.subTest(s=s.name):
                r=resolve(s.name)
                self.assertEqual((r["film_model"],r["film_kind"],r["film_icon"]),(s.name,s.kind,s.name))
        for name,kind in (("北京-KodakGold_200",NEG),("2024-05 IlfordHP5+",BW),("RDP III",SLIDE),("电影分装",CINE)):
            self.assertEqual(resolve(name)["film_kind"],kind)
        self.assertEqual(resolve("20240501 152190 ISO 400")["film_kind"],"")
        self.assertEqual(resolve("HP5 和 Portra 400")["film_icon"],"")
        self.assertEqual(resolve("未知 黑白")["film_model"],"")
        custom=resolve("未知","自装实验卷",BW)
        self.assertEqual((custom["film_kind"],custom["film_model"],custom["film_icon"]),(BW,"自装实验卷",""))

    def test_remjet_is_a_distinct_stock_across_families(self):
        for code,kind in (("5219",CINE),("5207",CINE),("5222",BW)):
            with self.subTest(code=code):
                plain=resolve("香港 "+code);treated=resolve("香港 "+code+"除碳")
                self.assertEqual(treated["film_model"],plain["film_model"]+" · 除碳")
                self.assertNotEqual(plain["film_icon"],treated["film_icon"]);self.assertEqual(treated["film_kind"],kind)
                for suffix in ("（已去碳）","_去除炭层"," rem-jet removed"):
                    self.assertEqual(resolve(code+suffix),treated)
                for suffix in (" 未除碳"," 不去碳"," 未去除碳"," rem-jet not removed"):
                    self.assertEqual(resolve(code+suffix),plain)
                self.assertEqual(resolve(code+"除碳",plain["film_model"]),plain)
                self.assertEqual(resolve(code,treated["film_model"]),treated)
                self.assertEqual(resolve(code+"除碳",code+" 未除碳"),plain)
        self.assertEqual(compact_model(resolve("5219除碳")["film_model"]),"5219 · 除碳")
        self.assertEqual(resolve("5219除碳","HP5"),resolve("HP5"))

    def test_photographer_named_future_stocks_with_no_icon(self):
        names=("5294","XQ-88","My-X 100","实验青")
        for base in names:
            raw="2026-07 上海 "+base+"除碳 扫描"
            aliases=marked_aliases([dict(name=raw,model_override="")])
            plain=resolve("2026-08 北京 "+base+" 扫描",aliases=aliases);treated=resolve(raw,aliases=aliases)
            self.assertEqual((plain["film_model"],treated["film_model"]),(base,base+" · 除碳"))
            self.assertEqual((plain["film_icon"],treated["film_icon"]),("",""))
            self.assertEqual(resolve(raw,base,aliases=aliases),plain)
            self.assertEqual(resolve("",base+" · 除碳"),treated)
        aliases=marked_aliases([dict(name="测试 5294除碳",model_override="")])
        self.assertEqual(resolve("202407 152940",aliases=aliases)["film_model"],"")
        for ambiguous in ("胶卷 除碳","202407 除碳","5219 + 5207 除碳"):
            self.assertEqual(resolve(ambiguous)["film_model"],"")


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.rolls=[dict(id=i,name=name,month=m,hint=h,**resolve(name)) for i,(name,m,h) in enumerate((
            ("香港 5219","","2024-07"),("香港 5219除碳","2024-08",""),("HP5","","")),1)]
        self.photos=[dict(id=i,rid=rid,rating=rating,pending_rating=5,pending=["主题|大海"],hier=tags)
            for i,(rid,rating,tags) in enumerate(((1,5,["地点|香港","主题|街景","主题|大海","主题|大海"]),
                (1,0,["地点|香港"]),(2,4,["地点|香港","主题|街景"]),(2,3,["主题|大海"]),(3,0,[])),1)]

    def test_boolean_groups_overlap_and_multi_tag_counts(self):
        hk=rule("place","香港");high=rule("rating","4","ge");sea=rule("theme","大海")
        a=dict(join="all",rules=[hk,high]);b=dict(join="any",rules=[sea])
        spec=dict(panels.fresh(),join="any",groups=[a,b],dimension="theme")
        total,rows=panels.compute(spec,self.rolls,self.photos)
        self.assertEqual((total["n"],total["five"],total["average"]),(3,1,4))
        self.assertEqual({r["key"]:r["ids"] for r in rows},{"街景":[1,3],"大海":[1,4]})
        total,_=panels.compute(dict(spec,join="all"),self.rolls,self.photos);self.assertEqual(total["n"],1)
        a["join"]="any";total,_=panels.compute(spec,self.rolls,self.photos);self.assertEqual(total["n"],4)
        total,rows=panels.compute(dict(spec,roll_ids=[2]),self.rolls,self.photos)
        self.assertEqual((total["n"],total["rolls"],{i for row in rows for i in row["ids"]}),(2,1,{3,4}))
        self.assertEqual(panels.compute(dict(spec,roll_ids=[]),self.rolls,self.photos)[0]["n"],0)

    def test_distinct_models_with_their_own_filters_and_drilldown(self):
        s=dict(panels.fresh(),dimension="model",metric="five")
        _,models=panels.compute(s,self.rolls,self.photos)
        self.assertEqual(len(models),3);kodak=models[0]
        self.assertEqual((kodak["ids"],kodak["plot_ids"]),([1,2],[1]))
        for value,ids in (("5219",[1,2]),("5219除碳",[3,4])):
            spec=panels.stock_fields(dict(s,groups=[dict(join="all",rules=[rule("model",value)])]))
            _,rows=panels.compute(spec,self.rolls,self.photos);self.assertEqual([r["ids"] for r in rows],[ids])
        by_family=panels.compute(dict(s,dimension="kind"),self.rolls,self.photos)[1]
        self.assertEqual(next(r["ids"] for r in by_family if r["key"]==CINE),[1,2,3,4])
        total,rows=panels.compute(dict(s,metric="rate"),self.rolls,self.photos,4,False)
        self.assertEqual(len(rows),3);self.assertAlmostEqual(total["rate"],200/3)
        self.assertEqual(rows[0]["plot_ids"],[1])
        total,rows=panels.compute(dict(s,metric="rate"),self.rolls,self.photos,4,True)
        self.assertEqual(total["rate"],40);self.assertTrue(all(v["ids"]==v["plot_ids"] for v in rows))
        month=dict(s,chart="line",dimension="month",groups=[dict(join="all",rules=[rule("month","2024-07","eq")])])
        self.assertEqual(panels.compute(month,self.rolls,self.photos,hints=True)[0]["n"],2)
        self.assertEqual(panels.compute(month,self.rolls,self.photos,hints=False)[0]["n"],0)

    def test_cover_and_panel_survive_reopen_and_rescan(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);lib=Catalog(root)
            with lib.db() as c:
                for i,name in ((1,"5219 除碳"),(2,"HP5")):
                    c.execute("INSERT INTO roll(id,name,path) VALUES(?,?,?)",(i,name,str(root/name)))
                    c.execute("INSERT INTO photo(id,rid,name,rating,hier,flat) VALUES(?,?,?,5,'[]','[]')",(i,i,"a.jpg"))
            lib.set_cover(1,1);lib.set_first_favorite(2)
            lib.roll_notes(1,"2024-07","","","","","")
            spec=dict(panels.fresh(),chart="pie",metric="five",dimension="model")
            pid=lib.save_panel(None,"五星构成",spec)
            reloaded=Catalog(root);rolls,photos=reloaded.snapshot()
            self.assertEqual((rolls[0]["cover_pid"],rolls[0]["film_model"],reloaded.first_favorite()),(1,"Kodak VISION3 500T / 5219 · 除碳",2))
            self.assertEqual(reloaded.panels(),[dict(id=pid,name="五星构成",spec=spec)])
            with self.assertRaises(ValueError):reloaded.set_cover(1,2)
            with self.assertRaises(ValueError):reloaded.save_panel(None,"五星构成",spec)
            with self.assertRaises(ValueError):reloaded.save_panel(None,"未完成条件",dict(spec,groups=[dict(join="any",rules=[])]))
            reloaded.save_panel(pid,"按月回看",dict(spec,dimension="month",chart="line",metric="average"))
            self.assertEqual(lib.panels()[0]["name"],"按月回看")
            with lib.db() as c:c.execute("UPDATE photo SET listed=0 WHERE id=1")
            self.assertIsNone(lib.snapshot()[0][0]["cover_pid"])
            with self.assertRaises(ValueError):lib.set_first_favorite(1)
            lib.stage([2],rating=3)
            with self.assertRaises(ValueError):lib.set_first_favorite(2)
            reloaded.delete_panel(pid);reloaded.set_first_favorite(None)
            self.assertEqual(lib.panels(),[]);self.assertIsNone(lib.first_favorite())

    def test_old_manual_base_keeps_treatment_but_new_explicit_choice_wins(self):
        with tempfile.TemporaryDirectory() as d:
            lib=Catalog(d)
            with lib.db() as c:
                for rid,manual in ((1,"5219"),(2,"5219 未除碳"),(3,"5207")):
                    c.execute("INSERT INTO roll(id,path,name) VALUES(?,?,?)",(rid,str(rid),"5219除碳"))
                    c.execute("INSERT INTO roll_display(rid,model_override) VALUES(?,?)",(rid,manual))
                c.execute("PRAGMA user_version=0")
            upgraded=Catalog(d)
            names=lambda lib:[compact_model(r["film_model"]) for r in lib.snapshot()[0]]
            self.assertEqual(names(upgraded),["5219 · 除碳","5219","5207"])
            upgraded.roll_notes(1,"","","","","5219","")
            self.assertEqual(names(Catalog(d)),["5219","5219","5207"])
            upgraded.roll_notes(1,"","","","","","")
            self.assertEqual(names(upgraded)[0],"5219 · 除碳")

    def test_saved_version_panel_from_previous_build_reopens_and_remains_editable(self):
        with tempfile.TemporaryDirectory() as d:
            lib=Catalog(d);name=resolve("5219除碳")["film_model"]
            old=dict(panels.fresh(),dimension="version",chart="pie",metric="five",groups=[
                dict(join="all",rules=[rule("version",name),rule("kind",CINE)])])
            old.pop("roll_ids")
            with lib.db() as c:c.execute("INSERT INTO stat_panel(name,spec) VALUES(?,?)",("旧面板",json.dumps(old)))
            panel=lib.panels()[0];spec=panel["spec"];panels.validate(spec)
            self.assertEqual(spec["dimension"],"model")
            self.assertIsNone(spec["roll_ids"])
            self.assertEqual(spec["groups"][0]["rules"],[rule("model",name),rule("kind",CINE)])
            self.assertEqual(panels.compute(spec,self.rolls,self.photos)[1][0]["ids"],[3,4])
            lib.save_panel(panel["id"],"改名",spec);self.assertEqual(lib.panels()[0]["spec"],spec)


if __name__=="__main__":unittest.main()
