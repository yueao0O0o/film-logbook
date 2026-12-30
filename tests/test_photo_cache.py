import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PIL import Image
from PySide6.QtCore import QPoint,QPointF,QSettings,Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from desktop import appearance,pictures
from desktop.cache_settings import CacheSettings
from desktop.catalog import Catalog,sig
from desktop.preview_cache import MIB
from desktop.window import Window
from film_desktop import application
from tools.make_trial import preview_bytes


def add_frame(lib,rid,folder,name,color,dims=(1200,800),orientation=1):
    p=folder/name;exif=Image.Exif();exif[274]=orientation
    Image.new("RGB",dims,color).save(p,exif=exif)
    with lib.db() as c:
        pid=c.execute("INSERT INTO photo(rid,name,source_path,size,stamp,hier,flat) VALUES(?,?,?,?,?,'[]','[]')",
                      (rid,name,str(p),*sig(p))).lastrowid
    lib.thumb(pid).write_bytes(preview_bytes(p));return pid,p


class DiskPreviewTests(unittest.TestCase):
    def test_limit_manual_clear_rebuild_and_offline_draft_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=Catalog(root/"cat");rid=lib.create_roll("自选");disk=lib.preview_cache
            a,pa=add_frame(lib,rid,root,"a.jpg","blue");b,pb=add_frame(lib,rid,root,"b.jpg","red")
            z,pz=add_frame(lib,rid,root,"z.jpg","green");lib.stage([b],["主题|草稿"]);pb.rename(root/"moved.jpg")
            before=pa.read_bytes();backup=lib.root/"backups/test.jpg";backup.parent.mkdir();backup.write_bytes(before)
            touch=lib.thumb(a).stat();os.utime(lib.thumb(a),ns=(1,touch.st_mtime_ns))
            original_preview=lib.thumb(a).read_bytes();os.utime(lib.thumb(a),ns=(1,touch.st_mtime_ns))
            disk.limit=lib.thumb(b).stat().st_size+lib.thumb(z).stat().st_size
            info=disk.maintain();self.assertFalse(lib.thumb(a).exists());self.assertLessEqual(info["used"],disk.limit)
            info=disk.maintain("clear");self.assertTrue(lib.thumb(b).exists());self.assertEqual((info["removed"],info["protected"]),(1,1))
            lim=lib.thumb(b).stat().st_size;disk.limit=lim
            rows={p["id"]:p for p in lib.snapshot()[1]}
            self.assertEqual(disk.material(rows[a]),original_preview);self.assertFalse(lib.thumb(a).exists())
            disk.limit=1024*1024;self.assertEqual(disk.material(rows[a]),original_preview);self.assertTrue(lib.thumb(a).exists())
            self.assertTrue(rows[b]["offline"]);self.assertEqual(rows[b]["pending"],["主题|草稿"])
            self.assertEqual(backup.read_bytes(),before);self.assertEqual(pa.read_bytes(),before)

    @unittest.skipUnless(os.environ.get("FILMLOG_TEST_EXIF") or shutil.which("exiftool"),"requires ExifTool")
    def test_relink_checks_preview_identity_after_eviction_even_if_timestamp_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"卷";folder.mkdir();image=folder/"1.jpg"
            Image.new("RGB",(120,80),"red").save(image);lib=Catalog(root/"cat",os.environ.get("FILMLOG_TEST_EXIF"))
            rid=lib.scan(folder)[0];self.assertEqual(lib.preview_cache.maintain("clear")["removed"],1)
            self.assertEqual(lib.scan(folder)[2],0)
            correct=root/"新位置";folder.rename(correct);os.utime(correct/"1.jpg",ns=(1_700_000_000_000_000_000,)*2)
            wrong=root/"同名";wrong.mkdir();Image.new("RGB",(120,80),"blue").save(wrong/"1.jpg")
            with self.assertRaisesRegex(ValueError,"同名文件"):lib.relink_folder(rid,wrong)
            self.assertEqual(lib.relink_folder(rid,correct),1);self.assertFalse(lib.snapshot()[1][0]["offline"])


class PhotoLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=application()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.prefs=patch.object(appearance,"preferences",lambda:QSettings(str(self.root/"settings.ini"),QSettings.IniFormat));self.prefs.start()
        self.lib=Catalog(self.root/"cat");rid=self.lib.create_roll("胶卷")
        self.a,self.pa=add_frame(self.lib,rid,self.root,"01.jpg","red",(3000,2000))
        self.b,self.pb=add_frame(self.lib,rid,self.root,"02.jpg","blue",(3000,2000),6)
        self.w=Window(self.lib);self.w.resize(1500,1100);self.w.show();self.w.open_gallery(rid)
        self.motion=self.app.property("reduceMotion");self.app.setProperty("reduceMotion",True)

    def tearDown(self):
        self.w.pictures.cancel_detail();self.w.hide()
        for pool in (self.w.pictures.pool,self.w.pictures.detail_pool,self.w.pictures.service_pool):pool.waitForDone(3000)
        self.app.processEvents();self.w.close();self.w.deleteLater();self.app.processEvents()
        self.app.setProperty("reduceMotion",self.motion);self.prefs.stop();self.tmp.cleanup()

    def until(self,predicate):
        end=time.monotonic()+4
        while not predicate() and time.monotonic()<end:
            self.app.processEvents();time.sleep(.004)
        self.assertTrue(predicate())

    def test_async_loupe_orientation_stale_result_and_offline_fallback(self):
        w=self.w;v=w.loupe;entered=threading.Event();release=threading.Event();decode=pictures.read_image
        def slow(path,bounds):
            if str(path)==str(self.pa):
                self.assertNotEqual(threading.get_ident(),main);entered.set();release.wait(3)
            return decode(path,bounds)
        main=threading.get_ident()
        with patch.object(pictures,"read_image",slow):
            try:
                w.detail(self.a);self.until(entered.is_set);self.until(lambda:not v.pix.isNull())
                old=v.image_token;v.advance(1);self.assertNotEqual(old,v.image_token)
            finally:release.set()
            self.until(lambda:v.original)
        self.assertGreater(v.pix.height(),v.pix.width());self.assertGreater(v.pix.height(),960)
        color=v.pix.toImage().pixelColor(5,5);self.assertGreater(color.blue(),color.red())
        self.assertIn("原片",v.position.text());self.assertTrue(v.testAttribute(Qt.WA_OpaquePaintEvent))
        v.leave(immediate=True);self.pb.rename(self.root/"lost.jpg");w.reload();w.detail(self.b)
        self.until(lambda:v.pix.height()==960);self.assertFalse(v.original);self.assertIn("离线预览",v.position.text())
        self.assertTrue(v.locate_btn.isVisible())

    def test_wheel_anchor_drag_resolution_and_zoom_reset(self):
        w=self.w;v=w.loupe;w.detail(self.a);self.until(lambda:v.original)
        start=v.image_rect();point=start.topLeft()+QPointF(start.width()*.38,start.height()*.44);initial=v.pix.width()
        def wheel(angle=0,pixels=0,modifier=Qt.ControlModifier):
            event=QWheelEvent(point,QPointF(v.mapToGlobal(point.toPoint())),QPoint(0,pixels),QPoint(0,angle),
                              Qt.NoButton,modifier,Qt.ScrollUpdate,False)
            self.app.sendEvent(v,event)
        def coords():
            rect=v.image_rect();return ((point.x()-rect.left())/rect.width(),(point.y()-rect.top())/rect.height())
        wheel(120,modifier=Qt.NoModifier);self.assertEqual(v.zoom_factor,1)
        anchor=coords();wheel(240);wheel(pixels=65)
        self.assertGreater(v.zoom_factor,1.8)
        for a,b in zip(anchor,coords()):self.assertAlmostEqual(a,b)
        self.until(lambda:v.pix.width()>initial)
        self.assertLessEqual(v.image_key[1][0]*v.image_key[1][1],v.MAX_PIXELS)
        before=v.image_rect();pos=point.toPoint()
        QTest.mousePress(v,Qt.LeftButton,pos=pos);QTest.mouseMove(v,pos+QPoint(37,28))
        QTest.mouseRelease(v,Qt.LeftButton,pos=pos+QPoint(37,28))
        self.assertAlmostEqual(v.image_rect().left()-before.left(),37)
        self.assertAlmostEqual(v.image_rect().top()-before.top(),28)
        factor=v.zoom_factor;token=v.image_token;QTest.keyClick(v,Qt.Key_Z)
        self.assertEqual((v.zoom_factor,v.pan),(1,QPointF()));QTest.qWait(90)
        self.assertEqual(v.image_token,token)  # fit reuses the already sharp photo
        QTest.keyClick(v,Qt.Key_Z);self.assertAlmostEqual(v.zoom_factor,factor)
        QTest.keyClick(v,Qt.Key_4);self.assertEqual(v.zoom_factor,factor)
        wheel(2400);self.assertEqual(v.zoom_factor,v.MAX_ZOOM)
        QTest.keyClick(v,Qt.Key_Right);self.assertEqual((v.zoom_factor,v.pan),(1,QPointF()))
        self.until(lambda:v.original);self.assertGreater(v.pix.height(),v.pix.width())

    def test_offline_zoom_does_not_decode_again_or_expose_empty_edges(self):
        w=self.w;v=w.loupe;self.pa.rename(self.root/"moved.jpg");w.reload();w.detail(self.a)
        self.until(lambda:v.pix.width()==960);token=v.image_token
        room=v.image_room();v.zoom_at(5,room.center())
        p=room.center().toPoint();QTest.mousePress(v,Qt.LeftButton,pos=p)
        QTest.mouseMove(v,p+QPoint(6500,6000));QTest.mouseRelease(v,Qt.LeftButton,pos=p+QPoint(6500,6000))
        rect=v.image_rect();self.assertAlmostEqual(rect.left(),room.left());self.assertAlmostEqual(rect.top(),room.top())
        QTest.qWait(100);self.assertEqual(v.image_token,token);self.assertIn("离线预览",v.position.text())
        v.zoom_at(.1,room.center());self.assertEqual(v.zoom_factor,1);self.assertEqual(v.pan,QPointF())

    def test_settings_apply_persist_and_clear_only_regenerable_files(self):
        w=self.w;w.home();self.pb.rename(self.root/"lost.jpg");w.reload()
        d=CacheSettings(w,w.pictures);d.show();self.until(lambda:"当前占用" in d.usage.text())
        d.memory.setValue(96);d.disk.setValue(128);QTest.mouseClick(d.save,Qt.LeftButton)
        self.until(lambda:"已生效" in d.status.text());self.assertEqual(w.pictures.limit,96*MIB)
        self.assertEqual(appearance.preferences().value("thumbnailDiskMiB",type=int),128)
        w.hide();QTest.mouseClick(d.clear,Qt.LeftButton);self.until(lambda:"已清理" in d.status.text())
        self.assertEqual(w.pictures.cost,0);self.assertFalse(self.lib.thumb(self.a).is_file());self.assertTrue(self.lib.thumb(self.b).is_file())
        second=pictures.Pictures(Catalog(self.lib.root));self.assertEqual((second.limit,second.library.preview_cache.limit),(96*MIB,128*MIB))
        d.close();d.deleteLater()

    def test_repaints_share_a_worker_and_old_reads_cannot_refill_a_cleared_cache(self):
        w=self.w;cache=w.pictures
        self.until(lambda:not cache.active and bool(cache.items));cache.clear_memory()
        started=threading.Event();release=threading.Event();calls=[];read=pictures.read_image
        def slow(path,bounds):
            if str(path)==str(self.lib.thumb(self.a)):
                calls.append((threading.get_ident(),bounds));started.set();release.wait(3)
            return read(path,bounds)
        with patch.object(pictures,"read_image",slow):
            try:
                w.wall.viewport().update();self.until(started.is_set)
                for _ in range(3):w.wall.viewport().repaint()
                self.assertEqual(len(calls),1);self.assertNotEqual(calls[0][0],threading.get_ident())
                self.assertLess(max(calls[0][1]),960)
                cache.clear_memory();w.show_stats()
            finally:release.set()
            self.until(lambda:not cache.active)
        self.assertEqual(cache.cost,0);self.assertFalse(cache.items)
