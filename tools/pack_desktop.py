"""Bundle the native client and its offline model on the target OS."""
import argparse
import hashlib
import os
import plistlib
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

MODEL_URL = "https://media.githubusercontent.com/media/onnx/models/main/validated/vision/classification/mobilenet/model/mobilenetv2-12.onnx"
DIGEST = "c0c3f76d93fa3fd6580652a45618618a220fced18babf65774ed169de0432ad5"
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from desktop import __version__


def bundle_icon(folder):
    from PIL import Image
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from desktop.studio import MARK
    side=1024
    image=QImage(side,side,QImage.Format_ARGB32_Premultiplied);image.fill(Qt.transparent)
    renderer=QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 26 26">{MARK}</svg>'.encode())
    p=QPainter(image);renderer.render(p);p.end()
    png=folder/"aperture.png";image.save(str(png))
    icon=png.with_suffix(".icns" if sys.platform=="darwin" else ".ico")
    with Image.open(png) as source:source.save(icon)
    return icon


def windows_version(folder):
    parts=tuple(map(int,__version__.split(".")))+(0,)
    strings={"FileDescription":"胶片手记 · Film Logbook","FileVersion":__version__,
             "ProductName":"Film Logbook","ProductVersion":__version__,
             "OriginalFilename":"Film-Logbook-Windows-x64.exe"}
    info=", ".join(f"StringStruct({k!r}, {v!r})" for k,v in strings.items())
    body=(f"VSVersionInfo(ffi=FixedFileInfo(filevers={parts},prodvers={parts},mask=63,flags=0,OS=262148,"
          f"fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[{info}])]),"
          "VarFileInfo([VarStruct('Translation',[1033,1200])])])")
    path=folder/"version.txt";path.write_text(body,encoding="utf-8");return path


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exiftool",required=True,type=Path,help="Official exiftool script or Windows exiftool.exe")
    ap.add_argument("--model",type=Path,help="Verified mobilenetv2-12.onnx; downloads the public weights when omitted")
    ap.add_argument("--output",required=True,type=Path,help="New or empty distribution directory")
    ap.add_argument("--local-preview",action="store_true",help="Build a side-by-side app with a separate catalog")
    args=ap.parse_args();out=args.output.resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):ap.error("请选择空输出目录")
    exe=args.exiftool.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="filmlog-package-") as td:
        tmp=Path(td)
        model=args.model or tmp/"mobilenetv2-12.onnx"
        if not args.model:urllib.request.urlretrieve(MODEL_URL,model)
        if hashlib.sha256(model.read_bytes()).hexdigest()!=DIGEST or model.name!="mobilenetv2-12.onnx":
            ap.error("视觉模型版本或文件名不匹配")
        support="exiftool_files" if os.name=="nt" else "lib"
        name="胶片手记验证版" if args.local_preview else "胶片手记"
        args_pack=[sys.executable,"-m","PyInstaller","--windowed","--onefile" if os.name=="nt" else "--onedir","--name",name,
            "--distpath",str(out),"--workpath",str(tmp/"work"),"--specpath",str(tmp),
            "--add-data",f"{model.resolve()}:vendor","--add-data",f"{exe}:vendor",
            "--add-data",f"{(exe.parent/support).resolve(strict=True)}:vendor/{support}",
            "--add-data",f"{PROJECT/'docs'/'desktop-notices.md'}:vendor",
            "--copy-metadata","onnxruntime","--collect-binaries","onnxruntime"]
        if args.local_preview:
            marker=tmp/"local-preview";marker.touch();args_pack+=["--add-data",f"{marker}:vendor"]
        if os.name!="nt" and (exe.parent/"README").is_file():
            args_pack+=["--add-data",f"{exe.parent/'README'}:vendor/exiftool-notice"]
        if sys.platform=="darwin" or os.name=="nt":args_pack+=["--icon",str(bundle_icon(tmp))]
        if sys.platform=="darwin":args_pack+=["--osx-bundle-identifier","org.filmlogbook.desktop"+(".preview" if args.local_preview else "")]
        if os.name=="nt":args_pack+=["--version-file",str(windows_version(tmp))]
        subprocess.run(args_pack+[str(PROJECT/"film_desktop.py")],check=True,cwd=PROJECT)
        if sys.platform=="darwin":
            app=out/(name+".app");info=app/"Contents/Info.plist"
            values=plistlib.loads(info.read_bytes())
            values.update(CFBundleVersion=__version__,CFBundleShortVersionString=__version__)
            info.write_bytes(plistlib.dumps(values))
            subprocess.run(["codesign","--force","--sign","-",str(app)],check=True)
            subprocess.run(["codesign","--verify","--deep","--strict",str(app)],check=True)


if __name__=="__main__":main()
