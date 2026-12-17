#!/usr/bin/env python3
"""Updates the way students run them on Windows (the C2_PRACTICE 4.5.1 field bug of 2026-12-13 happened on Windows;
C1 has the same updater). Ported from C2_PRACTICE tests/windows_update.py.

  python tests/windows_update.py           local HTTP: every published version of the one-folder-per-problem layout
                                           to this build
  python tests/windows_update.py --live    live GitHub: the oldest, the field and the newest published versions to the
                                           release on GitHub
  python tests/windows_update.py --zip URL a fresh install from the release zip (a GitHub release asset): unpacked
                                           (Windows: Expand-Archive), judge.bat judges a correct solution with
                                           reports pointed at tools/fake_report_server.py (ACCEPTED, nothing sent
                                           before --login), then `judge update` against GitHub main says up to date

Run by .github/workflows/windows-update.yml on windows-latest (native Windows Python); it also runs on Linux and
macOS (the lock cases need Windows and are skipped elsewhere). Same file in C1_PRACTICE and C1_MOCK (CONFIG below).
CONFIG lists every published version with its release commit (tags v4.3.0 / v3.2.0 on: the same commits). The older layouts (Topic_K, Mock_K) update through their own updaters' bootstrap views: run_regression.py
"From the Topic_K layout" / "From the old layout".

Local mode (this build served over local HTTP as one version above every release):
  a) every published version in CONFIG: its own package (built by its own tools/build_dist.py), code written, then
     what Ctrl+Shift+B runs (the VS Code task: python <package>/Judge/judge.py <file>, from the file's folder):
     the old judge.py + old updater install the new build; then `judge update` (judge.bat) says up to date;
     the code is kept; timings
  b) the field version through judge.bat (`judge <n>` in a set folder)
  c) a problem PDF opened with an exclusive lock (like a PDF viewer) during the update: the field version's old
     updater, and this build's updater (the rest goes in, one line names the PDF; after closing it the next run
     finishes)
  d) an interrupted run (killed during the download), then a normal run: old updater and this build's
  e) the one-line recovery: python -c "...urlopen(<url>/core/updater.py)..." in the package folder, then
     python Judge\\judge.py --update, and `judge update` (judge.bat)
  f) the file-read cost on this machine: open + read + SHA-256 of every file of a package, os.stat, one walk
Exit code 0 when every "ok" check passed; "info" lines report behaviour of old versions (not checks).
"""
import functools, hashlib, http.server, io, json, os, re, shutil, subprocess, sys, tarfile, tempfile, threading, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_NAME = os.path.basename(REPO)
CONFIG = {      # versions: (version, release commit) of every published release of the current layout, oldest first
    # ok: (set folder, judge.bat argument, code file) of the problem samples/batch/primes_ok.cpp solves (--zip)
    "C1_PRACTICE": dict(name="C1_Practice", field="4.2.0", set_dir="03_Primes_and_Divisors",
                        code="03_Primes_and_Divisors/01/03-01.cpp", bat_arg="1", gh="Petkub/C1_PRACTICE",
                        ok=("03_Primes_and_Divisors", "1", "03_Primes_and_Divisors/01/03-01.cpp"),
                        versions=[("4.0.0", "3310f58"), ("4.1.0", "099ad6a"), ("4.2.0", "66c4f4e"), ("4.2.1", "7aca049"),
                                  ("4.3.0", "313f903"), ("4.4.0", "968cc85")]),
    "C1_MOCK": dict(name="Mock_Test", field="3.1.1", set_dir="Mock_01",
                    code="Mock_01/1/M01-1.cpp", bat_arg="1", gh="Petkub/C1_MOCK", ok=("Mock_05", "2", "Mock_05/2/M05-2.cpp"),
                    versions=[("3.0.0", "ce35b88"), ("3.1.0", "96b76c4"), ("3.1.1", "79fcef9"), ("3.1.2", "1603b96"),
                              ("3.2.0", "8b56e99"), ("3.3.0", "aac886d")]),
}[REPO_NAME if REPO_NAME in ("C1_PRACTICE", "C1_MOCK") else
  ("C1_MOCK" if os.path.isdir(os.path.join(REPO, "student", "Mock_01")) else "C1_PRACTICE")]
WIN = os.name == "nt"
PY = shutil.which("python") or sys.executable          # what the VS Code task and the recovery line call
FAILED, RESULTS = [], []
CODE_TEXT = "#include <cstdio>\nint main() { std::puts(\"my code\"); return 0; }\n"


def check(ok, name, detail=""):
    RESULTS.append(("ok" if ok else "FAIL", name))
    print(("  ok    " if ok else "  FAIL  ") + name + ("" if ok or not detail else "\n        " + str(detail)[-1500:]),
          flush=True)
    if not ok:
        FAILED.append(name)


def info(name):
    RESULTS.append(("info", name))
    print("  info  " + name, flush=True)


def vkey(v):
    k = [int(x) for x in v.strip().lstrip("v").split(".")]
    while len(k) > 1 and k[-1] == 0:
        k.pop()
    return tuple(k)


def git(*args, binary=False):
    p = subprocess.run(["git", "-C", REPO, *args], capture_output=True)
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


def published():
    """[(version, commit)] of every published version in CONFIG that git has, oldest first."""
    have = [(v, c) for v, c in CONFIG["versions"] if git("cat-file", "-t", c).strip() == "commit"]
    return sorted(have, key=lambda vt: vkey(vt[0]))


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def build_package(ref, out):
    """The student package of a git ref (None: this working tree), built by that ref's own tools/build_dist.py."""
    src = REPO
    if ref:
        src = os.path.join(out + "_src")
        shutil.rmtree(src, ignore_errors=True)
        os.makedirs(src)
        with tarfile.open(fileobj=io.BytesIO(git("archive", ref, binary=True))) as t:
            t.extractall(src)
    shutil.rmtree(out, ignore_errors=True)
    subprocess.run([sys.executable, os.path.join(src, "tools", "build_dist.py"), "--out", out, "--no-zip"], cwd=src,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    if ref:
        shutil.rmtree(src, ignore_errors=True)
    return os.path.join(out, CONFIG["name"])


def served_build(tmp, version, name, touch=None):
    """A copy of this working tree as release `version` (manifest rebuilt); touch: a package path of a managed file
    whose bytes change in this release (e.g. a PDF)."""
    repo2 = os.path.join(tmp, name)
    shutil.rmtree(repo2, ignore_errors=True)
    shutil.copytree(REPO, repo2, ignore=shutil.ignore_patterns(".git", "dist", "__pycache__"))
    with open(os.path.join(repo2, "VERSION"), "w") as f:
        f.write(version + "\n")
    with open(os.path.join(repo2, "core", "judge.py"), "a", encoding="utf-8") as f:
        f.write(f"\n# release {version} (tests/windows_update.py)\n")        # a release changes judge.py
    if touch:
        m = json.load(open(os.path.join(repo2, "manifest.json"), encoding="utf-8"))
        m = m.get("full_v4") or m.get("full_v3") or m      # C1: the top level is the legacy / bootstrap view
        with open(os.path.join(repo2, *m["managed"][touch][1].split("/")), "ab") as f:
            f.write(b"\n% " + version.encode() + b"\n")
    subprocess.run([sys.executable, os.path.join(repo2, "tools", "build_manifest.py")], check=True,
                   stdout=subprocess.DEVNULL)
    return repo2


def serve(folder, hang=()):
    """Serve folder like GitHub raw on a free local port; a path ending with one of hang is never finished."""
    stop = threading.Event()

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if any(self.path.split("?")[0].endswith(h) for h in hang):
                self.send_response(200)
                self.send_header("Content-Length", "1000000")
                self.end_headers()
                self.wfile.write(b"x" * 1000)
                stop.wait(120)
                return
            super().do_GET()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=folder))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    real = srv.shutdown
    srv.shutdown = lambda: (stop.set(), real())
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"


def env_for(url, report="off"):
    env = dict(os.environ, JUDGE_REPORT_URL=report, NO_COLOR="1")
    env.pop("JUDGE_NO_UPDATE", None)
    if url:
        env["JUDGE_UPDATE_URL"] = url
    else:
        env.pop("JUDGE_UPDATE_URL", None)
    env.setdefault("STUPIDGRADER_HOME", tempfile.mkdtemp(prefix="sg_home_"))
    return env


def run(cmd, cwd, url, timeout=900, report="off"):
    t0 = time.time()
    p = subprocess.run(cmd, cwd=cwd, env=env_for(url, report), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       stdin=subprocess.DEVNULL, timeout=timeout)
    return p.returncode, p.stdout.decode("utf-8", "replace"), time.time() - t0


def ctrl_shift_b(root, url, timeout=900):
    """What the VS Code task runs: python ${workspaceFolder}/Judge/judge.py ${file}, cwd = the file's folder."""
    f = os.path.join(root, *CONFIG["code"].split("/"))
    return run([PY, os.path.join(root, "Judge", "judge.py"), f, "--no-color"], os.path.dirname(f), url, timeout)


def judge_bat(root, arg, url, set_dir=None, report="off"):
    d = os.path.join(root, set_dir or CONFIG["set_dir"])
    if WIN:
        return run(["cmd", "/c", "judge.bat", arg], d, url, report=report)
    a = "--update" if arg == "update" else arg                # elsewhere: what judge.bat does
    return run([PY, os.path.join(os.pardir, "Judge", "judge.py"), a, "--no-color"], d, url, report=report)


def version_of(root):
    return json.load(open(os.path.join(root, "Judge", "manifest.json"), encoding="utf-8")).get("version")


def write_code(root):
    p = os.path.join(root, *CONFIG["code"].split("/"))
    with open(p, "w", encoding="utf-8") as f:
        f.write(CODE_TEXT)
    return p


def stamp(root):
    return os.path.join(root, "Judge", ".update_check")


class Lock:
    """Open a file the way a PDF viewer can: no sharing at all (Windows), so nobody can rename, replace or read it."""
    def __init__(self, path):
        import ctypes
        from ctypes import wintypes
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateFileW.restype = wintypes.HANDLE
        self.k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.h = self.k.CreateFileW(path, 0x80000000, 0, None, 3, 0x80, None)      # GENERIC_READ, share none
        if self.h in (None, wintypes.HANDLE(-1).value):
            raise OSError(ctypes.get_last_error(), "CreateFileW failed: " + path)

    def close(self):
        self.k.CloseHandle(self.h)


def file_cost(root):
    """Seconds per file on this machine: open + read + SHA-256 of every file, os.stat of every file, one walk."""
    paths = [os.path.join(dp, f) for dp, _, fs in os.walk(root) for f in fs]
    t = time.time()
    for p in paths:
        sha(p)
    t_read = time.time() - t
    t = time.time()
    for p in paths:
        os.stat(p)
    t_stat = time.time() - t
    t = time.time()
    n = sum(len(fs) for _, _, fs in os.walk(root))
    t_walk = time.time() - t
    size = sum(os.path.getsize(p) for p in paths)
    info(f"file cost on this machine ({sys.platform}): {len(paths)} files, {size / 1e6:.0f} MB: read+hash "
         f"{t_read:.1f} s ({t_read / len(paths) * 1000:.2f} ms/file), stat {t_stat:.2f} s "
         f"({t_stat / len(paths) * 1000:.3f} ms/file), one walk {t_walk:.2f} s ({n} files)")


def local_mode():
    tmp = tempfile.mkdtemp(prefix="win_update_")
    print(f"{REPO_NAME}: Windows-style update tests ({sys.platform}, Python {sys.version.split()[0]}, python = {PY})")
    try:
        vers = published()
        top = max([vkey(v) for v, _ in vers] + [vkey(open(os.path.join(REPO, "VERSION")).read())])
        new = ".".join(str(x) for x in top[:-1] + (top[-1] + 1,)) if len(top) > 1 else f"{top[0]}.0.1"
        repo2 = served_build(tmp, new, "served")
        srv, url = serve(repo2)
        field = next(t for v, t in vers if v == CONFIG["field"])

        # a) every published version: Ctrl+Shift+B, then judge update
        for v, tag in vers:
            root = build_package(tag, os.path.join(tmp, "pkg"))
            mine = write_code(root)
            code, out, dt = ctrl_shift_b(root, url)
            check(code == 0 and "restarting" in out and version_of(root) == new and read(mine) == CODE_TEXT,
                  f"{v}: Ctrl+Shift+B (python Judge\\judge.py <file>) installs {new} in {dt:.1f} s, code kept", out)
            code, out, dt = judge_bat(root, "update", url)
            check(code == 0 and "up to date" in out, f"{v}: then `judge update` (judge.bat): up to date ({dt:.1f} s)",
                  out)
            if v == vers[-1][0]:
                file_cost(root)
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)

        # b) the field version through judge.bat
        root = build_package(field, os.path.join(tmp, "pkg"))
        write_code(root)
        code, out, dt = judge_bat(root, CONFIG["bat_arg"], url)
        check(code == 0 and "restarting" in out and version_of(root) == new,
              f"{CONFIG['field']}: `judge {CONFIG['bat_arg']}` (judge.bat in {CONFIG['set_dir']}) installs {new} "
              f"in {dt:.1f} s", out)
        code, out, dt = judge_bat(root, "update", url)
        check(code == 0 and "up to date" in out, f"{CONFIG['field']}: then `judge update`: up to date", out)
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)

        # c) a PDF open in a viewer (exclusive lock) during the update
        if WIN:
            for label, ref in ((CONFIG["field"] + " (old updater)", field), ("this build", None)):
                root = build_package(ref, os.path.join(tmp, "pkg"))
                write_code(root)
                m = json.load(open(os.path.join(root, "Judge", "manifest.json"), encoding="utf-8"))
                pdf = sorted(k for k in m["managed"] if k.startswith(CONFIG["set_dir"] + "/") and k.endswith(".pdf"))[0]
                above = vkey(version_of(root))
                rel = ".".join(str(x) for x in above[:-1] + (above[-1] + 1,)) if ref is None else new
                repo3 = served_build(tmp, rel if ref is None else new + ".1", "served_pdf", touch=pdf)
                srv3, url3 = serve(repo3)
                target = os.path.join(root, *pdf.split("/"))
                lock = Lock(target)
                try:
                    code, out, dt = ctrl_shift_b(root, url3)
                finally:
                    lock.close()
                first_version = version_of(root)
                first_stamp = os.path.exists(stamp(root))         # before the next run (which may stamp)
                code2, out2, dt2 = ctrl_shift_b(root, url3)
                if ref is None:
                    lines = [l for l in out.splitlines() if "Update check:" in l]
                    check(code == 0 and bool(lines) and "another program has open" in lines[0] and pdf in lines[0]
                          and first_version != rel and not first_stamp,
                          f"this build: {pdf} locked: judged as usual ({dt:.1f} s), one line names the PDF, "
                          "version kept", f"exit {code}, version {first_version} (served {rel}), stamp "
                          f"{first_stamp}, update lines {lines}, first lines: {out[:700]}")
                    check(code2 == 0 and "restarting" in out2 and version_of(root) == rel and
                          sha(target) == sha(os.path.join(repo3, *m["managed"][pdf][1].split("/"))),
                          f"this build: PDF closed, the next run finishes the update ({dt2:.1f} s)", out2)
                else:
                    info(f"{label}: with {pdf} locked the run took {dt:.1f} s, exit {code}, version after: "
                         f"{first_version} (update {'FAILED' if first_version != new + '.1' else 'went in'}); "
                         f"output said: {' | '.join(l.strip() for l in out.splitlines()[:3])}")
                    if os.path.exists(stamp(root)):
                        os.remove(stamp(root))                     # (the old updater stamps before checking)
                    code2, out2, dt2 = ctrl_shift_b(root, url3)
                    info(f"{label}: PDF closed, stamp removed, next run: exit {code2}, version {version_of(root)} "
                         f"({dt2:.1f} s)")
                srv3.shutdown()
                shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        else:
            info("PDF lock cases need Windows: skipped")

        # d) an interrupted run, then a normal run
        srv_h, url_h = serve(repo2, hang=["core/judge.py"])
        for label, ref in ((CONFIG["field"] + " (old updater)", field), ("this build", None)):
            root = build_package(ref, os.path.join(tmp, "pkg"))
            write_code(root)
            target = new
            if ref is None:                         # this build is the version under test: serve one above it
                above = vkey(version_of(root))
                target = ".".join(str(x) for x in above[:-1] + (above[-1] + 1,))
                repo4 = served_build(tmp, target, "served_next")
                srv_h.shutdown()
                srv_h, url_h = serve(repo4, hang=["core/judge.py"])
            f = os.path.join(root, *CONFIG["code"].split("/"))
            p = subprocess.Popen([PY, os.path.join(root, "Judge", "judge.py"), f, "--no-color"], cwd=os.path.dirname(f),
                                 env=env_for(url_h), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(12)
            p.kill()
            p.wait()
            killed_version = version_of(root)
            srv_ok, url_ok = serve(repo2 if ref else repo4)
            code, out, dt = ctrl_shift_b(root, url_ok)
            if ref is None:
                check(killed_version != target and code == 0 and "restarting" in out and version_of(root) == target,
                      f"this build: killed during the download (still {killed_version}), the next normal run updates "
                      f"to {target} ({dt:.1f} s)", out)
            else:
                info(f"{label}: killed during the download (still {killed_version}); the next normal run: exit "
                     f"{code}, version {version_of(root)} ({dt:.1f} s) "
                     f"{'(skipped: checked recently)' if version_of(root) == killed_version else ''}")
            srv_ok.shutdown()
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        srv_h.shutdown()

        # e) the one-line recovery on the field version
        root = build_package(field, os.path.join(tmp, "pkg"))
        write_code(root)
        line = ("import urllib.request as u; open('Judge/updater.py','wb').write(u.urlopen('" + url
                + "core/updater.py', timeout=60).read())")
        code, out, dt = run([PY, "-c", line], root, url)
        check(code == 0 and sha(os.path.join(root, "Judge", "updater.py")) == sha(os.path.join(REPO, "core", "updater.py")),
              f"{CONFIG['field']}: python -c \"...urlopen(.../core/updater.py)...\" in the package folder ({dt:.1f} s)", out)
        code, out, dt = run([PY, os.path.join("Judge", "judge.py"), "--update", "--no-color"], root, url)
        check(code == 0 and "updated to v" + new in out and version_of(root) == new,
              f"{CONFIG['field']}: then python Judge\\judge.py --update installs {new} ({dt:.1f} s)", out)
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        root = build_package(field, os.path.join(tmp, "pkg"))
        run([PY, "-c", line], root, url)
        code, out, dt = judge_bat(root, "update", url)
        info(f"{CONFIG['field']}: recovery line, then `judge update` with that version's judge.bat: exit {code}, "
             f"version {version_of(root)}; output: {' | '.join(l.strip() for l in out.splitlines()[:2])}")
        shutil.rmtree(os.path.dirname(root), ignore_errors=True)
        srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def live_mode():
    """The release on GitHub: the oldest, the field and the newest earlier published version update in one normal run."""
    tmp = tempfile.mkdtemp(prefix="win_live_")
    try:
        import urllib.request
        live = urllib.request.urlopen(f"https://raw.githubusercontent.com/{CONFIG['gh']}/main/VERSION?t={time.time():.0f}",
                                      timeout=30).read().decode().strip()
        vers = [vt for vt in published() if vkey(vt[0]) < vkey(live)]
        print(f"{REPO_NAME}: live update from GitHub (published {live}) on {sys.platform}")
        pick = [vers[0]] + [vt for vt in vers[1:-1] if vt[0] == CONFIG["field"]] + vers[-1:] if len(vers) > 1 else vers
        for v, tag in pick:
            root = build_package(tag, os.path.join(tmp, "pkg"))
            mine = write_code(root)
            code, out, dt = ctrl_shift_b(root, None)
            check(code == 0 and "restarting" in out and version_of(root) == live and read(mine) == CODE_TEXT,
                  f"{v}: one normal run (Ctrl+Shift+B) installs {live} from GitHub in {dt:.1f} s, code kept", out)
            code, out, dt = judge_bat(root, "update", None)
            check(code == 0 and "up to date" in out, f"{v}: then `judge update`: up to date ({dt:.1f} s)", out)
            shutil.rmtree(os.path.dirname(root), ignore_errors=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def zip_mode(url):
    """A fresh install from the release zip at url, as a student makes it: judge one correct solution, then update."""
    import urllib.request, zipfile
    sys.path.insert(0, os.path.join(REPO, "tools"))
    from fake_report_server import FakeServer
    tmp = tempfile.mkdtemp(prefix="win_zip_")
    try:
        z = os.path.join(tmp, "package.zip")                     # fixed name: nothing from the URL reaches the shell
        with urllib.request.urlopen(url, timeout=600) as r, open(z, "wb") as f:
            shutil.copyfileobj(r, f)
        print(f"{REPO_NAME}: fresh install from {url} ({os.path.getsize(z) / 1e6:.1f} MB, sha256 {sha(z)}) on {sys.platform}")
        root = os.path.join(tmp, CONFIG["name"])
        if WIN:                                                   # what Windows "Extract All" does
            # .NET's ZipFile (what Expand-Archive wraps; PowerShell 7's Expand-Archive fails on the CI runner); the
            # paths go in by environment, and any error stops the script with a non-zero exit
            ps = ("$ErrorActionPreference = 'Stop'; Add-Type -AssemblyName System.IO.Compression.FileSystem; "
                  "[System.IO.Compression.ZipFile]::ExtractToDirectory($env:WIN_ZIP_FILE, $env:WIN_ZIP_DEST)")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                           env=dict(os.environ, WIN_ZIP_FILE=z, WIN_ZIP_DEST=root))
        else:
            zipfile.ZipFile(z).extractall(root)
        check(os.path.isfile(os.path.join(root, "Judge", "judge.py")), "the zip unpacks to the package (Judge/judge.py at its top)")
        set_dir, arg, code_file = CONFIG["ok"]
        shutil.copy(os.path.join(REPO, "samples", "batch", "primes_ok.cpp"), os.path.join(root, *code_file.split("/")))
        srv = FakeServer({})
        try:
            code, out, dt = judge_bat(root, arg, None, set_dir=set_dir, report=srv.start())
        finally:
            srv.stop()
        check(code == 0 and "ACCEPTED" in out and "Not logged in" in out and not srv.requests,
              f"`judge {arg}` (judge.bat in {set_dir}) on {code_file}: ACCEPTED in {dt:.1f} s, 0 report requests before "
              f"--login ({len(srv.requests)})", out)
        code, out, dt = judge_bat(root, "update", None)
        check(code == 0 and "up to date" in out, f"then `judge update` against GitHub main: up to date ({dt:.1f} s)", out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    t0 = time.time()
    args = sys.argv[1:]
    if "--zip" in args:
        zip_mode(args[args.index("--zip") + 1])
    else:
        (live_mode if "--live" in args else local_mode)()
    print(f"\n{len(FAILED)} failed of {sum(1 for r in RESULTS if r[0] != 'info')} checks, {time.time() - t0:.0f} s"
          + (": " + "; ".join(FAILED) if FAILED else ""))
    sys.exit(1 if FAILED else 0)
