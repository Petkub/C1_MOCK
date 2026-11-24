#!/usr/bin/env python3
"""
Write each problem's own PDF from its set's PDF (C1_MOCK has no Typst sources in this repo: the set PDFs were built
from the Typst sources in Mock_Test_Solutions.zip, Source/typst/; page 1 is the cover, page 1 + i is problem i).

  python3 tools/split_pdfs.py            write student/Mock_KK/<i>/<i>_<EnglishTitle>.pdf for every problem
  python3 tools/split_pdfs.py --check    exit 1 when a problem PDF is missing or differs from its page

Needs poppler-utils (pdfseparate, pdftotext); teacher-side only, never run on a student's computer.
Each page is checked to hold its problem's Thai title before it is written. The output is deterministic: an
unchanged set PDF gives byte-identical problem PDFs, so a release ships only the PDFs that changed.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BATCH = os.path.join(REPO, "problems", "batch")
STUDENT = os.path.join(REPO, "student")


def page_text(pdf, page):
    return subprocess.run(["pdftotext", "-f", str(page), "-l", str(page), pdf, "-"], check=True,
                          stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")


def squash(text):
    return "".join(text.split())


def holds(page, i, title):
    """True when the page's head is problem i with this Thai title. pdftotext repeats some Thai clusters
    ("จำนวนคู่คู่คู่มิตร") and may put the title before "ข้อ", so the head lines must hold "ข้อ" and i, and the
    title only has to appear in order (as a subsequence) in the other head lines."""
    lines = [ln.strip() for ln in page.splitlines() if ln.strip()][:4]
    if "ข้อ" not in lines or str(i) not in lines:
        return False
    rest = iter(squash("".join(ln for ln in lines if ln not in ("ข้อ", str(i)))))
    return all(c in rest for c in squash(title))


def stable(data):
    """pdfseparate writes a random file /ID in the trailer: replace it by one made from the rest of the file, so the
    same page always gives the same bytes. The trailer comes after the xref table, so no offset changes."""
    t = data.rfind(b"trailer")
    a = data.find(b"/ID [", t)
    b = data.find(b"] /Root", a)
    if t < 0 or a < 0 or b < 0:
        raise SystemExit("unexpected pdfseparate output (no trailer /ID)")
    h = hashlib.md5(data[:a] + data[b:]).hexdigest()
    return data[:a] + b"/ID [<" + h.encode() + b"> <" + h.encode() + b">" + data[b:]


def main():
    check = "--check" in sys.argv[1:]
    with open(os.path.join(BATCH, "sets.json"), encoding="utf-8") as f:
        sets = json.load(f)
    with open(os.path.join(BATCH, "problems.json"), encoding="utf-8") as f:
        meta = json.load(f)
    bad, written = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for s in sets:
            pdf = os.path.join(STUDENT, *layout.set_pdf_path(s).split("/"))
            subprocess.run(["pdfseparate", pdf, os.path.join(tmp, f"{s['set']}_%d.pdf")], check=True)
            for i, pid in enumerate(s["problems"], 1):
                e = meta[str(pid)]
                page = os.path.join(tmp, f"{s['set']}_{i + 1}.pdf")
                if not holds(page_text(pdf, i + 1), i, e["title"]):
                    bad.append(f"{layout.folder(s)} page {i + 1}: no title {e['title']!r}")
                    continue
                dest = os.path.join(STUDENT, *layout.pdf_path(s, i, e["en"]).split("/"))
                with open(page, "rb") as f:
                    data = stable(f.read())
                if check:
                    try:
                        with open(dest, "rb") as f:
                            same = f.read() == data
                    except OSError:
                        same = False
                    if not same:
                        bad.append(f"{layout.pdf_path(s, i, e['en'])} is missing or stale")
                    continue
                d = os.path.dirname(dest)
                os.makedirs(d, exist_ok=True)
                for old in os.listdir(d):                   # one PDF per problem folder: an earlier title's file goes
                    if old.endswith(".pdf") and old != os.path.basename(dest):
                        os.remove(os.path.join(d, old))
                with open(dest, "wb") as f:
                    f.write(data)
                written += 1
    if bad:
        print("\n".join(bad))
        return 1
    print("problem PDFs up to date" if check else f"wrote {written} problem PDFs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
