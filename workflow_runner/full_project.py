"""Full Project SCI. Keep the supplied official form and compose the narrative in its own document."""
from copy import deepcopy
from io import BytesIO
import re

from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.enum.table import WD_TABLE_ALIGNMENT

from . import brief as b
from .proposal import HEADINGS, PENDING, template

FACE = "TH Sarabun New"
BLACK = "121212"


def para(doc, text, *, size=16, bold=False, keep=False, page=False, indent=False, align=0):
    p = b.fmt(doc.add_paragraph(), 4 if bold else 0, 4, align, keep=keep)
    p.paragraph_format.page_break_before = page
    if indent:
        p.paragraph_format.first_line_indent = Cm(.95)
    b.write(p, text, size, bold, BLACK, FACE)
    return p


def compose(data, obj, refs, pictures, uploads, demo=False, profile=None):
    from . import report_layout, report_skills
    opts=report_skills.options(profile)
    smart=opts.get("smart",{})
    flow=smart.get("flow")
    b.verify(obj)
    doc = template(data)
    ps, ts = doc.paragraphs, doc.tables
    if len(ps) < 246 or len(ts) < 12 or not ps[185].text.strip().startswith("แบบสำรวจ"):
        raise ValueError("ตรวจแม่แบบ Full Project ปี 2570 ต้องมีแบบสำรวจ รายชื่อ และแบบนำผลงานไปใช้ฉบับเต็ม")
    body = doc._element.body
    sec = doc.sections[0]
    if "government" in opts and opts["government"]["margin"]!="ตามแม่แบบ":
        sec.left_margin=sec.right_margin=Cm(opts["government"]["margin"])
    protected={p._p for p in ps}|{t._tbl for t in ts}
    width = sec.page_width.cm - sec.left_margin.cm - sec.right_margin.cm
    sec.footer_distance = Cm(.85)
    footer = sec.footer.paragraphs[0]
    if not footer.text.strip() and not footer._p.xpath(".//w:fldSimple|.//w:instrText"):
        footer.alignment = 1
        b.write(footer,"หน้า ",12,False,b.GRAY,FACE)
        b.node(footer._p,"fldSimple",instr="PAGE")
    # Preserve the cover, original floating logos, fields, margins and document relationships.
    for el in list(body)[body.index(ps[9]._p):]:
        if el.tag != qn("w:sectPr"):
            body.remove(el)

    def restore(element):
        body.insert(body.index(body.sectPr), element)

    def original(*indices):
        for i in indices:
            restore(ps[i]._p)

    def sub(title, page=False):
        return para(doc, title, bold=True, keep=True, page=page)

    def heading(i, page=False):
        label = ps[HEADINGS[i-1]].text.split(":")[0].strip()
        label = re.sub(r"^\d+\.\s*", "", label)
        label = " ".join(label.split())
        p = sub(f"{i}. {label}", page)
        p.runs[0].underline = True
        b.node(p._p.get_or_add_pPr(),"outlineLvl",val=0)

    def narrative(i):
        for line in sections[str(i)].splitlines():
            if line.strip():
                para(doc,line.strip(),indent=True)

    def figure(i):
        if i not in figs:
            return
        spec,png = figs[i]
        p = b.fmt(doc.add_paragraph(), 6, 1, 1, keep=True)
        p.add_run().add_picture(BytesIO(png), width=Cm(min(width,{6:13.4,12:13.1}.get(i,15.6))))
        caption = para(doc,spec["caption"],size=14,align=1)
        caption.paragraph_format.keep_together = True

    def grid(headers, rows, weights, **kwargs):
        return b.grid(doc,headers,rows,[x*width/sum(weights) for x in weights],**kwargs)

    def form_table(index):
        table = ts[index]
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i,row in enumerate(table.rows):
            prop = row._tr.get_or_add_trPr()
            b.node(prop,"cantSplit")
            if i == 0:
                b.node(prop,"tblHeader")
        restore(table._tbl)

    sections, tbl = obj["sections"], obj["tables"]
    figs = {pic["section"]:(pic,png) for pic,png in pictures}
    doc.core_properties.title = sections["2"]
    doc.core_properties.author = "SCI"
    b.write(ps[7],"\n" + ("ตัวอย่างจำลอง ห้ามใช้ยื่น" if demo else "ร่างเพื่อพิจารณา") +
            "   " + obj["status"], 14, False, BLACK, FACE)
    report_layout.extras(doc,obj,opts,width,page=True)
    for i in (1,2,3,4):
        heading(i, i==1)
        narrative(i)
    grid(["ชื่อและข้อมูลติดต่อ","หน้าที่รับผิดชอบ¹","ความรู้และเทคโนโลยี","ประสบการณ์²"],
         tbl["people"] or [[PENDING]*4],[4.7,3.7,4,4])
    original(19,20)
    heading(5)
    narrative(5)
    original(*range(22,31))

    heading(6)
    narrative(6)
    if not profile or "swot" in opts:
        matrix = b.swot(doc,obj["swot"],width)
        for row in matrix.rows:
            b.node(row._tr.get_or_add_trPr(),"cantSplit")
        for cell in matrix.rows[0].cells:
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True
    sub("ประเด็นปัญหาและแนวทางพัฒนาด้วยวิทยาศาสตร์ เทคโนโลยีและนวัตกรรม")
    grid(["ประเด็นปัญหา","แนวทางพัฒนาและหลักฐานที่ใช้วัดผล"],tbl["problems"],[5,11.4],size=16)
    if isinstance(obj.get("decision_basis"),str) and obj["decision_basis"].strip():
        sub("เกณฑ์ตัดสินใจเลือกแนวทางพัฒนา")
        for line in obj["decision_basis"].splitlines():
            if line.strip():
                para(doc,line.strip(),indent=True)
    figure(6)
    sub("ผลการดำเนินงานที่ผ่านมา กรณีโครงการต่อเนื่อง")
    for entry in obj["prior_years"]:
        para(doc,entry)
    grid(["แผนการดำเนินงาน","ผลการดำเนินงาน","ผลที่ได้รับและตัวชี้วัดจริง"],
         tbl["history"] or [[PENDING]*3],[5.4,5.6,5.4])
    sub("ผลรายบุคคลทุกปีที่ได้รับการสนับสนุน")
    for n in (2,3):
        c = ts[4].rows[1].cells[n+1]
        if c.text.strip()=="T1":
            b.write(c.paragraphs[0].clear(),"T"+str(n),12,False,BLACK,FACE)
    form_table(4)
    original(48,49)

    heading(7)
    for idx,value in enumerate(obj["objectives"],1):
        para(doc,f"{idx})  {value}")
    narrative(7)
    heading(8)
    for name,key in (("ชื่อกลุ่มเป้าหมาย","group"),("ผู้ประสานงานและโทรศัพท์","contact"),("พื้นที่และพิกัด","location")):
        para(doc,name+"   "+obj[key])
    narrative(8)
    heading(9)
    para(doc,obj["duration"])
    narrative(9)
    heading(10)
    narrative(10)
    figure(10)
    heading(11)
    narrative(11)
    figure(11)
    para(doc,"รายละเอียดแผน วทน. รายปี"+("และโมเดลธุรกิจชุมชนทั้งเก้าด้าน" if not profile or "canvas" in opts else "")+"อยู่ในแผนภาพท้ายเล่ม",size=14)

    heading(12,not flow)
    narrative(12)
    for monthly, label, key in [(False, "12.1 แผนการดำเนินงานรายปี แยกรายไตรมาส", "annual"),
                                (True, "12.2 แผนรายเดือนของปีที่ขอรับการสนับสนุนงบประมาณ", "monthly")]:
        sub(label,page=monthly and not flow)
        b.plan(doc,tbl[key],monthly,width,chart=not profile or "gantt" in opts,official=True)
        if not monthly:
            original(81,82)
    figure(12)
    heading(13,12 in figs and not flow)
    kpis=grid(["ผลผลิตและผลลัพธ์","ปีที่ 1","ปีที่ 2","ปีที่ 3"],
         [[name,*row] for name,row in zip(b.KPI,tbl["kpi"])],[6.2,3.4,3.4,3.4],cent=(1,2,3))
    if flow:
        for row in kpis.rows[:-1]:
            for c in row.cells:
                c.paragraphs[0].paragraph_format.keep_with_next=True
    narrative(13)
    heading(14)
    narrative(14)
    grid(["ชื่อหน่วยงานสนับสนุน","รูปแบบการสนับสนุน"],tbl["partners"] or [[PENDING,PENDING]],[6,10.4])
    heading(15)
    sub("15.1 เศรษฐกิจ")
    for i, title in enumerate(("เพิ่มรายได้","ลดรายจ่าย")):
        para(doc,title+"   "+obj["impacts"][i])
    impact_parts=[[],[],[]]
    if flow:
        part=0
        for line in sections["15"].splitlines():
            m=re.match(r"^\s*15\.([123])\s*(เศรษฐกิจ|สังคม|สิ่งแวดล้อม)\s*",line)
            if m:
                part=int(m[1])-1
                line=line[m.end():]
            if line.strip():
                impact_parts[part].append(line.strip())
        for line in impact_parts[0]:
            para(doc,line,indent=True)
    else:
        narrative(15)
    figure(15)
    for i, title in enumerate(("15.2 สังคม","15.3 สิ่งแวดล้อม"),2):
        sub(title)
        para(doc,obj["impacts"][i],indent=True)
        for line in impact_parts[i-1]:
            para(doc,line,indent=True)
    heading(16)
    narrative(16)
    grid(["ปีที่ 1","ปีที่ 2","ปีที่ 3"],[obj["annual_budget"]],[1,1,1],cent=(0,1,2))
    sub("งบประมาณปีที่ขอรับการสนับสนุนตามกิจกรรมข้อ 12.2")
    para(doc,obj.get("requested_budget") or PENDING,keep=True)
    grid(["กิจกรรม","รายการค่าใช้จ่าย","ปริมาณ","ราคาต่อหน่วย","รวมเงิน (บาท)"],
         tbl["costs"] or [[PENDING]*5],[1.8,4.5,3.5,3.1,3.5],cent=(0,3,4))
    heading(17)
    narrative(17)
    figure(17)
    heading(18)
    narrative(18)
    doc.paragraphs[-1].paragraph_format.keep_with_next=True
    # Keep the original signatory field and the three fill-in attachments, each on a proper page.
    ps[139].paragraph_format.page_break_before = False
    ps[139].paragraph_format.line_spacing = Pt(115)
    ps[139].paragraph_format.keep_together = True
    original(139)
    for i in (179,218,226):
        ps[i].paragraph_format.page_break_before = True
    original(*[i for i in range(179,214) if i not in (187,192,201)])
    original(218)
    attendance = ts[10]
    while len(attendance.rows) < 51:
        attendance._tbl.append(deepcopy(attendance.rows[-1]._tr))
    for n,row in enumerate(attendance.rows[1:],1):
        row.height = Cm(.91)
        c = row.cells[0]
        if not c.text.strip():
            b.write(c.paragraphs[0],str(n),13,False,BLACK,FACE)
    form_table(10)
    original(*range(226,len(ps)))
    ps[239]._p.addnext(ts[11]._tbl)

    sub("รายการตรวจสอบก่อนลงนามและยื่นข้อเสนอ",True)
    checks = obj["missing"] or ["ตรวจเอกสารแนบและลายเซ็นตามแบบที่ใช้สำหรับปีที่ยื่น"]
    grid(["ลำดับ","รายการที่ต้องตรวจสอบและหลักฐานที่ต้องจัดเตรียม","สถานะ"],
         [[i,v,"รอตรวจ"] for i,v in enumerate(checks,1)],[1.5,12.4,2.5],size=16,cent=(0,2),pad=75)
    names = {x.get("role"):x["original"]["name"] for x in uploads}
    b.sources(doc,refs,[names.get(k,k) for k in ("proposal_guide","regional_plan","proposal_template")])
    b.graphics(doc,obj,demo,canvas=not profile or "canvas" in opts,compact=smart.get("canvas"))
    if profile:
        report_layout.apply(doc,opts,protected)
    output=BytesIO()
    doc.save(output)
    return output.getvalue()
