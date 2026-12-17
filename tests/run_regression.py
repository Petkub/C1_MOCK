#!/usr/bin/env python3
"""
Regression tests for the POSN Practice Judge.

  python3 tests/run_regression.py          run everything (exit code 0 = all passed)

1. Every sample in samples/expected.json is judged and must get its verdict (and score, when given).
   Verdict = CE if it does not compile, else the first non-AC verdict, else AC.
2. The judge's command line is run like a student would (repo layout, --ascii, --list).
3. A student package is built with tools/build_dist.py: the layout (one folder per problem, tools/layout.py) and
   judging from a problem folder, from the topic folder and by file name.
   (1. and 2. also run in a built package, so the big tests that gen.py rebuilds never land in the repo.)
4. Self-update: a local HTTP server serves a modified copy of the repo as v9.9; a package must update itself
   (hashes, backups, restart, create-only code files), and must refuse bad hashes, bad paths and no network.
5. A later release (a fake next version, VERSION + 1 in the last place) over local HTTP: a re-titled, a replaced and a moved problem, a clash,
   files the updater did not ship, and a quiet second run.
6. From the old layout (the 2.0, 1.4 and 1.2 releases students may have, built from git): the update installs the
   3.1 layout (6 problems per set) through the bootstrap views, moves the written Mock_K/N.cpp files to their problems'
   new places (pinned targets: kept, moved, removed to Mock_KK/old/) and tidies the old folders; a 2.0 package with
   all 120 files written loses none of them; nothing written is overwritten or deleted.
6b. Updates on slow, broken and interrupted networks (the C2_PRACTICE 4.5.1 field bug, 2026-12-13): --update trusts
   the installed hashes (--repair re-reads them), progress lines, a slow manifest and stalled downloads, offline (one
   line, quick), an interrupted try (no stamp, the next run goes on), a locked package file, an old judge.py with
   this updater.
7. manifest.json is up to date.
"""
import contextlib
import functools
import glob
import hashlib
import http.server
import importlib.util
import socket
import threading
import time
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(REPO, "core")
SAMPLES = os.path.join(REPO, "samples")
JUDGE = os.path.join(CORE, "judge.py")
sys.path.insert(0, CORE)
sys.dont_write_bytecode = True     # no __pycache__ inside core/ (it ships to students)
import judge  # noqa: E402
sys.path.insert(0, os.path.join(REPO, "tools"))
import layout  # noqa: E402     tools/layout.py: the names of the student package
import updater  # noqa: E402    core/updater.py: its path rules must agree with tools/layout.py

FAILED = []
STUDENT_JUDGE = os.path.join(os.pardir, "Judge", "judge.py")     # a package's judge, run from a topic folder
PRIMES = "Twin, Cousin and Sexy Primes"         # the sample problem (samples/batch/primes_*.cpp); 3.1: set 5, problem 2


def sample_place():
    """(set, slot) of the sample problem in sets.json, found by its English title."""
    with open(os.path.join(REPO, "problems", "batch", "problems.json"), encoding="utf-8") as f:
        meta = json.load(f)
    with open(os.path.join(REPO, "problems", "batch", "sets.json"), encoding="utf-8") as f:
        for s in json.load(f):
            for i, pid in enumerate(s["problems"], 1):
                if meta[str(pid)]["en"] == PRIMES:
                    return s["set"], i
    raise SystemExit(f"the sample problem {PRIMES!r} is in no set")


SP_SET, SP_SLOT = sample_place()
SP = f"{SP_SET}-{SP_SLOT}"                      # "5-2": samples/expected.json judges every sample as this problem
TOPIC3 = f"Mock_{SP_SET:02d}"                   # its set folder
SP_CODE = f"M{SP_SET:02d}-{SP_SLOT}.cpp"        # its code file
P31 = os.path.join(str(SP_SLOT), SP_CODE)       # its code file inside the set folder
OTHER = 1 if SP_SLOT != 1 else 2                # another problem of the same set (left empty in the tests)
OTHER_CODE = f"M{SP_SET:02d}-{OTHER}.cpp"


def problems_json():
    with open(os.path.join(REPO, "problems", "batch", "problems.json"), encoding="utf-8") as f:
        return json.load(f)
os.environ["JUDGE_NO_UPDATE"] = "1"       # the judge never contacts GitHub during the tests
os.environ["JUDGE_REPORT_URL"] = "off"    # ... nor the teacher's report server (report_tests uses a fake one)
os.environ["STUPIDGRADER_HOME"] = tempfile.mkdtemp(prefix="judge_login_")   # never the real login file


def check(ok, name, detail=""):
    detail = detail.encode("ascii", "backslashreplace").decode("ascii")    # Windows consoles: cp1252
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok else "   " + detail))
    if not ok:
        FAILED.append(name)


# ----------------------------------------------------------------------------- 1. verdicts
def judge_sample(src, problem, full):
    """(verdict, score) of src on problem K-P; full = run every test (needed for the score)."""
    meta = judge.load_meta()
    pdir, num = judge.find_problem(problem, meta)
    if not pdir:
        return "no such problem " + problem, 0
    judge.set_sample_count(meta, num)
    st = judge.Style(color=False, ascii_only=True, tty=False)
    tmp = tempfile.mkdtemp(prefix="judge_")
    try:
        exe, _, _, _ = judge.compile_source(src, tmp)
        if not exe:
            return "CE", 0
        with contextlib.redirect_stdout(io.StringIO()):
            if not judge.ensure_tests(pdir, st):
                return "could not rebuild the big tests", 0
            results, _, total = judge.run_tests(exe, pdir, st, 1.0, 0, not full, quiet=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [r[1] for r in results if r[1] != "AC"]
    peaks = [r[3] for r in results if r[3] is not None]
    PEAK[0] = max(peaks) / (1024 * 1024) if peaks else None
    return (bad[0] if bad else "AC"), judge.compute_score(results, total)[0]


PEAK = [None]      # peak memory (MB) seen by the last judge_sample call


def test_samples():
    print("Samples")
    with open(os.path.join(SAMPLES, "expected.json"), encoding="utf-8") as f:
        expected = json.load(f)
    for name, want in expected.items():
        full = "score" in want
        verdict, score = judge_sample(os.path.join(SAMPLES, name), want["problem"], full)
        ok = verdict == want["verdict"] and (not full or score == want["score"])
        got = verdict + (f" {score}" if full else "")
        check(ok, f"{name:<28} {want['verdict']}", f"got {got}")
        if name.endswith("_ok.cpp"):      # a small program must be measured as small (not the judge's own image)
            check(PEAK[0] is not None and 0.1 < PEAK[0] < 16, f"peak memory of a small program is measured: {PEAK[0]} MB")


def test_exited_peak():
    """A program that exits before the first memory reading must not get the judge's own size (wait4's ru_maxrss)."""
    if os.name == "nt":
        return
    import resource
    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    scale = 1 if sys.platform == "darwin" else 1024
    check(judge.exited_peak(own) is None, "a fast small program's peak is unknown, not the judge's own size",
          f"got {judge.exited_peak(own)}")
    check(judge.exited_peak(3 * own) == 3 * own * scale, "a fast big program's ru_maxrss is still used",
          f"got {judge.exited_peak(3 * own)}")


def test_missed_last_reading():
    """A program that grows after the last memory reading (it exits before the next one) is still MLE: wait4's
    ru_maxrss is used too. On macOS this happened when the exiting program was reaped before its final reading."""
    if os.name == "nt":
        return
    name = "linux_peak_memory" if sys.platform.startswith("linux") else "mac_peak_memory"
    real = getattr(judge, name)
    seen = set()

    def first_only(pid):           # one reading right after each start (the program is still tiny), then none
        if pid in seen:
            return None
        seen.add(pid)
        return 1024 * 1024
    setattr(judge, name, first_only)
    try:
        verdict, _ = judge_sample(os.path.join(SAMPLES, "batch", "primes_mle.cpp"), SP, False)
    finally:
        setattr(judge, name, real)
    check(verdict == "MLE", "a 200 MB program is MLE even when the readings miss its growth", f"got {verdict}")

# ----------------------------------------------------------------------------- 2. command line
def run_judge(args, cwd=REPO, judge_path=None):
    """Run judge.py like a student. Returns (exit code, output text, output is plain ASCII)."""
    p = subprocess.run([sys.executable, judge_path or JUDGE] + args, cwd=cwd,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stdout.isascii()


def test_cli():
    print("Command line")
    ok_cpp = os.path.join(SAMPLES, "batch", "primes_ok.cpp")
    wa_cpp = os.path.join(SAMPLES, "batch", "primes_offbyone.cpp")
    code, out, _ = run_judge([ok_cpp, SP, "--no-color"])
    check(code == 0 and "ACCEPTED" in out, f"judge.py primes_ok.cpp {SP}", f"exit {code}\n{out}")
    code, out, _ = run_judge([os.path.join(SAMPLES, "batch", "primes_throw.cpp"), SP, "--no-color", "--stop"])
    check("out_of_range" in out and "stderr" in out, "RE shows the program's stderr (out_of_range)", out)
    code, out, _ = run_judge([os.path.join(SAMPLES, "batch", "primes_warn.cpp"), SP, "--no-color", "--stop"])
    check("g++ warning" in out and "unused" in out, "warnings are shown after Compiled", out)
    code, out, _ = run_judge([ok_cpp, SP, "--no-color", "--stop"])
    check("warning" not in out and "Memory  peak" in out and "64 MB per test" in out,
          "clean program: no warnings, memory line, limit in header", out)
    mle_cpp = os.path.join(SAMPLES, "batch", "primes_mle.cpp")     # 200 MB: a tiny program is under 1 MB on macOS
    code, out, _ = run_judge([mle_cpp, SP, "--no-color", "--stop", "--ml", "100"])
    check("Memory Limit Exceeded" in out and "limit is 100 MB" in out, "--ml 100: a 200 MB program is MLE", out)
    code, out, _ = run_judge([mle_cpp, SP, "--no-color", "--stop", "--ml", "512"])
    check(code == 0 and "ACCEPTED" in out, "--ml 512: the same program is accepted", f"exit {code}\n{out}")
    code, out, _ = run_judge(["--ml", "0"])
    check(code == 2 and "--ml must be" in out, "judge.py --ml 0 is rejected", f"exit {code}\n{out}")
    code, out, plain = run_judge([wa_cpp, SP, "--ascii", "--no-color"])
    check(code == 0 and "First failure" in out and plain, "judge.py --ascii shows the failure, ASCII only",
          f"exit {code}, ascii={plain}\n{out}")
    code, out, plain = run_judge(["--list", "--ascii"])
    check(code == 0 and "Set 1" in out and plain, "judge.py --list --ascii", f"exit {code}\n{out}")
    code, out, _ = run_judge(["--tl", "abc"])
    check(code == 2 and "--tl must be" in out, "judge.py --tl abc is rejected", f"exit {code}\n{out}")


# ----------------------------------------------------------------------------- 3. student package
def test_student_package():
    print("Student package (one folder per problem)")
    tmp = tempfile.mkdtemp(prefix="judge_dist_")
    try:
        p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        check(p.returncode == 0, "build_dist.py", p.stdout.decode("utf-8", "replace"))
        if p.returncode != 0:
            return
        root = os.path.join(tmp, "Mock_Test")
        test_layout(root)
        set1 = os.path.join(root, TOPIC3)
        old = os.path.join(root, "old_template.cpp")          # the main() starter of older versions
        with open(old, "w") as f:
            f.write("#include <bits/stdc++.h>\nusing namespace std;\n\nint32_t main() {\n"
                    "    cin.tie(0); ios::sync_with_stdio(0);\n\n    return 0;\n}\n")
        check(judge.is_template(old), "the old main() starter still counts as untouched")
        os.remove(old)
        test_judging(root, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_layout(root):
    """The package is laid out as tools/layout.py says, and judge.py names the files the same way."""
    sets, meta = judge.load_sets(), problems_json()
    bad, agree, rules, count = [], True, [], 0
    for s in sets:
        folder = layout.folder(s)                       # Mock_04
        top = os.path.join(root, *folder.split("/"))
        want_top = {"Makefile", "judge.bat", f"{s['dir']}.pdf"} | {layout.slot(s, i) for i in range(1, len(s["problems"]) + 1)}
        got_top = set(os.listdir(top)) if os.path.isdir(top) else set()
        if got_top != want_top:
            bad.append(f"{folder}: {sorted(got_top ^ want_top)}")
        agree = agree and judge.set_folder(s) == folder
        for rel in (f"{folder}/Makefile", f"{folder}/judge.bat", layout.set_pdf_path(s)):
            if not updater.managed_path(rel):
                rules.append(rel)
        for i, pid in enumerate(s["problems"], 1):
            count += 1
            agree = agree and judge.code_name(s, i) == layout.code_name(s, i) and judge.slot_name(s, i) == layout.slot(s, i)
            if not updater.set_path(layout.code_path(s, i)) or not updater.managed_path(layout.pdf_path(s, i, meta[str(pid)]["en"])):
                rules.append(layout.code_path(s, i))
            d = os.path.join(top, layout.slot(s, i))
            want = {layout.code_name(s, i), layout.pdf_name(s, i, meta[str(pid)]["en"])}
            got = set(os.listdir(d)) if os.path.isdir(d) else set()
            if got != want:
                bad.append(f"{folder}/{layout.slot(s, i)}: {sorted(got ^ want)}")
            elif os.path.getsize(os.path.join(d, layout.code_name(s, i))) != 0:
                bad.append(f"{folder}/{layout.slot(s, i)}: the code file is not empty")
            else:
                with open(os.path.join(d, layout.pdf_name(s, i, meta[str(pid)]["en"])), "rb") as f:
                    if f.read(5) != b"%PDF-":
                        bad.append(f"{folder}/{layout.slot(s, i)}: not a PDF")
    check(not bad, f"every problem folder ({count}) holds exactly its empty code file and its PDF; "
          "every topic folder its PDF, Makefile, judge.bat and the problem folders", "\n".join(bad[:8]))
    check(agree, "judge.py and tools/layout.py name the topic / set folders, problem folders and code files the same way")
    check(not rules, "updater.py accepts every code file (create-only), PDF, Makefile and judge.bat of tools/layout.py",
          str(rules[:5]))
    names = [n for _, _, fs in os.walk(root) for n in fs] + [n for _, ds, _ in os.walk(root) for n in ds]
    check(all(n.isascii() and " " not in n for n in names), "every file and folder name is ASCII without spaces")
    pdfs = [layout.pdf_name(s, i, meta[str(pid)]["en"]) for s in sets for i, pid in enumerate(s["problems"], 1)]
    check(all(re.fullmatch(r"[0-9]{1,2}_[A-Za-z0-9_]{1,60}\.pdf", n) for n in pdfs),
          "problem PDF names: <slot>_<EnglishTitle>.pdf, letters, digits and _ only, title at most 60 characters")
    check(layout.title_slug("Mo's  Algo-rithm: 2 (hard)") == "Mos_Algorithm_2_hard" and len(layout.title_slug("x" * 80)) == 60,
          "title -> file name: spaces become _, other characters are dropped, at most 60 characters")
    stray = [os.path.join(dp, n) for dp, _, fs in os.walk(root) for n in fs
             if os.path.basename(os.path.dirname(dp)) != "Judge" and "Judge" not in dp.split(os.sep)
             and (n.endswith((".in", ".out", ".exe", ".o")) or n == "a.out")]
    check(not stray, "no sample files or binaries in the topic and problem folders", str(stray[:5]))


def test_judging(root, tmp):
    """Judging from the problem folder, from the topic folder and by file name; nothing is left in the folders,
    and Judge/.build/ (where the programs are compiled) is empty afterwards."""
    set1 = os.path.join(root, TOPIC3)
    prob = os.path.join(set1, str(SP_SLOT))
    ok_cpp = os.path.join(SAMPLES, "batch", "primes_ok.cpp")
    shutil.copy(ok_cpp, os.path.join(set1, P31))
    before = {dp: sorted(fs) for dp, _, fs in os.walk(set1)}
    deep = os.path.join(os.pardir, os.pardir, "Judge", "judge.py")
    code, out, _ = run_judge(["--no-color"], cwd=prob, judge_path=deep)
    check(code == 0 and "ACCEPTED" in out and SP_CODE in out, "inside the problem folder: judge.py (no arguments)",
          f"exit {code}\n{out}")
    code, out, _ = run_judge([SP_CODE, "--no-color"], cwd=prob, judge_path=deep)
    check(code == 0 and "ACCEPTED" in out, f"inside the problem folder: judge.py {SP_CODE}", f"exit {code}\n{out}")
    for arg in (str(SP_SLOT), P31):
        code, out, _ = run_judge([arg, "--no-color"], cwd=set1, judge_path=STUDENT_JUDGE)
        check(code == 0 and "ACCEPTED" in out, f"inside the topic folder: judge.py {arg}", f"exit {code}\n{out}")
    code, out, _ = run_judge(["--no-color"], cwd=set1, judge_path=STUDENT_JUDGE)
    check(code == 0 and "Total" in out and f"{OTHER}/{OTHER_CODE} is still empty - skipped" in out
          and f"Problem {SP_SLOT}" in out and " 100 / 600" in out, "inside the set folder: judge.py (whole set, 6 problems)",
          f"exit {code}\n{out}")
    code, out, _ = run_judge([str(OTHER), "--no-color"], cwd=set1, judge_path=STUDENT_JUDGE)
    check(code == 0 and f"{OTHER_CODE} is empty" in out and "Compil" not in out, "an empty code file: plain message, no compile",
          f"exit {code}\n{out}")
    full = os.path.join(root, "Judge", "judge.py")
    code, out, _ = run_judge([os.path.join(set1, P31), "--no-color"], cwd=tmp, judge_path=full)
    check(code == 0 and "ACCEPTED" in out, f"anywhere: judge.py <path>/{SP_CODE} (the VS Code task)", f"exit {code}\n{out}")
    away = os.path.join(tmp, "elsewhere")
    os.makedirs(away)
    shutil.copy(ok_cpp, os.path.join(away, SP_CODE))
    code, out, _ = run_judge([os.path.join(away, SP_CODE), "--no-color"], cwd=away, judge_path=full)
    check(code == 0 and "ACCEPTED" in out, f"by file name alone: {SP_CODE} in another folder", f"exit {code}\n{out}")
    shutil.copy(ok_cpp, os.path.join(prob, "second_try.cpp"))
    code, out, _ = run_judge(["second_try.cpp", "--no-color"], cwd=prob, judge_path=deep)
    check(code == 0 and "ACCEPTED" in out, "by folder alone: another .cpp inside the problem folder", f"exit {code}\n{out}")
    os.remove(os.path.join(prob, "second_try.cpp"))
    code, out, _ = run_judge([os.path.join(away, SP_CODE), f"{SP_SET}-{OTHER}", "--no-color", "--stop"], cwd=away,
                             judge_path=full)
    check(code == 0 and "ACCEPTED" not in out and "Problem not found" not in out, "an explicit K-P wins over the file name",
          f"exit {code}\n{out}")
    shutil.copy(ok_cpp, os.path.join(away, "mine.cpp"))
    code, out, _ = run_judge([os.path.join(away, "mine.cpp"), "--no-color"], cwd=away, judge_path=full)
    check(code == 1 and "Cannot tell which problem" in out and "Mock_04/5/M04-5.cpp" in out,
          "a .cpp with no problem in its name or folders: a clear message", f"exit {code}\n{out}")
    code, out, _ = run_judge(["99", "--no-color"], cwd=set1, judge_path=STUDENT_JUDGE)
    check(code != 0 and "Traceback" not in out, "inside the topic folder: judge.py 99 is refused", f"exit {code}\n{out}")
    code, out, _ = run_judge(["7", "--no-color"], cwd=set1, judge_path=STUDENT_JUDGE)
    check(code != 0 and "Traceback" not in out, "a set has 6 problems: judge.py 7 is refused", f"exit {code}\n{out}")
    if os.name != "nt" and shutil.which("make"):
        env = dict(os.environ, PYTHON=sys.executable, NO_COLOR="1")
        for args, what in (([str(SP_SLOT)], f"make {SP_SLOT} in the set folder"),):
            r = subprocess.run(["make"] + args, cwd=set1, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out = r.stdout.decode("utf-8", "replace")
            check(r.returncode == 0 and "ACCEPTED" in out, what, out[-600:])
        r = subprocess.run(["make"], cwd=set1, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = r.stdout.decode("utf-8", "replace")
        check(r.returncode == 0 and "Total" in out and " 100 / 600" in out, "make in the set folder (whole set)",
              out[-600:])
        bad = []
        for mk in sorted(glob.glob(os.path.join(root, "*", "Makefile")) + glob.glob(os.path.join(root, "00_Mixed", "*", "Makefile"))):
            d = os.path.dirname(mk)
            want = ("../../Judge/judge.py" if os.path.dirname(os.path.dirname(d)) == root else "../Judge/judge.py") + " --update"
            r = subprocess.run(["make", "-n", "update"], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            if r.returncode != 0 or not r.stdout.decode("utf-8", "replace").rstrip().endswith(want):
                bad.append(os.path.relpath(d, root))
        check(not bad, "make -n update calls judge.py --update in every folder with a Makefile", ", ".join(bad[:8]))
    with open(os.path.join(set1, "judge.bat"), "rb") as f:
        topic_bat = f.read()
    check(b'"%JUDGE%" %ARG%' in topic_bat and b'set "ARG=%1"' in topic_bat
          and b'if /i "%~1"=="update" set "ARG=--update"' in topic_bat and b'set "JUDGE=..\\Judge\\judge.py"' in topic_bat
          and b'"..\\..\\Judge\\judge.py"' in topic_bat and b'cd /d "%~dp0"' in topic_bat
          and topic_bat.count(b"\r\n") == topic_bat.count(b"\n") > 5,
          "judge.bat (topic / Mixed-set folder): finds ..\\Judge or ..\\..\\Judge, quoted, runs from its own folder, passes %1 "
          "(judge update = judge.py --update), CRLF")
    with open(os.path.join(root, ".vscode", "tasks.json"), encoding="utf-8") as f:
        tasks = json.load(f)["tasks"]
    check(tasks[0]["args"][-1] == "${file}" and tasks[0]["group"].get("isDefault") and "/.." in tasks[1]["options"]["cwd"],
          "VS Code: Ctrl+Shift+B judges the open file, the second task the whole topic")
    after = {dp: sorted(fs) for dp, _, fs in os.walk(set1)}
    check(after == before, "judging leaves no binary or temporary file in the topic or problem folders",
          str([(k, v) for k, v in after.items() if before.get(k) != v][:3]))
    build = os.path.join(root, "Judge", ".build")
    check(os.path.isdir(build) and os.listdir(build) == [], "programs are compiled in Judge/.build/, which is empty afterwards",
          str(os.listdir(build)) if os.path.isdir(build) else "no Judge/.build")
    os.chmod(build, 0o500)
    try:
        if os.name != "nt" and not os.access(build, os.W_OK):       # (root can always write: skipped then)
            code, out, _ = run_judge(["--no-color"], cwd=prob, judge_path=deep)
            check(code == 0 and "ACCEPTED" in out and os.listdir(build) == [],
                  "Judge/.build/ not writable: the judge compiles in the system temp folder instead", f"exit {code}\n{out}")
    finally:
        os.chmod(build, 0o700)
    code, out, _ = run_judge(["--list", "--no-color"], cwd=root, judge_path=os.path.join("Judge", "judge.py"))
    check(code == 0 and SP_CODE[:-4] + " " in out and f"{TOPIC3}/1 ... 6" in out, "judge.py --list shows the folders and code names",
          f"exit {code}\n{out[:900]}")


# ----------------------------------------------------------------------------- 4. self-update
def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def serve(folder, log=None):
    """Serve folder over HTTP on a free port of this computer (stands in for raw.githubusercontent.com).
    log: a list that gets the path of every request."""
    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if log is not None:
                log.append(self.path.split("?")[0])
            super().do_GET()

    handler = functools.partial(Handler, directory=folder)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_repo2(tmp, version, marker):
    """A copy of the repo with a new VERSION, a marker line in judge.py and a changed README, manifest rebuilt."""
    repo2 = os.path.join(tmp, "repo2")
    if os.path.exists(repo2):
        shutil.rmtree(repo2)
    shutil.copytree(REPO, repo2, ignore=shutil.ignore_patterns(".git", "dist", "__pycache__"))
    with open(os.path.join(repo2, "VERSION"), "w") as f:
        f.write(version + "\n")
    with open(os.path.join(repo2, "core", "judge.py"), "a") as f:
        f.write(f"\n# {marker}\n")
    with open(os.path.join(repo2, "core", "README.txt"), "a") as f:
        f.write(f"{marker}\n")
    for name in (("student", "README.txt"), ("student", "set_files", "Makefile")):     # managed package files
        if os.path.exists(os.path.join(repo2, *name)):
            with open(os.path.join(repo2, *name), "a", encoding="utf-8") as f:
                f.write(f"\n# {marker}\n")
    rebuild_manifest(repo2)
    return repo2


def rebuild_manifest(repo2):
    subprocess.run([sys.executable, os.path.join(repo2, "tools", "build_manifest.py")], check=True,
                   stdout=subprocess.DEVNULL)


def installed_view(m):
    """The part of manifest.json the 3.0 updater reads (format 3: "full_v3"; the rest is for older updaters)."""
    return m.get("full_v3") or m.get("full") or m


def edit_manifest(repo2, fn):
    """fn changes manifest.json as the 3.0 updater reads it (its "full_v3" part)."""
    p = os.path.join(repo2, "manifest.json")
    with open(p, encoding="utf-8") as f:
        m = json.load(f)
    fn(installed_view(m))
    with open(p, "w", encoding="utf-8") as f:
        json.dump(m, f)


def run_student(args, cwd, url, judge_path=None):
    """Run the package's judge from a topic folder (../Judge/judge.py, or judge_path) with updates from url."""
    env = dict(os.environ, JUDGE_UPDATE_URL=url)
    env.pop("JUDGE_NO_UPDATE", None)
    t0 = time.time()
    p = subprocess.run([sys.executable, judge_path or os.path.join(os.pardir, "Judge", "judge.py")] + args, cwd=cwd, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t0


def run_make(args, cwd, url):
    """Run make in a package folder (its Makefile calls the package's judge) with updates from url."""
    env = dict(os.environ, PYTHON=sys.executable, NO_COLOR="1", JUDGE_UPDATE_URL=url)
    env.pop("JUDGE_NO_UPDATE", None)
    p = subprocess.run(["make"] + args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def test_updater():
    print("Self-update")
    tmp = tempfile.mkdtemp(prefix="judge_upd_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        root = os.path.join(tmp, "Mock_Test")
        judge_dir, set1 = os.path.join(root, "Judge"), os.path.join(root, TOPIC3)
        one, two, new = P31, os.path.join(str(OTHER), OTHER_CODE), os.path.join("9", f"M{SP_SET:02d}-9.cpp")
        shutil.copy(os.path.join(SAMPLES, "batch", "primes_ok.cpp"), os.path.join(set1, one))
        student_hash, old_judge = sha(os.path.join(set1, one)), sha(os.path.join(judge_dir, "judge.py"))
        template = sha(os.path.join(set1, two))

        # a) automatic update during a normal run: new files, backup, restart with the new judge
        repo2 = make_repo2(tmp, "9.9", "marker-v9.9")
        edit_manifest(repo2, lambda m: m["create_only"].update(
            {f"{TOPIC3}/9/M{SP_SET:02d}-9.cpp": [sha(os.path.join(REPO, "student", "set_files", "template.cpp")), "student/set_files/template.cpp"]}))
        srv, url = serve(repo2)
        code, out, _ = run_student([one, "--no-color"], set1, url)
        check(code == 0 and "restarting" in out and "ACCEPTED" in out and "Judge v9.9" in out,
              "normal run updates to v9.9, restarts, judges", f"exit {code}\n{out}")
        with open(os.path.join(judge_dir, "judge.py"), encoding="utf-8") as f:
            new_judge = f.read()
        check("marker-v9.9" in new_judge and sha(os.path.join(judge_dir, ".backup", "judge.py")) == old_judge,
              "judge.py replaced, old one kept in Judge/.backup/")
        with open(os.path.join(root, "README.txt"), encoding="utf-8") as f:
            readme = f.read()
        with open(os.path.join(set1, "Makefile"), encoding="utf-8") as f:
            makefile = f.read()
        check("marker-v9.9" in readme and "marker-v9.9" in makefile
              and os.path.exists(os.path.join(judge_dir, ".backup", "_package", TOPIC3, "Makefile")),
              "managed files README.txt and the topic Makefile replaced, old copies in Judge/.backup/_package/")
        check(sha(os.path.join(set1, one)) == student_hash and sha(os.path.join(set1, two)) == template,
              "student files untouched")
        check(os.path.exists(os.path.join(set1, new)) and sha(os.path.join(set1, new)) == template,
              f"a create-only code file (9/M{SP_SET:02d}-9.cpp) is added")
        check(not os.path.exists(os.path.join(judge_dir, ".update_tmp")), "no temp folder left behind")
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        check(code == 0 and "up to date" in out, "--update: up to date", f"exit {code}\n{out}")
        if os.name != "nt" and shutil.which("make"):
            code, out = run_make(["update"], set1, url)
            check(code == 0 and "Checking for a new version" in out and "up to date" in out,
                  "make update: judge.py --update (up to date)", f"exit {code}\n{out}")

        # b) a newer version appears: normal runs wait 10 minutes, --update takes it now
        repo2 = make_repo2(tmp, "9.11", "marker-v9.11")
        code, out, _ = run_student([one, "--no-color"], set1, url)
        check(code == 0 and "Judge v9.9" in out and "restarting" not in out, "checked recently: no update yet")
        if os.name != "nt" and shutil.which("make"):
            code, out = run_make(["update"], set1, url)
            check(code == 0 and "updated to v9.11" in out and "marker-v9.11" in (read(os.path.join(set1, "Makefile")) or "")
                  and sha(os.path.join(set1, one)) == student_hash,
                  "make update: updated to v9.11 (new Makefile in place, the student's code untouched)", f"exit {code}\n{out}")
        else:
            code, out, _ = run_student(["--update", "--no-color"], set1, url)
            check(code == 0 and "updated to v9.11" in out, "--update: updated to v9.11", f"exit {code}\n{out}")

        # c) served file does not match its hash: nothing changes
        edit_manifest(repo2, lambda m: m["files"].update({"README.txt": "1" * 64}) or m.update(version="9.12"))
        before = sha(os.path.join(judge_dir, "README.txt"))
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        check(code == 1 and "hash mismatch" in out and sha(os.path.join(judge_dir, "README.txt")) == before
              and "9.11" in open(os.path.join(judge_dir, "manifest.json"), encoding="utf-8").read(),
              "bad hash: update refused, files unchanged", f"exit {code}\n{out}")

        # d) manifest with a path outside Judge/: refused
        rebuild_manifest(repo2)
        edit_manifest(repo2, lambda m: m["files"].update({"../evil.txt": "0" * 64}) or m.update(version="9.13"))
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        check(code == 1 and "bad path" in out and not os.path.exists(os.path.join(root, "evil.txt")),
              "path outside Judge/: refused", f"exit {code}\n{out}")
        rebuild_manifest(repo2)
        edit_manifest(repo2, lambda m: m["managed"].update(
            {f"{TOPIC3}/{SP_SLOT}/{SP_CODE}": [sha(os.path.join(repo2, "student", "set_files", "template.cpp")), "student/set_files/template.cpp"]})
            or m.update(version="9.14"))
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        check(code == 1 and "bad managed entry" in out and sha(os.path.join(set1, one)) == student_hash,
              "a .cpp listed as managed: refused, student file untouched", f"exit {code}\n{out}")
        for n, name in enumerate(("Makefile", "judge.bat")):     # a problem folder holds its code file and its PDF only
            rebuild_manifest(repo2)
            edit_manifest(repo2, lambda m: m["managed"].update(
                {f"{TOPIC3}/{SP_SLOT}/{name}": [sha(os.path.join(repo2, "student", "set_files", name)), "student/set_files/" + name]})
                or m.update(version=f"9.1{5 + n}"))
            code, out, _ = run_student(["--update", "--no-color"], set1, url)
            check(code == 1 and "bad managed entry" in out and not os.path.exists(os.path.join(set1, str(SP_SLOT), name)),
                  f"a managed {name} inside a problem folder ({TOPIC3}/{SP_SLOT}/{name}) is refused", f"exit {code}\n{out}")
        for n, rel in enumerate((TOPIC3 + "/1.cpp", TOPIC3 + "/1/M04-1.cpp", TOPIC3 + "/1/M01-2.cpp", "Mock_1/3/M01-3.cpp",
                                 TOPIC3 + "/old/1_X.cpp", "Judge/x.cpp", "M01/3/M01-3.cpp", TOPIC3 + "/03/M01-03.cpp",
                                 TOPIC3 + "/3/01-3.cpp")):
            rebuild_manifest(repo2)
            edit_manifest(repo2, lambda m: m["create_only"].update(
                {rel: [sha(os.path.join(repo2, "student", "set_files", "template.cpp")), "student/set_files/template.cpp"]})
                or m.update(version=f"9.2{n}"))
            code, out, _ = run_student(["--update", "--no-color"], set1, url)
            check(code == 1 and "bad create-only entry" in out and not os.path.exists(os.path.join(root, *rel.split("/"))),
                  f"a create-only path that is not Mock_<KK>/<n>/M<KK>-<n>.cpp is refused ({rel})", f"exit {code}\n{out}")
        for n, rel in enumerate(("Mock_1/Makefile", "Mock_01/Mock_1.pdf", "Mock_01/Problems_Mock_01.pdf")):
            rebuild_manifest(repo2)
            edit_manifest(repo2, lambda m: m["managed"].update(
                {rel: [sha(os.path.join(repo2, "student", "set_files", "Makefile")), "student/set_files/Makefile"]})
                or m.update(version=f"9.3{n}"))
            code, out, _ = run_student(["--update", "--no-color"], set1, url)
            check(code == 1 and "bad managed entry" in out and not os.path.exists(os.path.join(root, *rel.split("/"))),
                  f"a managed path that is not a set folder's file ({rel}) is refused", f"exit {code}\n{out}")

        # e) recovery: a damaged file is re-downloaded by python Judge/updater.py
        rebuild_manifest(repo2)
        os.remove(os.path.join(judge_dir, "README.txt"))
        shutil.rmtree(os.path.join(root, ".vscode"))     # lost when the package was copied (hidden folder)
        env = dict(os.environ, JUDGE_UPDATE_URL=url)
        p = subprocess.run([sys.executable, os.path.join(judge_dir, "updater.py")], env=env, cwd=set1,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        check(p.returncode == 0 and os.path.exists(os.path.join(judge_dir, "README.txt")),
              "python Judge/updater.py restores a missing file", f"exit {p.returncode}\n{out}")
        check(os.path.exists(os.path.join(root, ".vscode", "tasks.json")),
              "a missing .vscode/ (Ctrl+Shift+B task) is restored too", f"exit {p.returncode}\n{out}")
        srv.shutdown()

        # f) no network: the judge works as usual, quickly
        os.remove(os.path.join(judge_dir, ".update_check"))
        code, out, dt = run_student([one, "--no-color"], set1, f"http://127.0.0.1:{free_port()}/")
        check(code == 0 and "ACCEPTED" in out and "restarting" not in out and dt < 30,
              f"offline: judge works ({dt:.1f} s)", f"exit {code}\n{out}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_versions():
    """The updater only moves to a strictly newer version. The release served here (9.9) is older-looking content:
    no report.py / config.json, another judge.py and a re-titled problem PDF (what made a newer build go back to 4.0.0,
    retiring its PDFs). Installed newer (9.10) or the same (9.9): nothing changes, even with --update. Older (9.8):
    the normal update."""
    print("Update only to a newer version")
    tmp = tempfile.mkdtemp(prefix="judge_ver_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        root = os.path.join(tmp, "Mock_Test")
        judge_dir, set1 = os.path.join(root, "Judge"), os.path.join(root, TOPIC3)
        repo2 = make_repo2(tmp, "9.9", "marker-v9.9")
        for name in ("report.py", "config.json"):            # files of a newer build (grader-discord)
            if os.path.exists(os.path.join(repo2, "core", name)):
                os.remove(os.path.join(repo2, "core", name))
        rebuild_manifest(repo2)
        pdf = next(k for k in sorted(installed_view(json.load(open(os.path.join(repo2, "manifest.json"), encoding="utf-8")))["managed"])
                   if re.fullmatch(r".+/[0-9]+/[0-9]+_[A-Za-z0-9_]+\.pdf", k))
        retitled = pdf.rsplit("/", 1)[0] + "/" + pdf.rsplit("/", 1)[1].split("_")[0] + "_Retitled_Problem.pdf"
        edit_manifest(repo2, lambda m: m["managed"].update({retitled: m["managed"].pop(pdf)}))
        srv, url = serve(repo2)

        def mark(version):
            p = os.path.join(judge_dir, "manifest.json")
            with open(p, encoding="utf-8") as f:
                m = json.load(f)
            m["version"] = version
            with open(p, "w", encoding="utf-8") as f:
                json.dump(m, f)

        def snapshot():
            out = {}
            for dp, ds, fs in os.walk(root):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/")
                    if rel not in ("Judge/.update_check", "Judge/manifest.json"):
                        out[rel] = sha(os.path.join(dp, f))
            return out

        def runs():
            outs = []
            for args in (["--list"], ["--update"]):
                if os.path.exists(os.path.join(judge_dir, ".update_check")):
                    os.remove(os.path.join(judge_dir, ".update_check"))
                outs.append(run_student(args + ["--no-color"], set1, url)[1])
            return outs

        before = snapshot()
        for version, word in (("9.10", "newer than the published v9.9"), ("9.9.0", "up to date")):
            mark(version)
            auto, forced = runs()
            check(snapshot() == before and "restarting" not in auto and word in forced
                  and not os.path.exists(os.path.join(judge_dir, ".backup")),
                  f"installed {version}, release 9.9: nothing changes (no file, no PDF retired), also with --update",
                  forced[-500:])
        header = os.path.join("include", "bits", "stdc++.h")         # the same bytes in the release: put back
        os.remove(os.path.join(judge_dir, header))
        os.remove(os.path.join(judge_dir, "README.txt"))              # other bytes in the release: not touched
        p = subprocess.run([sys.executable, os.path.join(judge_dir, "updater.py")], cwd=set1, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, env=dict(os.environ, JUDGE_UPDATE_URL=url))
        after = snapshot()
        check("repaired 1 files" in p.stdout.decode() and after.get("Judge/include/bits/stdc++.h") == before["Judge/include/bits/stdc++.h"]
              and after.get("Judge/README.txt") is None and after.get("Judge/report.py") == before.get("Judge/report.py"),
              "same version, forced: only a file the release has exactly as installed is put back (README.txt differs: not)",
              p.stdout.decode()[-300:])
        shutil.copy(os.path.join(REPO, "core", "README.txt"), os.path.join(judge_dir, "README.txt"))
        mark("9.8")
        auto, _ = runs()
        check("restarting" in auto and "marker-v9.9" in open(os.path.join(judge_dir, "judge.py"), encoding="utf-8").read()
              and os.path.exists(os.path.join(root, *retitled.split("/"))),
              "installed 9.8, release 9.9: the normal update", auto[-500:])
        srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_fast_update():
    """A package from a release before the newest topic gets that whole topic in a few requests (a bundle for the
    test data, one template for all the code files, the topic's Makefile and judge.bat, and the PDFs)."""
    print("Fast update")
    tmp = tempfile.mkdtemp(prefix="judge_fast_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        root = os.path.join(tmp, "Mock_Test")
        judge_dir = os.path.join(root, "Judge")
        last = sorted(d for d in os.listdir(root) if re.fullmatch(r"Mock_[0-9]{2}", d))[-1]
        last_n = len(next(s for s in judge.load_sets() if s["dir"] == last)["problems"])
        # an older package: its manifest does not know the last topic, whose folders are not there yet
        with open(os.path.join(judge_dir, "manifest.json"), encoding="utf-8") as f:
            old = json.load(f)
        old["version"] = "0.9"
        old["files"] = {k: v for k, v in old["files"].items() if not k.startswith("problems/batch/%s/" % last)}
        for key in ("managed", "create_only"):
            old[key] = {k: v for k, v in old.get(key, {}).items() if not k.startswith(last + "/")}
        old.pop("bundles", None)
        with open(os.path.join(judge_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        shutil.rmtree(os.path.join(judge_dir, "problems", "batch", last))
        shutil.rmtree(os.path.join(root, last))
        log = []
        srv, url = serve(REPO, log)
        env = dict(os.environ, JUDGE_UPDATE_URL=url)
        p = subprocess.run([sys.executable, os.path.join(judge_dir, "updater.py")], env=env, cwd=root,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        data = os.path.join(judge_dir, "problems", "batch", last)
        files = [f for _, _, fs in os.walk(data) for f in fs]
        last_set = next(s for s in judge.load_sets() if s["dir"] == last)
        check(p.returncode == 0 and len(files) > 50
              and os.path.exists(os.path.join(root, *layout.code_path(last_set, last_n).split("/")))
              and os.path.exists(os.path.join(root, last, last + ".pdf"))
              and len(glob.glob(os.path.join(root, last, "*", "*.pdf"))) == last_n and len(log) <= 10 + last_n,
              f"updater installs {last} ({len(files)} files) in {len(log)} requests", f"{log}\n{out}")
        with open(os.path.join(judge_dir, "manifest.json"), encoding="utf-8") as f:
            installed = json.load(f)
        check(installed.get("version") == build_version()
              and len(installed.get("create_only", {})) == sum(len(s["problems"]) for s in judge.load_sets()),
              "the installed manifest is the new version")
        srv.shutdown()

        # a bundle that does not match its hash: refused, nothing installed
        repo2 = make_repo2(tmp, "9.9", "marker-bundle")
        edit_manifest(repo2, lambda m: m["bundles"]["bundles/%s.zip" % last].update(sha256="0" * 64))
        shutil.rmtree(data)
        srv, url = serve(repo2)
        p = subprocess.run([sys.executable, os.path.join(judge_dir, "updater.py")],
                           env=dict(os.environ, JUDGE_UPDATE_URL=url), cwd=root,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = p.stdout.decode("utf-8", "replace")
        check(p.returncode == 1 and "hash mismatch" in out and not os.path.exists(data)
              and "marker-bundle" not in open(os.path.join(judge_dir, "judge.py"), encoding="utf-8").read(),
              "bad bundle: update refused, nothing installed", out)
        srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def build_version():
    with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()


def serve_slow(folder, ttfb=0.0, stall=0.0, every=1, hang=(), log=None):
    """Like serve(), slowly: wait ttfb seconds before answering manifest.json, pause stall seconds half-way through
    every every-th other file, and never finish a file whose path ends with one of hang (until shutdown)."""
    stop, count, lock = threading.Event(), [0], threading.Lock()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = self.path.split("?")[0].lstrip("/")
            if log is not None:
                log.append(path)
            with lock:
                count[0] += 1
                n = count[0]
            full = os.path.join(folder, *path.split("/"))
            if not os.path.isfile(full):
                self.send_response(404)
                self.end_headers()
                return
            with open(full, "rb") as f:
                data = f.read()
            if path == "manifest.json":
                time.sleep(ttfb)
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data[:len(data) // 2])
                self.wfile.flush()
                if any(path.endswith(h) for h in hang):
                    stop.wait(120)
                    return
                if stall and path not in ("manifest.json", "VERSION") and n % every == 0:
                    time.sleep(stall)
                self.wfile.write(data[len(data) // 2:])
            except OSError:
                pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    real_shutdown = srv.shutdown
    srv.shutdown = lambda: (stop.set(), real_shutdown())
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def load_updater(judge_dir):
    """A package's own updater.py as a fresh module (in-process checks: counting file reads, a locked file)."""
    spec = importlib.util.spec_from_file_location("pkg_updater_%d" % time.time_ns(), os.path.join(judge_dir, "updater.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@contextlib.contextmanager
def update_url(url):
    old = os.environ.get("JUDGE_UPDATE_URL")
    os.environ["JUDGE_UPDATE_URL"] = url
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("JUDGE_UPDATE_URL", None)
        else:
            os.environ["JUDGE_UPDATE_URL"] = old


def installed_version(judge_dir):
    with open(os.path.join(judge_dir, "manifest.json"), encoding="utf-8") as f:
        return json.load(f).get("version")


def test_update_resilience():
    """The C2_PRACTICE 4.5.1 field bug (2026-12-13), the same updater here: --update re-hashed every file before any
    output (minutes on Windows or WSL), every network operation had 2 s (a slow link or a slow first byte failed every
    time), the stamp was written before the check (an interrupted run blocked the next 10 minutes) and an automatic
    check failed silently."""
    print("Updates on slow, broken and interrupted networks")
    tmp = tempfile.mkdtemp(prefix="judge_slow_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        root = os.path.join(tmp, "Mock_Test")
        judge_dir, set1 = os.path.join(root, "Judge"), os.path.join(root, TOPIC3)
        shutil.copy(os.path.join(SAMPLES, "batch", "primes_ok.cpp"), os.path.join(set1, P31))
        mine = sha(os.path.join(set1, P31))
        stamp = os.path.join(judge_dir, ".update_check")
        version = build_version()

        # a) --update trusts the installed hashes (reads only what changed); --repair reads every file
        repo2 = make_repo2(tmp, next_version(version), "marker-slow-a")
        srv, url = serve(repo2)
        u = load_updater(judge_dir)
        reads, shown = [], []
        real = u.file_sha
        u.file_sha = lambda p: (reads.append(p), real(p))[1]
        with update_url(url):
            r = u.check(judge_dir, force=True, progress=lambda text, done: shown.append(text))
        n_files = len(installed_view(json.load(open(os.path.join(repo2, "manifest.json"), encoding="utf-8")))["files"])
        changed = len([x for x in reads if ".update_tmp" not in x])
        check(r.status == "updated" and changed < 100,
              f"--update of a {n_files}-file package reads {changed} installed files (only those that changed)",
              f"{r.status} {r.message} reads {len(reads)}")
        check(any(t.startswith("Comparing files") for t in shown) and any(t.startswith("Downloading Judge v") for t in shown),
              "progress: Comparing files ... n/N, Downloading ... MB (n/N)", str(shown[-5:]))
        reads.clear()
        with update_url(url):
            r = u.check(judge_dir, force=True, repair=True)
        check(r.status == "current" and len(reads) >= n_files,
              f"--repair re-reads every file ({len(reads)}) and finds nothing to fix", f"{r.status} {r.message}")
        os.remove(os.path.join(judge_dir, "README.txt"))
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        check(code == 0 and "Checking for a new version ..." in out and "repaired 1 files" in out
              and os.path.exists(os.path.join(judge_dir, "README.txt")),
              "--update (same version) puts a missing file back", out[-800:])
        with open(os.path.join(judge_dir, "README.txt"), "a", encoding="utf-8") as f:
            f.write("damaged\n")
        code, out, _ = run_student(["--update", "--no-color"], set1, url)
        code2, out2, _ = run_student(["--repair", "--no-color"], set1, url)
        check("up to date" in out and code2 == 0 and "repaired 1 files" in out2
              and sha(os.path.join(judge_dir, "README.txt")) == sha(os.path.join(repo2, "core", "README.txt")),
              "a damaged file: --update trusts it, --repair re-reads and fixes it", out2[-800:])
        srv.shutdown()

        # b) a slow first byte of the manifest and stalled downloads (both longer than the old 2 s): a normal run updates
        repo2 = make_repo2(tmp, next_version(next_version(version)), "marker-slow-b")
        os.remove(stamp)
        srv, url = serve_slow(repo2, ttfb=2.5, stall=2.5, every=2)
        code, out, dt = run_student([P31, "--no-color"], set1, url)
        check(code == 0 and "restarting" in out and "ACCEPTED" in out and "marker-slow-b" in read(os.path.join(judge_dir, "judge.py"))
              and dt < 120, f"slow manifest (2.5 s to the first byte) and stalled files: updated in {dt:.1f} s", out[-800:])
        srv.shutdown()

        # c) offline: one line with the reason and the fix, judged as usual, quickly; no stamp, so the next run checks again
        os.remove(stamp)
        dead = f"http://127.0.0.1:{free_port()}/"
        code, out, dt = run_student([P31, "--no-color"], set1, dead)
        lines = [l for l in out.splitlines() if "Update check:" in l]
        check(code == 0 and "ACCEPTED" in out and len(lines) == 1 and "Couldn't reach GitHub" in lines[0]
              and "make update" in lines[0] and dt < 15 and not os.path.exists(stamp),
              f"offline: one line ({lines[0].strip()[:60] if lines else ''}...), judged in {dt:.1f} s, no stamp", out[-800:])
        code, out, _ = run_student([P31, "--no-color"], set1, dead)
        check("Update check:" in out, "offline again: the next run checks again (a failed check sets no stamp)")
        code, out, _ = run_student(["--update", "--no-color"], set1, dead)
        check(code == 1 and "No update: Couldn't reach GitHub" in out, "--update offline: the reason", out[-800:])

        # d) an interrupted try: no stamp; the verified downloads stay; the next run goes on from there
        repo2 = make_repo2(tmp, next_version(next_version(next_version(version))), "marker-slow-d")
        log = []
        srv, url = serve_slow(repo2, hang=["judge.py"], log=log)
        env = dict(os.environ, JUDGE_UPDATE_URL=url)
        env.pop("JUDGE_NO_UPDATE", None)
        p = subprocess.Popen([sys.executable, STUDENT_JUDGE, P31, "--no-color"], cwd=set1, env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 60
        while time.time() < deadline and not any(x.endswith("judge.py") for x in log):
            time.sleep(0.1)
        time.sleep(1.0)
        p.kill()                                  # like closing the terminal: no clean-up at all
        p.wait()
        kept = sum(len(fs) for _, _, fs in os.walk(os.path.join(judge_dir, ".update_tmp")))
        check(not os.path.exists(stamp) and installed_version(judge_dir) != next_version(next_version(next_version(version))),
              f"killed during the download: no stamp, still the old version ({kept} verified files kept)")
        srv.shutdown()
        log2 = []
        srv, url = serve(repo2, log2)
        code, out, _ = run_student([P31, "--no-color"], set1, url)
        done_before = [x for x in log if x.endswith("README.txt")]
        check(code == 0 and "restarting" in out and "marker-slow-d" in read(os.path.join(judge_dir, "judge.py"))
              and not os.path.exists(os.path.join(judge_dir, ".update_tmp")) and done_before and kept
              and not any(x in log2 for x in done_before),
              f"the next run updates; files verified before the kill are not downloaded again ({done_before})",
              f"{out[-800:]}\nbefore {log}\nafter {log2}")
        srv.shutdown()

        # e) a package file another program holds open (Windows: a PDF in a viewer): the rest goes in, the update
        #    fails with that file's name, the next run finishes it
        repo2 = make_repo2(tmp, next_version(next_version(next_version(next_version(version)))), "marker-slow-e")
        busy = os.path.join(set1, "Makefile")
        if os.path.exists(stamp):
            os.remove(stamp)
        srv, url = serve(repo2)
        u = load_updater(judge_dir)
        real_move = u.move
        def locked_move(src, dest):                # Windows: a file open in another program cannot be renamed
            if busy in (src, dest):
                raise PermissionError(13, "The process cannot access the file because it is being used")
            return real_move(src, dest)
        u.move = locked_move
        with update_url(url):
            r = u.check(judge_dir)
        check(r.status == "failed" and "another program has open" in r.message and TOPIC3 + "/Makefile" in r.message
              and "marker-slow-e" in read(os.path.join(judge_dir, "judge.py")) and "marker-slow-e" not in read(busy)
              and not os.path.exists(stamp),
              "a locked package file: everything else installed, the update fails naming it, no stamp", r.message)
        u.move = real_move
        with update_url(url):
            r = u.check(judge_dir)
        check(r.status == "updated" and "marker-slow-e" in read(busy) and sha(os.path.join(set1, P31)) == mine,
              "the next check (file closed) finishes the update; the student's code untouched", r.message)
        srv.shutdown()

        # f) an old judge.py (before the progress lines: 3.1.1, the release before this fix) with this
        #    updater.py, e.g. dropped in by hand
        old_judge = subprocess.run(["git", "-C", REPO, "show", "79fcef9:core/judge.py"], capture_output=True).stdout
        if old_judge:
            with open(os.path.join(judge_dir, "judge.py"), "wb") as f:
                f.write(old_judge)
            repo2 = make_repo2(tmp, next_version(next_version(next_version(next_version(next_version(version))))),
                               "marker-slow-f")
            srv, url = serve(repo2)
            code, out, _ = run_student(["--update", "--no-color"], set1, url)
            check(code == 0 and "updated to v" in out and "marker-slow-f" in read(os.path.join(judge_dir, "judge.py")),
                  "the judge.py of 3.1.1 with this updater.py: --update installs the new version", out[-800:])
            srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def outside_judge(root):
    """{path: bytes} of every file of a package outside Judge/."""
    out = {}
    for dp, ds, fs in os.walk(root):
        if dp == root and "Judge" in ds:
            ds.remove("Judge")
        for n in fs:
            with open(os.path.join(dp, n), "rb") as f:
                out[os.path.relpath(os.path.join(dp, n), root).replace(os.sep, "/")] = f.read()
    return out


def next_version(v):
    """The version after v (4.1.0 -> 4.1.1, 7.3 -> 7.4): the updater only installs a strictly newer release."""
    parts = v.split(".")
    return ".".join(parts[:-1] + [str(int(parts[-1]) + 1)])


FUT_SET = 1 if SP_SET != 1 else 2               # the set a fake later release changes (not the sample problem's)
FUT_DIR = f"Mock_{FUT_SET:02d}"


def make_next_release(tmp, version=None):
    """A copy of the repo as a later release that changes set FUT_SET (6 problems): problem 2 is re-titled, 1, 3 and
    6 are replaced by new problems, 4 and 5 swap places, and the old problem 6 moves to a new slot 7 (a new bank id).
    Returns (repo2, the old English titles {slot: title})."""
    version = version or next_version(build_version())
    repo2 = make_repo2(tmp, version, "marker-" + version)
    batch = os.path.join(repo2, "problems", "batch")
    os.makedirs(os.path.join(repo2, "tools", "moves"), exist_ok=True)       # what the teacher saves at release time
    shutil.copy(os.path.join(REPO, "problems", "batch", "problems.json"),
                os.path.join(repo2, "tools", "moves", f"problems_{build_version()}.json"))
    with open(os.path.join(batch, "problems.json"), encoding="utf-8") as f:
        P = json.load(f)
    with open(os.path.join(batch, "sets.json"), encoding="utf-8") as f:
        S = json.load(f)
    s1 = next(s for s in S if s["set"] == FUT_SET)
    ids = {i: str(pid) for i, pid in enumerate(s1["problems"], 1)}
    old = {i: P[ids[i]]["en"] for i in ids}
    renamed = {old[2]: "Renamed Problem Two"}
    P[ids[2]]["en"] = renamed[old[2]]
    a, b = P[ids[4]], P[ids[5]]                                            # 4 <-> 5 (the test data moves too)
    P[ids[4]], P[ids[5]] = dict(b, dir=a["dir"]), dict(a, dir=b["dir"])
    d4, d5 = (os.path.join(batch, FUT_DIR, n) for n in ("4", "5"))
    os.rename(d4, d4 + "_x"), os.rename(d5, d4), os.rename(d4 + "_x", d5)
    new_id = str(max(int(k) for k in P) + 1)                               # old problem 6 -> a new slot 7
    P[new_id] = dict(P[ids[6]], dir=FUT_DIR + "/7")
    shutil.copytree(os.path.join(batch, FUT_DIR, "6"), os.path.join(batch, FUT_DIR, "7"))
    for i, title in ((1, "Brand New One"), (3, "Brand New Three"), (6, "Brand New Six")):
        P[ids[i]]["en"] = title
    s1["problems"].append(int(new_id))
    ids[7] = new_id
    with open(os.path.join(batch, "problems.json"), "w", encoding="utf-8") as f:
        json.dump(P, f, ensure_ascii=False, indent=1)
    with open(os.path.join(batch, "sets.json"), "w", encoding="utf-8") as f:
        json.dump(S, f, ensure_ascii=False, indent=1)
    bm = os.path.join(repo2, "tools", "build_manifest.py")
    with open(bm, encoding="utf-8") as f:
        text = f.read()
    assert text.count("\nRENAMED = {") == 1, "tools/build_manifest.py: no RENAMED = {...} line"
    with open(bm, "w", encoding="utf-8") as f:                  # add to the real RENAMED (it may hold entries)
        f.write(text.replace("\nRENAMED = {", "\nRENAMED = {**" + repr(renamed) + ", ", 1))
    for i in range(1, 8):                                                  # the PDFs follow the titles
        d = os.path.join(repo2, "student", FUT_DIR, layout.slot(s1, i))
        os.makedirs(d, exist_ok=True)
        want = os.path.join(d, layout.pdf_name(s1, i, P[ids[i]]["en"]))
        if not os.path.exists(want):
            have = glob.glob(os.path.join(d, "*.pdf"))
            if have:
                os.rename(have[0], want)
            else:
                shutil.copy(glob.glob(os.path.join(repo2, "student", FUT_DIR, "6", "*.pdf"))[0], want)
    rebuild_manifest(repo2)
    return repo2, old


def test_future_update(root=None):
    """From 3.0.0 on, releases replace, re-title and move problems (as in C2_MOCK). A package gets a
    fake next version over local HTTP: the student's written files follow their problems, nothing is overwritten or
    deleted, old PDFs are retired only when their bytes are the shipped ones, and the second run is quiet."""
    print("A later release (a fake next version over local HTTP)")
    tmp = tempfile.mkdtemp(prefix="judge_next_")
    try:
        if root is None:
            subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                           check=True, stdout=subprocess.DEVNULL)
            root = os.path.join(tmp, "Mock_Test")
        judge_dir, set1 = os.path.join(root, "Judge"), os.path.join(root, FUT_DIR)
        sp_dir = os.path.join(root, TOPIC3)             # the sample problem's set: judged before and after
        s3 = next(s for s in judge.load_sets() if s["set"] == FUT_SET)
        repo2, old = make_next_release(tmp)

        def code(i):
            return os.path.join(root, *layout.code_path(s3, i).split("/"))

        def old_pdf(i):
            return os.path.join(root, *layout.pdf_path(s3, i, old[i]).split("/"))

        # the student's work before the update
        shutil.copy(os.path.join(SAMPLES, "batch", "primes_ok.cpp"), os.path.join(sp_dir, P31))
        written = {i: f"// my code for problem {i}: {old[i]}\nint main() {{ return 0; }}\n" for i in (2, 1, 4, 5, 6)}
        for i, text in written.items():
            write(code(i), text)
        own = {os.path.join(set1, "1", "notes.txt"): "my notes\n", os.path.join(set1, "mysol.cpp"): "// scratch\n",
               os.path.join(set1, "2", "backup.cpp"): "// an older try\n",
               code(7): "// I made this file myself\nint main() {}\n"}
        for path, text in own.items():
            write(path, text)
        shipped2 = sha(old_pdf(2))
        mixed = [s for s in judge.load_sets() if judge.is_mixed(s)]
        m2 = mixed[1] if mixed else None
        if m2:                                  # the student's Mixed work: the re-titled problem and another one
            meta0 = problems_json()
            mcode = {i: os.path.join(root, *layout.code_path(m2, i).split("/")) for i in (3, 4)}
            mwritten = {i: f"// my Mixed code {i}\nint main() {{ return 0; }}\n" for i in mcode}
            for i in mcode:
                write(mcode[i], mwritten[i])
            m4_old = os.path.join(root, *layout.pdf_path(m2, 4, meta0[str(m2["problems"][3])]["en"]).split("/"))
            m4_shipped = sha(m4_old)
        with open(old_pdf(3), "ab") as f:
            f.write(b"\n% a note the student saved into this PDF\n")
        changed3 = sha(old_pdf(3))

        srv, url = serve(repo2)
        code_, out, _ = run_student([P31, "--no-color"], sp_dir, url)
        check(code_ == 0 and "restarting" in out and f"Judge v{next_version(build_version())}" in out and "ACCEPTED" in out,
              f"a normal run finds {next_version(build_version())}, installs it, restarts and judges", f"exit {code_}\n{out}")
        with open(os.path.join(judge_dir, "problems", "batch", "problems.json"), encoding="utf-8") as f:
            P = {e["dir"]: e["en"] for e in json.load(f).values()}       # the titles after the update
        s21 = s3

        def new_pdf(i):
            return os.path.join(root, *layout.pdf_path(s21, i, P[f"{FUT_DIR}/{i}"]).split("/"))

        # a re-titled problem: the code stays, the old PDF is retired, the new one appears
        bak2 = os.path.join(judge_dir, ".backup", "_package", *layout.pdf_path(s3, 2, old[2]).split("/"))
        check(read(code(2)) == written[2] and not glob.glob(os.path.join(set1, "old", "2_*")),
              "re-titled problem: the written file stays in its folder")
        check(os.path.isfile(new_pdf(2)) and "Renamed_Problem_Two" in new_pdf(2) and not os.path.exists(old_pdf(2))
              and os.path.isfile(bak2) and sha(bak2) == shipped2,
              "re-titled problem: the new PDF appears, the old one is retired to Judge/.backup/_package/")
        check(os.path.isfile(new_pdf(3)) and os.path.isfile(old_pdf(3)) and sha(old_pdf(3)) == changed3,
              "an old PDF whose bytes are not the shipped ones stays where it is")
        # a replaced problem: the written file goes to <topic>/old/, the slot gets an empty starter
        parked3 = os.path.join(set1, "old", layout.old_name(1, old[1]))
        check(read(parked3) == written[1] and read(code(1)) == "",
              f"replaced problem: the written file goes to {FUT_DIR}/old/{layout.old_name(1, old[1])}, the slot is empty again",
              f"{os.listdir(os.path.join(set1, 'old')) if os.path.isdir(os.path.join(set1, 'old')) else None}")
        check(read(code(3)) == "" and not glob.glob(os.path.join(set1, "old", "3_*")),
              "replaced problem with an untouched empty starter: nothing is moved")
        # moved problems follow their titles
        check(read(code(4)) == written[5] and read(code(5)) == written[4],
              "moved problems (4 <-> 5): each written file follows its problem")
        # a clash: the destination already holds written code
        parked6 = os.path.join(set1, "old", f"M{FUT_SET:02d}-6_moved.cpp")
        check(read(code(7)) == own[code(7)] and read(parked6) == written[6] and read(code(6)) == ""
              and "already held your code" in out,
              "clash (6 -> 7, where the student has code): nothing overwritten, the incoming file goes to old/, reported",
              out)
        check(all(read(path) == text for path, text in own.items()), "files the updater did not ship are untouched")
        lines = [ln for ln in out.splitlines() if " -> " in ln]
        check(len(lines) == 4 and "moved with their problems" in out, "every move is printed once", "\n".join(lines))
        folder6 = sorted(os.listdir(os.path.join(set1, "6")))
        check(folder6 == ["6_Brand_New_Six.pdf", f"M{FUT_SET:02d}-6.cpp"],
              "a replaced problem's folder holds exactly its code file and the new PDF (the old shipped one is retired)",
              str(folder6))
        folder7 = sorted(os.listdir(os.path.join(set1, "7")))
        check(folder7 == sorted([f"M{FUT_SET:02d}-7.cpp", os.path.basename(new_pdf(7))]),
              "a new problem folder (7) holds exactly the code file and its PDF", str(folder7))
        if m2:                                  # Mixed sets in 00_Mixed/ (plans/V4_MIXED_FOLDER.md)
            sets_after = json.load(open(os.path.join(judge_dir, "problems", "batch", "sets.json"), encoding="utf-8"))
            meta1 = json.load(open(os.path.join(judge_dir, "problems", "batch", "problems.json"), encoding="utf-8"))
            m9 = next((s for s in sets_after if s["set"] == mixed[-1]["set"] + 1), None)
            bad = ["no new set in sets.json"] if m9 is None else []
            if m9 is not None:
                top = os.path.join(root, *layout.folder(m9).split("/"))
                want = sorted([str(n) for n in range(1, 7)] + ["Makefile", "judge.bat", f"Problems_{m9['dir']}.pdf"])
                if not os.path.isdir(top) or sorted(os.listdir(top)) != want:
                    bad.append(f"{layout.folder(m9)}: {sorted(os.listdir(top)) if os.path.isdir(top) else None}")
                for n, pid in enumerate(m9["problems"], 1):
                    d = os.path.join(top, str(n))
                    w = sorted([layout.code_name(m9, n), layout.pdf_name(m9, n, meta1[str(pid)]["en"])])
                    if not os.path.isdir(d) or sorted(os.listdir(d)) != w or read(os.path.join(d, layout.code_name(m9, n))) != "":
                        bad.append(f"{layout.folder(m9)}/{n}")
            check(not bad and m9["dir"] == f"M{int(mixed[-1]['dir'][1:]) + 1:02d}" and not os.path.exists(os.path.join(root, m9["dir"])),
                  "a new Mixed set appears as 00_Mixed/M<last + 1>/ (Makefile, judge.bat, Problems_M<last + 1>.pdf, 1 ... 6 with an "
                  "empty code file and its PDF each), nothing at the package root", str(bad))
            m4_new = os.path.join(root, *layout.pdf_path(m2, 4, "Renamed Mixed Four").split("/"))
            bak4 = os.path.join(judge_dir, ".backup", "_package", *os.path.relpath(m4_old, root).split(os.sep))
            check(os.path.isfile(m4_new) and not os.path.exists(m4_old) and os.path.isfile(bak4) and sha(bak4) == m4_shipped
                  and sorted(os.listdir(os.path.dirname(m4_new))) == sorted([layout.code_name(m2, 4), os.path.basename(m4_new)]),
                  f"a re-titled Mixed problem ({layout.folder(m2)}/4): the new PDF appears, the old-title PDF is retired "
                  "to Judge/.backup/_package/", str(os.listdir(os.path.dirname(m4_new))))
            check(all(read(mcode[i]) == mwritten[i] for i in mcode)
                  and not os.path.exists(os.path.join(root, *layout.folder(m2).split("/"), "old")),
                  "the student's Mixed .cpp files are untouched (nothing moved to old/)")
            code_, outm, _ = run_student(["--no-color"], os.path.join(root, *layout.folder(m9).split("/")) if m9 else root,
                                         url, judge_path=os.path.join(os.pardir, os.pardir, "Judge", "judge.py"))
            check(code_ == 0 and f"Mixed {m9['dir'] if m9 else ''}" in outm and outm.count("still empty - skipped") == 6
                  and "moved" not in outm and "restarting" not in outm,
                  "the new set is judged in 00_Mixed/M<last + 1> (whole set); this second run is quiet", outm)
        # the second run is quiet and changes nothing
        snap = outside_judge(root)
        code_, out2, _ = run_student([P31, "--no-color"], sp_dir, url)
        check(code_ == 0 and "ACCEPTED" in out2 and "moved" not in out2 and "restarting" not in out2
              and outside_judge(root) == snap, "the second run is quiet and changes nothing", out2)
        code_, out3, _ = run_student(["--update", "--no-color"], set1, url)
        check(code_ == 0 and "up to date" in out3 and outside_judge(root) == snap, "--update afterwards: up to date",
              out3)
        srv.shutdown()
        with open(os.path.join(REPO, "manifest.json"), encoding="utf-8") as f:
            real = json.load(f)
        check(set(real["full_v3"]) == {"version", "sources", "files", "managed", "create_only", "bundles", "moves", "retired"}
              and real["full"].get("bootstrap") and real.get("bootstrap") and not real["full"].get("moves"),
              "the manifest has three views: legacy (top), bootstrap (full) and the real one (full_v3)", str(sorted(real)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------- an update stopped half-way
RELEASED_UPDATER = "1603b96"     # the last release's core/updater.py (3.1.2, before the .moves_done fix of 2026-12-18)


def code_files(root):
    """{path: text} of every .cpp file of a package outside Judge/."""
    return {k: v.decode("utf-8", "replace") for k, v in outside_judge(root).items() if k.endswith(".cpp")}


def update_lines(out):
    """The lines of a judge run's output about the update and the moves (not the usage text)."""
    return "\n".join(ln for ln in out.splitlines() if any(w in ln for w in ("Judge v", "restart", "pdate", "moved", " -> ")))


def put(path, text):
    """Write text as these exact bytes (no newline translation, so all copies of a package compare equal)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def released_updater(tmp):
    """RELEASED_UPDATER's core/updater.py as a module, or None when the git history is not there (a shallow clone)."""
    p = subprocess.run(["git", "-C", REPO, "show", RELEASED_UPDATER + ":core/updater.py"], stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL)
    if p.returncode != 0 or not p.stdout:
        return None
    path = os.path.join(tmp, "released_updater.py")
    with open(path, "wb") as f:
        f.write(p.stdout)
    spec = importlib.util.spec_from_file_location("released_updater_%d" % time.time_ns(), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def same_release(repo2, tmp, version, marker):
    """A copy of release repo2 as the release after it: a new VERSION and a marker line in judge.py, nothing else
    (the same problems.json and the same moves)."""
    repo3 = os.path.join(tmp, "repo3")
    shutil.copytree(repo2, repo3)
    with open(os.path.join(repo3, "VERSION"), "w") as f:
        f.write(version + "\n")
    with open(os.path.join(repo3, "core", "judge.py"), "a") as f:
        f.write(f"\n# {marker}\n")
    rebuild_manifest(repo3)
    return repo3


def test_forget_moves_unreadable():
    """forget_moves (the .moves_done repair at an update) never blocks an update: a Judge/.moves_done that is not UTF-8
    or is a folder is left alone, and a bad line is dropped while others stay (verifier finding, 2026-12-17)."""
    import importlib.util
    print("forget_moves: an unreadable .moves_done never blocks an update")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core", "updater.py")
    spec = importlib.util.spec_from_file_location("forget_updater_%d" % os.getpid(), path)
    u = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(u)
    tmp = tempfile.mkdtemp(prefix="judge_forget_")
    try:
        def sha(b):
            return hashlib.sha256(b).hexdigest()
        def judge(done):
            d = tempfile.mkdtemp(dir=tmp)
            for top in ("", u.BACKUP):
                os.makedirs(os.path.join(d, top, "problems", "batch"), exist_ok=True)
            open(os.path.join(d, "problems", "batch", "problems.json"), "wb").write(b"NEW")
            open(os.path.join(d, u.BACKUP, "problems", "batch", "problems.json"), "wb").write(b"OLD")
            if done is not None:
                open(os.path.join(d, u.MOVES_DONE), "wb").write(done)
            return d, {"files": {u.PROBLEMS_JSON: sha(b"OLD")}}
        for name, done in (("not UTF-8", b"\xff\xfe\xfa\x80garbage\n"), ("a folder", None)):
            d, local = judge(done)
            if done is None:
                os.makedirs(os.path.join(d, u.MOVES_DONE))
            try:
                u.forget_moves(d, local)
                err = ""
            except Exception as e:  # noqa: BLE001
                err = "%s: %s" % (type(e).__name__, e)
            check(not err, ".moves_done %s: the update goes on" % name, err)
        d, local = judge((sha(b"A") + "\n" + sha(b"OLD") + "\n").encode())
        u.forget_moves(d, local)
        with open(os.path.join(d, u.MOVES_DONE), encoding="utf-8") as f:
            left = f.read().split()
        check(left == [sha(b"A")], "the half-done update's line is dropped, other lines stay", str(left))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_interrupted_moves():
    """An update that stops after the Judge files are in (a package file another program holds open, e.g. a PDF in a
    viewer on Windows) must not lose that release's moves (found 2026-12-17): the old process went on into
    follow_moves with the previous release's manifest, found no moves there and still wrote the backed-up
    problems.json's hash into Judge/.moves_done, so the finished update skipped the moves for good (the files stayed
    in slots that now hold other problems). Three copies of one package with the same written files: a normal
    update (the reference), and an update stopped by a locked file, once in this updater and once in the last
    release's updater (which records the hash: the case students on it meet). The next normal run must finish each
    one exactly like the reference, a file the student writes in between is never overwritten, and a later release
    with the same problems.json does not run the moves again."""
    print("An update stopped after the Judge files are in, then finished by the next run")
    tmp = tempfile.mkdtemp(prefix="judge_int_")
    srv = None
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", os.path.join(tmp, "ref"),
                        "--no-zip"], check=True, stdout=subprocess.DEVNULL)
        ref = os.path.join(tmp, "ref", "Mock_Test")
        jrel = os.path.join("Judge", "judge.py")
        repo2, _ = make_next_release(tmp)
        with open(os.path.join(repo2, "manifest.json"), encoding="utf-8") as f:
            m2 = json.load(f)
        m2 = next((m2[k] for k in ("full_v4", "full_v3") if isinstance(m2.get(k), dict)), m2)   # the real view
        old_sha = sha(os.path.join(ref, "Judge", "problems", "batch", "problems.json"))
        pairs = (m2.get("moves") or {}).get(old_sha) or []
        srcs = {s for s, _ in pairs}
        written = {}
        for s, _ in pairs:                      # the student wrote every file that the release moves
            if os.path.isfile(os.path.join(ref, *s.split("/"))):
                written[s] = f"// my code in {s}\nint helper(int x) {{ return 2 * x; }}\nint main() {{ return 0; }}\n"
                put(os.path.join(ref, *s.split("/")), written[s])
        late = next((d for _, d in pairs if "/old/" not in d and d not in srcs), None)    # a slot nothing leaves
        late_text = "// written after the stopped update\nint main() { return 1; }\n"
        managed = m2.get("managed") or {}
        busy = next((rel for rel in sorted(managed, key=lambda r: (r != "README.txt", r))
                     if os.path.isfile(os.path.join(ref, *rel.split("/")))
                     and sha(os.path.join(ref, *rel.split("/"))) != managed[rel][0]), None)
        check(len(written) >= 3 and late is not None and busy is not None,
              "the next release moves at least 3 written files, has a slot that only receives one, changes a package file",
              f"{pairs} {late} {busy}")
        if len(written) < 3 or late is None or busy is None:
            return
        copies = {}
        for name in ("this", "released"):
            copies[name] = os.path.join(tmp, name, "Mock_Test")
            shutil.copytree(ref, copies[name])
        before = code_files(ref)
        put(os.path.join(ref, *late.split("/")), late_text)     # the reference: written before its one update

        srv, url = serve(repo2)
        code_, out, _ = run_student(["--help", "--no-color"], ref, url, judge_path=jrel)
        after = code_files(ref)
        followed = all(after.get(s) != t and list(after.values()).count(t) == 1 for s, t in written.items())
        check("restarting" in out and "moved with their problems" in out and followed and after.get(late) == late_text
              and old_sha in (read(os.path.join(ref, "Judge", ".moves_done")) or "").split(),
              "a normal update (the reference): every written file follows its problem, the file in the receiving slot "
              "stays (the incoming one goes to old/), the hash is recorded", update_lines(out))
        code_, out, _ = run_student(["--help", "--no-color"], ref, url, judge_path=jrel)
        check("moved with" not in out and "restarting" not in out and code_files(ref) == after,
              "the reference's next run is quiet (no moves again)", update_lines(out))
        want = outside_judge(ref)

        old_mod = released_updater(tmp)
        for name, root in copies.items():
            judge_dir = os.path.join(root, "Judge")
            u = load_updater(judge_dir) if name == "this" or old_mod is None else old_mod
            locked = os.path.abspath(os.path.join(root, *busy.split("/")))
            real = u.replace_file

            def replace_file(src, dest, bak, real=real, locked=locked):  # Windows: a file open in another program
                if os.path.abspath(dest) == locked:
                    raise PermissionError(13, "The process cannot access the file because it is being used")
                return real(src, dest, bak)
            u.replace_file = replace_file
            try:
                with update_url(url):
                    r = u.check(judge_dir)
                    moved = u.follow_moves(judge_dir)       # the old process goes on (judge.py: show_moves)
            finally:
                u.replace_file = real
            marker = os.path.join(judge_dir, ".moves_done")
            done = (read(marker) or "").split()
            check(r.status == "failed" and "marker-" in (read(os.path.join(judge_dir, "judge.py")) or "")
                  and installed_version(judge_dir) == build_version() and not moved
                  and all(code_files(root).get(k) == v for k, v in before.items()),
                  f"{name} updater: a locked package file stops the update after the Judge files are in; nothing moves "
                  "with the old manifest", f"{r.status} {r.message} {moved}")
            if name == "this":
                check(old_sha not in done, "this updater does not record the hash while the update is unfinished",
                      str(done))
            elif old_mod is not None:
                check(old_sha in done, f"the released updater ({RELEASED_UPDATER}) records the hash: the bug", str(done))
            else:
                with open(marker, "a", encoding="utf-8") as f:     # what the released updater writes
                    f.write(old_sha + "\n")
                print(f"  (no git history: {RELEASED_UPDATER}'s updater not run; its .moves_done line written instead)")
            put(os.path.join(root, *late.split("/")), late_text)        # the student goes on in the new slot
            if os.path.exists(os.path.join(judge_dir, ".update_check")):   # later (the released updater wrote the
                os.remove(os.path.join(judge_dir, ".update_check"))         # 10-minute stamp before its check)
            code_, out, _ = run_student(["--help", "--no-color"], root, url, judge_path=jrel)
            got = outside_judge(root)
            diff = sorted(k for k in set(got) | set(want) if got.get(k) != want.get(k))
            check("restarting" in out and "moved with their problems" in out and not diff
                  and installed_version(judge_dir) == m2["version"]
                  and (read(marker) or "").split().count(old_sha) == 1,
                  f"{name} updater: the next normal run finishes the update and runs the moves: every file ends where "
                  "the normal update put it, the file written in between is not overwritten, the hash recorded once",
                  f"{diff[:8]}\n{update_lines(out)}")
        srv.shutdown()
        srv = None

        # a later release with the same problems.json: Judge/.backup still holds the old one, the moves for it are
        # still in the manifest, and they were done: nothing moves again
        root = copies["this"]
        judge_dir = os.path.join(root, "Judge")
        repo3 = same_release(repo2, tmp, next_version(m2["version"]), "marker-same-problems")
        with open(os.path.join(repo3, "manifest.json"), encoding="utf-8") as f:
            m3 = json.load(f)
        m3 = next((m3[k] for k in ("full_v4", "full_v3") if isinstance(m3.get(k), dict)), m3)   # the real view
        before3 = code_files(root)
        os.remove(os.path.join(judge_dir, ".update_check"))                 # 10 minutes later
        srv, url = serve(repo3)
        code_, out, _ = run_student(["--help", "--no-color"], root, url, judge_path=jrel)
        check(sha(os.path.join(judge_dir, ".backup", "problems", "batch", "problems.json")) == old_sha
              and (m3.get("moves") or {}).get(old_sha) == pairs and "restarting" in out and "moved with" not in out
              and installed_version(judge_dir) == m3["version"] and code_files(root) == before3,
              "a later release with the same problems.json (its moves for the old one still listed): nothing moves again",
              update_lines(out))
    finally:
        if srv is not None:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------------------- 6. from the old layout (Mock_K/N.cpp)
OLD_RELEASES = (("2.0", "933842d"), ("1.4", "v1.4"), ("1.2", "v1.2"))   # what students may have: 2.0 (main, 1.9+
# updater), 1.4 (GitHub Release zip), 1.2 (the first release whose updater reaches GitHub raw). Their problems.json
# is the same file (tools/moves/problems_2.1.json); 2.1 and 3.0.0 were never released.


def old_package(tmp, rev, name):
    """The student package of an earlier release, built from git (that release's own build_dist.py); None when the
    history is not there (e.g. a shallow clone)."""
    import tarfile
    src, out = os.path.join(tmp, "src_" + name), os.path.join(tmp, "pkg_" + name)
    p = subprocess.run(["git", "-C", REPO, "archive", rev], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if p.returncode != 0:
        return None
    os.makedirs(src)
    with tarfile.open(fileobj=io.BytesIO(p.stdout)) as t:
        t.extractall(src)
    subprocess.run([sys.executable, os.path.join(src, "tools", "build_dist.py"), "--out", out, "--no-zip"], check=True,
                   stdout=subprocess.DEVNULL)
    return os.path.join(out, "Mock_Test")


def old_problems():
    """problems.json of every release before 3.0 (1.0 - 2.1: it never changed)."""
    with open(os.path.join(REPO, "tools", "moves", "problems_2.1.json"), encoding="utf-8") as f:
        return json.load(f)


def expected_moves():
    """{old Mock_K/N.cpp: new code path} for every problem of the releases before 3.0 that is still in a set."""
    now = {e["en"]: layout.entry_code_path(e) for e in problems_json().values()}
    return {layout.old_entry_code_path(e): now[e["en"]] for e in old_problems().values() if e["en"] in now}


def expected_parking():
    """{old Mock_K/N.cpp: Mock_KK/old/<N>_<Title>.cpp} for every problem of the releases before 3.0 that left the sets
    (written here independently of build_manifest.moves(): the file stays in its old set's number, two digits)."""
    now = {e["en"] for e in problems_json().values()}
    out = {}
    for e in old_problems().values():
        if e["en"] not in now:
            k, n = (int(x) for x in e["dir"][len("Mock_"):].split("/"))
            title = "".join(w[:1].upper() + w[1:] for w in re.sub(r"[^A-Za-z0-9]", " ", e["en"]).split())
            out[e["dir"] + ".cpp"] = f"Mock_{k:02d}/old/{n}_{title}.cpp"
    return out


PINNED_31 = {   # 2.0 / 1.4 / 1.2 -> 3.1 targets of the regrouping (C1_EASY Phase 2, Appendix B); a change here moves
    # students' files. kind: kept = the same set and slot, moved = another set or slot, removed = left the sets (old/)
    "Mock_5/1.cpp": ("Mock_05/1/M05-1.cpp", "kept"),                          # Thai ID Check Digit
    "Mock_1/3.cpp": ("Mock_05/2/M05-2.cpp", "moved"),                         # Twin, Cousin and Sexy Primes (judged)
    "Mock_12/5.cpp": ("Mock_12/6/M12-6.cpp", "moved"),                        # Diagonals of a Polygon (same set folder)
    "Mock_12/8.cpp": ("Mock_09/5/M09-5.cpp", "moved"),                        # 2048 Game (slot 8 is gone)
    "Mock_13/8.cpp": ("Mock_11/6/M11-6.cpp", "moved"),                        # Othello
    "Mock_3/6.cpp": ("Mock_04/2/M04-2.cpp", "moved"),                         # Counting Squares and Rectangles
    "Mock_1/5.cpp": ("Mock_01/old/5_PerfectAndAmicableNumbers.cpp", "removed"),
    "Mock_12/2.cpp": ("Mock_12/old/2_RunLengthEncoding.cpp", "removed"),      # a set folder that stays
    "Mock_15/8.cpp": ("Mock_15/old/8_PerpetualCalendar.cpp", "removed"),      # slot 8 is gone
    "Mock_9/3.cpp": ("Mock_09/old/3_VigenReCipher.cpp", "removed"),           # Vigenere: non-ASCII letter dropped
}


def migration_cases():
    """The written files of the migration test: {old path: (text, expected new path, kind)}, the pinned ones; each
    target is also what the data says (expected_moves / expected_parking), so a wrong pin or a wrong move fails."""
    moves, parked = expected_moves(), expected_parking()
    cases = {}
    for rel, (dst, kind) in PINNED_31.items():
        text = (read(os.path.join(SAMPLES, "batch", "primes_ok.cpp")) if rel == "Mock_1/3.cpp"
                else f"// my {rel} ({kind})\nint main() {{ return 0; }}\n")
        cases[rel] = (text, dst, kind)
    return cases, {rel: moves.get(rel, parked.get(rel)) for rel in cases}


def test_old_layout_update():
    """Packages of 2.0, 1.4 and 1.2 (Mock_K/N.cpp, 8 problems per set) update over local HTTP: the old updater installs
    its bootstrap view, the new judge installs the 3.1 layout at once (6 problems per set), every written file follows
    its problem by English title (kept, moved to another set or slot, or parked in Mock_KK/old/ when the problem left
    the sets), the old folders Mock_1 ... Mock_9 are tidied (removed only when nothing of the student's is left),
    Mock_10 ... Mock_15 (set folders again) lose only their empty starters; nothing written is overwritten or deleted."""
    print("From the old layout (2.0, 1.4 and 1.2 packages, built from git)")
    tmp = tempfile.mkdtemp(prefix="judge_old_")
    srv, url = serve(REPO)
    try:
        moves = expected_moves()
        cases, data_dst = migration_cases()
        bad = [f"{rel}: pinned {dst}, data {data_dst[rel]}" for rel, (_, dst, _) in cases.items() if data_dst[rel] != dst]
        check(not bad, f"the pinned 3.1 targets ({len(PINNED_31)}) are what the problems' titles say", "\n".join(bad))
        kinds = sorted({k for _, _, k in cases.values()})
        check(kinds == ["kept", "moved", "removed"], "the test writes files of every kind: " + ", ".join(
            f"{k} {sum(1 for c in cases.values() if c[2] == k)}" for k in kinds), str(kinds))
        for release, rev in OLD_RELEASES:
            root = old_package(tmp, rev, release)
            if root is None:
                check(os.environ.get("CI") is None, f"{release}: git history not available, skipped")
                continue
            judge_dir = os.path.join(root, "Judge")
            written = {rel: text for rel, (text, _, _) in cases.items()}
            written["Mock_5/5.cpp"] = "// my 5-5 (old place)\nint main() { return 0; }\n"
            for rel, text in written.items():
                write(os.path.join(root, *rel.split("/")), text)
            clash_dst = moves["Mock_5/5.cpp"]           # the student already made the new file by hand
            write(os.path.join(root, *clash_dst.split("/")), "// written in the new place first\n")
            own = {"Mock_4/notes.txt": "my notes\n", "Mock_7/try.cpp": "// scratch\n", "Mock_12/mine.txt": "mine\n"}
            for rel, text in own.items():
                write(os.path.join(root, *rel.split("/")), text)
            with open(os.path.join(root, "Mock_2", "Mock_2.pdf"), "ab") as f:
                f.write(b"\n% the student's note in the PDF\n")
            edited_pdf = sha(os.path.join(root, "Mock_2", "Mock_2.pdf"))
            shipped6 = sha(os.path.join(root, "Mock_6", "Mock_6.pdf"))

            code_, out, _ = run_student(["--list", "--no-color"], root, url, judge_path=os.path.join("Judge", "judge.py"))
            m = json.loads(read(os.path.join(judge_dir, "manifest.json")) or "{}")
            check(code_ == 0 and "restarting" in out and m.get("version") == build_version() and not m.get("bootstrap")
                  and "full" not in m and "Traceback" not in out,
                  f"{release}: one run installs {build_version()} (bootstrap view, then the 3.1 layout at once)",
                  f"exit {code_}\n{out[-1500:]}")
            bad = [s["dir"] for s in judge.load_sets()
                   if not os.path.isfile(os.path.join(root, *layout.set_pdf_path(s).split("/")))
                   or not all(os.path.isfile(os.path.join(root, *layout.code_path(s, i).split("/")))
                              and os.path.isfile(os.path.join(root, *layout.pdf_path(
                                  s, i, problems_json()[str(pid)]["en"]).split("/")))
                              for i, pid in enumerate(s["problems"], 1))]
            check(not bad, f"{release}: every set folder, problem folder (1 ... 6), code file and PDF of the 3.1 layout "
                  "is there", str(bad))
            bad = [f"{a} -> {dst} ({kind})" for a, (text, dst, kind) in cases.items()
                   if read(os.path.join(root, *dst.split("/"))) != text or os.path.exists(os.path.join(root, *a.split("/")))]
            check(not bad, f"{release}: every written file follows its problem ({len(cases)} files: "
                  + "; ".join(f"{a} -> {dst} ({kind})" for a, (_, dst, kind) in sorted(cases.items())) + ")",
                  "\n".join(bad))
            parked = os.path.join(root, *clash_dst.split("/")[:-2], "old", "5_moved.cpp")
            check(read(os.path.join(root, *clash_dst.split("/"))) == "// written in the new place first\n"
                  and read(parked) == written["Mock_5/5.cpp"],
                  f"{release}: clash: the student's new file stays, the old one goes to {clash_dst.split('/')[0]}/old/5_moved.cpp")
            lines = [ln for ln in out.splitlines() if " -> " in ln]
            check(len(lines) == len(written) and "moved with their problems" in out,
                  f"{release}: every move is printed once ({len(written)})", "\n".join(lines))
            gone = [d for d in ("Mock_1", "Mock_3", "Mock_6", "Mock_9") if os.path.exists(os.path.join(root, d))]
            check(not gone and sha(os.path.join(judge_dir, ".backup", "_package", "Mock_6", "Mock_6.pdf")) == shipped6,
                  f"{release}: an old folder with nothing of the student's left is removed (its shipped PDF, Makefile and "
                  "judge.bat go to Judge/.backup/_package/)", str(gone))
            kept = {d: sorted(os.listdir(os.path.join(root, d))) if os.path.isdir(os.path.join(root, d)) else None
                    for d in ("Mock_2", "Mock_4", "Mock_7")}
            check(kept == {"Mock_2": ["Mock_2.pdf", "README_MOVED.txt"], "Mock_4": ["README_MOVED.txt", "notes.txt"],
                           "Mock_7": ["README_MOVED.txt", "try.cpp"]}
                  and sha(os.path.join(root, "Mock_2", "Mock_2.pdf")) == edited_pdf
                  and all(read(os.path.join(root, *rel.split("/"))) == text for rel, text in own.items()),
                  f"{release}: an old folder holding the student's own files (or a PDF they changed) stays with "
                  "README_MOVED.txt; those files are untouched", str(kept))
            s12 = sorted(os.listdir(os.path.join(root, "Mock_12")))
            check(s12 == sorted([str(i) for i in range(1, 7)] + ["Makefile", "judge.bat", "Mock_12.pdf", "mine.txt", "old"]),
                  f"{release}: Mock_12 (a set folder before and after): problem folders 1 ... 6, old/ for the problem "
                  "that left, its old starters (7.cpp, 8.cpp too) are gone, the student's own file stays, no "
                  "README_MOVED.txt", str(s12))
            check_stale_tests(release, judge_dir, tmp)
            snap = outside_judge(root)
            sp_dst = cases["Mock_1/3.cpp"][1]
            code_, out2, _ = run_student([sp_dst.split("/")[1], "--no-color"], os.path.join(root, sp_dst.split("/")[0]), url)
            check(code_ == 0 and "ACCEPTED" in out2 and "moved" not in out2 and "restarting" not in out2
                  and outside_judge(root) == snap,
                  f"{release}: the moved Mock_1/3.cpp is judged in {sp_dst.split('/')[0]} (judge.py {sp_dst.split('/')[1]}): "
                  "ACCEPTED; the second run is quiet", out2[-800:])
            code_, out3, _ = run_student(["--update", "--no-color"], root, url, judge_path=os.path.join("Judge", "judge.py"))
            check(code_ == 0 and "up to date" in out3, f"{release}: --update afterwards: up to date", out3)
        test_full_move(tmp, url)
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


def check_stale_tests(release, judge_dir, tmp):
    """A slot of Mock_10 ... Mock_15 that holds another problem since 3.1 keeps the old problem's extra test files (the
    updater never deletes): the judge runs exactly the tests of the problem's manifest.json, never the left-overs."""
    batch = os.path.join(judge_dir, "problems", "batch")
    worst, extra = None, []
    for s in judge.load_sets():
        for i in range(1, len(s["problems"]) + 1):
            pdir = os.path.join(batch, s["dir"], str(i))
            man = judge.load_manifest(pdir)
            names = {t["name"] for t in man["tests"]} if man else set()
            left = sorted(f[:-3] for f in os.listdir(pdir) if f.endswith(".in") and f[:-3] not in names)
            if len(left) > len(extra):
                worst, extra = pdir, left
    if worst is None:
        check(False, f"{release}: no slot with old test files left over (expected e.g. Mock_15/6)")
        return
    src = os.path.join(tmp, "empty_main.cpp")
    write(src, "int main() { return 0; }\n")
    exe, _, _, _ = judge.compile_source(src, tmp)
    st = judge.Style(color=False, ascii_only=True, tty=False)
    with contextlib.redirect_stdout(io.StringIO()):
        results, _, _ = judge.run_tests(exe, worst, st, 1.0, 0, False, quiet=True)
    want = [t["name"] for t in judge.load_manifest(worst)["tests"]]
    rel = os.path.relpath(worst, batch).replace(os.sep, "/")
    check(sorted(r[0] for r in results) == sorted(want),
          f"{release}: {rel} keeps {len(extra)} old test files of the problem that was there before 3.1; the judge "
          f"runs exactly the {len(want)} tests of its manifest.json", f"{[r[0] for r in results]} vs {want}")


def test_full_move(tmp, url):
    """A 2.0 package where the student wrote all 120 files Mock_K/N.cpp (each different): after the update every one
    is at its problem's new place (90) or in Mock_KK/old/ (30), byte for byte, and no written file is anywhere else."""
    root = old_package(tmp, OLD_RELEASES[0][1], "full")
    if root is None:
        return
    targets = dict(expected_moves(), **expected_parking())
    written = {}
    for e in old_problems().values():
        rel = layout.old_entry_code_path(e)
        written[rel] = f"// {rel}: {e['en']}\nint main() {{ return {len(written)}; }}\n"
        write(os.path.join(root, *rel.split("/")), written[rel])
    code_, out, _ = run_student(["--list", "--no-color"], root, url, judge_path=os.path.join("Judge", "judge.py"))
    found = {}
    for dp, ds, fs in os.walk(root):
        if dp == root:
            ds.remove("Judge")
        for n in fs:
            if n.endswith(".cpp") and os.path.getsize(os.path.join(dp, n)) > 0:
                found[os.path.relpath(os.path.join(dp, n), root).replace(os.sep, "/")] = read(os.path.join(dp, n))
    bad = [f"{rel} -> {targets.get(rel)}" for rel, text in written.items() if found.get(targets.get(rel)) != text]
    olds = sum(1 for t in targets.values() if "/old/" in t)
    check(code_ == 0 and len(targets) == len(written) == 120 and not bad and len(found) == len(written)
          and len(set(targets.values())) == 120,
          f"2.0, every file written ({len(written)}): each is at its problem's new place ({len(written) - olds}) or in "
          f"Mock_KK/old/ ({olds}), byte for byte; no written file anywhere else ({len(found)} found)",
          f"exit {code_}\n" + "\n".join(bad[:10]) + f"\nextra: {sorted(set(found) - set(targets.values()))[:10]}")
    left = sorted(d for d in os.listdir(root) if re.fullmatch(r"Mock_[1-9]", d))
    check(left == [], "2.0, every file written: the old folders Mock_1 ... Mock_9 are gone (nothing of the student's "
          "left in them)", str(left))


def test_data():
    """Every test input has its expected output (the judge silently skips an .in without .out)."""
    print("Test data")
    orphans = [f for f in glob.glob(os.path.join(REPO, "problems", "batch", "Mock_*", "*", "*.in"))
               if not os.path.exists(f[:-3] + ".out")]
    check(not orphans, "every .in has an .out", ", ".join(os.path.relpath(f, REPO) for f in orphans[:5]))
    check(sorted(os.listdir(os.path.join(REPO, "problems", "batch"))) == sorted(
        [s["dir"] for s in judge.load_sets()] + ["problems.json", "sets.json"]),
          "problems/batch holds exactly the set folders of sets.json (Mock_01 ... Mock_15)")


def test_manifest():
    print("Manifest")
    p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_manifest.py"), "--check"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    check(p.returncode == 0, "manifest.json is up to date", p.stdout.decode("utf-8", "replace"))


# ----------------------------------------------------------------------------- reports to the teacher
PKG_NAME = "c1-mock"
C2_SHARED = ("core/report.py", "tools/fake_report_server.py", "tests/report_tests.py", "tools/bot_index.py")


def test_reports():
    """The C2 report system (tests/report_tests.py, the same file in all four packages) on this package."""
    import report_tests
    if not all(os.path.isdir(os.path.join(os.path.dirname(REPO), c2)) for c2 in ("C2_PRACTICE", "C2_MOCK")):
        print("  ..    C2_PRACTICE / C2_MOCK are not next to this repo: shared files not compared (e.g. on CI)")
    for c2 in ("C2_PRACTICE", "C2_MOCK"):
        for rel in C2_SHARED:
            b = os.path.join(os.path.dirname(REPO), c2, rel)
            if os.path.exists(b):
                with open(os.path.join(REPO, rel), "rb") as fa, open(b, "rb") as fb:
                    check(fa.read() == fb.read(), f"{rel} is the same file as {c2}'s")
    tmp = tempfile.mkdtemp(prefix="judge_report_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", tmp, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        report_tests.run(check, os.path.join(tmp, "Mock_Test"), f"{TOPIC3}/{SP_SLOT}", SP_CODE, judge.set_of(SP_SET)["problems"][SP_SLOT - 1],
                         os.path.join(SAMPLES, "batch", "primes_ok.cpp"), "c1-mock",
                         sibling=os.path.join(os.path.dirname(REPO), "C1_PRACTICE"))
        root = os.path.join(tmp, "Mock_Test")
        code_file = os.path.join(root, *(f"{TOPIC3}/{SP_SLOT}").split("/"), SP_CODE)
        before = open(code_file, "rb").read()
        for other in ("practice", "mock", "c1-practice", "c1-mock"):
            if other == PKG_NAME:
                continue
            zpath = os.path.join(tmp, f"other_{other}.zip")
            with zipfile.ZipFile(zpath, "w") as z:
                z.writestr("backup.json", json.dumps({"pkg": other, "version": "1", "files": {}}))
                z.writestr((f"{TOPIC3}/{SP_SLOT}") + "/" + SP_CODE, "// code of another package\n")
            env = dict(os.environ, JUDGE_NO_UPDATE="1", JUDGE_REPORT_URL="http://127.0.0.1:9/")
            p = subprocess.run([sys.executable, os.path.join(root, "Judge", "judge.py"), "--restore", zpath],
                               cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out = p.stdout.decode("utf-8", "replace")
            check(p.returncode == 1 and "other package" in out and open(code_file, "rb").read() == before,
                  f"--restore of a {other} backup is refused, nothing written", out[-300:])
        with open(os.path.join(tmp, "Mock_Test", "Judge", "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        check(set(cfg) == {"about", "endpoint"} and isinstance(cfg["endpoint"], str),
              "Judge/config.json ships (endpoint: the report server, empty = no reports)", str(cfg))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_bot_index():
    """bot_index.json (the teacher's bot imports it after a release): current, never shipped to students, built the
    same way twice, and only what the package already shows."""
    print("Bot index")
    p = subprocess.run([sys.executable, os.path.join(REPO, "tools", "bot_index.py"), "--check"],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    check(p.returncode == 0, "bot_index.json is up to date", p.stdout.decode("utf-8", "replace"))
    import bot_index
    first, second = bot_index.text(), bot_index.text()
    check(first == second, "bot_index.json is deterministic (two builds, the same bytes)")
    d = json.loads(first)
    with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as f:
        ver = f.read().strip()
    keys = {"pid", "label", "title_en", "title_th", "set_key", "set_kind", "slot", "tier", "pdf"}
    check(d["format"] == 1 and d["package"] == "c1-mock" and d["version"] == ver and d["problems"]
          and all(set(x) == keys for x in d["problems"])
          and all(set(s) == {"set_key", "kind", "title", "pids"} for s in d["sets"]),
          "bot_index.json: package c1-mock, version = VERSION, the agreed fields only")
    pids = [x["pid"] for x in d["problems"]]
    check(pids == sorted(pids) and sorted(pids) == sorted(n for s in d["sets"] for n in s["pids"]),
          "bot_index.json: every problem once, sorted, and each in its set")
    check(len(d["sets"]) == 15 and all(x["set_kind"] == "mock" for x in d["problems"]),
          "bot_index.json: 15 sets, every problem of kind mock")
    check(all(x["pdf"] and os.path.isfile(os.path.join(REPO, "student", *x["pdf"].split("/"))) for x in d["problems"]),
          "bot_index.json: every pdf is the problem's PDF under student/")
    with open(os.path.join(REPO, "manifest.json"), encoding="utf-8") as f:
        m = json.load(f)
    shipped = set()
    for view in (m, m.get("full", {}), m.get("full_v3", {}), m.get("full_v4", {})):
        shipped |= set(view.get("files", {})) | set(view.get("managed", {})) | set(view.get("create_only", {}))
        shipped |= {v[1] for v in view.get("managed", {}).values()} | {v[1] for v in view.get("create_only", {}).values()}
    check(shipped and not any("bot_index" in x for x in shipped),
          "bot_index.json is not in manifest.json (students never get it)")
    real = m.get("full_v4") or m.get("full_v3") or m        # what the current updater installs
    check({"report.py", "config.json"} <= set(real["files"]) and {"report.py", "config.json"} <= set(m.get("full", m)["files"]),
          "report.py and config.json are Judge files of the package (and of the bootstrap view for 3.x updaters)")


def test_starter_rule():
    """updater.is_starter decides which old Topic_K / Mock_K files may be deleted by the tidy: only an empty file or
    the untouched template; the student's comments or functions above an untouched main() are code (2026-12-17)."""
    print("Starter files (what the old-folder tidy may delete)")
    tmp = tempfile.mkdtemp(prefix="judge_starter_")
    try:
        main = "int32_t main() {\n    cin.tie(0); ios::sync_with_stdio(0);\n\n    return 0;\n}\n"
        head = "#include <bits/stdc++.h>\nusing namespace std;\n\n"
        cases = {"empty": ("", True), "template": (head + main, True), "template, no includes": (main, True),
                 "helper above main": (head + "bool isPrime(int n) { return n > 1; }\n" + main, False),
                 "comment above main": ("// my notes\n" + head + main, False),
                 "code in main": (head + main.replace("return 0;", "cout << 1;\n    return 0;"), False),
                 "CRLF template": ((head + main).replace("\n", "\r\n"), True),
                 "BOM template": ("\ufeff" + head + main, True),
                 "int main template": (head + main.replace("int32_t", "int"), True),
                 "comment on the include line": (head.replace("<bits/stdc++.h>", "<bits/stdc++.h> // idea: sort") + main, False),
                 "another include": ("#include <vector>\n" + head + main, False)}
        for name, (text, want) in cases.items():
            p = os.path.join(tmp, "x.cpp")
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(text)
            check(updater.is_starter(p) == want, f"is_starter: {name} -> {want}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    if not shutil.which("g++"):
        print("g++ not found: the regression tests need a C++ compiler in PATH.")
        return 1
    # samples and command line run in a built package: problem 3-1's big tests are rebuilt there by gen.py,
    # never inside the repo
    global judge, JUDGE
    repo_judge = judge
    pkg = tempfile.mkdtemp(prefix="judge_pkg_")
    try:
        subprocess.run([sys.executable, os.path.join(REPO, "tools", "build_dist.py"), "--out", pkg, "--no-zip"],
                       check=True, stdout=subprocess.DEVNULL)
        JUDGE = os.path.join(pkg, "Mock_Test", "Judge", "judge.py")
        spec = importlib.util.spec_from_file_location("judge", JUDGE)
        judge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(judge)
        test_samples()
        test_exited_peak()
        test_missed_last_reading()
        test_cli()
    finally:
        judge, JUDGE = repo_judge, os.path.join(CORE, "judge.py")
        shutil.rmtree(pkg, ignore_errors=True)
    test_student_package()
    test_updater()
    test_versions()
    test_fast_update()
    test_future_update()
    test_interrupted_moves()
    test_forget_moves_unreadable()
    test_old_layout_update()
    test_update_resilience()
    test_data()
    test_manifest()
    test_starter_rule()
    test_bot_index()
    test_reports()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED: " + ", ".join(FAILED))
        return 1
    print("All regression tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
