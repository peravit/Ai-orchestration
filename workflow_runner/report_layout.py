"""Local-only Word layout rules shared by the two SCI templates."""
from docx.shared import Pt, RGBColor
from docx.oxml.ns import qn
from . import brief as b
from .thai_wrap import hints


def extras(doc,obj,opts,width,*,page=False):
    if "summary" not in opts and "infographic" not in opts:
        return
    b.heading(doc,"สรุปโครงการ",obj["sections"]["2"],page)
    if "summary" in opts:
        b.grid(doc,["ประเด็น","รายละเอียด"],[
            ["พื้นที่",obj["location"]],["กลุ่มเป้าหมาย",obj["group"]],
            ["วัตถุประสงค์","\n".join(obj["objectives"])],["ระยะเวลา",obj["duration"]],
            ["งบประมาณที่ขอ",obj.get("requested_budget") or "[รอยืนยัน]"]],
            [width*.26,width*.74],two=True,size=16)
    if "infographic" in opts:
        b.part(doc,"เป้าหมายปีแรก")
        tiles=b.table(doc,[width/3]*3,2,85,"FFFFFF",9)
        for i,row in enumerate(obj["tables"]["kpi"][:6]):
            c=tiles.cell(i//3,i%3)
            b.cell(c,row[0],["E5F2E9","FAEFD8","E3F1F5"][i%3],17,True,b.INK,1)
            b.write(b.fmt(c.add_paragraph(),3,1,1),b.KPI[i],14,False,b.GRAY)


def apply(doc,opts,protected=()):
    """Keep the official cover, form controls and signature/attachment XML unchanged."""
    smart=opts.get("smart",{})
    font=opts.get("font",{})
    face=font.get("face")
    modern="modern" in opts
    gov="government" in opts
    accent={"เขียวเข้ม":"174D3B","น้ำเงิน":"173C62","เทาเข้ม":"383D47"}[
        opts.get("table",{}).get("accent","น้ำเงิน" if modern else "เขียวเข้ม")]
    def style(p,table=False):
        fmt=p.paragraph_format
        if smart.get("flow"):
            b.node(p._p.get_or_add_pPr(),"wordWrap",val="1")
            b.node(p._p.get_or_add_pPr(),"autoSpaceDE",val="0")
        heading=bool(p._p.xpath("./w:pPr/w:outlineLvl"))
        if heading and smart:
            fmt.keep_with_next=smart["headings"]
        if smart.get("flow") and not table:
            fmt.widow_control=True
            if not heading and fmt.first_line_indent:
                fmt.space_after=Pt(3)
        for r in p.runs:
            if not r.text:
                continue
            pr=r._r.get_or_add_rPr()
            if smart.get("flow") and (table or fmt.first_line_indent):
                for t in r._r.xpath("./w:t"):
                    if t.text:
                        t.text=hints(t.text)
            for lang in pr.xpath("./w:lang"):
                lang.set(qn("w:eastAsia"),"th-TH")
                lang.set(qn("w:bidi"),"th-TH")
            if face:
                r.font.name=face
                for part in ("cs","eastAsia"):
                    pr.rFonts.set(qn("w:"+part),face)
                if not table and fmt.first_line_indent:
                    r.font.size=Pt(font["size"])
                    for cs in pr.xpath("./w:szCs"):
                        cs.set(qn("w:val"),str(font["size"]*2))
            if heading and (modern or gov):
                if gov:
                    fmt.keep_together=True
                    fmt.space_before=Pt(6)
                r.font.color.rgb=RGBColor.from_string("173C62" if modern else "121212")
                if modern:
                    r.underline=False
                    fmt.space_before=Pt(10)
    for p in doc.paragraphs:
        if p._p not in protected:
            style(p)
    for t in doc.tables:
        if t._tbl in protected:
            continue
        for i,row in enumerate(t.rows):
            pr=row._tr.get_or_add_trPr()
            if smart and not smart["rows"]:
                for node in pr.xpath("./w:cantSplit"):
                    pr.remove(node)
            elif smart.get("rows") and not pr.xpath("./w:cantSplit"):
                b.node(pr,"cantSplit")
            for c in row.cells:
                for p in c.paragraphs:
                    style(p,True)
                for sh in c._tc.xpath("./w:tcPr/w:shd"):
                    color=sh.get(qn("w:fill"))
                    if color==b.GREEN:
                        sh.set(qn("w:fill"),accent if "table" in opts else "51565B")
                    elif color==b.LIGHT and "table" not in opts:
                        sh.set(qn("w:fill"),"FFFFFF")


def reflow(data,profile):
    """A bounded second layout pass. Leave template forms and all text untouched."""
    from io import BytesIO
    from docx import Document
    from .report_skills import options
    smart=options(profile).get("smart",{})
    if not smart.get("flow"):
        return data
    doc=Document(BytesIO(data))
    for p in doc.paragraphs:
        if p._p.xpath("./w:pPr/w:wordWrap") and p.paragraph_format.first_line_indent:
            p.paragraph_format.space_after=Pt(2)
    for table in doc.tables:
        # Tighten padding on generated data grids, never on the cover or blank attachments.
        if not table._tbl.xpath("./w:tr[1]/w:trPr/w:tblHeader") or not table._tbl.xpath(".//w:pPr/w:wordWrap"):
            continue
        for el in table._tbl.xpath("./w:tblPr/w:tblCellMar/*"):
            if el.get(qn("w:type"))=="dxa":
                el.set(qn("w:w"),str(min(35,int(el.get(qn("w:w"))))))
    output=BytesIO()
    doc.save(output)
    return output.getvalue()
