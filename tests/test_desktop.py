import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from PIL import Image
from desktop.catalog import Catalog, detail_values, groups, measures


class MetricTests(unittest.TestCase):
    def test_unrated_denominator_and_multi_theme(self):
        photos=[dict(id=1,rating=5,hier=["主题|建筑","主题|街头","主题|街头"]),
                dict(id=2,rating=0,hier=["主题|街头"]),dict(id=3,rating=3,hier=["地点|上海"])]
        m=measures(photos)
        self.assertEqual((m["n"],m["rated"],m["average"],m["five"],m["good"],m["denom"]),(3,2,4,1,1,2))
        self.assertAlmostEqual(measures(photos,4,True)["rate"],100/3)
        self.assertEqual({k:len(v) for k,v in groups(photos,"主题").items()},{"街头":2,"建筑":1,None:1})
        self.assertIsNone(measures([photos[1]])["rate"])

    def test_existing_archive_keeps_digitalization_device_separate_from_shooting_camera(self):
        with tempfile.TemporaryDirectory() as directory:
            with closing(sqlite3.connect(Path(directory)/"catalog.sqlite3")) as c, c:
                c.executescript("""CREATE TABLE roll(id INTEGER PRIMARY KEY,path TEXT UNIQUE,name TEXT,month TEXT DEFAULT '',
                    process TEXT DEFAULT '',method TEXT DEFAULT '',device TEXT DEFAULT '');
                    INSERT INTO roll(id,path,name,method,device) VALUES(1,'offline','202407 哈苏','相机翻拍','Hasselblad');
                    PRAGMA user_version=1;""")
            lib=Catalog(directory)
            with lib.db() as c:
                c.execute("INSERT INTO photo(rid,name,rating,hier,flat) VALUES(1,'01.jpg',0,'[\"主题| \"]','[\"相机\",\"地点\"]')")
            rolls,photos=lib.snapshot()
            self.assertEqual((rolls[0]["device"],rolls[0]["shooting_camera"]),("Hasselblad",""))
            self.assertEqual(photos[0]["missing"],("主题","胶片类型","拍摄相机","地点","评分"))
            lib.roll_notes(1,"","","相机翻拍","Hasselblad","","黑白胶卷","Leica M6")
            lib.roll_notes(1,"2024-07","","相机翻拍","Hasselblad")
            rolls,photos=Catalog(directory).snapshot()
            self.assertEqual((detail_values(photos[0],rolls[0],"胶片类型"),detail_values(photos[0],rolls[0],"拍摄相机")),
                             (["黑白胶卷"],["Leica M6"]))
            self.assertEqual(photos[0]["missing"],("主题","地点","评分"))
            self.assertEqual((photos[0]["pending"],photos[0]["pending_rating"]),([],-1))


@unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"),"requires ExifTool")
class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        base=Path(self.tmp.name);self.folder=base/"2025-04 测试卷";self.folder.mkdir()
        self.lib=Catalog(base/"data",os.environ.get("FILMLOG_TEST_EXIF"))
        self.path=self.folder/"一张.jpg"
        Image.new("RGB",(64,48),(70,30,100)).save(self.path)
        self.lib.exif_run(["-overwrite_original","-IPTC:CodedCharacterSet=UTF8","-XMP-lr:HierarchicalSubject=地点|上海",
            "-XMP-dc:Subject=上海","-IPTC:Keywords=上海","-XMP-dc:Rights=保留版权","-XMP-xmp:Rating=3",str(self.path)])
        self.lib.scan(self.folder)
        self.pid=self.lib.snapshot()[1][0]["id"]

    def tearDown(self):self.tmp.cleanup()

    def test_batch_draft_then_verified_write(self):
        original=self.path.read_bytes()
        self.lib.stage([self.pid,self.pid],["主题|街头","主题|街头"],5)
        self.assertEqual(self.lib.scan(self.folder)[2],0)
        p=self.lib.snapshot()[1][0]
        self.assertEqual((p["pending"],p["rating"],p["pending_rating"]),(["主题|街头"],3,5))
        self.assertEqual(original,self.path.read_bytes())
        self.assertTrue(self.lib.write_one(self.pid))
        p=self.lib.snapshot()[1][0]
        self.assertEqual((p["pending"],p["pending_rating"],p["rating"]),([],-1,5))
        self.assertEqual(set(p["hier"]),{"地点|上海","主题|街头"})
        backups=list((self.lib.root/"backups").rglob("*.jpg"))
        self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),original)
        with Image.open(backups[0]) as img,Image.open(self.path) as output:
            self.assertEqual(img.tobytes(),output.tobytes())
        self.assertIn("保留版权",self.lib.exif_run(["-s3","-XMP-dc:Rights",str(self.path)]).decode("utf-8"))

    def test_external_change_preserves_draft_and_original(self):
        self.lib.stage([self.pid],["主题|街头"])
        self.lib.exif_run(["-overwrite_original","-XMP-xmp:Rating=1",str(self.path)])
        digest=hashlib.sha256(self.path.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):self.lib.write_one(self.pid)
        self.assertEqual(digest,hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(self.lib.snapshot()[1][0]["pending"],["主题|街头"])
        self.assertEqual(self.lib.scan(self.folder)[2],1)
        self.assertTrue(self.lib.write_one(self.pid))
        self.assertEqual(self.lib.snapshot()[1][0]["rating"],1)

    def test_rescanned_lightroom_branches_follow_metadata_and_keep_drafts_out_of_statistics(self):
        from desktop.tag_filters import tag_index
        self.lib.exif_run(["-overwrite_original","-XMP-lr:HierarchicalSubject+=拍摄机器|尼康|F2",str(self.path)])
        self.lib.scan(self.folder);self.lib.stage([self.pid],["拍摄机器|宾得|MX"])
        ps=self.lib.snapshot()[1]
        self.assertEqual(tag_index(ps)["拍摄机器"],{"尼康":{self.pid},"尼康|F2":{self.pid}})
        self.assertIn("宾得",tag_index(ps,True)["拍摄机器"])
        self.lib.exif_run(["-overwrite_original","-XMP-lr:HierarchicalSubject=拍摄机器|佳能|A-1",str(self.path)])
        self.lib.scan(self.folder);ps=self.lib.snapshot()[1]
        self.assertEqual(tag_index(ps)["拍摄机器"],{"佳能":{self.pid},"佳能|A-1":{self.pid}})
        self.lib.write_one(self.pid)
        self.assertIn("宾得|MX",tag_index(self.lib.snapshot()[1])["拍摄机器"])

    def test_five_fields_use_effective_drafts_then_verified_file_values(self):
        self.lib.exif_run(["-overwrite_original","-IFD0:Model=Frontier scanner",str(self.path)])
        self.lib.scan(self.folder);original=self.path.read_bytes()
        before=self.lib.snapshot()[1][0]
        self.assertEqual(before["missing"],("主题","胶片类型","拍摄相机"))
        tags=["主题|街头","胶卷|自装实验卷","相机|Nikon F2"]
        self.lib.stage([self.pid],tags,0)
        self.assertEqual(self.lib.snapshot()[1][0]["missing"],("评分",))
        self.lib.discard([self.pid])
        self.assertEqual(self.lib.snapshot()[1][0]["missing"],before["missing"])
        self.lib.stage([self.pid],tags,5)
        self.assertEqual(Catalog(self.lib.root).snapshot()[1][0]["missing"],())
        self.assertEqual(self.path.read_bytes(),original)
        self.assertTrue(self.lib.write_one(self.pid));self.assertEqual(self.lib.scan(self.folder)[2],0)
        rolls,photos=self.lib.snapshot();p=photos[0]
        self.assertEqual((p["missing"],p["pending"],p["pending_rating"],p["rating"]),((),[],-1,5))
        self.assertEqual(set(p["hier"]),{"地点|上海",*tags})
        self.lib.roll_notes(p["rid"],"","","扫描","Frontier","5219除碳","","Leica M6")
        rolls,photos=self.lib.snapshot()
        self.assertTrue(detail_values(photos[0],rolls[0],"胶片类型")[0].endswith("5219 · 除碳"))
        self.assertEqual(detail_values(photos[0],rolls[0],"拍摄相机"),["Nikon F2"])


if __name__=="__main__":unittest.main()
