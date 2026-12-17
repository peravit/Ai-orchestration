"""SCI Full Project template adapter. Model output is data only."""
from copy import deepcopy
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph

from .artifacts import checked, strict_json
from .library import digest
from .store import save

PENDING = "[รอยืนยัน]"
HEADINGS = [9,10,12,18,21,31,53,58,64,66,68,78,84,85,86,108,129,135]
ANCHORS = {6:32, 10:67, 11:69, 12:79, 15:87, 17:129}
COLUMNS = {"people":4, "problems":2, "history":3, "partners":2, "costs":5, "kpi":3}


def template(data):
    with ZipFile(BytesIO(data)) as z:
        if any("vbaproject" in p.lower() or "/activex/" in p.lower() for p in z.namelist()):
            raise ValueError("เลือก DOCX ที่ไม่มีมาโครหรือ ActiveX")
    d = Document(BytesIO(data))
    ps = d.paragraphs
    if (len(ps)<137 or len(d.tables)<10 or
        any(len(t.rows)<n for t,n in zip(d.tables,[1,2,2,2,1,4,3,8,2,2])) or
        any(not ps[index].text.strip().startswith(str(i)+".") for i,index in enumerate(HEADINGS,1))
        or [len(t.columns) for t in d.tables[:10]] != [2,4,2,3,10,16,16,5,2,5]):
        raise ValueError("แม่แบบไม่ตรงโครงสร้าง Full Project SCI ที่ตั้งไว้ ใช้ต้นฉบับในคลังหรือปรับการจับคู่หัวข้อ")
    return d


def example(task):
    if task == "research":
        return dict(question="จำลอง ไม่มีการค้นเว็บ", findings=["ข้อมูลสาธิต"], alternatives=[], gaps=[], references=[])
    if task == "analysis":
        return dict(assessment="ตัวอย่างการพักเพื่อตรวจข้อมูล",matrix=[{"criterion":"ผลการดำเนินงานปีก่อน","source":"ตัวอย่างจำลอง","fit":"ไม่ทราบ","action":"แนบหลักฐานก่อนยื่น"}],
                    value_chain=[], indicators=[], risks=[], questions=["โปรดตรวจข้อมูลปีก่อน"])
    if task == "diagram":
        return {"diagrams":[dict(section=10,title="ตัวอย่างห่วงโซ่คุณค่า",caption="ตัวอย่างสำหรับโหมดจำลอง",
                                 nodes=[dict(label=x,detail=y) for x,y in [
                                     ("ต้นน้ำ","สำรวจปัญหาของชุมชน"),("กลางน้ำ","ถ่ายทอดความรู้"),
                                     ("ปลายน้ำ","ติดตามการนำไปใช้")]])]}
    return dict(sections={str(k):"ตัวอย่างจำลอง "+PENDING for k in range(1,19)},status=PENDING,
                objectives=[PENDING], group=PENDING,contact=PENDING,location=PENDING,duration=PENDING,
                prior_years=[], impacts=[PENDING]*4, annual_budget=[PENDING]*3,requested_budget=PENDING,missing=["ข้อมูลจริงทั้งหมด"],
                swot=[[PENDING,PENDING] for _ in range(4)],sti=[[PENDING]*5 for _ in range(3)],canvas=[PENDING]*9,
                tables=dict(people=[],problems=[],history=[],partners=[],costs=[],kpi=[[PENDING]*3 for _ in range(6)],
                            annual=[],monthly=[]))


def require(ok, msg):
    if not ok:
        raise ValueError("ตรวจผล SCI · "+msg)


def validate_result(task, obj, demo):
    require(isinstance(obj,dict), "ต้องเป็น JSON object")
    if task=="research":
        refs=obj.get("references",[])
        require(obj.get("findings") and (demo or refs), "ต้องมีข้อค้นพบและแหล่งอ้างอิงจากเว็บ")
        for i,r in enumerate(refs,1):
            require(isinstance(r,dict) and r.get("id")==f"R{i}" and re.match(r"https?://\S+",str(r.get("url","")))
                    and r.get("title") and r.get("evidence"), "ตรวจแหล่งอ้างอิง R"+str(i))
    elif task=="analysis":
        require(isinstance(obj.get("assessment"),str) and obj["assessment"].strip() and
                isinstance(obj.get("matrix"),list) and obj["matrix"] and
                all(isinstance(row,dict) and all(isinstance(row.get(k),str) for k in ("criterion","source","fit","action"))
                    for row in obj["matrix"]) and isinstance(obj.get("questions"),list),
                "ขาด assessment, matrix หรือ questions")
    elif task=="proposal":
        for key in ("status","group","contact","location","duration"):
            require(isinstance(obj.get(key),str) and obj[key].strip(),key)
        for key,n in (("impacts",4),("annual_budget",3),("objectives",None),("missing",None),("prior_years",None)):
            values=obj.get(key)
            require(isinstance(values,list) and (n is None or len(values)==n)
                    and all(isinstance(x,str) for x in values),key)
        require(1<=len(obj["objectives"])<=3,"ต้องมีวัตถุประสงค์ 1–3 ข้อ")
        sec=obj.get("sections")
        require(isinstance(sec,dict) and all(isinstance(sec.get(str(i)),str) and sec[str(i)].strip()
                for i in range(1,19)), "ต้องมีข้อความครบ 18 หัวข้อ")
        t=obj.get("tables")
        require(isinstance(t,dict),"tables")
        for name,count in COLUMNS.items():
            require(isinstance(t.get(name),list) and all(isinstance(row,list) and len(row)==count for row in t[name]),
                    f"{name} ต้องมี {count} ช่องต่อแถว")
        require(len(t["kpi"]) in (6, 7),"kpi ต้องมี 6 แถวหลักและเพิ่มแถวที่ 7 อื่น ๆ ได้หนึ่งแถว")
        require(all(type(v) in (str,int,float) for row in t["kpi"] for v in row),
                "kpi แต่ละช่องต้องเป็นข้อความหรือตัวเลข")
        for key in ("annual","monthly"):
            require(isinstance(t.get(key),list),key)
            for row in t[key]:
                require(isinstance(row,dict) and row.get("activity") and isinstance(row.get("periods"),list)
                        and all(type(p)==int and 1<=p<=12 for p in row["periods"]), key+" ช่วงเวลาต้องเป็นเลข 1–12")
    elif task=="diagram":
        pictures=obj.get("diagrams")
        require(isinstance(pictures,list) and 1<=len(pictures)<=3,"ต้องมี 1–3 ภาพ")
        used=set()
        for pic in pictures:
            require(isinstance(pic,dict) and pic.get("section") in ANCHORS and pic["section"] not in used
                    and pic.get("title") and pic.get("caption"),"ตำแหน่งและชื่อภาพ")
            used.add(pic["section"])
            require(isinstance(pic.get("nodes"),list) and 3<=len(pic["nodes"])<=6,"ภาพต้องมี 3–6 ขั้น")
            for node in pic["nodes"]:
                require(isinstance(node,dict) and node.get("label") and node.get("detail")
                        and len(str(node["label"]))<=32 and len(str(node["detail"]))<=75,"ตรวจขนาดข้อความในภาพ")
        require(10 in used,"ต้องมีภาพห่วงโซ่คุณค่าข้อ 10")


def put(p, value, size=15):
    r = p.add_run(str(value))
    r.font.name="TH Sarabun New"
    r.font.size=Pt(size)
    props=r._element.get_or_add_rPr()
    props.rFonts.set(qn("w:cs"),"TH Sarabun New")
    sz=OxmlElement("w:szCs")
    sz.set(qn("w:val"),str(size*2))
    props.append(sz)
    return p


def after(p, text=""):
    node=OxmlElement("w:p")
    p._p.addnext(node)
    new=Paragraph(node,p._parent)
    if text:
        put(new,text)
    return new


def cell(c,value,small=False):
    p=c.paragraphs[0]
    for x in list(c.paragraphs)[1:]:
        x._p.getparent().remove(x._p)
    put(p.clear(),value,12 if small else 14)


def rows(table,start,values,footer=False):
    end=len(table.rows)-int(footer)
    while end-start<len(values):
        r=table.rows[end-1]._tr
        r.addnext(deepcopy(r))
        end+=1
    for i in range(start,end):
        cells=table.rows[i].cells
        vals=values[i-start] if i-start<len(values) else [""]*len(cells)
        for c,val in zip(cells,vals):
            cell(c,val,len(cells)>5)


def timeline(entries):
    return [[r["activity"], *["●" if j in r["periods"] else "" for j in range(1,13)],
             r.get("cost",PENDING),r.get("owner",PENDING),r.get("method",PENDING)] for r in entries]


def compose(data,obj,refs,images=(),demo=False):
    d=template(data)
    ps=d.paragraphs
    t=d.tables
    s=obj["sections"]
    put(ps[7],"\n"+("ตัวอย่างจำลอง ห้ามใช้ยื่น" if demo else "ร่างเพื่อพิจารณา")+" · "+obj["status"])
    for i in (1,2,3):
        put(ps[HEADINGS[i-1]],"  "+s[str(i)])
    for i in (4,5,6,7,8,9,10,11,12,13,14,15,17,18):
        after(ps[ANCHORS.get(i,HEADINGS[i-1])],s[str(i)])
    for n in range(3):
        p=ps[55+n].clear()
        if n<len(obj["objectives"]):
            put(p,f"{n+1}. {obj['objectives'][n]}")
    for n,key,prefix in [(60,"group","ชื่อกลุ่มเป้าหมาย"),(61,"contact","ผู้ประสานงานและโทรศัพท์"),
                         (62,"location","พื้นที่และพิกัด"),(65,"duration","ระยะเวลา")]:
        put(ps[n].clear(), prefix+"  "+obj[key])
    for n,v in enumerate(obj["prior_years"][:2]):
        put(ps[51+n],"  "+v)
    for n,v in zip([90,92,105,107],obj["impacts"]):
        put(ps[n].clear(),v)
    for i,v in enumerate(obj["annual_budget"],1):
        put(ps[109+i].clear(),f"ปีที่ {i}  {v}")
    put(ps[109].clear(),"รวมทุกปี  "+s["16"])
    put(ps[117].clear(),"ปีงบประมาณและวงเงินที่ขอ  "+str(obj.get("requested_budget",PENDING)))
    put(ps[118].clear(),"รายละเอียดงบปีที่ขอรับการสนับสนุนตามกิจกรรมข้อ 12.2")
    tb=obj["tables"]
    for i,k in [(1,"people"),(2,"problems"),(3,"history"),(8,"partners"),(9,"costs")]:
        rows(t[i],1,tb[k] or [[PENDING]+[""]*(COLUMNS[k]-1)])
    for i,k,start in [(5,"annual",2),(6,"monthly",1)]:
        rows(t[i],start,timeline(tb[k]),True)
    if len(tb["kpi"]) == 7 and len(t[7].rows) == 8:
        extra = t[7].add_row()
        cell(extra.cells[0], "7. อื่น ๆ (โปรดระบุ)")
    for i,values in enumerate(tb["kpi"],2):
        for c,v in zip(t[7].rows[i].cells[2:],values):
            cell(c,v)
    for pic,png in images:
        anchor=ps[ANCHORS[pic["section"]]]
        # Insert after the new narrative, before the next form heading.
        p=after(Paragraph(anchor._p.getnext(),anchor._parent))
        p.alignment=1
        p.paragraph_format.keep_with_next=True
        width=min(15.5,d.sections[0].page_width.cm-d.sections[0].left_margin.cm-d.sections[0].right_margin.cm)
        p.add_run().add_picture(BytesIO(png),width=Cm(width))
        after(p,pic["caption"]).alignment=1
    d.add_page_break()
    put(d.add_paragraph(),"เอกสารอ้างอิงและรายการตรวจร่าง",18)
    for item in refs:
        put(d.add_paragraph(),reference(item))
    put(d.add_paragraph(),"ข้อมูลที่ต้องยืนยันก่อนส่ง",17)
    for text in obj["missing"]+["ตรวจผลและหลักฐานทุกปีก่อนหน้า อัตรางบและ BCR กับประกาศปีที่ยื่น",
        "ตรวจแบบสำรวจ รายชื่อผู้เข้าร่วมพร้อมอาชีพ ประวัติทีม และลายเซ็นจากผู้มีอำนาจจริง"]:
        put(d.add_paragraph(),"• "+text)
    output=BytesIO()
    d.save(output)
    return output.getvalue()


def reference(item):
    return f"[{item['id']}] {item['title']} · {item.get('publisher','')} ({item.get('year','')}) {item['url']}"


def draw(pic,compact=False):
    import resvg_py
    from PIL import ImageFont
    font_dir=Path("C:/Windows/Fonts")
    def text(x,y,content,width,size,bold=False):
        txt=" ".join(str(content).split())
        font=ImageFont.truetype(str(font_dir/("tahomabd.ttf" if bold else "tahoma.ttf")),size)
        scale=min(1,width/max(font.getlength(txt),1))
        return (f'<text x="{x}" y="{y}" font-size="{max(1,int(size*scale))}" '
                f'font-weight="{700 if bold else 400}">{escape(txt)}</text>')
    if compact:
        h=95+len(pic["nodes"])*98
        lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="{h}" font-family="Tahoma" fill="#1B352F">',
               '<rect width="100%" height="100%" fill="white"/>',
               '<rect width="1500" height="80" fill="#174D3B"/>',
               '<g fill="white">'+text(30,54,pic["title"],1440,39,True)+'</g>']
        for i,n in enumerate(pic["nodes"]):
            y=88+98*i
            lines += [f'<rect y="{y}" width="1500" height="91" fill="#F1F5F1"/>',
                      f'<rect y="{y}" width="510" height="91" fill="#DDECE2"/>',
                      f'<circle cx="47" cy="{y+45}" r="29" fill="#216451"/>',
                      '<g fill="white">'+text(37,y+56,i+1,30,31,True)+'</g>',
                      text(95,y+56,n["label"],396,32,True),text(535,y+56,n["detail"],940,31)]
        svg="".join(lines)+"</svg>"
        return svg.encode("utf-8"),resvg_py.svg_to_bytes(svg_string=svg,zoom=1.5)
    h=106+len(pic["nodes"])*158
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{h}" font-family="Tahoma" fill="#15324C">',
           '<rect width="100%" height="100%" fill="white"/>',text(40,58,pic["title"],1120,42,True)]
    for i,node in enumerate(pic["nodes"]):
        y=94+i*158
        if i:
            lines.append(f'<path d="M596 {y-40}h8v18h12L600 {y-4}l-16 -18h12z" fill="#118477"/>')
        lines += [f'<rect x="40" y="{y}" width="1120" height="118" rx="18" fill="#EAF4F5"/>',
                  f'<circle cx="104" cy="{y+59}" r="35" fill="#A8DDD4"/>',
                  text(91,y+72,i+1,32,36,True),text(166,y+46,node["label"],965,36,True),
                  text(166,y+91,node["detail"],965,31)]
    svg="".join(lines)+"</svg>"
    return svg.encode("utf-8"),resvg_py.svg_to_bytes(svg_string=svg,zoom=1.5)


def binary(folder,path,data,task_id):
    save(path,data)
    return dict(id=task_id+"/"+path.name,name=path.name,path=path.relative_to(folder).as_posix(),
                sha256=digest(data),bytes=len(data),task_id=task_id,generated=True)


def form_data(folder,state):
    doc=next(x for x in state["uploads"] if x.get("role")=="proposal_template")
    return checked(folder,doc["original"])


def generated(folder,attempt,state,task,files,prior):
    key=task["id"]
    obj=strict_json(next(iter(files.values())))
    validate_result(key,obj,state["demo"])
    extras=[]
    def add(name,data):
        extras.append(binary(folder,attempt/"output"/name,data,key))
    if key=="research":
        add("references.json",json.dumps(obj["references"],ensure_ascii=False,indent=2).encode())
    elif key=="analysis":
        add("alignment_matrix.json",json.dumps(obj["matrix"],ensure_ascii=False,indent=2).encode())
    elif key=="proposal":
        refs=strict_json(prior[0]["output"])["references"]
        if task.get("_brief") or task.get("_full"):
            from .brief import verify
            verify(obj)
        cited=set(re.findall(r"\[(R\d+)\]",json.dumps(obj,ensure_ascii=False)))
        require(cited <= {r["id"] for r in refs},"พบการอ้างอิงที่ไม่มีในผลวิจัย")
        if task.get("_full"):
            from .full_project import compose as compose_full
            add("proposal.docx",compose_full(form_data(folder,state),obj,refs,[],state["uploads"],state["demo"]))
        else:
            add("proposal.docx",compose(form_data(folder,state),obj,refs,demo=state["demo"]))
    elif key=="diagram":
        for pic in obj["diagrams"]:
            svg,png=draw(pic,task.get("_brief",False))
            add(f"section-{pic['section']}.svg",svg)
            add(f"section-{pic['section']}.png",png)
    return extras


def assemble(folder,state,prior,flow,stop,destination=None):
    refs=strict_json(prior[0]["output"])["references"]
    specs=strict_json(prior[3]["output"])["diagrams"]
    proposal=strict_json(prior[2]["output"])
    files={e["name"]:checked(folder,e) for e in prior[3]["artifacts"] if e.get("generated")}
    pics=[(pic,files[f"section-{pic['section']}.png"]) for pic in specs]
    if flow.get("layout")=="full-v2":
        from .full_project import compose as compose_full
        result=compose_full(form_data(folder,state),proposal,refs,pics,state["uploads"],state["demo"],flow.get("report"))
    elif flow.get("layout")=="brief-v1":
        from .brief import compose as compose_brief
        names={x.get("role"):x["original"]["name"] for x in state["uploads"]}
        result=compose_brief(proposal,refs,pics,[names.get(k,k) for k in ("proposal_guide","regional_plan","proposal_template")],state["demo"],flow.get("report"))
    else:
        result=compose(form_data(folder,state),proposal,refs,pics,state["demo"])
    if flow.get("layout_retry") and flow.get("report"):
        from .report_layout import reflow
        result=reflow(result,flow["report"])
    final=destination if destination is not None else folder/"final"
    outputs=[binary(folder,final/"Final_Proposal.docx",result,"assembly")]
    notes=["# เอกสารอ้างอิง",*[reference(x) for x in refs]]
    notes+=["## เอกสารต้นทาง",*[x["original"]["name"] for x in state["uploads"]+state.get("supplements",[])]]
    outputs.append(binary(folder,final/"References.md","\n\n".join(notes).encode(),"assembly"))
    for name,data in files.items():
        outputs.append(binary(folder,final/"diagrams"/name,data,"assembly"))
    summary="ประกอบเอกสารแล้ว · "+str(len(pics))+" ภาพ · ตรวจข้อมูลและหลักฐานก่อนยื่น"
    if flow.get("layout")=="full-v2":
        summary+=" · Full Project 18 ข้อ พร้อมแบบแนบและแผน วทน."
    if flow.get("layout")=="brief-v1":
        summary+=" · รูปแบบ Project Brief และแผน วทน."
    if state["demo"]:
        summary="ตัวอย่างจำลอง ไม่มีการค้นเว็บหรือใช้บัญชีจริง · "+summary
    if flow.get("pdf") and not stop.is_set():
        pdf=final/"Final_Proposal.pdf"
        try:
            subprocess.run([sys.executable,"-I",str(Path(__file__).with_name("word_pdf.py")),str(final)],
                           check=True,timeout=100, capture_output=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            data=pdf.read_bytes()
            if not data.startswith(b"%PDF-"):
                raise ValueError
            outputs.append(binary(folder,pdf,data,"assembly"))
        except (OSError,ValueError,subprocess.SubprocessError):
            summary+=" · Word ส่งออก PDF ไม่สำเร็จ ให้เปิด DOCX แล้วเลือก Save As PDF"
    return outputs,summary
