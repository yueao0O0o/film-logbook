(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const rolls = JSON.parse($("catalog").textContent);
  const fields = ["month", "process", "method", "device"];
  const own = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);
  const blank = () => ({fields: {}, photos: {}});
  const storageKey = id => "film-logbook:trial:1:" + id;
  const pretty = tag => tag.split("|").join(" › ");
  const starText = rating => rating ? `${"★".repeat(rating)} · ${rating} 星` : "未评分";
  const empty = el => el.replaceChildren();
  const element = (type, text, cls) => {
    const el = document.createElement(type);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  function sourceTags(photo) {
    const hierarchy = photo.hierarchy;
    const components = new Set(hierarchy.flatMap(t => t.split("|")));
    const leaves = hierarchy.filter(tag => !hierarchy.some(other => other.startsWith(tag + "|")));
    return [...new Set([...leaves, ...photo.flat.filter(tag => !components.has(tag))])];
  }
  function notesFrom(roll, data) {
    if (!data || typeof data.fields !== "object" || !data.fields || typeof data.photos !== "object" || !data.photos) {
      throw new Error("补录格式不正确");
    }
    const notes = blank();
    fields.forEach(key => {
      if (typeof data.fields[key] === "string" && data.fields[key]) notes.fields[key] = data.fields[key];
    });
    for (const p of roll.photos) {
      if (!own(data.photos, p.name)) continue;
      const item = data.photos[p.name], entry = {};
      if (!item || typeof item !== "object") throw new Error("单张补录格式不正确");
      if (own(item, "rating")) {
        if (![null, 1, 2, 3, 4, 5].includes(item.rating)) throw new Error("无效星级");
        entry.rating = item.rating;
      }
      if (own(item, "tags")) {
        if (!Array.isArray(item.tags) || !item.tags.every(t => typeof t === "string")) throw new Error("无效标签");
        if (item.tags.length) entry.tags = [...new Set(item.tags)];
      }
      if (Object.keys(entry).length) notes.photos[p.name] = entry;
    }
    return notes;
  }
  const notes = new Map(), drafts = new Map();
  for (const roll of rolls) {
    try {
      const raw = localStorage.getItem(storageKey(roll.id));
      notes.set(roll.id, raw ? notesFrom(roll, JSON.parse(raw)) : blank());
    } catch {
      notes.set(roll.id, blank());
      $("backup-message").textContent = "未能读取此浏览器的补录。可载入备份，离开前请导出。";
    }
  }
  let roll = rolls[0], selected = null;
  const current = () => notes.get(roll.id);
  const extra = p => current().photos[p.name] || {};
  const ratingOf = p => own(extra(p), "rating") ? extra(p).rating : p.rating;
  const tagsOf = p => [...new Set([...sourceTags(p), ...(extra(p).tags || [])])];
  function persist(item) {
    try {
      localStorage.setItem(storageKey(item.id), JSON.stringify(notes.get(item.id)));
      return true;
    } catch {
      return false;
    }
  }
  const outcome = success => success ? "已保存在此浏览器。" : "暂存于本页，请点「导出补录」保留。";
  const readFields = () => Object.fromEntries(fields.map(k => [k, $(k).value.trim()]).filter(([,v]) => v));

  function renderNav() {
    empty($("rolls"));
    rolls.forEach((item, i) => {
      const button = element("button", `${String(i + 1).padStart(2, "0")}　${item.name}`);
      button.type = "button"; button.setAttribute("aria-pressed", String(item.id === roll.id));
      button.onclick = () => {
        if (roll === item) return;
        drafts.set(roll.id, readFields());
        roll = item; $("rating-filter").value = "all";
        renderNav(); renderRoll(); renderOptions(false); renderWall();
      };
      $("rolls").append(button);
    });
  }
  function renderRoll() {
    $("roll-title").textContent = roll.name;
    const common = sourceTags(roll.photos[0]).filter(tag =>
      /^(胶卷|相机)\|/.test(tag) && roll.photos.every(p => sourceTags(p).includes(tag)));
    $("roll-facts").textContent = common.length
      ? "整卷共同标签：" + common.map(pretty).join("、")
      : "每张照片的原始标签可在照片详情中查看。";
    const values = drafts.get(roll.id) || current().fields;
    fields.forEach(k => { $(k).value = values[k] || ""; });
    for (const [key, hint] of [["month", roll.monthHint], ["device", roll.deviceHint]]) {
      const button = $(key + "-hint"); button.hidden = !hint;
      button.textContent = `目录建议：${hint} · 填入`;
      button.onclick = () => { $(key).value = hint; $("roll-message").textContent = "已填入建议，保存后生效。"; };
    }
    $("roll-message").textContent = JSON.stringify(values) !== JSON.stringify(current().fields)
      ? "还有未保存的修改。" : Object.keys(values).length ? "已载入保存的卷档案。" : "尚未补录；目录建议需你确认。";
  }
  function renderOptions(keep) {
    const select = $("tag-filter"), old = keep ? select.value : "";
    const counts = new Map();
    for (const p of roll.photos) for (const tag of tagsOf(p)) counts.set(tag, (counts.get(tag) || 0) + 1);
    empty(select); select.add(new Option("全部关键词", ""));
    for (const tag of [...counts.keys()].sort((a,b) => a.localeCompare(b, "zh-CN"))) {
      select.add(new Option(`${pretty(tag)}（${counts.get(tag)}）`, tag));
    }
    select.value = counts.has(old) ? old : "";
  }
  function renderWall() {
    const stars = $("rating-filter").value, tag = $("tag-filter").value;
    const visible = roll.photos.filter(p => {
      const r = ratingOf(p);
      const match = stars === "all" || (stars === "high" ? r >= 4 : stars === "none" ? !r : r === Number(stars));
      return match && (!tag || tagsOf(p).includes(tag));
    });
    $("count").textContent = `显示 ${visible.length} / ${roll.photos.length} 张`;
    const wall = $("wall"); empty(wall);
    if (!visible.length) wall.append(element("p", "没有符合条件的照片。可放宽星级或关键词。", "empty"));
    for (const photo of visible) {
      const card = element("button", undefined, "print");
      card.type = "button"; card.setAttribute("aria-label", "查看 " + photo.name);
      const img = element("img"); img.alt = ""; img.loading = "lazy"; img.src = photo.preview;
      const caption = element("span", undefined, "print-meta");
      caption.append(element("span", photo.name, "print-name"), element("span", starText(ratingOf(photo)), "stars"));
      card.append(img, caption); card.onclick = () => showPhoto(photo); wall.append(card);
    }
  }
  function showPhoto(photo) {
    selected = photo;
    $("photo-name").textContent = photo.name; $("large").src = photo.preview;
    $("original").textContent = `原片：${starText(photo.rating)} · ${photo.shotAt || "无原始拍摄时间"}`;
    empty($("original-tags"));
    for (const tag of sourceTags(photo)) $("original-tags").append(element("span", pretty(tag)));
    $("photo-rating").value = ratingOf(photo) || "";
    $("extra").value = (extra(photo).tags || []).join("\n"); $("photo-message").textContent = "";
    $("detail").showModal();
  }
  $("close").onclick = () => $("detail").close();
  $("detail").addEventListener("close", () => { selected = null; });
  $("roll-form").addEventListener("input", () => { $("roll-message").textContent = "还有未保存的修改。"; });
  $("roll-form").onsubmit = event => {
    event.preventDefault(); current().fields = readFields(); drafts.delete(roll.id);
    $("roll-message").textContent = "卷档案：" + outcome(persist(roll));
  };
  $("photo-form").onsubmit = event => {
    event.preventDefault();
    const p = selected, entry = {};
    const rating = Number($("photo-rating").value) || null;
    if (p.rating !== rating) entry.rating = rating;
    const original = sourceTags(p);
    const tags = [...new Set($("extra").value.split(/\r?\n/).map(t => t.trim()).filter(t => t && !original.includes(t)))];
    if (tags.length) entry.tags = tags;
    if (Object.keys(entry).length) current().photos[p.name] = entry;
    else delete current().photos[p.name];
    $("extra").value = tags.join("\n");
    $("photo-message").textContent = "单张补录：" + outcome(persist(roll));
    renderOptions(true); renderWall();
  };
  $("rating-filter").onchange = renderWall; $("tag-filter").onchange = renderWall;
  $("clear").onclick = () => { $("rating-filter").value = "all"; $("tag-filter").value = ""; renderWall(); };

  $("export").onclick = () => {
    const saved = rolls.filter(r => {
      const n = notes.get(r.id); return Object.keys(n.fields).length || Object.keys(n.photos).length;
    });
    if (!saved.length) { $("backup-message").textContent = "尚无已保存的补录。"; return; }
    const payload = {format: "film-logbook-notes", version: 1, rolls: saved.map(r => ({id: r.id, name: r.name, ...notes.get(r.id)}))};
    const blob = new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"});
    const url = URL.createObjectURL(blob), a = element("a");
    a.href = url; a.download = "胶片手记-补录.json"; document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    $("backup-message").textContent = `已准备 ${saved.length} 卷的补录文件，不包含照片。`;
  };
  $("restore").onclick = () => $("backup-file").click();
  $("backup-file").onchange = async event => {
    const file = event.target.files[0]; if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      if (data.format !== "film-logbook-notes" || data.version !== 1 || !Array.isArray(data.rolls)) throw new Error("不是本试用版的补录文件");
      const matched = data.rolls.flatMap(item => {
        const target = rolls.find(r => r.id === item.id);
        return target ? [[target, notesFrom(target, item)]] : [];
      });
      if (!matched.length) throw new Error("备份中没有与本页匹配的胶卷");
      const hasExisting = matched.some(([r]) => {
        const n = notes.get(r.id); return Object.keys(n.fields).length || Object.keys(n.photos).length || Object.keys(drafts.get(r.id) || {}).length;
      }) || Object.keys(readFields()).length;
      if (hasExisting && !window.confirm("用备份内容替换对应胶卷的现有补录？")) return;
      let stored = true;
      for (const [r,n] of matched) { notes.set(r.id,n); drafts.delete(r.id); if (!persist(r)) stored = false; }
      renderRoll(); renderOptions(true); renderWall();
      $("backup-message").textContent = `已载入 ${matched.length} 卷。` + outcome(stored);
    } catch (err) { $("backup-message").textContent = "载入失败：" + err.message; }
    finally { event.target.value = ""; }
  };
  $("total").textContent = `${rolls.length} 卷 / ${rolls.reduce((n,r) => n+r.photos.length,0)} 张`;
  renderNav(); renderRoll(); renderOptions(false); renderWall();
})();
