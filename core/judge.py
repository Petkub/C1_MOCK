#!/usr/bin/env python3
"""
POSN Camp 1 Practice Judge
==========================

Layout of the package: one folder per problem, holding its code file and its statement PDF
  Mock_04/5/M04-5.cpp      set 4, problem 5

Usage (the judge is in Judge/ next to the set folders)
  python3 ../../Judge/judge.py                 inside a problem folder (Mock_04/5): judge that problem
  python3 ../Judge/judge.py                    inside a set folder: judge the whole set
  python3 ../Judge/judge.py 5                  inside a set folder: judge problem 5
  python3 <path>/Judge/judge.py FILE.cpp       anywhere: the problem comes from the file's name (M04-5.cpp) or from
                                               its folder (Mock_04/5/)

Usage (anywhere)
  python3 judge.py SOLUTION.cpp K-P            judge one solution for set K, problem P   (e.g. 3-5)
  python3 judge.py --set K FOLDER              judge a whole mock exam set (FOLDER laid out like a set folder)
  python3 judge.py --set K                     show the problems of mock exam set K
  python3 judge.py --list                      list all sets and problems

Options
  --tl SECONDS     time limit per test (default 1.0)
  --ml MB          memory limit per test (default: the problem's, usually 64 MB)
  --diff N         show up to N differing lines for the first failed test (default 3, 0 = off)
  --stop           stop at the first failed test
  --ascii          plain ASCII drawing (for old consoles)
  --no-color       disable colors
  --update         check for a new judge version now (otherwise checked at most once every 10 minutes)
  --repair         like --update, and re-check every installed file (slow: reads them all)
  --no-update      do not check for a new version this time

Reports to your teacher (Judge/report.py; asked once per computer, the first time you judge)
  --login [CODE]   log in with the student code from your teacher (<name>-XXXX); --logout to stop
  --report on|off  send your scores to your teacher (--report status: login, server, results waiting)
  --sync on|off    keep a copy of your code with your teacher (to move to another computer)
  --pull           copy the code your teacher keeps into this package (never over code you wrote)
  --backup         save every .cpp you wrote in a zip; --restore ZIP puts them back (no internet needed)

Requirements: Python 3.7+ and g++ in PATH (Linux / macOS / Windows).
Output comparison: line by line, ignoring trailing spaces and trailing empty lines.
Score: share of tests passed (with subtasks: each subtask's points x share of its tests passed).
Progress: every judged solution is recorded in Judge/progress.json (best score per problem).
Compiled programs go to Judge/.build/ (removed after the run), never into a set or problem folder.
"""
import glob
import hashlib
import json
import locale
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True      # no __pycache__ in Judge/ (updater.py is imported from there)
try:
    import updater                  # Judge/updater.py: self-update from the GitHub repo
except Exception:                   # missing or broken: the judge works without it
    updater = None
try:
    import report                   # Judge/report.py: results to the teacher, copies of the code
except Exception:                   # missing or broken: the judge works without it
    report = None
WIDTH = 64
PY = "python" if os.name == "nt" else "python3"
OUTPUT_LIMIT = 64 * 1024 * 1024     # bytes of stdout kept per test; more than this = Wrong Answer
COMPILE_TIMEOUT = 60                # seconds
STACK_BYTES = 256 * 1024 * 1024     # stack size for the judged program (like most online judges)
MEMORY_LIMIT_MB = 64                # default memory limit per test (the statements); problems.json "ml" overrides
STDERR_KEEP = 8 * 1024              # bytes of the judged program's stderr kept (shown after a crash)
WARNINGS_SHOWN = 6                  # g++ warning lines printed after a successful compile

# ----------------------------------------------------------------------------- styling
class Style:
    def __init__(self, color=True, ascii_only=False, tty=True):
        self.color = color
        self.ascii = ascii_only
        self.tty = tty

    def c(self, code, s):
        return f"\033[{code}m{s}\033[0m" if self.color else s

    def bold(self, s): return self.c("1", s)
    def dim(self, s): return self.c("2", s)
    def green(self, s): return self.c("32", s)
    def red(self, s): return self.c("31", s)
    def yellow(self, s): return self.c("33", s)
    def magenta(self, s): return self.c("35", s)
    def cyan(self, s): return self.c("36", s)
    def blue(self, s): return self.c("34", s)

    # box drawing
    @property
    def chars(self):
        if self.ascii:
            return dict(tl="+", tr="+", bl="+", br="+", h="-", v="|", ok="+", bad="x", full="#", empty=".",
                        star="*", nostar=".", dot="*", arrow=">")
        return dict(tl="╭", tr="╮", bl="╰", br="╯", h="─", v="│", ok="✔", bad="✘", full="█", empty="░",
                    star="★", nostar="☆", dot="•", arrow="›")


def char_width(c):
    """Terminal columns of one character: Thai vowel/tone marks take 0, CJK takes 2."""
    if ord(c) < 0x300:
        return 1
    if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def visible_len(s):
    out, i = 0, 0
    while i < len(s):
        if s[i] == "\033":
            while i < len(s) and s[i] != "m":
                i += 1
        else:
            out += char_width(s[i])
        i += 1
    return out


def box(st, lines, color_fn=None):
    ch = st.chars
    paint = color_fn or (lambda x: x)
    print(paint(ch["tl"] + ch["h"] * (WIDTH - 2) + ch["tr"]))
    for ln in lines:
        pad = WIDTH - 4 - visible_len(to_ascii(ln) if st.ascii else ln)
        print(paint(ch["v"]) + " " + ln + " " * max(pad, 0) + " " + paint(ch["v"]))
    print(paint(ch["bl"] + ch["h"] * (WIDTH - 2) + ch["br"]))


def rule(st, title=""):
    ch = st.chars
    if title:
        t = f" {title} "
        print(st.dim(ch["h"] * 2) + st.bold(t) + st.dim(ch["h"] * max(WIDTH - 2 - len(t), 2)))
    else:
        print(st.dim(ch["h"] * WIDTH))


def bar(st, frac, width=24):
    ch = st.chars
    n = round(frac * width)
    col = st.green if frac >= 0.999 else (st.yellow if frac >= 0.4 else st.red)
    return col(ch["full"] * n) + st.dim(ch["empty"] * (width - n))


def stars(st, tier):
    ch = st.chars
    if not tier:                        # a Mixed set shows no level
        return "   "
    return st.yellow(ch["star"] * tier) + st.dim(ch["nostar"] * (3 - tier))


def installed_version():
    """Version of the installed package (Judge/manifest.json), '' in the source repo."""
    try:
        with open(os.path.join(ROOT, "manifest.json"), encoding="utf-8") as f:
            return str(json.load(f).get("version", ""))
    except (OSError, ValueError):
        return ""


def title(st, text):
    """First line of the header box: the title and, in an installed package, 'Judge vX.Y'."""
    ver = installed_version()
    return st.bold(st.cyan(text)) + (st.dim(f"  Judge v{ver}") if ver else "")


VERDICT = {
    "AC": ("Accepted", "green"),
    "WA": ("Wrong Answer", "red"),
    "TLE": ("Time Limit Exceeded", "yellow"),
    "RE": ("Runtime Error", "magenta"),
    "MLE": ("Memory Limit Exceeded", "blue"),
}

ASCII_MAP = {"·": "-", "…": "...", "→": "->", "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"}


def to_ascii(s):
    if s.isascii():
        return s
    res = []
    for c in s:
        if ord(c) < 128:
            res.append(c)
        elif c in ASCII_MAP:
            res.append(ASCII_MAP[c])
        else:
            base = unicodedata.normalize("NFKD", c).encode("ascii", "ignore").decode("ascii")
            res.append(base or "?")
    return "".join(res)


class AsciiOut:
    """Transliterate output to plain ASCII for consoles without Unicode support."""

    def __init__(self, out):
        self.out = out

    def write(self, s):
        self.out.write(to_ascii(s))

    def flush(self):
        self.out.flush()


# ----------------------------------------------------------------------------- data
# test data folders <set>/P, first found wins: Judge/problems/batch (student package), ../problems/batch
# (judge.py run from core/ in the repo), Judge/tests (older student packages)
DATA_DIRS = (os.path.join(ROOT, "problems", "batch"),
             os.path.normpath(os.path.join(ROOT, os.pardir, "problems", "batch")),
             os.path.join(ROOT, "tests"))


def data_file(name):
    """problems.json / sets.json: next to the test data, else next to judge.py (older packages)."""
    p = os.path.join(data_root(), name)
    return p if os.path.exists(p) else os.path.join(ROOT, name)


def load_meta():
    p = data_file("problems.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return {int(k): v for k, v in json.load(f).items()}
    return {}


def set_of(k, sets=None):
    """The set numbered k in sets.json ("set": k), else None. Older packages list sets 1..K in order."""
    sets = load_sets() if sets is None else sets
    for s in sets:
        if s.get("set") == k:
            return s
    return None


def is_mixed(s):
    """C2_PRACTICE has "Mixed sets"; C1_MOCK has none (kept so the code stays in step with C1_PRACTICE / C2)."""
    return False


def set_folder(s):
    """The package folder of a set: Mock_04 (sets.json "dir"; tools/layout.py folder)."""
    return str(s.get("dir", f"Mock_{s['set']:02d}"))


def set_label(s):
    """"Set 4"."""
    return f"Set {s['set']}"


def load_sets():
    p = data_file("sets.json")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return []


# One folder per problem (v3.0): <set folder>/<slot>/M<set>-<slot>.cpp, e.g. Mock_04/5/M04-5.cpp. The slot is the
# problem's number in the set (one digit). tools/layout.py in the repo builds the package with the same names (the
# regression test compares them).
CODE_NAME = re.compile(r"^[Mm]([0-9]{1,2})-([0-9])\.cpp$")


def set_prefix(s):
    """The first part of a code file's name: "M04" for set 4."""
    return f"M{s['set']:02d}"


def slot_name(s, i):
    """The folder of problem i inside its set folder: "5"."""
    return str(i)


def code_name(s, i):
    """The code file of problem i: M04-5.cpp."""
    return f"{set_prefix(s)}-{slot_name(s, i)}.cpp"


def code_path(folder, s, i):
    """Where problem i's code file is inside the set folder `folder`."""
    return os.path.join(folder, slot_name(s, i), code_name(s, i))


def problem_of_name(name):
    """(set, i) for a code file name such as M04-5.cpp (m4-5.cpp too), else None."""
    m = CODE_NAME.match(name)
    if not m:
        return None
    s, i = set_of(int(m.group(1))), int(m.group(2))
    return (s, i) if s is not None and 1 <= i <= len(s["problems"]) else None


def problem_of_folder(folder):
    """(set, i) when folder is a problem folder (Mock_04/5), else None."""
    d = os.path.abspath(folder).rstrip("/\\")
    base = os.path.basename(d)
    if not base.isdecimal():
        return None
    k = topic_set_of(os.path.dirname(d))
    s = set_of(k) if k is not None else None
    if s is None or not 1 <= int(base) <= len(s["problems"]):
        return None
    return s, int(base)


def student_layout():
    """True when the test data is in <set>/P folders (student package or repo), not the source tree's work/."""
    return any(os.path.isdir(d) for d in DATA_DIRS)


def data_root():
    """Test data root: the first of DATA_DIRS that exists, else work/ in the full source tree."""
    for d in DATA_DIRS:
        if os.path.isdir(d):
            return d
    return os.path.join(ROOT, "work")


def tests_dir(pdir):
    """Folder holding the .in/.out files of a problem folder (PROBLEM/tests/ or the folder itself)."""
    t = os.path.join(pdir, "tests")
    return t if os.path.isdir(t) else pdir


def has_tests(d):
    return os.path.isdir(d) and bool(glob.glob(os.path.join(glob.escape(tests_dir(d)), "*.in")))


def find_problem(arg, meta):
    parts = arg.split("-")
    m = re.match(r"^[Mm]([0-9]{1,2})$", parts[0]) if len(parts) == 2 else None
    if m and parts[1].isdecimal():      # M03-5 (the code file's name) = 3-5
        return find_problem(f"{int(m.group(1))}-{parts[1]}", meta)
    if len(parts) == 2 and all(x.isdecimal() for x in parts):
        k, p = int(parts[0]), int(parts[1])
        sets = load_sets()
        s = set_of(k, sets)
        if s is not None and 1 <= p <= len(s["problems"]):
            return find_problem(str(s["problems"][p - 1]), meta)
        return None, None
    if arg.isdecimal():                 # a bank id: never a folder of the current directory
        n = int(arg)
        if n in meta and meta[n].get("dir"):
            d = os.path.join(data_root(), meta[n]["dir"])
            if os.path.isdir(d):
                return os.path.abspath(d), n
    for d in (arg, os.path.join(ROOT, arg), os.path.join(data_root(), arg)):
        if not arg.isdecimal() and has_tests(d):
            d = os.path.abspath(d)
            if os.path.basename(d.rstrip("/\\")) == "tests" and has_tests(os.path.dirname(d)):
                d = os.path.dirname(d)          # PROBLEM/tests given instead of PROBLEM
            real = os.path.normcase(os.path.realpath(d))
            for n, m in meta.items():          # a folder listed in problems.json
                md = m.get("dir")
                if md and os.path.normcase(os.path.realpath(os.path.join(data_root(), md))) == real:
                    return d, n
            if student_layout():
                return d, None
            base = os.path.basename(d.rstrip("/\\"))
            num = int(base.split("_")[0]) if base.split("_")[0].isdecimal() else None
            return d, num
    key = arg.split("_")[0]
    if key.isdecimal():
        n = int(key)
        if n in meta and meta[n].get("dir"):
            d = os.path.join(data_root(), meta[n]["dir"])
            if os.path.isdir(d):
                return d, n
        cands = glob.glob(os.path.join(glob.escape(data_root()), f"{n:02d}_*"))
        if len(cands) == 1:
            return cands[0], n
    return None, None


# ----------------------------------------------------------------------------- compact test data
# The all-in-one package ships small tests as files; big inputs are rebuilt on this computer by the problem's
# gen.py the first time the problem is judged, and checked against the sha256 in manifest.json. Expected outputs
# that are too big to ship are compared by the sha256 of the normalized output.
def load_manifest(pdir):
    p = os.path.join(tests_dir(pdir), "manifest.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def generated_ok(path, want):
    """True if the input gen.py wrote matches its sha256. gen.py writes in text mode, so on Windows the lines end
    in CRLF while the sha256 is of the LF file: change them back to LF, then check again."""
    if sha256_file(path) == want:
        return True
    with open(path, "rb") as f:
        data = f.read()
    if b"\r\n" not in data:
        return False
    with open(path, "wb") as f:
        f.write(data.replace(b"\r\n", b"\n"))
    return sha256_file(path) == want


def output_hash(b):
    return hashlib.sha256("\n".join(normalize(b)).encode("utf-8")).hexdigest()


def ensure_tests(pdir, st):
    """Build missing big inputs with gen.py (first run only). Returns False if the test data is not usable.
    A big input left over from an older version of the problem (sha256 differs) is rebuilt too."""
    man = load_manifest(pdir)
    if not man:
        return True
    td = tests_dir(pdir)
    missing = [t for t in man["tests"] if not os.path.isfile(os.path.join(td, t["name"] + ".in"))
               or (not t["in_file"] and sha256_file(os.path.join(td, t["name"] + ".in")) != t["in"])]
    if not missing:
        return True
    print("  " + st.dim(f"Preparing {len(missing)} big test files (first run of this problem only, a few seconds) ..."),
          flush=True)
    tmp = tempfile.mkdtemp(prefix="judge_gen_")
    try:
        shutil.copy(os.path.join(td, "gen.py"), tmp)
        r = subprocess.run([sys.executable, "-I", "gen.py"], cwd=tmp, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE)
        bad = []
        for t in missing:
            src = os.path.join(tmp, "tests", t["name"] + ".in")
            if r.returncode == 0 and os.path.isfile(src) and generated_ok(src, t["in"]):
                shutil.move(src, os.path.join(td, t["name"] + ".in"))
            else:
                bad.append(t["name"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if bad:
        print("  " + st.red(f"Could not rebuild test(s) {', '.join(bad)} on this computer."))
        print("  " + st.dim("Please tell your teacher (Python version: " + sys.version.split()[0] + ")."))
        return False
    return True


def expected_matches(fin, got, man_out):
    """True if the program output got equals the expected output of test fin. A test whose output is checked by
    sha256 only ignores a .out file left over from an older version of the problem."""
    fout = fin[:-3] + ".out"
    if os.path.isfile(fout) and os.path.basename(fin)[:-3] not in HASH_ONLY[0]:
        with open(fout, "rb") as f:
            return normalize(got) == normalize(f.read())
    return man_out is not None and output_hash(got) == man_out


def where_in_sets(num):
    for s in load_sets():
        if num in s["problems"]:
            return f"{set_label(s)} · #{s['problems'].index(num) + 1}"
    return f"{num:02d}" if num is not None else "?"


def normalize(b):
    text = b.decode("utf-8", "replace")
    # ignore trailing ASCII whitespace " \t\r\f\v" (also the \r of CRLF), not e.g. a no-break space;
    # for usual ASCII text plain rstrip() does the same, and is much faster
    if text.isascii() and not any(c in text for c in "\x1c\x1d\x1e\x1f"):
        lines = [ln.rstrip() for ln in text.split("\n")]
    else:
        lines = [ln.rstrip(" \t\r\f\v") for ln in text.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def test_key(path):
    name = os.path.basename(path)[:-3]
    return (0, int(name), name) if name.isdecimal() else (1, 0, name)


SAMPLE_COUNT = [6]  # number of statement samples of the problem being judged (tests 01..k)


SUBTASKS = [None]  # [{"points": 40, "tests": ["01", ...]}, ...] or None (score = share of tests passed)
TEST_NAMES = [[]]  # names of all tests of the problem being judged (also those --stop did not run)
HASH_ONLY = [set()]  # names of its tests whose expected output is checked by sha256 only (out_file false)


MEM_LIMIT = [MEMORY_LIMIT_MB]   # MB, of the problem being judged
ML_OPTION = [None]              # --ml MB overrides the problem's limit


def set_sample_count(meta, num):
    m = meta.get(num, {}) if num is not None else {}
    SAMPLE_COUNT[0] = int(m.get("samples", 6))
    SUBTASKS[0] = m.get("subtasks")
    ml = m.get("ml", MEMORY_LIMIT_MB)
    MEM_LIMIT[0] = ML_OPTION[0] or (ml if isinstance(ml, int) and ml > 0 else MEMORY_LIMIT_MB)


def subtasks_usable():
    """Use the subtasks only if they split exactly the tests on disk (no test missing, extra or in two subtasks);
    otherwise (e.g. a test was added to the folder later) score by the share of tests passed."""
    subs = SUBTASKS[0]
    # a hand-edited problems.json may have e.g. "points": "40" or "tests": [1, 2]: fall back, do not crash
    if not isinstance(subs, list) or not subs or not all(
            isinstance(s, dict) and type(s.get("points")) is int and s["points"] >= 0
            and isinstance(s.get("tests"), list) and s["tests"] and all(isinstance(x, str) for x in s["tests"])
            for s in subs):
        return False
    listed = [x for s in subs for x in s["tests"]]
    return sum(s["points"] for s in subs) == 100 and sorted(listed) == sorted(TEST_NAMES[0])


def compute_score(results, total):
    """Score out of 100, rounded down. Problems with subtasks: each subtask gives points x (share of its tests
    passed); tests that were not run (--stop) count as failed. Returns (score, [(points, got, passed, tests)])."""
    if not total:
        return 0, None
    ok = set(r[0] for r in results if r[1] == "AC")
    if not subtasks_usable():
        return 100 * len(ok) // total, None
    parts, num, den = [], 0, 1
    for sub in SUBTASKS[0]:
        t = sub["tests"]
        p = sum(1 for x in t if x in ok)
        parts.append((sub["points"], (sub["points"] * p, len(t)), p, len(t)))
        num, den = num * len(t) + sub["points"] * p * den, den * len(t)     # exact fractions, no float rounding
    return num // den, parts


def fmt_points(frac):
    """Points of one subtask: whole number, or one decimal (6.7 for 60 x 1/9)."""
    a, b = frac
    if a % b == 0:
        return str(a // b)
    tenths = (20 * a + b) // (2 * b)          # rounded to 0.1
    return f"{tenths // 10}.{tenths % 10}"


def is_sample(name):
    return name.isdecimal() and int(name) <= SAMPLE_COUNT[0]


# ----------------------------------------------------------------------------- progress
PROGRESS_FILE = os.path.join(ROOT, "progress.json")


def load_progress():
    try:
        with open(PROGRESS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("problems"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "problems": {}}


def save_progress(data):
    tmp = PROGRESS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, PROGRESS_FILE)


def record_progress(st, num, score, src):
    """Remember the result of one judged solution (like C2_Mock). Returns (runs of this problem on this computer or
    None when not recorded, True when this was its first 100). Never breaks judging if something goes wrong."""
    if num is None or not student_layout() or is_template(src):
        return None, False
    try:
        data = load_progress()
        e = data["problems"].setdefault(str(num), {"best": 0, "attempts": 0})
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        first_full = score == 100 and not e.get("solved_at")
        e["attempts"] = e.get("attempts", 0) + 1
        e["last"], e["last_score"] = now, score
        if score > e.get("best", 0):
            e["best"], e["best_at"] = score, now
        if first_full:
            e["solved_at"] = now
        e["history"] = (e.get("history", []) + [[now, score]])[-30:]
        save_progress(data)
        if first_full:
            print("  " + st.green(st.bold("First 100 on this problem!")) + st.dim("  recorded in your progress"))
        return e["attempts"], first_full
    except Exception as ex:          # e.g. read-only folder
        print("  " + st.dim(f"(progress not saved: {ex})"))
        return None, True


# ----------------------------------------------------------------------------- reports (Judge/report.py)
REPORT = [None]                 # the report.Package of this judge, made on first use


def report_ready():
    """Reports work in an installed package only (Judge/manifest.json, like the updater), never in the repo."""
    return report is not None and os.path.isfile(os.path.join(ROOT, "manifest.json"))


def report_package():
    """report.Package for this package: every problem's code path, title and set (for the teacher's bot)."""
    if REPORT[0] is None:
        meta = load_meta()
        problems = {}
        for s in load_sets():
            kind = "mixed" if is_mixed(s) else "mock"
            for i, n in enumerate(s["problems"], 1):
                problems[n] = {"problem": f"{set_prefix(s)}-{slot_name(s, i)}",
                               "slot_path": f"{set_folder(s)}/{slot_name(s, i)}/{code_name(s, i)}",
                               "title": meta.get(n, {}).get("en", ""), "set": set_prefix(s), "set_kind": kind,
                               "set_pids": list(s["problems"])}
        REPORT[0] = report.Package("c1-mock", installed_version(), ROOT, problems, is_template, f"{PY} {prog_name()}",
                                   "C1_Mock")
    return REPORT[0]


def report_login(st):
    """First judged run on this computer: ask for the student code (only in a terminal that can type)."""
    if not report_ready():
        return
    try:
        report.ensure_login(report_package(), st)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        pass


def report_record(num, score, results, src, attempt):
    """Queue the event of one judged solution (nothing when not logged in or reports are off)."""
    if num is None or not report_ready():
        return
    try:
        report.record(report_package(), num, score, [r[1] for r in results], attempt, src)
    except Exception:
        pass


def report_flush(st):
    """Send the queued events (at most a few seconds, after the result is shown). True if a line was printed."""
    if not report_ready():
        return False
    try:
        return report.flush(report_package(), st)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        return False


REPORT_COMMANDS = {"--login": "login", "--logout": "logout", "--report": "report", "--sync": "sync",
                   "--pull": "pull", "--backup": "backup", "--restore": "restore"}


def cmd_report(st, name, value):
    """--login, --logout, --report, --sync, --pull, --backup, --restore."""
    if report is None:
        print(st.red("report.py is missing next to judge.py; run --update or download the package again."))
        return 1
    if not report_ready():
        print(st.red("These commands work in the student package (Judge/ next to the set folders)."))
        return 1
    try:
        return report.command(report_package(), st, name, value)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as ex:             # e.g. a damaged zip or a full disk: one line, no traceback
        print(st.red(f"--{name} failed: {ex}"))
        return 1


# ----------------------------------------------------------------------------- core
def compile_source(src, outdir):
    """Compile src into outdir. Returns (exe or None, seconds, error lines, warning lines)."""
    exe = os.path.join(outdir, "prog" + (".exe" if os.name == "nt" else ""))
    src_abs = os.path.abspath(src)
    # -Wall: an uninitialized variable or an out-of-bounds index can work on the student's own compile and fail
    # here (-O2); the warning is shown after "Compiled". -Wno-sign-compare, -Wno-char-subscripts: i < v.size() and
    # count[c] are everywhere in contest code and harmless
    cmd = ["g++", "-O2", "-std=c++17", "-Wall", "-Wno-sign-compare", "-Wno-char-subscripts", "-o", exe, src_abs]
    if os.name == "nt":
        # Windows default stack is only 1 MB. -static: the program does not need libstdc++-6.dll at run time,
        # so another (incompatible) copy of that DLL earlier in PATH cannot make every test crash
        cmd[1:1] = [f"-Wl,--stack,{STACK_BYTES}", "-static"]
    inc = os.path.join(ROOT, "include")
    if os.path.isdir(inc):
        # fallback <bits/stdc++.h> for macOS (g++ = Apple clang); searched after the system headers,
        # so GNU g++ keeps using its own
        cmd[1:1] = ["-idirafter", inc]
    # English messages, plain ASCII quotes; g++'s own temp files (cc*.s) go to outdir, so they are removed
    # with it even when the compiler is killed (timeout, Ctrl-C)
    env = dict(os.environ, LC_ALL="C", LANG="C", TMPDIR=outdir)
    t0 = time.perf_counter()
    while True:
        try:
            # own process group, so that a timeout or Ctrl-C also stops cc1plus (g++ only starts it)
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                                 start_new_session=(os.name != "nt"))
        except FileNotFoundError:
            return None, 0, ["g++ not found. Please install a C++ compiler and add it to PATH."], []
        try:
            out, _ = p.communicate(timeout=COMPILE_TIMEOUT)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            p.communicate()
            return None, COMPILE_TIMEOUT, [f"The compiler did not finish within {COMPILE_TIMEOUT} s."], []
        except BaseException:                    # Ctrl-C
            kill_tree(p)
            p.wait()
            raise
        # a MinGW without static libraries ("cannot find -lstdc++"): link the usual way instead
        if p.returncode != 0 and "-static" in cmd and b"cannot find -l" in out:
            cmd.remove("-static")
            continue
        break
    dt = time.perf_counter() - t0
    text = compiler_text(out, src_abs)
    if p.returncode != 0 or not os.path.exists(exe):
        msg = text.strip().splitlines()
        if "bits/stdc++.h" in text and "not found" in text:
            msg = ["Hint: your g++ is clang (macOS), which has no <bits/stdc++.h>, and the judge's",
                   "fallback (folder include/ next to judge.py) is missing. Include the headers you need",
                   "(<iostream>, <vector>, ...) or install GNU g++.", ""] + msg
        return None, dt, msg or [f"g++ exited with code {p.returncode}"], []
    return exe, dt, [], [ln for ln in text.splitlines() if ": warning:" in ln]


BUILD_DIR = os.path.join(ROOT, ".build")    # Judge/.build/: compiled programs of the run in progress
BUILD_KEEP = 24 * 3600                      # seconds; an older sub-folder was left by a run that was killed


def make_build_dir():
    """A fresh folder for this run's compiled program: Judge/.build/<new>, or one in the system temp folder when
    Judge/ cannot be written. Nothing is ever compiled into a set or problem folder."""
    try:
        os.makedirs(BUILD_DIR, exist_ok=True)
        for name in os.listdir(BUILD_DIR):          # left-overs of a run that was killed
            d = os.path.join(BUILD_DIR, name)
            if time.time() - os.path.getmtime(d) > BUILD_KEEP:
                shutil.rmtree(d, ignore_errors=True)
        return tempfile.mkdtemp(prefix="run_", dir=BUILD_DIR)
    except OSError:
        return tempfile.mkdtemp(prefix="judge_")


def compiler_text(out, src_abs):
    """g++ output as text, without the folder of the source file."""
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:          # e.g. Windows g++ printing a Thai path in the ANSI code page
        text = out.decode(locale.getpreferredencoding(False), "replace")
    d = os.path.dirname(src_abs)
    text = text.replace(d + os.sep, "")
    if os.name == "nt":
        text = text.replace(d.replace("\\", "/") + "/", "")
    return text


def print_warnings(st, warns, quiet=False):
    """The g++ -Wall warnings of a program that compiled."""
    if not warns:
        return
    n = len(warns)
    head = f"{n} g++ warning{'s' if n != 1 else ''}"
    if quiet:
        print("  " + st.dim(head))
        return
    print("  " + st.yellow(head) + st.dim("  (read them: such code can pass here and fail on the real grader)"))
    for ln in warns[:WARNINGS_SHOWN]:
        print("    " + st.dim(clip(ln.replace(" warning: ", " "), 100)))
    if n > WARNINGS_SHOWN:
        print("    " + st.dim(f"... {n - WARNINGS_SHOWN} more"))


def print_compile_error(st, msg):
    print(st.red(st.bold("Compilation Error")))
    rule(st)
    for ln in msg[:25]:
        print("  " + st.dim(clip(ln, 200)))
    if len(msg) > 25:
        more = [ln for ln in msg[25:] if ": error:" in ln]
        print(st.dim(f"  ... ({len(msg) - 25} more lines" + ("; the other errors:)" if more else ")")))
        for ln in more[:5]:
            print("  " + st.dim(clip(ln, 200)))


def kill_tree(p):
    """Kill a process and everything it started (g++ -> cc1plus, as, ld)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGKILL)
    except OSError:
        pass
    try:
        p.kill()
    except OSError:
        pass


def raise_stack_limit():
    """Raise this process's stack limit once; the judged programs inherit it (Linux / macOS)."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
        want = STACK_BYTES if hard == resource.RLIM_INFINITY else min(STACK_BYTES, hard)
        if soft != resource.RLIM_INFINITY and soft < want:
            resource.setrlimit(resource.RLIMIT_STACK, (want, hard))
    except Exception:
        pass


LAUNCH_FAILED = -1000          # returncode used when the judged program could not be started at all
LAUNCH_ERROR = [""]
UNSTARTABLE = set()           # programs that could not be started even after waiting: do not wait again
LAUNCH_WAITS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.5)    # seconds between launch attempts


def start_program(exe):
    """Popen the judged program. A just-built program can be briefly locked ('Text file busy' on Linux,
    an antivirus scan of a new .exe on Windows): wait a little and try again instead of failing."""
    for wait in (LAUNCH_WAITS if exe not in UNSTARTABLE else ()) + (None,):
        try:
            return subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            LAUNCH_ERROR[0] = e.strerror or str(e)
            if wait is None or not os.path.exists(exe):
                UNSTARTABLE.add(exe)
                return None
            time.sleep(wait)


def exit_code(status):
    """returncode of a waited-for POSIX child: -signal when killed by a signal."""
    return -os.WTERMSIG(status) if os.WIFSIGNALED(status) else os.WEXITSTATUS(status)


def wait_program(p, timeout):
    """Wait for the judged program like p.wait(timeout) and return its peak memory in bytes (None if unknown).
    Windows: GetProcessMemoryInfo on the handle after the exit (exact). Linux / macOS: the program's own
    high-water mark is read every millisecond while it runs (/proc VmHWM, proc_pid_rusage); ru_maxrss from
    wait4 (exited_peak) is added at the end, because the program can grow after the last reading (or exit before
    the first one); it is used only when clearly bigger than the judge, whose image it also counts."""
    if os.name == "nt":
        p.wait(timeout=timeout)
        return windows_peak_memory(p)
    read = linux_peak_memory if sys.platform.startswith("linux") else (
        mac_peak_memory if sys.platform == "darwin" else lambda pid: None)
    deadline = None if timeout is None else time.perf_counter() + timeout
    delay = 0.0002
    peak = None
    while True:
        m = read(p.pid)
        if m is not None and (peak is None or m > peak):
            peak = m
        pid, status, ru = os.wait4(p.pid, os.WNOHANG)
        if pid == p.pid:
            p.returncode = exit_code(status)
            last = exited_peak(ru.ru_maxrss)
            if last is not None and (peak is None or last > peak):
                peak = last
            return peak
        if deadline is not None and time.perf_counter() >= deadline:
            raise subprocess.TimeoutExpired(p.args, timeout)
        time.sleep(delay)
        delay = min(delay * 2, 0.001)


def exited_peak(maxrss):
    """Peak memory (bytes) of a program from wait4's ru_maxrss, or None.
    ru_maxrss is at least the judge's own peak (the child starts as a copy of the judge, or shares its memory
    until the exec), so it is the program's own peak only when it is clearly bigger than that (the kernel's
    counters are approximate); otherwise the program was small and only the readings know its peak."""
    try:
        import resource              # POSIX only; wait_program does not come here on Windows
        own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except Exception:
        return None
    if maxrss <= own + own // 4:
        return None
    return maxrss * (1 if sys.platform == "darwin" else 1024)      # macOS: bytes, Linux: KB


def linux_peak_memory(pid):
    """VmHWM (peak resident size) of a running process, bytes."""
    try:
        with open(f"/proc/{pid}/status", "rb") as f:
            for line in f:
                if line.startswith(b"VmHWM:"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


MAC_RUSAGE = [None]     # (libproc, buffer) once loaded; False when proc_pid_rusage is not usable


def mac_peak_memory(pid):
    """Peak footprint of a running process (proc_pid_rusage, RUSAGE_INFO_V4), bytes: ri_lifetime_max_phys_footprint,
    or ri_phys_footprint if that is bigger (the lifetime maximum can lag behind)."""
    if MAC_RUSAGE[0] is False:
        return None
    try:
        import ctypes
        if MAC_RUSAGE[0] is None:
            lib = ctypes.CDLL("/usr/lib/libproc.dylib")
            lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
            MAC_RUSAGE[0] = (lib, ctypes.create_string_buffer(16 + 64 * 8))
        lib, buf = MAC_RUSAGE[0]
        if lib.proc_pid_rusage(pid, 4, buf) != 0:
            return None
        fields = struct.unpack_from("<40Q", buf, 16)         # after the 16-byte uuid
        # not compared with ri_resident_size: that also counts shared library pages, so it is often bigger
        peak = max(fields[7], fields[28])
        if 0 < peak < (1 << 44):
            return int(peak)
    except Exception:
        MAC_RUSAGE[0] = False
    return None


def windows_peak_memory(p):
    """PeakWorkingSetSize of a finished program (its handle is still open), or None."""
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (f, ctypes.c_size_t) for f in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                               "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                               "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        if fn(int(p._handle), ctypes.byref(c), c.cb):
            return int(c.PeakWorkingSetSize)
    except Exception:
        pass
    return None


def run_program(exe, data, hard_limit):
    """Run exe with stdin=data. Returns (stdout bytes, returncode or None if killed, seconds, output_overflow,
    peak memory in bytes or None, last bytes of stderr)."""
    p = start_program(exe)
    if p is None:                # e.g. the .exe was removed or blocked by an antivirus program
        return b"", LAUNCH_FAILED, 0.0, False, None, b""
    t0 = time.perf_counter()
    chunks = []
    err = bytearray()
    state = {"size": 0, "overflow": False}

    def feed():
        try:
            p.stdin.write(data)
        except OSError:          # program exited / closed stdin without reading everything
            pass
        try:
            p.stdin.close()
        except OSError:
            pass

    def drain():
        while True:
            try:
                b = p.stdout.read1(1 << 16)    # returns what is available (read() would wait for 64 KB)
            except (OSError, ValueError):
                break
            if not b:
                break
            if state["size"] + len(b) > OUTPUT_LIMIT:
                state["overflow"] = True
                try:
                    p.kill()
                except OSError:
                    pass
                break
            state["size"] += len(b)
            chunks.append(b)

    def drain_err():
        while True:
            try:
                b = p.stderr.read1(1 << 16)
            except (OSError, ValueError):
                break
            if not b:
                break
            err.extend(b)
            if len(err) > 2 * STDERR_KEEP:     # keep only the end (the exception message is there)
                del err[:-STDERR_KEEP]

    tw = threading.Thread(target=feed, daemon=True)
    tr = threading.Thread(target=drain, daemon=True)
    te = threading.Thread(target=drain_err, daemon=True)
    tw.start()
    tr.start()
    te.start()
    killed = False
    peak = None
    try:
        peak = wait_program(p, hard_limit)
    except subprocess.TimeoutExpired:
        killed = True
        p.kill()
        peak = wait_program(p, None)
    finally:
        if p.poll() is None:     # e.g. Ctrl-C
            p.kill()
            p.wait()
    dt = time.perf_counter() - t0
    tr.join(5)
    te.join(5)
    tw.join(5)
    for stream, t in ((p.stdout, tr), (p.stderr, te)):
        if not t.is_alive():    # still alive only if a process started by the program keeps the pipe open
            try:
                stream.close()
            except OSError:
                pass
    return b"".join(chunks), (None if killed else p.returncode), dt, state["overflow"], peak, bytes(err[-STDERR_KEEP:])


def run_tests(exe, pdir, st, tl, show_diff, stop, quiet=False):
    ch = st.chars
    # glob.escape: the judge folder may contain [ ] (e.g. "POSN [2026]"), which glob would read as a pattern
    man = load_manifest(pdir)
    out_hash = {}
    if man:
        out_hash = {t["name"]: t["out"] for t in man["tests"]}
        ins = sorted((os.path.join(tests_dir(pdir), n + ".in") for n in out_hash), key=test_key)
    else:
        ins = sorted((f for f in glob.glob(os.path.join(glob.escape(tests_dir(pdir)), "*.in"))
                      if os.path.exists(f[:-3] + ".out")),
                     key=test_key)
    TEST_NAMES[0] = [os.path.basename(f)[:-3] for f in ins]
    HASH_ONLY[0] = {t["name"] for t in man["tests"] if not t["out_file"]} if man else set()
    hard = tl * 2 + 0.5
    results = []
    first_fail = None
    if not quiet:
        print(st.dim(f"  {'test':<6}{'kind':<9}{'verdict':<24}{'time':>8}"))
    for fin in ins:
        name = os.path.basename(fin)[:-3]
        with open(fin, "rb") as f:
            data = f.read()
        for attempt in range(2):
            got, code, dt, overflow, peak, err = run_program(exe, data, hard)
            if peak is not None and peak > MEM_LIMIT[0] * 1024 * 1024:
                v = "MLE"
            elif code is None and not overflow:
                v = "TLE"
            elif overflow:
                v = "WA"
            elif code != 0:
                v = "RE"
            elif dt > tl:
                v = "TLE"
            else:
                v = "AC" if expected_matches(fin, got, out_hash.get(name)) else "WA"
            # a run that finished but was a little slow is measured once more (system noise,
            # antivirus scanning a fresh .exe, ...); a killed run is not repeated
            if not (v == "TLE" and code is not None):
                break
        if v == "TLE":
            dt = max(dt, tl)
        results.append((name, v, dt, peak))
        if v != "AC" and first_fail is None:
            first_fail = (name, v, fin, got, overflow, code, peak, err)
        if quiet:       # set mode: one character per test, printed as soon as it is known
            print(st.green(ch["ok"]) if v == "AC" else getattr(st, VERDICT[v][1])(v[0]), end="", flush=True)
        else:
            label, col = VERDICT[v]
            mark = ch["ok"] if v == "AC" else ch["bad"]
            kind = "sample" if is_sample(name) else "hidden"
            tstr = f"{dt:.2f} s" if v != "TLE" else f">{tl:.1f} s"
            cell = f"{mark} {label}"
            print("  " + st.bold(name) + (" " * max(6 - len(name), 1)) + st.dim(f"{kind:<9}")
                  + getattr(st, col)(cell) + " " * (24 - len(cell)) + st.dim(f"{tstr:>8}"))
        if v != "AC" and stop:
            break
    return results, first_fail, len(ins)


INPUT_LINES = 6     # input lines shown in the failure box
COL = 26            # width of the "expected" and "your output" columns


def rel_path(p):
    """p relative to the current folder when that is shorter (e.g. ../../Judge/problems/batch/Mock_04/5/01.in)."""
    try:
        r = os.path.relpath(p)
    except ValueError:          # Windows: another drive
        return p
    return r if len(r) < len(p) else p


def show_input(st, fin):
    with open(fin, "rb") as f:
        data = f.read()
    n = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
    if n == 0:
        print("  " + st.dim("input (empty)"))
        return
    print("  " + st.dim(f"input ({n} line{'s' if n != 1 else ''})"))
    lines = data[:20000].decode("utf-8", "replace").split("\n")
    for ln in lines[:min(n, INPUT_LINES)]:
        print("    " + clip("".join(visible_char(c) for c in ln.rstrip("\r")[:200]), WIDTH - 6))
    if n > INPUT_LINES:
        print("    " + st.dim(f"... {n - INPUT_LINES} more line{'s' if n - INPUT_LINES != 1 else ''}"))


def diagnose(exp, out, diffs):
    """One-line summary of a wrong answer."""
    le, lo = len(exp), len(out)
    plural = lambda k, w: f"{k} {w}{'s' if k != 1 else ''}"
    if not out:
        return "your program printed nothing"
    if lo < le and out == exp[:lo]:
        return f"your output stops early ({plural(le - lo, 'line')} missing)"
    if lo > le and out[:le] == exp:
        return f"{plural(lo - le, 'extra line')} at the end"
    if le == lo and all(words(a) == words(b) for a, b in zip(exp, out)):
        return "only the spaces differ (shown as \u00b7)"
    if [w for x in exp for w in words(x)] == [w for x in out for w in words(x)]:
        return "same values, different line breaks"
    if "\n".join(exp).lower() == "\n".join(out).lower():
        return "only upper/lower case differs"
    i = diffs[0]
    return f"line {i + 1} differs" if len(diffs) == 1 else f"{len(diffs)} lines differ, first at line {i + 1}"


def cell(st, s, start, show_spaces):
    """Text of one table cell (raw string s from index start) and its visible width."""
    if s is None:
        t = "(end)"
    elif s == "":
        t = "(empty line)"
    else:
        t = "".join(visible_char(c) for c in s[start:start + 2 * COL])
        if show_spaces:
            t = t.replace(" ", "_" if st.ascii else "\u00b7")
        t = clip("..." + t if start else t, COL)
    if st.ascii:
        t = to_ascii(t)
    return t, visible_len(t)


def show_table(st, exp, out, diffs, show_diff, show_spaces):
    ch = st.chars
    indent = 2 + 4 + 3          # "  " + line number + mark
    print("  " + st.dim(f"{'line':>4}   {'expected':<{COL}}  your output"))
    if not out:
        rows, marked = list(range(min(len(exp), INPUT_LINES))), set()
    else:
        marked = set(diffs[:show_diff])
        rows = sorted({r for d in marked for r in (d - 1, d) if r >= 0})
    prev = None
    for r in rows:
        if prev is not None and r > prev + 1:
            print("  " + st.dim(f"{'...':>4}"))
        prev = r
        e = exp[r] if r < len(exp) else None
        g = out[r] if r < len(out) else None
        start, caret = 0, None
        if r in marked and e is not None and g is not None:
            j = first_diff(e, g)
            if visible_len("".join(visible_char(c) for c in e[:j])) > COL - 8:
                start = max(0, j - 10)
                k = e.rfind(" ", 0, start + 1)          # start at the beginning of a value when close by
                if k != -1 and j - k <= 16:
                    start = k + 1
            head = "".join(visible_char(c) for c in g[start:j])
            if show_spaces:
                head = head.replace(" ", "_")
            caret = visible_len(to_ascii(head) if st.ascii else head) + (3 if start else 0)
            if caret > COL - 1:
                caret = None
        te, we = cell(st, e, start, show_spaces)
        if not out:
            tg, wg = ("(nothing)", 9) if r == 0 else ("", 0)
        else:
            tg, wg = cell(st, g, start, show_spaces)
        num = f"{r + 1:>4}"
        gap = " " * (COL - we + 2) if tg else ""
        if r in marked:
            line = num + " " + st.red(ch["bad"]) + " " + st.green(te) + gap + st.red(tg)
        else:
            line = st.dim(num + "   " + te + gap + tg)
        print("  " + line)
        if caret is not None:
            print(" " * (indent + COL + 2 + caret) + st.red("^"))
    if not out and len(exp) > INPUT_LINES:
        print("  " + st.dim(f"{'':>4}   ... {len(exp) - INPUT_LINES} more expected line" + ("s" if len(exp) - INPUT_LINES != 1 else "")))
    elif len(diffs) > show_diff:
        print("  " + st.dim(f"{'':>4}   ... {len(diffs) - show_diff} more differing line" + ("s" if len(diffs) - show_diff != 1 else "")))


WINDOWS_CRASHES = {0xC0000005: "access violation", 0xC00000FD: "stack overflow",
                   0xC0000094: "division by zero", 0xC0000409: "abort",
                   0xC0000374: "heap corruption (writing outside an array?)",
                   0xC000001D: "illegal instruction",
                   0xC0000135: "a DLL was not found (check the g++ folder in PATH)",
                   0xC0000139: "wrong DLL version (another libstdc++ DLL earlier in PATH)"}


def crash_reason(code):
    """' (exit code ...)' / ' (signal ...)' for a crash, or '' when nothing useful is known."""
    if code is None or code == 0:
        return ""
    if code < 0:                                # POSIX: killed by a signal
        try:
            name = signal.Signals(-code).name
        except ValueError:
            name = ""
        meaning = {"SIGSEGV": "invalid memory access", "SIGFPE": "division by zero",
                   "SIGABRT": "abort", "SIGBUS": "invalid memory access", "SIGKILL": "killed"}.get(name, "")
        return f" (signal {-code}" + (f" {name}: {meaning}" if meaning else f" {name}" if name else "") + ")"
    if os.name == "nt" and code == 3:           # MinGW abort(): uncaught exception, failed assert, .at()
        return " (exit code 3: abort)"
    if code > 255 and code in WINDOWS_CRASHES:
        return f" (exit code 0x{code:08X}: {WINDOWS_CRASHES[code]})"
    if code > 255:
        return f" (exit code 0x{code:08X})"
    return f" (exit code {code})"


def show_failure(st, first_fail, show_diff):
    if not first_fail or show_diff <= 0:
        return
    name, v, fin, got, overflow, code, peak, err = first_fail
    rule(st, f"First failure: test {name} · " + (f"sample {int(name)}" if is_sample(name) else "hidden"))
    label, col = VERDICT[v]
    exp = out = diffs = None
    if v == "WA" and overflow:
        summary = f"printed over {OUTPUT_LIMIT // (1024 * 1024)} MB and was stopped"
    elif v == "WA" and (name in HASH_ONLY[0] or not os.path.isfile(fin[:-3] + ".out")):
        summary = "wrong answer on a big hidden test (its expected output is checked by checksum only)"
    elif v == "WA":
        with open(fin[:-3] + ".out", "rb") as f:
            exp = normalize(f.read())
        out = normalize(got)
        diffs = [i for i in range(max(len(exp), len(out)))
                 if (exp[i] if i < len(exp) else None) != (out[i] if i < len(out) else None)]
        summary = diagnose(exp, out, diffs)
    elif v == "TLE":
        summary = "your program did not finish in time"
    elif v == "MLE":
        summary = f"your program used {peak / (1024 * 1024):.0f} MB, the limit is {MEM_LIMIT[0]} MB"
    elif code == LAUNCH_FAILED:
        summary = f"the judge could not start your program ({LAUNCH_ERROR[0]})"
    else:
        summary = "your program crashed" + crash_reason(code)
    if st.ascii:
        summary = summary.replace("\u00b7", "_")
    print("  " + getattr(st, col)(label) + st.dim(" · " + summary))
    print()
    show_input(st, fin)
    if exp is not None:
        print()
        show_table(st, exp, out, diffs, show_diff, summary.startswith("only the spaces"))
    if v == "RE":
        show_stderr(st, err)
    print()
    print("  " + st.dim("Input  ") + rel_path(fin))


def show_stderr(st, err, keep=5):
    """The last lines the program wrote to stderr: an exception message, a failed assert, a debug print."""
    lines = [ln for ln in err.decode("utf-8", "replace").replace("\r", "").split("\n") if ln.strip()]
    if not lines:
        return
    print()
    more = f" (last {keep} of {len(lines)} lines)" if len(lines) > keep else ""
    print("  " + st.dim("your program's stderr" + more))
    for ln in lines[-keep:]:
        print("    " + st.magenta(clip("".join(visible_char(c) for c in ln[:300]), 100)))


def first_diff(a, b):
    """Index of the first differing character (block compare first: fast also for very long lines)."""
    n, k, step = min(len(a), len(b)), 0, 1 << 14
    while k < n and a[k:k + step] == b[k:k + step]:
        k += step
    while k < n and a[k] == b[k]:
        k += 1
    return min(k, n)


def words(s):
    """Split on spaces and tabs only (a no-break space or CR is a real difference, not spacing)."""
    return [w for w in s.replace("\t", " ").split(" ") if w]


def visible_char(c):
    """Show characters that are invisible or move the cursor as escapes (CR, ESC, no-break space, ...)."""
    o = ord(c)
    if 32 <= o < 127 or c == "\t":
        return c
    if c == "\r":
        return "\\r"
    if o < 32 or 127 <= o <= 159:
        return "\\x%02x" % o
    if c.isspace() or unicodedata.category(c) == "Cf":     # e.g. U+00A0, U+200B, U+FEFF
        return "\\u%04x" % o
    return c


def clip(s, n=46):
    """Cut s to at most n terminal columns."""
    s = s.replace("\t", " ")
    if visible_len(s) <= n:
        return s
    out, w = [], 0
    for c in s:
        w += char_width(c)
        if w > n - 3:
            break
        out.append(c)
    return "".join(out) + "..."


def judge_one(src, pdir, num, meta, st, tl, show_diff, stop):
    set_sample_count(meta, num)
    m = meta.get(num, {})
    name = m.get("en", os.path.basename(pdir))
    tier = m.get("tier", 0)
    label = where_in_sets(num)
    srcname = os.path.basename(src)
    if st.ascii:                       # measure what will really be printed
        name, srcname = to_ascii(name), to_ascii(srcname)
    name = clip(name, WIDTH - 4 - 9 - visible_len(label) - 2 - (5 if tier else 2))
    report_login(st)
    head = [title(st, "POSN Camp 1 · Practice Judge"),
            f"Problem  {st.bold(label)}  {name}  " + (stars(st, tier) if tier else ""),
            f"Source   {clip(srcname, WIDTH - 4 - 9)}",
            f"Limits   {tl:.1f} s · {MEM_LIMIT[0]} MB per test"]
    box(st, head, st.dim)
    print()
    if is_empty_source(src):        # g++ would only say "undefined reference to main"
        print("  " + st.yellow(f"{os.path.basename(src)} is empty. Write your program in it, save it, and judge again."))
        print()
        return 0
    print("  " + st.dim("Compiling ..."), end="" if st.tty else "\n", flush=True)
    tmp = make_build_dir()
    try:
        exe, ct, msg, warns = compile_source(src, tmp)
        print("\r  " if st.tty else "  ", end="")
        if not exe:
            print_compile_error(st, msg)
            print()
            rule(st, "Result")
            print("  Score   " + bar(st, 0) + "  " + st.bold("0") + " / 100   " + st.red("Compilation Error"))
            rule(st)
            return 0
        print(st.green("Compiled") + st.dim(f" in {ct:.2f} s"))
        print_warnings(st, warns)
        if not ensure_tests(pdir, st):
            return 0
        print()
        results, first_fail, total = run_tests(exe, pdir, st, tl, show_diff, stop)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for r in results if r[1] == "AC")
    print()
    if first_fail and show_diff > 0:
        show_failure(st, first_fail, show_diff)
        print()
    summary(st, passed, total, results, tl)
    score = compute_score(results, total)[0]
    if not stop:                      # with --stop some tests are skipped: neither recorded nor reported
        attempt, printed = record_progress(st, num, score, src)
        report_record(num, score, results, src, attempt)
        if report_flush(st) or printed:       # lines under the result: close them with a rule like the result
            rule(st)
    return score


def summary(st, passed, total, results, tl):
    rule(st, "Result")
    score, subparts = compute_score(results or [], total)
    print(f"  Score   {bar(st, score / 100)}  {st.bold(str(score))} / 100   " + st.dim(f"({passed}/{total} tests)"))
    if subparts:
        print("  Subtask " + "   ".join(f"{i}: {fmt_points(got)}/{pts}" + st.dim(f" ({p}/{t} tests)")
                                      for i, (pts, got, p, t) in enumerate(subparts, 1)))
    if results:
        counts = {}
        for r in results:
            counts[r[1]] = counts.get(r[1], 0) + 1
        parts = []
        for v in ("AC", "WA", "TLE", "RE", "MLE"):
            if counts.get(v):
                parts.append(getattr(st, VERDICT[v][1])(f"{v} {counts[v]}"))
        if len(results) < total:
            parts.append(st.dim(f"not run {total - len(results)}"))
        print("  Tests   " + "   ".join(parts))
        if counts.get("TLE"):
            print("  Slowest " + st.dim(f">{tl:.1f} s"))
        else:
            print("  Slowest " + st.dim(f"{max(r[2] for r in results):.2f} s"))
        peaks = [r[3] for r in results if r[3] is not None]
        if peaks:
            print("  Memory  " + st.dim(f"peak {max(peaks) / (1024 * 1024):.1f} MB · limit {MEM_LIMIT[0]} MB"))
    if total and passed == total:
        print("  " + st.green(st.bold("ACCEPTED  All tests passed. Well done!")))
    elif subparts and subparts[0][2] == subparts[0][3] and any(r[1] in ("TLE", "RE", "MLE") for r in results) and all(
            r[1] != "WA" for r in results if is_sample(r[0])):
        # all of subtask 1 passed and subtask 2 fails because the program is too slow (TLE) or crashes (RE:
        # array / memory too big for n = 10^18), typical of a simulation. A wrong answer on a sample still gets
        # FIX THE SAMPLES FIRST, and only wrong answers on hidden tests get PARTIAL.
        print("  " + st.yellow(st.bold("SUBTASK 1 DONE")) + st.dim("  now look for a pattern/formula for the big cases"))
    elif results and any(r[1] != "AC" for r in results if is_sample(r[0])):
        print("  " + st.red(st.bold("FIX THE SAMPLES FIRST")) + st.dim("  run your program on the samples in the statement"))
    elif total:
        print("  " + st.yellow(st.bold("PARTIAL")) + st.dim("  samples pass; check edge cases, limits and long long"))
    else:
        print("  " + st.red("No tests found for this problem."))
    rule(st)


def cmd_list(meta, st):
    sets = load_sets()
    mixed = sum(1 for s in sets if is_mixed(s))
    box(st, [st.bold(st.cyan("POSN Camp 1 · Mock exam sets")),
             f"{len(sets) - mixed} sets" + (f" · {mixed} mixed sets" if mixed else "")
             + f" · {sum(len(s['problems']) for s in sets)} problems"], st.dim)
    for s in sets:
        print()
        print("  " + st.bold(set_label(s)) + st.dim(f"  {s.get('level_en', '')}")
              + st.dim(f"   {set_folder(s)}/{slot_name(s, 1)} ... {slot_name(s, len(s['problems']))}"))
        for i, n in enumerate(s["problems"], 1):
            m = meta.get(n, {})
            print(f"    {code_name(s, i)[:-4]:<6} {stars(st, m.get('tier', 0))}  {m.get('en', '?')}")


TEMPLATE_WORDS = ("#include <bits/stdc++.h> using namespace std; int32_t main() { "
                  "cin.tie(0); ios::sync_with_stdio(0); return 0; }").split()


def is_empty_source(src):
    """True for a .cpp with nothing in it but whitespace (the starter files are empty)."""
    try:
        with open(src, "rb") as f:
            data = f.read(4096)
            more = f.read(1)
    except OSError:
        return False
    return not more and not data.decode("utf-8", "replace").lstrip("\ufeff").strip()


def is_template(src):
    """True if src is still the untouched N.cpp starter: empty, or the main() template of older versions
    (whitespace ignored)."""
    if is_empty_source(src):
        return True
    try:
        with open(src, "rb") as f:
            data = f.read(4096)
    except OSError:
        return False
    return data.decode("utf-8", "replace").lstrip("﻿").split() == TEMPLATE_WORDS


def cmd_set(k, folder, meta, sets, st, tl, show_diff):
    if set_of(k, sets) is None:
        print(st.red(f"Set {k} does not exist (1-{max_topic(sets)}; see --list)."))
        return 1
    if folder is not None and not os.path.isdir(folder):
        print(st.red(f"Folder not found: {folder}"))
        return 1
    s = set_of(k, sets)
    probs = s["problems"]
    if folder is not None:
        report_login(st)
    head = [title(st, f"POSN Camp 1 · Mock Exam {set_label(s)}"),
            f"{s.get('level_en', '')}",
            f"{len(probs)} problems · {100 * len(probs)} points · easy to hard"]
    box(st, head, st.dim)
    w = len(str(len(probs)))            # 'Problem 1 ' lines up with 'Problem 10' in a 20-problem set
    for i, n in enumerate(probs, 1):
        m = meta.get(n, {})
        print(f"  Problem {i:<{w}}   {stars(st, m.get('tier', 0))}  " + st.bold(m.get("en", "?")))
    if folder is None:
        print()
        if student_layout():
            print(st.dim(f"  Each problem has its folder: write problem 1 in {topic_folder(k)}/{slot_name(s, 1)}/{code_name(s, 1)}"))
            print(st.dim(f"  (... {code_name(s, len(probs))}), then run in the folder {topic_folder(k)}:"))
            print(f"  {PY} {'../' * len(topic_folder(k).split('/'))}Judge/judge.py")
        else:
            print(st.dim(f"  Lay FOLDER out like a set folder ({slot_name(s, 1)}/{code_name(s, 1)} ...), then run:"))
            print(f"  {PY} judge.py --set {k} FOLDER")
        return 0
    scores = []
    print()
    print("  " + st.dim("legend  ") + st.green(st.chars["ok"]) + st.dim(" accepted   ") + st.red("W") + st.dim(" wrong answer   ")
          + st.yellow("T") + st.dim(" time limit   ") + st.magenta("R") + st.dim(" runtime error   ") + st.blue("M") + st.dim(" memory"))
    for i, n in enumerate(probs, 1):
        src = code_path(folder, s, i)
        where = f"{slot_name(s, i)}/{code_name(s, i)}"
        print()
        rule(st, f"Problem {i} · {meta.get(n, {}).get('en', '?')}")
        if not os.path.isfile(src):
            print("  " + st.dim(f"{where} not found - skipped (0 points)"))
            scores.append(0)
            continue
        if is_template(src):
            print("  " + st.dim(f"{where} is still empty - skipped (0 points)"))
            scores.append(0)
            continue
        pdir, _ = find_problem(str(n), meta)
        set_sample_count(meta, n)
        if not pdir:
            print("  " + st.red(f"Test data for problem {n} not found - skipped"))
            scores.append(0)
            continue
        tmp = make_build_dir()
        try:
            exe, _, msg, warns = compile_source(src, tmp)
            if not exe:
                print("  ", end="")
                print_compile_error(st, msg)
                print(f"  {bar(st, 0)}  {st.bold('0')} / 100")
                scores.append(0)
                continue
            if not ensure_tests(pdir, st):
                scores.append(0)
                continue
            print("  ", end="", flush=True)
            results, first_fail, total = run_tests(exe, pdir, st, tl, show_diff, False, quiet=True)
            print()
            print_warnings(st, warns, quiet=True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        sc = compute_score(results, total)[0]
        scores.append(sc)
        attempt, _ = record_progress(st, n, sc, src)
        report_record(n, sc, results, src, attempt)
        print(f"  {bar(st, sc / 100)}  {st.bold(str(sc))} / 100")
    print()
    rule(st, "Scoreboard")
    w = len(str(len(probs)))
    for i, (n, sc) in enumerate(zip(probs, scores), 1):
        name = clip(meta.get(n, {}).get("en", "?"), 28)
        print(f"  Problem {i:<{w}}  " + st.dim(name) + " " * (30 - len(name)) + f"{bar(st, sc / 100, 16)} {sc:>4}")
    total = sum(scores)
    print()
    full = 100 * len(probs)
    print(f"  Total   {bar(st, total / full)}  {st.bold(str(total))} / {full}")
    report_flush(st)
    rule(st)
    return 0


TOPIC_DIR = re.compile(r"^Mock_([0-9]{2})(?![0-9])")     # v3 set folders: Mock_04 (also "Mock_04 - Copy")


def max_topic(sets):
    """The largest set number."""
    return max([x.get("set", 0) for x in sets] or [0])


def topic_folder(k):
    """The package folder of set k (Mock_04)."""
    s = set_of(k)
    return set_folder(s) if s is not None else f"Mock_{k:02d}"


def topic_set_of(folder):
    """Set number K of a set folder (Mock_04 -> 4), else None. The old folders Mock_1 ... Mock_9 (before 3.0) are not
    set folders any more; Mock_10 ... Mock_15 kept their names."""
    m = TOPIC_DIR.match(os.path.basename(os.path.abspath(folder).rstrip("/\\")))
    if not m:
        return None
    k = int(m.group(1))
    return k if set_of(k) is not None else None


def prog_name():
    """judge.py as it was typed (../Judge/judge.py), or relative to the current folder when that is shorter."""
    return rel_path(sys.argv[0]) if sys.argv[0] else "judge.py"


def not_a_topic_folder(st, folder, name):
    """The problem comes from the file name (M04-5.cpp) or the folders (Mock_04/5); say what to do when
    neither tells it."""
    base = os.path.basename(os.path.abspath(folder).rstrip("/\\"))
    old = re.match(r"^Mock_([1-9])$", base)
    if old and set_of(int(old.group(1))) is not None and set_of(int(old.group(1))).get("dir"):
        k = int(old.group(1))
        print(st.yellow(f"Since v3.0 set {k} is the folder {topic_folder(k)}, with one folder per problem"))
        print(st.yellow(f"  (problem 5: {topic_folder(k)}/{code_path('', set_of(k), 5).lstrip('/')}). "
                        "Your written files moved there; this old folder is no longer used."))
    print(st.red(f"Cannot tell which problem this is from the folder '{base}'" + (f" and the file '{name}'." if name else ".")))
    print(st.dim("  A problem's code file is <set>/<problem>/<set no.>-<problem>.cpp, e.g. Mock_04/5/M04-5.cpp."))
    print(st.dim("  Put the file back there (do not rename the folders or the .cpp files), or give the problem yourself,"))
    print(st.dim("  e.g. set 4, problem 5:"))
    if name is None:
        print(f"  {PY} {prog_name()} --set 4 .")
    else:
        print(f"  {PY} {prog_name()} \"{name}\" 4-5")
    return 1


def usage(err=None):
    if err:
        print(f"Error: {err}")
        print(f"Run '{PY} {prog_name()} --help' for usage.")
    else:
        print(__doc__.replace("python3 ", PY + " "))
    return 0 if err is None else 2


def on_stop_signal(signum, frame):
    raise KeyboardInterrupt


KNOWN_FLAGS = {"--stop", "--ascii", "--no-color", "--color", "--list", "--help", "--update", "--repair", "--no-update",
               "--logout", "--pull", "--backup"}


class UpdateProgress:
    """Prints the updater's progress ("Comparing files ... n/N", "Downloading ... MB (n/N)"): one line rewritten in
    place in a terminal, only the last value otherwise."""
    def __init__(self, st):
        self.st, self.open = st, False

    def __call__(self, text, done):
        if self.st.tty:
            print("\r  " + self.st.dim(text) + "   ", end="\n" if done else "", flush=True)
            self.open = not done
        elif done:
            print("  " + self.st.dim(text), flush=True)

    def close(self):
        if self.open:
            print(flush=True)
            self.open = False


def update_hint():
    """How to try again (the student may be in a set folder or anywhere)."""
    return "run `make update` later (Windows: `judge update`)"


def call_updater(st, **kw):
    """updater.check with progress lines (updater.py of any version: an older one has no progress or repair)."""
    show = UpdateProgress(st)
    notify = lambda text: (show.close(), print("  " + st.dim(text), flush=True))
    try:
        try:
            return updater.check(ROOT, notify=notify, progress=show, **kw)
        except TypeError:                   # an updater.py from before the progress lines
            kw.pop("repair", None)
            return updater.check(ROOT, notify=notify, **kw)
    finally:
        show.close()


def cmd_update(st, repair=False):
    """--update / --repair: check the repo now and say what happened."""
    if updater is None:
        print(st.red("updater.py is missing next to judge.py; download the package again."))
        return 1
    print("  " + st.dim("Checking for a new version" + (" and every installed file" if repair else "") + " ..."),
          flush=True)
    r = call_updater(st, force=True, repair=repair)
    if r.status == "updated":
        print("  " + st.green(st.bold(f"Judge {r.message}")))
        for name in r.files[:15]:
            print("    " + st.dim(name))
        if len(r.files) > 15:
            print("    " + st.dim(f"... {len(r.files) - 15} more"))
        return 0
    if r.status == "current":
        print("  " + st.green(r.message))
        return 0
    print("  " + st.yellow(f"No update: {r.message}"))
    print("  " + st.dim("Try again later or on another network; your code is not affected."))
    return 1


UPDATE_FAILED = []                      # messages of this run's failed checks (self_update, finish_bootstrap)


def self_update(st, argv):
    """Automatic check (at most once every 10 minutes). After an update, run the new judge with the same arguments
    and return its exit code; None = nothing happened, carry on."""
    if updater is None or "--no-update" in argv or os.environ.get("JUDGE_NO_UPDATE"):
        return None
    try:
        r = call_updater(st)
    except Exception:
        return None
    if r.status == "failed":                # one line, then judge with what is installed
        print("  " + st.yellow(f"Update check: {r.message}.") + " "
              + st.dim(f"Judging with v{r.version}; {update_hint()}."), flush=True)
        UPDATE_FAILED.append(r.message)     # C1: finish_bootstrap does not try again in this run
    if r.status != "updated":
        return None
    print("  " + st.dim(f"Judge {r.message}; restarting ..."), flush=True)
    env = dict(os.environ, JUDGE_NO_UPDATE="1")
    try:
        return subprocess.call([sys.executable, os.path.abspath(__file__)] + argv, env=env)
    except OSError:
        return None


MOVED = []                              # [(from, to)] moved by show_moves in this run (paths from the package folder)


def moved_to(path):
    """Where this run's moves took the file at path, or None."""
    rel = os.path.relpath(os.path.abspath(path), os.path.dirname(ROOT)).replace(os.sep, "/")
    return next((dst for src, dst in MOVED if src == rel), None)


def show_moves(st):
    """After an update that moved or replaced problems, the student's written files follow their problems (once).
    From the old layout (before 3.0, Mock_3/5.cpp): every written N.cpp goes to its problem's folder, and the old folders
    are tidied (updater.tidy_old_folders)."""
    if updater is None or not hasattr(updater, "follow_moves") or not student_layout():
        return
    moved = updater.follow_moves(ROOT)
    tidied = list(getattr(updater, "TIDIED", []))
    if not moved and not tidied:
        return
    if moved:
        MOVED.extend((src, dst) for src, dst, _ in moved)
        print("  " + st.yellow(st.bold("Problems changed in this update: your written files moved with their problems")))
        w = max(len(src) for src, _, _ in moved)
        for src, dst, clash in moved:
            print("    " + f"{src:<{w}} -> {dst}" + (st.yellow("   (the planned place already held your code)") if clash else ""))
    if tidied:
        print("  " + st.yellow(st.bold("Since v3.0 every problem has its own folder, e.g. Mock_03/5/M03-5.cpp")))
        for folder, what in tidied:
            print("    " + f"{folder:<9} " + {"removed": "removed (nothing of yours was left in it)",
                                             "empty": "now empty (the judge was running in it): you can delete it"}.get(
                what, f"kept: it holds other files of yours (see {what})"))
    print("  " + st.dim("(nothing you wrote was deleted or overwritten; a replaced problem's file is in <set>/old/)"))


def finish_bootstrap(st):
    """An updater before 3.0 could install only the judge itself (its path rules reject the new folders): this run's
    updater adds the new set and problem folders at once, even right after the restart (JUDGE_NO_UPDATE) or a
    recent check."""
    if updater is None or not hasattr(updater, "bootstrapped") or not updater.bootstrapped(ROOT) or UPDATE_FAILED:
        return
    try:
        r = call_updater(st)
    except Exception:
        return
    if r.status == "failed":                # the next run tries again (a bootstrap view ignores the 10 minutes)
        print("  " + st.yellow(f"Update check: {r.message}.") + " "
              + st.dim(f"Judging with v{r.version}; {update_hint()}."), flush=True)
    if r.status == "updated":
        print("  " + st.dim(f"Judge {r.message}: the new set and problem folders are in place"))


def main():
    argv = sys.argv[1:]
    original_argv = list(argv)
    opts = {"--tl": "1.0", "--diff": "3", "--ml": None}
    flags = set()
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if "=" in a and a.split("=", 1)[0] in ("--tl", "--diff", "--set", "--ml", "--report", "--sync", "--restore",
                                               "--login"):
            a, val = a.split("=", 1)
            argv[i:i + 1] = [a, val]
        if a in ("--tl", "--diff", "--set", "--ml", "--report", "--sync", "--restore"):
            if i + 1 >= len(argv):
                return usage(f"{a} needs a value")
            opts[a] = argv[i + 1]
            i += 2
        elif a == "--login":            # --login [CODE]
            take = i + 1 < len(argv) and not argv[i + 1].startswith("-")
            opts[a] = argv[i + 1] if take else None
            i += 2 if take else 1
        elif a in ("-h", "/?"):
            flags.add("--help")
            i += 1
        elif a.startswith("--") or (len(a) > 1 and a[0] == "-" and a[1].isalpha()):
            if a not in KNOWN_FLAGS:
                return usage(f"unknown option {a}")
            flags.add(a)
            i += 1
        else:
            pos.append(a)
            i += 1
    tty = sys.stdout.isatty()
    color = "--color" in flags or ("--no-color" not in flags and tty and not os.environ.get("NO_COLOR"))
    ascii_only = "--ascii" in flags
    if not ascii_only:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            ascii_only = True
    if os.name == "nt" and color:
        os.system("")  # enable ANSI escape codes on Windows 10+
    if ascii_only:
        sys.stdout = AsciiOut(sys.stdout)
    st = Style(color, ascii_only, tty)
    if "--update" in flags or "--repair" in flags:
        return cmd_update(st, repair="--repair" in flags)
    code = self_update(st, original_argv)
    if code is not None:
        return code
    finish_bootstrap(st)
    show_moves(st)
    meta = load_meta()
    if os.name != "nt":
        raise_stack_limit()     # Windows: the stack size is set when linking (compile_source)
        for sig in (signal.SIGTERM, signal.SIGHUP):     # e.g. an IDE's stop button: clean up like Ctrl-C
            signal.signal(sig, on_stop_signal)

    if "--help" in flags:
        return usage()
    asked = [a for a in REPORT_COMMANDS if a in opts or a in flags]
    if len(asked) > 1:
        return usage(f"use one of {', '.join(asked)} at a time")
    if asked:
        return cmd_report(st, REPORT_COMMANDS[asked[0]], opts.get(asked[0]))
    # explicit checks, not assert (assert is skipped under python -O / PYTHONOPTIMIZE)
    try:
        tl = float(opts["--tl"])
    except ValueError:
        tl = -1.0
    if not 0 < tl <= 60:            # also rejects nan
        return usage(f"--tl must be a number of seconds between 0 and 60 (got {opts['--tl']})")
    try:
        show_diff = int(opts["--diff"])
    except ValueError:
        show_diff = -1
    if show_diff < 0:
        return usage(f"--diff must be a whole number >= 0 (got {opts['--diff']})")
    if opts["--ml"] is not None:
        if not opts["--ml"].isdecimal() or not 1 <= int(opts["--ml"]) <= 65536:
            return usage(f"--ml must be a number of MB between 1 and 65536 (got {opts['--ml']})")
        ML_OPTION[0] = int(opts["--ml"])
    if "--list" in flags:
        cmd_list(meta, st)
        return 0
    if "--set" in opts:
        if not opts["--set"].isdecimal():
            return usage(f"--set needs a set number (got {opts['--set']})")
        if len(pos) > 1:
            return usage("--set takes one folder")
        if pos and not shutil.which("g++"):
            print(st.red("g++ not found. Please install a C++ compiler and add it to PATH."))
            return 1
        return cmd_set(int(opts["--set"]), pos[0] if pos else None, meta, load_sets(), st, tl, show_diff)
    if not pos:
        here = problem_of_folder(os.getcwd())
        if here is not None:            # inside a problem folder (Mock_04/5): judge its code file
            pos = [code_name(*here)]
        elif topic_set_of(os.getcwd()) is not None:
            pos = ["."]                 # inside a set folder: judge the whole set
        elif glob.glob("*.cpp"):        # e.g. a renamed folder
            return not_a_topic_folder(st, os.getcwd(), None)
        else:
            return usage()
    if len(pos) == 1:
        a = pos[0]
        cwd_set = set_of(topic_set_of(os.getcwd())) if topic_set_of(os.getcwd()) is not None else None
        if a.isdecimal() and not os.path.exists(a) and cwd_set is not None and 1 <= int(a) <= len(cwd_set["problems"]):
            a = pos[0] = code_path(".", cwd_set, int(a))    # inside Mock_04: 'judge.py 5' (like make 5)
        elif a.isdecimal() and os.path.isdir(a) and cwd_set is not None and problem_of_folder(a) is not None:
            a = pos[0] = code_path(".", *problem_of_folder(a))     # 'judge.py 05' inside the set folder
        elif os.path.isdir(a) and problem_of_folder(a) is not None:
            a = pos[0] = os.path.join(a, code_name(*problem_of_folder(a)))      # judge.py Mock_04/5
        k = topic_set_of(a) if os.path.isdir(a) else None
        if k is not None:               # judge.py Mock_04  ->  --set 4 Mock_04
            if not shutil.which("g++"):
                print(st.red("g++ not found. Please install a C++ compiler and add it to PATH."))
                return 1
            return cmd_set(k, a, meta, load_sets(), st, tl, show_diff)
        name = os.path.basename(a)
        hit = None
        if name.lower().endswith(".cpp"):       # the name first (M04-5.cpp), then the folder (Mock_04/5/)
            hit = problem_of_name(name) or problem_of_folder(os.path.dirname(os.path.abspath(a)))
        if hit is not None and os.path.isfile(a):
            pos = [a, f"{hit[0]['set']}-{hit[1]}"]
        elif not os.path.exists(a) and (a.lower().endswith(".cpp") or cwd_set is not None
                                        or problem_of_folder(os.getcwd()) is not None):
            print(st.red(f"Source file not found: {a}"))
            dst = moved_to(a)
            if dst:
                print(st.yellow(f"  It just moved with its problem to {dst}: open it there."))
            else:
                print(st.dim("  A problem's code file is <set>/<problem>/<set no.>-<problem>.cpp, e.g. "
                             "Mock_04/5/M04-5.cpp"))
                print(st.dim("  (check the name: M04-5.cpp, not M04-5.cpp.txt)."))
            return 1
        elif os.path.isfile(a) and name.lower().endswith(".cpp"):
            return not_a_topic_folder(st, os.path.dirname(os.path.abspath(a)), name)
        else:
            return usage("expected SOLUTION.cpp and a problem (e.g. 3-5), "
                         "or run it inside a problem folder such as Mock_04/5")
    if len(pos) != 2:
        return usage("expected SOLUTION.cpp and a problem (e.g. 3-5)")
    src, parg = pos
    if os.path.isfile(parg) and (not os.path.isfile(src) or
                                 (parg.lower().endswith(".cpp") and not src.lower().endswith(".cpp"))):
        src, parg = parg, src           # arguments given in the other order
    if not os.path.isfile(src):
        print(st.red(f"Source file not found: {src}"))
        if moved_to(src):
            print(st.yellow(f"  It just moved with its problem to {moved_to(src)}: open it there."))
        return 1
    if student_layout() and parg.isdecimal():
        d = os.path.dirname(os.path.abspath(src))
        k = topic_set_of(d)
        if k is None and problem_of_folder(d) is not None:
            k = problem_of_folder(d)[0]["set"]
        if k is None:
            return usage(f"use K-P to name a problem (e.g. 3-{parg} for set 3, problem {parg})")
        parg = f"{k}-{int(parg)}"         # inside Mock_04: 'x.cpp 5' means problem 4-5
    pdir, num = find_problem(parg, meta)
    if not pdir:
        sets = load_sets()
        print(st.red(f"Problem not found: {parg}"))
        print(st.dim(f"  Use K-P with set K = 1-{max_topic(sets)} and problem P = 1-{max(len(s['problems']) for s in sets)} (e.g. 3-5); see --list."))
        return 1
    if not shutil.which("g++"):
        print(st.red("g++ not found. Please install a C++ compiler and add it to PATH."))
        return 1
    judge_one(src, pdir, num, meta, st, tl, show_diff, "--stop" in flags)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        pass
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)
