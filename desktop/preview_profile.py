"""Seed the side-by-side local test app once, without upgrading the release app's database."""
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def preview_root(live):
    live=Path(live);dest=live.with_name(live.name+"-Preview")
    if dest.exists() or not (live/"catalog.sqlite3").is_file():return dest
    with tempfile.TemporaryDirectory(dir=live.parent,prefix=".film-preview-") as td:
        stage=Path(td)/"profile";previews=stage/"previews";previews.mkdir(parents=True)
        with closing(sqlite3.connect((live/"catalog.sqlite3").as_uri()+"?mode=ro",uri=True)) as src, \
             closing(sqlite3.connect(stage/"catalog.sqlite3")) as dst:src.backup(dst)
        for path in (live/"previews").glob("*.jpg"):
            if not path.stem.isdigit():continue
            # The catalog replaces preview files atomically; it never mutates their contents in place.
            try:os.link(path,previews/path.name)
            except OSError:
                if path.is_file():shutil.copy2(path,previews/path.name)
        if not dest.exists():stage.rename(dest)
    return dest
