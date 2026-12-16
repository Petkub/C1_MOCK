#!/usr/bin/env python3
"""
Write bot_index.json: the problem list the teacher's Discord bot (C2_BOT) imports by itself after every release, so
its totals, titles, sets and tiers follow the package with no manual step.

  python3 tools/bot_index.py            write bot_index.json (also run by tools/build_manifest.py and by the
                                        source repo's build.py all)
  python3 tools/bot_index.py --check    exit 1 if bot_index.json is stale (tools/build_manifest.py --check, CI)

It sits at the repo root: not under student/, not in manifest.json (the manifest lists only core/, problems/ and
student/ files), not in the student zip, so students never download it. Everything in it is already in the package
(core/judge.py report_package(), problems/batch/problems.json and sets.json, the PDF names under student/); nothing
from the teacher's source repo.

Format (one problem or set per line, sorted by id, so a diff shows exactly what a release changed; a release with no
problem changes leaves every line but "version" byte-identical, and "catalog" is the SHA-256 of the problem and set
lines, so the bot can tell a version bump without problem changes):
  {"format": 1, "package": "practice", "version": "4.6.1", "catalog": "<sha256>",
   "problems": [
    {"pid": 101, "label": "01-01", "title_en": "...", "title_th": "...", "set_key": "01", "set_kind": "topic",
     "slot": 1, "tier": 1, "pdf": "01_Brute_Force_and_Implementation/01/01_Party_Guest_List.pdf"},
    ...],
   "sets": [
    {"set_key": "01", "kind": "topic", "title": "Brute Force and Implementation", "pids": [101, 102, ...]},
    ...]}
pdf is the problem's own PDF under student/ (the path the judge sends with every event); title is a topic's English
name (sets.json "level_en"), "" for a Mixed or Mock set; tier 0 = none (Mixed, Mock).
The same file is in C2_PRACTICE and C2_MOCK; keep the two equal.
"""
import hashlib
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(REPO, "bot_index.json")
FORMAT = 1
# judge.report_package() with a stand-in `report` module that only keeps its arguments: the problem table does not
# depend on core/report.py (a build without it, e.g. the regression's older-looking releases, still gets its index)
PROBE = ("import json, sys, types; sys.dont_write_bytecode = True; sys.path.insert(0, 'core'); "
         "m = types.ModuleType('report'); m.Package = lambda name, version, root, problems, *a, **k: "
         "types.SimpleNamespace(name=name, problems=problems); sys.modules['report'] = m; import judge; "
         "p = judge.report_package(); print(json.dumps({'name': p.name, 'problems': p.problems}))")


def package():
    """report_package() of this repo's judge (the same labels, titles and sets it sends with every event)."""
    env = dict(os.environ, JUDGE_REPORT_URL="off", JUDGE_NO_UPDATE="1", PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=REPO, env=env, check=True, stdout=subprocess.PIPE).stdout
    return json.loads(out.decode("utf-8").strip().splitlines()[-1])


def batch_json(name):
    path = os.path.join(REPO, "problems", "batch", name)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def version():
    with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()


def pdf_of(slot_path):
    """<set>/<slot>/<slot>_<Title>.pdf under student/ for a code path <set>/<slot>/<code>.cpp, or ""."""
    if "/" not in slot_path:
        return ""
    folder = slot_path.rsplit("/", 1)[0]
    slot = folder.rsplit("/", 1)[-1]
    try:
        names = sorted(n for n in os.listdir(os.path.join(REPO, "student", *folder.split("/")))
                       if n.startswith(slot + "_") and n.endswith(".pdf"))
    except OSError:
        return ""
    return f"{folder}/{names[0]}" if names else ""


def topic_titles():
    """{"04": "Binary Search"}: a topic's English name from sets.json (Mixed and Mock sets: none)."""
    out = {}
    for s in batch_json("sets.json"):
        if s.get("group") == "Mixed" or not str(s.get("set", "")).isdigit():
            continue
        out[f"{int(s['set']):02d}"] = str(s.get("level_en") or "").strip()
    return out


def tier_of(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def build():
    pkg = package()
    meta = batch_json("problems.json")
    titles = topic_titles()
    problems, sets = [], {}
    for pid, p in sorted(pkg["problems"].items(), key=lambda kv: int(kv[0])):
        pid = int(pid)
        pids = [int(x) for x in p.get("set_pids", [])]
        m = meta.get(str(pid), {})
        problems.append({"pid": pid, "label": p["problem"], "title_en": p.get("title", ""), "title_th": str(m.get("title", "")).strip(),
                         "set_key": p.get("set", ""), "set_kind": p.get("set_kind", ""),
                         "slot": pids.index(pid) + 1 if pid in pids else 0, "tier": tier_of(m.get("tier")),
                         "pdf": pdf_of(p.get("slot_path", ""))})
        if p.get("set"):
            sets[p["set"]] = {"set_key": p["set"], "kind": p.get("set_kind", ""),
                              "title": titles.get(p["set"], "") if p.get("set_kind") == "topic" else "", "pids": pids}
    return pkg["name"], problems, [sets[k] for k in sorted(sets)]


def dumps(name, problems, sets, ver):
    line = lambda o: json.dumps(o, ensure_ascii=False, separators=(", ", ": "))
    p_lines, s_lines = [line(p) for p in problems], [line(s) for s in sets]
    catalog = hashlib.sha256("\n".join(p_lines + ["--"] + s_lines).encode("utf-8")).hexdigest()
    head = f'{{"format": {FORMAT}, "package": {line(name)}, "version": {line(ver)}, "catalog": "{catalog}",\n'
    return (head + ' "problems": [\n  ' + ",\n  ".join(p_lines) + "\n ],\n"
            + ' "sets": [\n  ' + ",\n  ".join(s_lines) + "\n ]}\n")


def text():
    name, problems, sets = build()
    return dumps(name, problems, sets, version())


def write():
    t = text()
    try:
        with open(INDEX, encoding="utf-8") as f:
            if f.read() == t:
                return False
    except OSError:
        pass
    with open(INDEX, "w", encoding="utf-8", newline="\n") as f:
        f.write(t)
    return True


def stale():
    try:
        with open(INDEX, encoding="utf-8") as f:
            return f.read() != text()
    except OSError:
        return True


def main():
    if "--check" in sys.argv[1:]:
        if stale():
            print("bot_index.json is stale: run  python3 tools/bot_index.py  (or tools/build_manifest.py) and commit it.")
            return 1
        print("bot_index.json is up to date.")
        return 0
    changed = write()
    d = json.loads(open(INDEX, encoding="utf-8").read())
    print(f"{'Wrote' if changed else 'Unchanged:'} bot_index.json: {d['package']} v{d['version']}, {len(d['problems'])} problems, "
          f"{len(d['sets'])} sets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
