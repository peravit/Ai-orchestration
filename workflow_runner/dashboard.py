"""Presentation helpers for run snapshots. All external strings are escaped."""
from base64 import b64encode
from datetime import datetime
from html import escape
from math import sin, cos, radians
from time import time

STATUS = {"succeeded":"เสร็จแล้ว","running":"กำลังทำงาน","pending":"รอคิว",
          "review":"รออนุมัติ","cancelled":"ยกเลิกแล้ว","failed":"ไม่สำเร็จ","interrupted":"หยุดกลางคัน"}
ROUNDS = ("ก่อนแก้", "หลังแก้รอบ 1", "ฉบับส่งมอบ")
MONTHS = "ม.ค. ก.พ. มี.ค. เม.ย. พ.ค. มิ.ย. ก.ค. ส.ค. ก.ย. ต.ค. พ.ย. ธ.ค.".split()
NAMES = {"claude":"Claude", "codex":"GPT"}
ICONS = {
    "bolt": '<path d="M14 2 4 14h7l-1 8 10-12h-7z" fill="currentColor"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="4"/><path d="M7 3v4m10-4v4M3 10h18"/>',
    "check": '<path d="m5 12 5 5 9-10"/>',
    "chart": '<path d="m3 17 6-6 4 4 8-10m-6 0h6v6"/>',
    "steps": '<path d="M4 6h2m4 0h10M4 12h2m4 0h10M4 18h2m4 0h10"/>',
    "attention": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5m0 3v.2"/>',
}


def svg_image(markup, css):
    svg = markup.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    data = b64encode(svg.encode("ascii")).decode("ascii")
    return f'<img class="{css}" alt="" src="data:image/svg+xml;base64,{data}">'


def icon(name):
    svg = ('<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" '
            'stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">'
            + ICONS[name] + '</svg>')
    return svg_image(svg.replace("currentColor", "#211e19" if name=="bolt" else "#6a645a"), "symbol")


def stamp(rec):
    d = datetime.fromtimestamp(rec["created"])
    return f"{d.day} {MONTHS[d.month-1]} {d.year} · {d:%H:%M}"


def duration(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} วิ"
    if seconds < 3600:
        return f"{seconds // 60} นาที {seconds % 60} วิ"
    return f"{seconds // 3600} ชม. {seconds % 3600 // 60} นาที"


def stages(rec):
    return rec.get("quality", {}).get("stages", [])


def reviews(rec):
    return [t["review"] for t in stages(rec) if t["kind"] == "review" and t["status"] == "succeeded"]


def progress(rec):
    items = rec["steps"] + stages(rec)
    return sum(t["status"] == "succeeded" for t in items), len(items)


def badge(status):
    return f'<span class="wr-status {escape(status)}"><i></i>{escape(STATUS.get(status,status))}</span>'


def title(folder, rec, limit=78):
    topic = (folder/"input.md").read_text(encoding="utf8").strip().splitlines()
    label = topic[0] if topic else rec["name"]
    return label[:limit].rstrip() + ("…" if len(label)>limit else "")


def run_mode(rec):
    mode = "จำลองในเครื่อง" if rec["demo"] else "Subscription"
    if rec.get("source_run"):
        return mode+" · Re-render จากผลเดิม"
    if rec.get("research_provider") != "manus":
        return mode
    if rec["demo"]:
        return mode + " · Manus จำลอง"
    credit = rec["steps"][0].get("manus", {}).get("credit_usage")
    value = f"{credit:,} เครดิต" if credit is not None else "ยังไม่รายงานเครดิต"
    return f"{mode} + Manus · {value}"


def heading(folder, rec):
    mode = run_mode(rec)
    return f"""<div class="wr heading"><div class="headline"><h1>{escape(title(folder,rec))}</h1>
    {badge(rec["status"])}</div><div class="meta">{icon("calendar")}{stamp(rec)}
    <span>{escape(rec["name"])}</span><span>{mode}</span></div></div>"""


def gauge(done, total):
    # Rounded annular sectors. One sector per step, with a finer scale for short runs.
    n = total * max(1, 12 // total)
    sweep = 192 / n
    def point(r, a):
        return f"{170+r*cos(radians(a)):.2f},{168+r*sin(radians(a)):.2f}"
    paths = []
    for i in range(n):
        a = 174 + i*sweep + .85
        b = a + sweep - 1.7
        k = min(4, (b-a)*.32)
        path = (f"M{point(166,a+k)} A166 166 0 0 1 {point(166,b-k)} "
                f"Q{point(166,b)} {point(155,b)} L{point(119,b)} "
                f"Q{point(108,b)} {point(108,b-k)} A108 108 0 0 0 {point(108,a+k)} "
                f"Q{point(108,a)} {point(119,a)} L{point(155,a)} "
                f"Q{point(166,a)} {point(166,a+k)}Z")
        color = "#ffa16a" if i*total < done*n else "#e6e1d7"
        paths.append(f'<path fill="{color}" d="{path}"/>')
    return svg_image('<svg viewBox="0 0 340 188">' + ''.join(paths) + '</svg>',"dial")


def change(value):
    return f'<span class="delta {"down" if value<0 else ""}">{value:+g}</span>' if value else '<span class="same">เท่าเดิม</span>'


def scores(rec):
    results = reviews(rec)
    values = {r["version"]:r["total"] for r in results}
    checks = {t["version"]:t["status"] for t in stages(rec) if t["kind"]=="review"}
    mode = "คะแนนจำลอง" if rec["demo"] else "คะแนนจาก Claude"
    if rec.get("quality",{}).get("rubric_id"):
        return dual_scores(rec,results,checks)
    rows = []
    for i, label in enumerate(ROUNDS):
        v = values.get(i)
        if v is None:
            status = checks.get(i,"pending")
            value = "รอตรวจ" if status=="pending" else ("กำลังตรวจ" if status=="running" else STATUS[status])
            number = f'<span class="waiting">{value}</span>'
        else:
            number = f'<b>{v}</b>' + (change(v-values[i-1]) if i-1 in values else "")
        rows.append(f"""<div class="score-row"><div>{label}</div>
            <div class="track"><div style="width:{v or 0}%"></div></div><div class="num">{number}</div></div>""")
    if results:
        latest = results[-1]
        issues = latest["checklist"]
        human = sum(c["owner"]=="human" for c in issues)
        critical = sum(c["severity"]=="critical" for c in issues)
        note = f'ผลตรวจล่าสุด · {len(issues)} ประเด็น · สำคัญมาก {critical} · รอคุณ {human}'
    else:
        note = "Claude จะให้คะแนนครั้งแรกเมื่อประกอบเอกสาร V0 เสร็จ"
    return f"""<div class="panel-title">{icon("chart")}{mode}<small>เต็ม 100</small></div>
        <div class="rows">{''.join(rows)}</div><div class="foot">{icon("attention")}{note}</div>"""


def timing(rec, snap):
    rows = []
    elapsed = [max(0,t.get("ended",time() if t["status"]=="running" else t.get("started",0))-t.get("started",time()))
               for t in rec["steps"]]
    for t, task, dt in list(zip(rec["steps"],snap["tasks"],elapsed))[-4:]:
        label = duration(dt) if t["status"]=="succeeded" else STATUS[t["status"]]
        rows.append(f"""<div class="time-row"><div>{escape(task["name"])}</div>
        <div class="track"><div style="width:{100*dt/max(1,*elapsed):.2f}%"></div></div>
        <strong>{label}</strong></div>""")
    note = "รอบงานนี้ไม่มีผลตรวจคะแนน" if snap.get("assembly")=="sci" else "Workflow นี้ไม่มีขั้นให้คะแนน"
    return f"""<div class="panel-title">{icon("clock")}เวลาแต่ละขั้น<small>{'4 ขั้นท้าย' if len(elapsed)>4 else ''}</small></div>
        <div class="rows">{''.join(rows)}</div><div class="foot">{icon("attention")}{note}</div>"""


def overview(rec, snap):
    done,total = progress(rec)
    end = time() if rec["status"]=="running" else rec["updated"]
    return f"""<div class="wr overview"><div class="meter"><div class="arc">{gauge(done,total)}
    <div class="readout">{icon("bolt")}<strong>{int(done*100/total)}%</strong>เสร็จ {done} จาก {total} ขั้น</div></div>
    <div class="elapsed">{icon("clock")}เวลาจากเริ่มงาน <strong>{duration(end-rec["created"])}</strong></div></div>
    <div class="scoreboard">{scores(rec) if stages(rec) else timing(rec,snap)}</div></div>"""


def dual_scores(rec,results,checks):
    by_version={r["version"]:r for r in results}
    selected=rec["quality"].get("selection",{}).get("version")
    rows=[]
    for i in range(3):
        r=by_version.get(i)
        stage=checks.get(i,"pending")
        label=("ก่อนแก้","แก้รอบ 1","แก้รอบ 2")[i]
        if i==selected:
            label="ส่งมอบ"
        cells=[]
        for field,colour in (("total","#ffa16a"),("document","#829951")):
            if r:
                n=r[field]
                cells.append(f'<div class="dual-value"><b>{n:g}</b><div class="track"><div style="width:{n}%;background:{colour}"></div></div></div>')
            else:
                cells.append(f'<span class="waiting">{STATUS.get(stage,"รอตรวจ")}</span>')
        rows.append(f'<div class="dual-row"><span>V{i} · {label}</span>{"".join(cells)}</div>')
    title="คะแนนจำลอง" if rec["demo"] else "ผลตรวจ 25 ข้อ"
    note="Claude จะตรวจหลังประกอบเอกสาร V0"
    if results:
        active=by_version[selected] if selected is not None else results[-1]
        issues=active["checklist"]
        note=f'V{active["version"]} · วิกฤต {sum(x["severity"]=="critical" for x in issues)} · รอคุณ {sum(x["owner"]=="human" for x in issues)} · จัดหน้า {sum(x["owner"]=="renderer" for x in issues)}'
    return f"""<div class="panel-title">{icon("chart")}{title}<small>เต็มด้านละ 100</small></div>
    <div><div class="dual-row dual-head"><span>ฉบับ</span><span>พร้อมยื่น</span><span>คุณภาพเอกสาร</span></div>
    {''.join(rows)}</div><div class="foot">{icon("attention")}{note}</div>"""
