"""Editable SCI full project, set in the two-column style of a completed brief."""
import re
from io import BytesIO
from urllib.parse import urlparse
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.section import WD_SECTION, WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT

INK="1C302B"
GREEN="174D3B"
SOFT="EFF4EF"
LIGHT="F3F4F2"
GRAY="53655E"
GOLD="9D631F"
BLUE="216475"
WHITE="FFFFFF"
W=17.6
LABELS=["หน่วยงานผู้เสนอ","ชื่อโครงการ","ห่วงโซ่คุณค่า","ผู้รับผิดชอบ","ลักษณะโครงการ","หลักการและเหตุผล",
        "วัตถุประสงค์","กลุ่มเป้าหมาย","ระยะเวลาดำเนินงาน","ห่วงโซ่คุณค่า","แผนธุรกิจชุมชน","แผนการดำเนินงาน",
        "ผลผลิตและผลลัพธ์","หน่วยงานสนับสนุน","ผลกระทบ","งบประมาณ","ติดตามและประเมินผล","การเผยแพร่"]
KPI=["ผู้รับการถ่ายทอด (คน)","องค์ความรู้ เทคโนโลยี นวัตกรรมที่นำไปใช้ในชุมชน (เรื่อง)","วิทยากรตัวคูณ (คน)","ความพึงพอใจ (%)","ผู้ใช้ประโยชน์จริง (คน)","มูลค่าทางเศรษฐกิจ (บาท)","อื่น ๆ (โปรดระบุ)"]
CANVAS=["พันธมิตรหลัก","กิจกรรมหลัก","ทรัพยากรหลัก","คุณค่าที่ส่งมอบ","ความสัมพันธ์กับลูกค้า","ช่องทางเข้าถึง","กลุ่มลูกค้า","โครงสร้างต้นทุน","รายได้"]
def verify(obj):
    for name,count,cols in [('swot',4,2),('sti',3,5),('canvas',9,None)]:
        data=obj.get(name)
        if not isinstance(data,list) or len(data)!=count:
            raise ValueError(f"ตรวจ {name} ต้องมี {count} รายการ")
        for i,r in enumerate(data,1):
            row=r if cols else [r]
            if not isinstance(row,list) or len(row)!=(cols or 1):
                actual=len(row) if isinstance(row,list) else 0
                raise ValueError(f"{name} แถวที่ {i} ต้องมีข้อความ {cols} ช่อง ได้ {actual} ช่อง ให้รวมประเด็นที่เกี่ยวข้องโดยรักษาสาระเดิม")
            if any(not isinstance(x,str) or not x.strip() for x in row):
                raise ValueError(f"{name} รายการที่ {i} ต้องใส่ข้อความที่ไม่ว่างทุกช่อง")

def node(el,tag,**attrs):
    v=OxmlElement("w:"+tag)
    for k,val in attrs.items():
        v.set(qn("w:"+k),str(val))
    el.append(v)
    return v

def write(p,s,size=16,bold=False,color=INK,face="Cordia New"):
    r=p.add_run(str(s))
    r.bold=bold
    r.font.name=face
    r.font.size=Pt(size)
    r.font.color.rgb=RGBColor.from_string(color)
    pr=r._element.get_or_add_rPr()
    pr.rFonts.set(qn("w:cs"),face)
    node(pr,"szCs",val=int(size*2))
    node(pr,"bCs",val=int(bold))
    node(pr,"lang",val="th-TH",bidi="th-TH")
    return r

def fmt(p,before=0,after=0,align=0,leading=1.0,keep=False):
    f=p.paragraph_format
    f.space_before=Pt(before)
    f.space_after=Pt(after)
    f.line_spacing=leading
    f.keep_with_next=keep
    f.widow_control=True
    p.alignment=align
    return p

def txt(doc,s,size=16,bold=False,color=INK,before=0,after=4,align=0,keep=False):
    p=fmt(doc.add_paragraph(),before,after,align,keep=keep)
    write(p,s,size,bold,color)
    return p

def heading(doc,title,sub="",page=False):
    p=fmt(doc.add_paragraph(style="Heading 1"),0,5,keep=True)
    if page:p.paragraph_format.page_break_before=True
    write(p,title,16,True,GREEN,"Leelawadee UI")
    if sub:txt(doc,sub,15,False,GRAY,after=8,keep=True)

def part(doc,s):
    p=txt(doc,s,17,True,GREEN,before=6,after=4,keep=True)
    node(p._p.get_or_add_pPr(),"outlineLvl",val=1)

def table(doc, widths, n, pad=65, edge="B5C3BB", line=4):
    t=doc.add_table(rows=n,cols=len(widths))
    t.autofit=False
    t.alignment=WD_TABLE_ALIGNMENT.CENTER
    pr=t._tbl.tblPr
    borders=node(pr,"tblBorders")
    for k in ("top","bottom","left","right","insideH","insideV"):
        node(borders,k,val="single",sz=line,color=edge)
    margin=node(pr,"tblCellMar")
    for k in ("top","bottom","left","right"):
        node(margin,k,w=pad if k in ("top","bottom") else min(105,pad+25),type="dxa")
    for col,w in zip(t.columns,widths):
        col.width=Cm(w)
        for c in col.cells:c.width=Cm(w)
    return t

def paint(c,fill):
    node(c._tc.get_or_add_tcPr(),"shd",fill=fill)
def cell(c,text,bg=WHITE,size=15,bold=False,color=INK,align=0,center=False):
    paint(c,bg)
    c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER if center else WD_CELL_VERTICAL_ALIGNMENT.TOP
    p=fmt(c.paragraphs[0],align=align)
    write(p,text,size,bold,color)
    return p

def grid(doc,headers,rows,widths,*,two=False,size=15,cent=(),pad=55):
    t=table(doc,widths,1+len(rows),pad,edge="9EA9A2" if two else "B6C6BD")
    for i,row in enumerate(t.rows):
        tr=row._tr.get_or_add_trPr()
        if not i:node(tr,'tblHeader')
        node(tr,"cantSplit")
        for j,c in enumerate(row.cells):
            if i==0:
                p=cell(c,headers[j],"DFE4DF" if two else GREEN,15,True,INK if two else WHITE,1,True)
                p.paragraph_format.keep_with_next=True
            else:
                label=two and j==0
                cell(c,rows[i-1][j],LIGHT if label else (WHITE if i%2 or two else "F5F8F6"),
                     size,label,GREEN if label else INK,1 if j in cent else 0,not two)
    return t

def items(doc,entries):
    rows=[(f"{k}. {LABELS[k-1]}" if isinstance(k,int) else k,v) for k,v in entries]
    return grid(doc,["รายการ","เนื้อหา"],rows,[4.35,W-4.35],two=True,size=16,pad=75)

def setup(sec,demo=False,wide=False):
    if wide:sec.orientation=WD_ORIENT.LANDSCAPE
    w,h=(29.7,21) if wide else (21,29.7)
    sec.page_width,sec.page_height=Cm(w),Cm(h)
    sec.left_margin=sec.right_margin=Cm(1.7)
    sec.top_margin=sec.bottom_margin=Cm(1.75)
    sec.header_distance=sec.footer_distance=Cm(.75)
    for is_header,area in [(True,sec.header),(False,sec.footer)]:
        area.is_linked_to_previous=False
        p=fmt(area.paragraphs[0])
        p.style="Normal"
        p.paragraph_format.tab_stops.add_tab_stop(Cm(w-3.42),WD_TAB_ALIGNMENT.RIGHT)
        border=node(p._p.get_or_add_pPr(),"pBdr")
        node(border,"bottom" if is_header else "top",val="single",sz=7,space=3,color="60947C")
        if is_header:
            write(p,"SCI    แพลตฟอร์มบ่มเพาะหมู่บ้านวิทยาศาสตร์",13,True,GREEN)
            write(p,"\t"+("แผนภาพประกอบโครงการ" if wide else "ข้อเสนอโครงการฉบับสมบูรณ์"),13,True,GRAY)
        else:
            write(p,"ตัวอย่างจำลอง ห้ามใช้ยื่น" if demo else "ร่างเพื่อพิจารณา",13,True,GRAY)
            write(p,"\tหน้า  ",13,False,GRAY)
            node(p._p,"fldSimple",instr="PAGE")

def diagram(doc,figs,k):
    if k not in figs:return
    pic,data=figs[k]
    p=fmt(doc.add_paragraph(),7,1,1,keep=True)
    p.add_run().add_picture(BytesIO(data),width=Cm(W-.1))
    txt(doc,pic["caption"],14,False,GRAY,after=5,align=1)

def swot(doc,data,width=W):
    part(doc,"ปัจจัยภายในและภายนอกที่มีผลต่อโครงการ")
    t=table(doc,[width/2,width/2],2,95,"FFFFFF",13)
    for i,(label,color,bg) in enumerate([("S    จุดแข็ง",GREEN,"E4F1E8"),("W    จุดอ่อน",GOLD,"FAEFDE"),("O    โอกาส",BLUE,"E4F1F3"),("T    อุปสรรค","904435","F8E8E4")]):
        c=t.cell(i//2,i%2)
        cell(c,label,bg,17,True,color)
        for v in data[i]:
            p=fmt(c.add_paragraph(),2)
            p.paragraph_format.left_indent=Cm(.28)
            p.paragraph_format.first_line_indent=Cm(-.28)
            write(p,"•\u00a0"+v,15)

    return t

def plan(doc,rows,months,width=W,chart=True,official=False):
    periods=["ต.ค.","พ.ย.","ธ.ค.","ม.ค.","ก.พ.","มี.ค.","เม.ย.","พ.ค.","มิ.ย.","ก.ค.","ส.ค.","ก.ย."] if months else [f"{i}" for i in range(1,13)]
    yearly=official and not months
    method="วิธีดำเนินงานและสิ่งส่งมอบ⁵" if yearly else "วิธีดำเนินงานและสิ่งส่งมอบ"
    owner="ผู้รับผิดชอบ⁴" if yearly else "ผู้รับผิดชอบ"
    if not chart:
        grid(doc,["กิจกรรม","เดือน" if months else "ไตรมาส","วิธี⁵ และผู้รับผิดชอบ⁴" if yearly else "วิธีและผู้รับผิดชอบ","งบ (บาท)"],
             [[r["activity"]," ".join(periods[n-1] for n in r["periods"]),r.get("method","")+"\n"+r.get("owner",""),r.get("cost","")] for r in rows],
             [width*.30,width*.17,width*.33,width*.20],size=14,pad=40)
        return
    t=table(doc,[width-9.6]+[.8]*12,len(rows)+1+int(yearly),32,"C0CDC4")
    if yearly:
        periods=[f"Q{1+i%4}" for i in range(12)]
        head=t.rows[0]
        node(head._tr.get_or_add_trPr(),"tblHeader")
        cell(head.cells[0],"แผน 3 ปี",GREEN,14,True,WHITE,1,True)
        for n in range(3):
            group=head.cells[1+n*4].merge(head.cells[4+n*4])
            cell(group,f"ปีที่ {n+1}",GREEN,14,True,WHITE,1,True)
    for i,row in enumerate(t.rows[int(yearly):]):
        node(row._tr.get_or_add_trPr(),"cantSplit")
        if not i:node(row._tr.get_or_add_trPr(),"tblHeader")
        for j,c in enumerate(row.cells):
            if j:
                tc=node(c._tc.get_or_add_tcPr(),"tcMar")
                for side in ['left','right']:node(tc,side,w=0,type="dxa")
            if not i:
                cell(c,periods[j-1] if j else ("กิจกรรมรายเดือน" if months else "กิจกรรมรายไตรมาส"),GREEN,12 if j else 15,True,WHITE,1,True)
            elif not j:
                cell(c,rows[i-1]['activity'],LIGHT,14,True,INK,0,True)
            else:
                on=j in rows[i-1]['periods']
                bg=[GREEN,GOLD,BLUE][(j-1)//4] if on else ("F0F4F1" if ((j-1)//(3 if months else 4))%2 else WHITE)
                cell(c,"●" if on else "",bg,10,False,WHITE,1,True)
    for c in t.rows[-1].cells:
        c.paragraphs[-1].paragraph_format.keep_with_next=True
    legend=("เขียว ต.ค.–ม.ค.   น้ำตาล ก.พ.–พ.ค.   น้ำเงิน มิ.ย.–ก.ย." if months else
            "เขียว ไตรมาส 1–4 ปีแรก   น้ำตาล 5–8 ปีที่สอง   น้ำเงิน 9–12 ปีที่สาม")
    txt(doc,"แถบสีแสดงช่วงดำเนินงาน    "+legend,13,False,GRAY,3,4)
    grid(doc,["ลำดับ",method,owner,"งบ (บาท)"],
         [[i,r.get("method",""),r.get("owner",""),re.sub(r"(?m)(?<=\d) บาท$", "", r.get("cost",""))] for i,r in enumerate(rows,1)],
         [1.4,width-9.5,4.9,3.2],size=14,cent=(0,3),pad=40)


def band(doc,title,subtitle):
    t=table(doc,[26.3],1,120,WHITE,1)
    c=t.cell(0,0)
    cell(c,title,GREEN,23,True,WHITE)
    write(fmt(c.add_paragraph(),1),subtitle,17,False,"DFEEE5")
    fmt(doc.add_paragraph(),leading=Pt(8))

def graphics(doc,obj,demo,*,canvas=True,compact=False):
    sec=doc.add_section(WD_SECTION.NEW_PAGE)
    setup(sec,demo,True)
    band(doc,"แผนพัฒนาชุมชนด้วยวิทยาศาสตร์ เทคโนโลยีและนวัตกรรม",obj["sections"]["2"])
    colors=[(GREEN,"E5F2E9"),(GOLD,"FAEFD8"),(BLUE,"E3F1F5")]
    t=table(doc,[2.8,4.3,6.25,4.35,4.3,4.3],4,120,WHITE,12)
    for j,name in enumerate(["ระยะ","ปัจจัยนำเข้า","กระบวนการและกิจกรรม","ผลผลิต","ผลลัพธ์","ผลกระทบที่คาด"]):
        cell(t.cell(0,j),name,"334D45",16,True,WHITE,1,True)
    for i,(row,(fg,bg)) in enumerate(zip(obj["sti"],colors),1):
        t.rows[i].height=Cm(3.1)
        cell(t.cell(i,0),f"ปีที่ {i}\n"+["อยู่รอด","เข้มแข็ง","เติบโต"][i-1],fg,18,True,WHITE,1,True)
        for j,val in enumerate(row,1):
            cell(t.cell(i,j),val,bg,16,j==2,INK,0,True)
    part(doc,"การอ่านแผน")
    txt(doc,"อ่านจากซ้ายไปขวาในแต่ละปี กิจกรรมสร้างผลผลิตที่ตรวจนับได้ ส่วนผลลัพธ์และผลกระทบต้องตรวจจากการใช้จริงตามข้อ 13 และ 15",16)
    if not canvas:
        return
    p=fmt(doc.add_paragraph(),leading=Pt(1))
    p.paragraph_format.page_break_before=True
    band(doc,"โมเดลธุรกิจชุมชน    /    Community Business Model Canvas",obj["sections"]["2"])
    t=table(doc,[5.26]*5,2,70 if compact else 100,WHITE,14)
    for row in t.rows:row.height=Cm(3.6 if compact else 4.0)
    def box(c,index,fg,bg):
        cell(c,f"{index+1:02}   {CANVAS[index]}",bg,15 if compact else 17,True,fg)
        for line in obj["canvas"][index].splitlines():
            if line.strip():write(fmt(c.add_paragraph(),2 if compact else 5),line.strip(),14 if compact else 16)
    for j,index in [(0,0),(2,3),(4,6)]:
        c=t.cell(0,j).merge(t.cell(1,j))
        for p in c.paragraphs[1:]:c._tc.remove(p._p)
        fg,bg={0:(GREEN,"E1F0DF"),2:(GOLD,"FCEBCE"),4:("893B41","F8E7E8")}[j]
        box(c,index,fg,bg)
    for i in range(2):
        box(t.cell(i,1),i+1,BLUE,"DFEEF6")
        box(t.cell(i,3),i+4,"604992","EEE9F8")
    fmt(doc.add_paragraph(),leading=Pt(2))
    bot=table(doc,[13.15,13.15],1,105,WHITE,14)
    bot.rows[0].height=Cm(1.9 if compact else 2.4)
    box(bot.cell(0,0),7,GREEN,"E1F0DF")
    box(bot.cell(0,1),8,GOLD,"FCEBCE")
    txt(doc,"กรอบธุรกิจที่เสนอให้กลุ่มตรวจสอบกับลูกค้าและคู่ค้า ก่อนสรุปต้นทุน ราคา และรายได้จากยอดขายจริง",15,True,GRAY,6,2,1)

def sources(doc,refs,names):
    heading(doc,"เอกสารอ้างอิงและหลักฐานประกอบ","ใช้รหัสในวงเล็บเหลี่ยมเพื่อย้อนกลับมาดูแหล่งข้อมูล กดที่ชื่อเรื่องเพื่อเปิดต้นทาง",True)
    part(doc,"เอกสารกำหนดกรอบงาน")
    for code,name in zip("กขค",names):txt(doc,"["+code+"]   "+name,15)
    part(doc,"งานศึกษาและข้อมูลจากหน่วยงาน")
    for r in refs:
        p=fmt(doc.add_paragraph(),5,1,keep=True)
        write(p,"["+r["id"]+"]   ",15,True,GREEN)
        run=write(p,r["title"],15,True,BLUE)
        if urlparse(r["url"]).scheme in ("http","https"):
            link=OxmlElement("w:hyperlink")
            link.set(qn("r:id"),p.part.relate_to(r["url"],RT.HYPERLINK,is_external=True))
            link.append(run._r)
            p._p.append(link)
        txt(doc,f"{r.get('publisher','')}  ({r.get('year','')})",14,False,GRAY,after=3)


def compose(obj,refs,pics,names,demo,profile=None):
    from . import report_layout, report_skills
    opts=report_skills.options(profile)
    verify(obj)
    doc=Document()
    doc.core_properties.title=obj["sections"]["2"]
    doc.core_properties.author="SCI"
    setup(doc.sections[0],demo)
    figs={spec["section"]:(spec,data) for spec,data in pics}
    s=obj["sections"]
    t=obj["tables"]
    heading(doc,"ข้อเสนอโครงการบ่มเพาะหมู่บ้านวิทยาศาสตร์",obj["status"])
    report_layout.extras(doc,obj,opts,W)
    items(doc,[(i,s[str(i)]) for i in range(1,6)])
    if t["people"]:
        part(doc,"คณะทำงาน")
        grid(doc,["ชื่อและติดต่อ","หน้าที่","เทคโนโลยี","ประสบการณ์"],t["people"],[4.9,4,4.3,4.4])
    part(doc,"6. หลักการและเหตุผล")
    for para in s["6"].splitlines():
        if para.strip():txt(doc,para,16,after=6)
    if obj["prior_years"] or t["history"]:
        part(doc,"ผลการดำเนินงานที่ผ่านมา")
        for para in obj["prior_years"]:txt(doc,para)
        if t["history"]:grid(doc,["แผนเดิม","ผลดำเนินงาน","ตัวชี้วัดจริง"],t["history"],[5.6,6.4,5.6])
    heading(doc,"วิเคราะห์ปัญหาและแนวทางพัฒนา",page=True)
    if not profile or "swot" in opts:
        swot(doc,obj["swot"])
    part(doc,"เชื่อมปัญหากับวิธีแก้และการวัดผล")
    grid(doc,["ประเด็นปัญหา","แนวทางพัฒนาด้วย วทน. และหลักฐานที่ใช้"],t["problems"],[5.25,12.35],size=16)
    diagram(doc,figs,6)
    heading(doc,"เป้าหมายและการสร้างคุณค่า",page=True)
    goals="\n".join(f"{i})  {x}" for i,x in enumerate(obj["objectives"],1))
    items(doc,[(7,goals+"\n"+s["7"]),(8,obj["group"]+"\n"+s["8"]),
               ("พื้นที่และผู้ประสานงาน",obj["location"]+"\nผู้ประสานงาน  "+obj["contact"]),
               (9,obj["duration"]+"\n"+s["9"]),(10,s["10"])])
    diagram(doc,figs,10)
    part(doc,"11. แผนธุรกิจชุมชน")
    txt(doc,s["11"])
    diagram(doc,figs,11)
    part(doc,"12. แผนการดำเนินงาน     12.1  แผนรายไตรมาสตลอดสามปี")
    plan(doc,t["annual"],False,chart=not profile or "gantt" in opts)
    heading(doc,"12.2  แผนรายเดือนของปีที่ขอรับการสนับสนุน",page=True)
    txt(doc,s["12"],16,after=8)
    plan(doc,t["monthly"],True,chart=not profile or "gantt" in opts)
    if 12 in figs:
        part(doc,"การตรวจสอบผลการดำเนินงาน")
        diagram(doc,figs,12)
    heading(doc,"13. ผลผลิตและผลลัพธ์ที่ตั้งเป้าหมาย",page=12 in figs)
    grid(doc,["ตัวชี้วัด","ปีที่ 1","ปีที่ 2","ปีที่ 3"],[[k,*row] for k,row in zip(KPI,t["kpi"])],
         [6.2,3.8,3.8,3.8],cent=(1,2,3))
    txt(doc,s["13"],16,before=5)
    part(doc,"14. หน่วยงานสนับสนุน")
    txt(doc,s["14"])
    if t["partners"]:grid(doc,["หน่วยงาน","รูปแบบการสนับสนุน"],t["partners"],[6,11.6])
    part(doc,"15. ผลกระทบและการประเมินความคุ้มค่า")
    items(doc,list(zip(["รายได้","รายจ่าย","สังคม","สิ่งแวดล้อม"],obj["impacts"])))
    txt(doc,s["15"],16,before=6)
    diagram(doc,figs,15)
    heading(doc,"16. งบประมาณที่ขอรับการสนับสนุน",page=True)
    txt(doc,s["16"])
    grid(doc,["ปีที่ 1","ปีที่ 2","ปีที่ 3"],[obj["annual_budget"]],[5.8,5.9,5.9],cent=(0,1,2))
    txt(doc,obj.get("requested_budget") or "วงเงินปีที่ขอยังไม่ระบุ",15,True,GREEN,before=5,keep=True)
    if t["costs"]:
        grid(doc,["รหัส","รายการ","ปริมาณ","ราคาต่อหน่วย","รวม"],t["costs"],[1.4,4.65,4.15,3.35,4.05],size=15,cent=(0,3,4),pad=65)
    part(doc,"การติดตามและการเผยแพร่")
    items(doc,[(17,s["17"]),(18,s["18"])])
    diagram(doc,figs,17)
    heading(doc,"หลักฐานและประเด็นที่ต้องยืนยัน",page=True)
    txt(doc,"รายการนี้ใช้ตรวจความพร้อมของร่างก่อนลงนาม ข้อมูลที่ต้องยืนยันควรมีหลักฐานจากผู้รับผิดชอบหรือหน่วยงานที่เกี่ยวข้อง",16,after=9)
    if obj["missing"]:
        grid(doc,["ลำดับ","รายการตรวจสอบสำหรับผู้เสนอโครงการ","สถานะ"],[[i,x,"รอตรวจ"] for i,x in enumerate(obj["missing"],1)],[1.8,13.4,2.4],size=16,cent=(0,2),pad=75)
    else:txt(doc,"ตรวจเอกสารแนบและลายเซ็นตามแบบที่ใช้สำหรับปีที่ยื่น")
    sources(doc,refs,names)
    graphics(doc,obj,demo,canvas=not profile or "canvas" in opts,compact=opts.get("smart",{}).get("canvas"))
    if profile:
        report_layout.apply(doc,opts)
    dest=BytesIO()
    doc.save(dest)
    return dest.getvalue()
