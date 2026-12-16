#!/usr/bin/env python3
"""
Build the student package.

  python3 tools/build_dist.py                  writes dist/Mock_Test/ and dist/Mock_Test.zip
  python3 tools/build_dist.py --out DIR        writes DIR/Mock_Test/ (and DIR/Mock_Test.zip)
  python3 tools/build_dist.py --no-zip         folder only

Layout produced (one folder per problem, tools/layout.py):
  Mock_Test/README.txt, .vscode/                 from student/
  Mock_Test/Judge/                               exactly the files listed in manifest.json (core/ + problems/),
                                                 plus manifest.json itself (the installed version)
  Mock_Test/Mock_03/Mock_03.pdf                  from student/Mock_03/ (the whole set with its cover)
  Mock_Test/Mock_03/Makefile, judge.bat          from student/set_files/
  Mock_Test/Mock_03/5/M03-5.cpp                  the student's code file: empty (student/set_files/template.cpp)
  Mock_Test/Mock_03/5/5_<Title>.pdf              the problem's own PDF, from student/Mock_03/5/
                                                 (a problem folder holds exactly these two files)
The zip holds the contents of Mock_Test/ without the folder itself (see make_zip).
"""
import os
import re
import shutil
import sys
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_manifest  # noqa: E402
import layout  # noqa: E402

REPO = build_manifest.REPO
STUDENT = os.path.join(REPO, "student")
NAME = "Mock_Test"
MARKER = ".built_by_build_dist"     # only a folder with this file may be replaced by a new build


def prepare(out):
    """Create out/Mock_Test, replacing an earlier build but never a folder this script did not make."""
    root = os.path.join(out, NAME)
    if os.path.exists(root):
        if not os.path.exists(os.path.join(root, MARKER)):
            sys.exit(f"Refusing to replace {root}: it was not made by build_dist.py (it may hold student code).")
        shutil.rmtree(root)
    os.makedirs(root)
    with open(os.path.join(root, MARKER), "w") as f:
        f.write("Made by tools/build_dist.py; not part of the zip.\n")
    return root


def copy_file(src, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy2(src, dest)


def copy_judge(root, manifest):
    judge = os.path.join(root, "Judge")
    for rel, src in build_manifest.judge_files():
        copy_file(os.path.join(REPO, src), os.path.join(judge, *rel.split("/")))
    with open(os.path.join(judge, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(build_manifest.dumps(build_manifest.installed(manifest)))     # as the updater leaves it


def copy_package_files(root):
    """Everything outside Judge/: the managed files and the create-only templates, as the manifest lists them."""
    pairs = build_manifest.managed_files() + build_manifest.set_files()
    for rel, src in pairs:
        copy_file(os.path.join(REPO, src), os.path.join(root, *rel.split("/")))
    return len({rel.split("/")[0] for rel, _ in pairs if re.match(r"^Mock_[0-9]{2}/", rel)})


def make_zip(root):
    """No top-level folder in the zip: Windows "Extract All" already makes Mock_Test/, and a top-level folder gave
    Mock_Test/Mock_Test/, where VS Code opened on the outer folder finds no .vscode/tasks.json (no Ctrl+Shift+B).
    Entries in sorted order."""
    path = root + ".zip"
    names = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            if name != MARKER:
                names.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in names:
            z.write(os.path.join(root, *rel.split("/")), rel)
    return path


def main():
    argv = sys.argv[1:]
    out = os.path.join(REPO, "dist")
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 >= len(argv):
            sys.exit("--out needs a folder")
        out = os.path.abspath(argv[i + 1])
    manifest = build_manifest.build()
    with open(build_manifest.MANIFEST, "w", encoding="utf-8") as f:
        f.write(build_manifest.dumps(manifest))
    root = prepare(out)
    copy_judge(root, manifest)
    n = copy_package_files(root)
    print(f"Built {root} (v{build_manifest.installed(manifest)['version']}, {n} sets)")
    if "--no-zip" not in argv:
        path = make_zip(root)
        print(f"Built {path} ({os.path.getsize(path) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
