import os
import tempfile
import threading
import unittest

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
from PySide6.QtCore import QTimer
from desktop.catalog import Catalog
from desktop.window import Window
from film_desktop import application


class BackgroundTests(unittest.TestCase):
    def test_close_preserves_queue_and_job_then_explicit_quit_exits(self):
        app=application();policy=app.quitOnLastWindowClosed();state={};release=threading.Event()
        with tempfile.TemporaryDirectory() as root:
            w=Window(Catalog(root));w.enable_background();w.show();w.quick("missing")
            def finish(_):
                state["completed"]=True
                w.restore_window();state["restored"]=w.isVisible() and not w.isMinimized() and w._quick=="missing"
                next(a for a in w.settings_btn.menu().actions() if a.text()=="退出胶片手记").trigger()
            def close_during_job():
                w.run_job("test",lambda:release.wait(3),finish,browsable=True)
                w.close();state["background"]=not w.isVisible() or w.isMinimized()
                state["running"]=w.job.isRunning()
                QTimer.singleShot(25,try_quit)
            def try_quit():
                w.quit_app();state["protected"]=not w.quitting
                w.close();release.set()
            guard=QTimer();guard.setSingleShot(True);guard.timeout.connect(lambda:app.exit(7));guard.start(4000)
            QTimer.singleShot(0,close_during_job)
            try:
                self.assertEqual(app.exec(),0)
                self.assertEqual(state,dict(background=True,running=True,protected=True,completed=True,restored=True))
            finally:
                guard.stop();release.set();del app.background_window
                app.setQuitOnLastWindowClosed(policy);w.deleteLater();app.processEvents()
