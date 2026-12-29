"""Suggest only existing subject labels by looking for similar confirmed photographs."""
import os
from pathlib import Path

from .catalog import labels, resource

REV = "mobilenetv2-12:center224:class-scores-centered-l2:v1"


def vectors(library, photos, model=None):
    import numpy as np
    from PIL import Image, ImageOps

    with library.db() as c:
        cached = {r["pid"]:(r["stamp"],r["vector"]) for r in c.execute(
            "SELECT pid,stamp,vector FROM feature WHERE revision=?", (REV,))}
    ready = {p["id"]:np.frombuffer(cached[p["id"]][1], dtype="<f4") for p in photos
             if p["id"] in cached and p["stamp"] == cached[p["id"]][0]}
    missing = [p for p in photos if p["id"] not in ready]
    if not missing:
        return ready
    import onnxruntime as ort
    path = Path(model or os.environ.get("FILMLOG_MODEL") or resource("mobilenetv2-12.onnx"))
    if not path.is_file():
        raise ValueError("尚未安装本地视觉模型，仍可从片库已有主题中手动选标")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path),options,providers=["CPUExecutionProvider"])
    mean = np.array([.485,.456,.406],dtype=np.float32)
    std = np.array([.229,.224,.225],dtype=np.float32)
    for offset in range(0,len(missing),8):
        batch = missing[offset:offset+8]
        images = []
        for photo in batch:
            with Image.open(library.preview_cache.for_pillow(photo)) as im:
                cut = ImageOps.fit(im.convert("RGB"),(256,256),Image.Resampling.BILINEAR).crop((16,16,240,240))
                rgb = np.asarray(cut,dtype=np.float32)/255
                images.append(((rgb-mean)/std).transpose(2,0,1))
        result = session.run(None,{session.get_inputs()[0].name:np.stack(images)})[0]
        result -= result.mean(axis=1,keepdims=True)
        result /= np.maximum(np.linalg.norm(result,axis=1,keepdims=True),1e-9)
        with library.db() as c:
            for p,vec in zip(batch,result):
                ready[p["id"]] = vec
                c.execute("INSERT OR REPLACE INTO feature VALUES(?,?,?,?)",(p["id"],REV,p["stamp"],vec.astype("<f4").tobytes()))
    return ready


def suggest(target, references, features, ignore_existing=True):
    # Scores are image similarity, never advertised as calibrated probabilities.
    ranked = []
    for row in references:
        tags = labels(row,"主题")
        if row["id"] != target["id"] and tags:
            ranked.append((float(features[target["id"]] @ features[row["id"]]),row,tags))
    votes = {}
    already = set(labels(target,"主题",True)) if ignore_existing else set()
    for sim,row,tags in sorted(ranked,key=lambda e:-e[0])[:5]:
        if sim < .40:
            continue
        for tag in set(tags)-already:
            if tag not in votes:
                votes[tag] = dict(tag=tag,vote=0.,example=row["name"],example_id=row["id"],similarity=sim)
            votes[tag]["vote"] += sim**2
    return sorted(votes.values(),key=lambda e:(-e["vote"],-e["similarity"],e["tag"]))[:3]
