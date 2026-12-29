"""Build an offline contact sheet from one or more local Lightroom JPEG folders."""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageCms, ImageOps


WEB = Path(__file__).resolve().parents[1] / "trial"
META = ("XMP-lr:HierarchicalSubject", "XMP-dc:Subject", "IPTC:Keywords",
        "XMP-xmp:Rating", "ExifIFD:DateTimeOriginal", "XMP-exif:DateTimeOriginal")


def strings(value):
    return [v for v in (value if isinstance(value, list) else [value])
            if isinstance(v, str) and v.strip()]


def preview_bytes(path):
    with Image.open(path) as image:
        profile = image.info.get("icc_profile")
        image.draft("RGB", (960, 960))
        picture = ImageOps.exif_transpose(image)
        picture.thumbnail((960, 960), Image.Resampling.LANCZOS)
        if profile:
            try:
                picture = ImageCms.profileToProfile(
                    picture, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                    ImageCms.createProfile("sRGB"), outputMode="RGB")
            except ImageCms.PyCMSError:
                picture = picture.convert("RGB")
        else:
            picture = picture.convert("RGB")
        picture.info.clear()
        encoded = io.BytesIO()
        picture.save(encoded, format="JPEG", quality=80)
    return encoded.getvalue()


def thumbnail(path):
    return "data:image/jpeg;base64," + base64.b64encode(preview_bytes(path)).decode("ascii")


_MONTH = r"((?:19|20)\d{2})[-_. ]?(0[1-9]|1[0-2])(?!\d)"
_PERIOD = re.compile(r"^"+_MONTH+r"(?:\s*[-–—~～至到]\s*"+_MONTH+r")?")


def folder_clues(name):
    period = _PERIOD.match(name)
    start = f"{period[1]}-{period[2]}" if period else ""
    end = f"{period[3]}-{period[4]}" if period and period[3] else ""
    equipment = re.search(r"诺日士|哈苏|noritsu|hasselblad", name, re.IGNORECASE)
    return start, end if end>start else "", equipment.group() if equipment else ""


def folder_hints(name):
    start,_,equipment=folder_clues(name)
    return start,equipment


def read_roll(folder, executable):
    paths = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg"))
    if not paths:
        raise ValueError(f"此目录没有 JPG：{folder}")
    cmd = [executable, "-j", "-n", "-G1", "-s", "-charset", "filename=UTF8",
           "-ext", "jpg", "-ext", "jpeg", *["-" + tag for tag in META], str(folder)]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    records = {Path(row["SourceFile"]).resolve(): row for row in json.loads(raw)}
    photos = []
    for path in paths:
        row = records.get(path.resolve())
        if row is None or any(k.split(":")[-1] == "Error" for k in row):
            raise ValueError(f"未能读取文件元数据：{path}")
        rating = row.get("XMP-xmp:Rating")
        photos.append({
            "name": path.name, "rating": rating if rating in (1, 2, 3, 4, 5) else None,
            "hierarchy": strings(row.get("XMP-lr:HierarchicalSubject")),
            "flat": list(dict.fromkeys(strings(row.get("XMP-dc:Subject")) + strings(row.get("IPTC:Keywords")))),
            "shotAt": row.get("ExifIFD:DateTimeOriginal") or row.get("XMP-exif:DateTimeOriginal"),
            "preview": thumbnail(path),
        })
    month, equipment = folder_hints(folder.name)
    return {
        "id": hashlib.sha256(os.path.normcase(str(folder)).encode("utf-8")).hexdigest()[:24],
        "name": folder.name, "photos": photos,
        "monthHint": month, "deviceHint": equipment,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path, help="每个输入目录视作一卷，只读其直属 JPG")
    parser.add_argument("-o", "--output", required=True, type=Path, help="新建的离线 .html 文件")
    parser.add_argument("--exiftool", default=shutil.which("exiftool"))
    args = parser.parse_args()
    if not args.exiftool:
        parser.error("请安装 ExifTool，或用 --exiftool 指定其可执行文件")
    folders = list(dict.fromkeys(p.expanduser().resolve(strict=True) for p in args.folders))
    output = args.output.expanduser().resolve()
    if output.suffix.lower() != ".html" or output.exists():
        parser.error("输出必须是尚不存在的 .html 文件")
    if any(not p.is_dir() or p in output.parents for p in folders):
        parser.error("请输入胶卷目录，输出文件须放在原片目录之外")
    rolls = []
    for folder in folders:
        roll = read_roll(folder, args.exiftool)
        rolls.append(roll)
        print(f"{folder.name}: {len(roll['photos'])} 张", flush=True)
    payload = json.dumps(rolls, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = html.replace("/* TRIAL_STYLE */", (WEB / "style.css").read_text(encoding="utf-8"))
    html = html.replace("/* TRIAL_JS */", (WEB / "workbench.js").read_text(encoding="utf-8"))
    html = html.replace("<!-- TRIAL_DATA -->", payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        handle.write(html)
    print(f"{output} ({output.stat().st_size / 1024**2:.1f} MiB)")


if __name__ == "__main__":
    main()
