"""Local, rule-based guidance. No model calls or storage."""
import re
from decimal import Decimal
from fastapi import HTTPException
from pydantic import BaseModel, Field


class Diagnostic(BaseModel):
    problem: str = Field(max_length=1800)
    times: str = Field("", max_length=4000)
    pages: str = Field("", max_length=20000)
    total_pages: int | None = None


def diagnose(body: Diagnostic):
    desc = body.problem.lower().strip()
    if not desc:
        raise HTTPException(400, "Describe what went wrong first.")
    pdf = body.total_pages is not None or body.pages.strip() or re.search(
        r"pdf|document|ocr|scann|pages?", desc)
    video = re.search(r"video|render|frame|encod|mp4", desc)
    kind = "pdf" if pdf else "video" if video else "other"
    times = {}
    for line in body.times.splitlines():
        if not line.strip():
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        if not 0 < len(name) <= 60 or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,6})?", value.strip()):
            raise HTTPException(400, "Use one stage per line with seconds, like stage=seconds. Use a decimal point and up to six decimal places.")
        if name.lower() in (s.lower() for s in times):
            raise HTTPException(400, "Use a different name for each stage.")
        times[name] = Decimal(value.strip())
    total = sum(times.values())
    if times and not total:
        raise HTTPException(400, "Record a positive duration for at least one stage.")
    ranking = [dict(name=k, seconds=float(v), share=round(float(100*v/total), 1))
               for k,v in sorted(times.items(), key=lambda pair: -pair[1])]
    n = body.total_pages
    missing, covered = None, None
    if n is not None or body.pages.strip():
        if n is None or not 1 <= n <= 10000 or not body.pages.strip():
            raise HTTPException(400, "Provide both the document length (up to 10,000 pages) and page IDs, or enter none for zero pages.")
        present = set()
        if body.pages.strip().lower() != "none":
            for term in body.pages.split(","):
                match = re.fullmatch(r"([0-9]{1,5})(?:\s*-\s*([0-9]{1,5}))?", term.strip())
                if not match:
                    raise HTTPException(400, "Use page numbers or ranges separated by commas.")
                lo, hi = int(match[1]), int(match[2] or match[1])
                if not 1 <= lo <= hi <= n:
                    raise HTTPException(400, "Check that each range is in order and within the document.")
                present.update(range(lo,hi+1))
        missing = sorted(set(range(1,n+1))-present)
        covered = len(present)
    if kind == "pdf":
        steps = ["Compare the PDF page count with the page IDs in the extracted text. Use file order, starting at page one.",
                 "For a blank page, try selecting text in the original. If it is a scanned image, run optical character recognition (OCR) on that page.",
                 "If the text exists but the answer skips it, check which passages reached the model. Try asking about one page with a known answer."]
        if missing:
            steps.insert(0, "Check the first unlisted page in your extraction log. Retry that page alone and compare it with the original.")
    elif kind == "video":
        steps = ["Time queueing, generation, encoding and download separately for the same clip.",
                 "If queueing dominates, check provider wait time. If generation dominates, try a shorter clip at the same resolution.",
                 "If encoding dominates, change one export setting and compare time and quality. For slow downloads, check file size and connection speed."]
    else:
        steps = ["Record the input, the expected output and what actually happened.",
                 "Time each step separately on the same input. Compare with a run that works.",
                 "If you isolate a compatible numerical Python function, use Studio or Verify to test it."]
    if ranking:
        steps.insert(0, "Repeat the longest recorded stage on the same input. Change one setting and compare both time and output quality.")
    return dict(kind=kind, total=float(total), ranking=ranking, missing=missing,
                covered=covered, total_pages=n, steps=steps)

