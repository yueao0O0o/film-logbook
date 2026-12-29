import argparse

from PySide6.QtCore import QEvent,QTimer
from PySide6.QtWidgets import QApplication
from desktop import __version__, appearance
from desktop.catalog import Catalog, default_root, resource
from desktop.preview_profile import preview_root
from desktop.studio import setup
from desktop.window import Window


class FilmApplication(QApplication):
    def event(self,event):
        if event.type()==QEvent.Quit and (window:=getattr(self,"background_window",None)):
            if not window.prepare_quit():
                event.ignore();return True
        return super().event(event)


def application():
    app=QApplication.instance() or FilmApplication([])
    setup(app)
    app.setApplicationVersion(__version__)
    return app


def main():
    parser=argparse.ArgumentParser();parser.add_argument("--data");parser.add_argument("--exiftool")
    parser.add_argument("--smoke-test",action="store_true")
    parser.add_argument("--check-install",action="store_true")
    args,_=parser.parse_known_args()
    preview=resource("local-preview").is_file()
    lib=Catalog(args.data or (preview_root(default_root()) if preview else None),args.exiftool)
    if args.check_install:
        import onnxruntime as ort
        import numpy as np
        assert lib.exif_run(["-ver"]).strip()
        session=ort.InferenceSession(str(resource("mobilenetv2-12.onnx")),providers=["CPUExecutionProvider"])
        assert session.run(None,{session.get_inputs()[0].name:np.zeros((1,3,224,224),np.float32)})[0].shape==(1,1000)
        return 0
    app=application();window=Window(lib);window.enable_background()
    if preview:window.setWindowTitle("胶片手记 · 本地验证片库")
    window.show()
    if args.smoke_test:
        # Render both appearances from the packaged app without changing saved preferences.
        window.show_stats();window.grab()
        appearance.apply_theme(app,"light" if appearance.theme().mode=="dark" else "dark")
        window.grab();window.quick("missing")
        first=next((p for p in window.photos if p["missing"]),None)
        if first:window.edit([first["id"]])
        QTimer.singleShot(300,app.quit)
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
