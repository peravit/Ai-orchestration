"""Choose between already reviewed files, retaining the score of the exact delivery."""
from .rubric import VALUES, token


def select(reviews,rows):
    if len(reviews)!=3 or {r["rubric_id"] for r in reviews}!={token(rows)}:
        raise ValueError("ต้องตรวจครบสามฉบับด้วยเกณฑ์ชุดเดียวกัน")
    # A newly found pre-existing problem is not a reason to roll back to an
    # uncorrected file. Do not reward older drafts for those blind spots.
    candidates=[]
    for i,r in enumerate(reviews):
        unresolved=set()
        for stage in reviews[1:i+1]:
            for d in stage["changes"]:
                if (d["cause"]=="regression" and
                        VALUES[r["checks"][d["id"]]["status"]]<VALUES[d["before"]]):
                    unresolved.add(d["id"])
        issues=r["checklist"]
        critical=sum(c["severity"]=="critical" for c in issues)
        adjusted={key: VALUES[v["status"]] for key,v in r["checks"].items()}
        for later in reviews[i+1:]:
            for d in later["changes"]:
                if d["cause"]=="overlooked":
                    adjusted[d["id"]]=min(adjusted[d["id"]],VALUES[d["after"]])
        def weighted(axis):
            return sum(rows[k][axis]*v/2 for k,v in adjusted.items())
        candidates.append(dict(version=i,critical=critical,regressions=sorted(unresolved),
                               readiness=r["total"],document=r["document"],compare_ready=weighted("ready"),compare_doc=weighted("document")))
    def rank(c):
        return (-c["critical"],-len(c["regressions"]),c["compare_doc"]+c["compare_ready"],
                c["compare_ready"],c["version"])
    winner=max(candidates,key=rank)
    i=winner["version"]
    return dict(version=i,candidates=candidates,
                reason=f"ส่งมอบ V{i} · ค้างระดับวิกฤต {winner['critical']} ข้อ · ถดถอยจากการแก้ {len(winner['regressions'])} ข้อ · "
                       f"พร้อมยื่น {winner['readiness']:g} · คุณภาพเอกสาร {winner['document']:g} "
                       "พิจารณาจำนวนข้อวิกฤตและข้อถดถอยก่อนผลรวมสองมิติ (ตัดแต้มที่เกิดจากการมองข้ามปัญหาเดิมตอนเปรียบเทียบ) ให้ความพร้อมยื่นเป็นลำดับต่อมา เมื่อเท่ากันเลือกฉบับใหม่กว่า")
