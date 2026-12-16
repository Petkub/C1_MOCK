#!/usr/bin/env python3
"""
Names of the student package (3.0: one folder per problem, the same layout as C2_MOCK 7.2 / C2_PRACTICE 4.0). The one
place the layout is written down for the build tools; Judge/judge.py and Judge/updater.py hold the same rules for
the students' side (the regression test compares them).

  Mock_03/                               set folder: sets.json "dir" ("Mock_" + the set number in two digits)
    Mock_03.pdf                          the whole set with its cover (timed practice like the real exam)
    Makefile, judge.bat                  whole set; make 3 / judge 3 = problem 3
    5/                                   problem 5 (1 ... 6 since 3.1; 1 ... 8 in 3.0)
      M03-5.cpp                          the student's code (create-only: empty at first, never replaced)
      5_Base_Conversion.pdf              the statement of this problem alone (managed: replaced when it changes)
                                         nothing else: no Makefile / judge.bat in a problem folder

A folder name never changes when a problem is replaced or re-titled; the PDF's name follows the English title.
Before 3.0 the package had Mock_3/5.cpp (one folder per set, one digit for sets 1-9); Mock_10 ... Mock_15 keep
their names, so their old N.cpp files sit next to the new problem folders until the update moves them.
"""
import re

TITLE_MAX = 60          # characters of the title kept in a PDF's file name


def folder(s):
    """Package folder of a set (s: an entry of sets.json): Mock_03."""
    return f"Mock_{int(s['set']):02d}"


def set_pdf_path(s):
    """The whole set's PDF: Mock_03/Mock_03.pdf."""
    return f"{folder(s)}/{folder(s)}.pdf"


def prefix(s):
    """First part of a code file's name: "M03" for set 3."""
    return f"M{int(s['set']):02d}"


def slot(s, i):
    """Folder of problem i (1-based) inside its set folder: one digit."""
    return str(i)


def code_name(s, i):
    return f"{prefix(s)}-{slot(s, i)}.cpp"


def code_path(s, i):
    """Package path of problem i's code file: Mock_03/5/M03-5.cpp."""
    return f"{folder(s)}/{slot(s, i)}/{code_name(s, i)}"


def title_slug(title):
    """An English title as part of a file name: ASCII letters, digits and "_" only; spaces become "_", every
    other character is dropped; at most TITLE_MAX characters (the same rule as C2)."""
    out = re.sub(r"[^A-Za-z0-9_]", "", re.sub(r"\s+", "_", title.strip()))
    out = re.sub(r"_+", "_", out).strip("_")[:TITLE_MAX].rstrip("_")
    if not out:
        raise ValueError(f"title gives an empty file name: {title!r}")
    return out


def pdf_name(s, i, title):
    """File name of problem i's own PDF: 5_Base_Conversion.pdf."""
    return f"{slot(s, i)}_{title_slug(title)}.pdf"


def pdf_path(s, i, title):
    return f"{folder(s)}/{slot(s, i)}/{pdf_name(s, i, title)}"


def old_name(i, title):
    """Where the written file of a replaced problem goes inside Mock_03/old/: 5_BaseConversion.cpp."""
    words = "".join(c if c.isalnum() and c.isascii() else " " for c in title).split()
    return f"{i}_{''.join(w[:1].upper() + w[1:] for w in words)}.cpp"


def entry_set(e):
    """The sets.json-like view of a problems.json entry ("dir": "Mock_03/5"; also "Mock_3/5" of a release before 3.0)."""
    return {"set": int(e["dir"].split("/")[0][len("Mock_"):])}


def entry_code_path(e):
    """Package path (3.0 layout) of the code file of a problems.json entry."""
    return code_path(entry_set(e), int(e["dir"].split("/")[1]))


def old_entry_code_path(e):
    """Package path of the code file of a problems.json entry of a release before 3.0: Mock_3/5.cpp."""
    return e["dir"] + ".cpp"
