# C1_MOCK — POSN Camp 1 Practice Judge (teacher's guide)

This repo is the source of the judge that students run on their own computers for the Camp 1 mock exams
(15 sets × 6 problems, 3 hours, 600 points since 3.1; one folder per problem, e.g. `Mock_03/5/M03-5.cpp` next to
`5_<Title>.pdf`). The test data and PDFs are exported from the private sources `../C1_MOCK_SRC` (`python3 build.py all`
there); never edit them here by hand.
Students never clone it: they download `Mock_Test.zip` once from
[Releases](https://github.com/Petkub/C1_MOCK/releases/latest), and from then on their judge **updates itself from
this repo** every time you push to `main`.

The Camp 2 judge lives in [C2_MOCK](https://github.com/Petkub/C2_MOCK) and works the same way (its README lists
the differences). `CLAUDE.md` has the rules for working on the code with Claude Code.

---

## 1. What is where

```
core/                  what students get inside Judge/   (judge.py, updater.py, include/, README.txt, CHANGELOG.txt)
problems/batch/        test data: Mock_KK/N/01.in, 01.out, ..., manifest.json (the problem's tests) + problems.json + sets.json
student/               the rest of the student package: README.txt, Guide.pdf (the student guide since 3.3.2; source C1_MOCK_SRC lib/guide.typ), .vscode/, Mock_KK/Mock_KK.pdf,
                       Mock_KK/<n>/<n>_<Title>.pdf, set_files/ (Makefile, judge.bat, template.cpp -> M<KK>-<n>.cpp)
tools/layout.py           the package's names (one folder per problem); judge.py and updater.py hold the same rules
tools/moves/              problems.json of earlier releases (students' files follow their problems by English title)
tools/retired.json        every shipped version of the old Mock_1 ... Mock_9 files (Makefile, judge.bat, Mock_K.pdf)
tools/legacy_manifest.json  the last manifest the updaters before 1.9 understood (never edit)
samples/               known-verdict programs used by the tests (expected.json says which verdict each must get)
tests/run_regression.py   the test suite: run before every push
tools/build_manifest.py   writes manifest.json (hashes of everything students get)
tools/build_dist.py       builds dist/Mock_Test.zip for new students
VERSION                   the version students see ("Judge v1.4")
manifest.json             generated, served to students by GitHub; never edit by hand
bundles/                  generated zips of each problem folder (fast updates); commit them with manifest.json
```

What a student has: `Mock_Test/Judge/` (= `core/` + `problems/` + `manifest.json`) and, per set, `Mock_03/` with
`Mock_03.pdf`, `Makefile`, `judge.bat` and the problem folders `1/` ... `6/`, each holding exactly the student's code
file (`M03-5.cpp`, never overwritten) and the problem's PDF.

## 2. One-time setup on a new computer

```bash
git clone https://github.com/Petkub/C1_MOCK.git
cd C1_MOCK
python3 tests/run_regression.py        # needs python3 and g++; a few minutes; must end with "All regression tests passed."
```
Optional: `gh auth login` (GitHub CLI) if you want to publish releases from the terminal.

## 3. The release routine (every change students should get)

```bash
cd ~/stupidGrader/C1_MOCK            # or wherever your clone is
# ... make the change (see section 4) ...
python3 tests/run_regression.py       # 1. tests pass
cat VERSION                           # 2. bump the version: one higher than this
echo 1.5 > VERSION
python3 tools/build_manifest.py       # 3. rebuild manifest.json (ALWAYS after the change, never before)
git add -A
git commit -m "Mock_3/5: add test 17"  # 4. commit ...
git push                              #    ... and push
```
Then check that CI is green: <https://github.com/Petkub/C1_MOCK/actions> (it runs the tests on Windows, macOS,
Linux and Python 3.7, and fails if `manifest.json` is stale).

Students receive it automatically: their judge checks GitHub at most every 10 minutes, GitHub caches files for
up to 5 minutes, so everyone who is judging gets the new version within ~15 minutes; a student who opens the judge
later gets it on that first run. To see it immediately on any installed copy:
`python3 ../Judge/judge.py --update` (inside a set folder).

Add one line to `core/CHANGELOG.txt` for each version; students can read it.

## 4. Common changes

### 4a. Add a test to a problem
1. Since 3.1 every test comes from `../C1_MOCK_SRC`: add it to the problem's `gen.py` there (a new test goes at the
   end as a hidden test; tests `01..samples` are the samples printed in the PDF), `python3 build.py check <id>`.
2. `python3 build.py all` there: it writes the tests, their outputs (from the official solution, never by hand) and
   the problem's `manifest.json` here. The judge runs exactly the tests that `manifest.json` lists.
3. Release (section 3). The test suite refuses an `.in` without its `.out`.

### 4b. Fix a bug in the judge
1. Edit `core/judge.py` (or `core/updater.py`).
2. Add a sample program that shows the bug under `samples/batch/` and its expected verdict in
   `samples/expected.json`, so the bug cannot come back.
3. Run the tests, release. If it cannot be tested on Linux (a Windows-only problem), rely on CI's Windows job.

### 4c. Add a new mock set (e.g. set 16)
1. In `../C1_MOCK_SRC`: the problems (meta.json, statement.typ, sol.cpp, gen.py, ...; new ids, never reuse one) and
   `{"set": 16, "dir": "Mock_16", "problems": [6 ids in order]}` in its `sets.json`; `python3 build.py check M16`.
2. `python3 build.py all` there: it writes `problems/batch/Mock_16/1/ ... 6/` (tests + manifest.json), problems.json,
   sets.json, `student/Mock_16/Mock_16.pdf` and the problem PDFs here.
3. Release. Existing students get the test data, the PDFs, `Makefile`, `judge.bat`, and the updater **creates**
   `Mock_16/1/M16-1.cpp ... 6/M16-6.cpp` (code files are only ever created, never overwritten).

### 4d. Change something students see outside Judge/ (README, Makefile, judge.bat, template)
Edit it under `student/` and release. These are *managed* files: the updater replaces them on every student's
computer when they change (the old copy goes to `Judge/.backup/_package/`), because students do not edit them.
The only files that are never replaced are the code files `Mock_KK/<n>/M<KK>-<n>.cpp` (created once, then the
student's own) and `Judge/progress.json`.

### 4f. Moving, replacing or re-titling problems (after 3.0)
Before you change problems.json in a release that moves, replaces or re-titles problems, save the problems.json of
the release students have as `tools/moves/problems_<that version>.json` (exact bytes:
`git show <commit>:problems/batch/problems.json`), and list every re-titled problem in `RENAMED` in
`tools/build_manifest.py` (otherwise a re-title counts as a replacement and the student's file goes to `old/`).

### 4g. The 3.0 move to one folder per problem (what the updater does once on a 2.x / 1.x package)
`manifest.json` has three views (format 3): the top level for the updaters before 1.9, `full` (a bootstrap view)
for the 1.9 - 2.x updaters, and `full_v3`, the real manifest. An old judge installs its view, which brings the new
judge.py and updater.py, restarts, and the new judge installs `full_v3` at once. Then every written `Mock_K/N.cpp`
moves to its problem's folder (`tools/moves/problems_2.1.json`); an old `Mock_1` ... `Mock_9` folder is removed when
nothing of the student's is left (its shipped Makefile, judge.bat and PDF go to `Judge/.backup/_package/`), else it
stays with `README_MOVED.txt`; `Mock_10` ... `Mock_15` are set folders again and only lose their empty starters.
The regression test "From the old layout" builds the 2.0, 1.4 and 1.2 packages from git and updates them.
3.1 regrouped the problems (15 sets × 6; 30 of the 120 left the sets): the same update moves each written file straight
to its 3.1 place by English title, or to `Mock_KK/old/<n>_<Title>.cpp` (KK, n = its old set and number) when its
problem left the sets. 2.1 and 3.0.0 were never released, so `tools/moves/problems_2.1.json` is the only moves file.

### 4e. A new zip for new students
```bash
python3 tools/build_dist.py                              # -> dist/Mock_Test.zip
gh release create v1.5 dist/Mock_Test.zip --title "Mock_Test v1.5"
```
The link <https://github.com/Petkub/C1_MOCK/releases/latest/download/Mock_Test.zip> always gives the newest
release. You only need a new release for new students (or new sets); existing students update themselves.

## 5. How the self-update works (so you can trust it)

- `Judge/updater.py` fetches `manifest.json` from `raw.githubusercontent.com/Petkub/C1_MOCK/main/`, compares the
  SHA-256 of every file in `Judge/`, downloads the changed ones to a temp folder, verifies each hash, compiles
  the new `.py` files and test-runs the new `judge.py --help`, and only then swaps them in. The old file is kept
  in `Judge/.backup/`.
- Outside `Judge/` it only replaces the managed files above and creates missing code files; it never deletes
  a student's file and never overwrites one. It moves written code files only to follow their problems (4f, 4g).
- It installs only a strictly newer version (an older or equal version on GitHub changes nothing).
- No network, a slow network (> 2 s), a bad hash, a strange path: it keeps the current version and says nothing.
  A failed update never stops a student from judging.
- Students with a zip from **before** the updater existed (before v1.2) must download the zip once; nothing can
  reach them otherwise.

## 6. Checking a student's problem report

- "The judge says I have the old version": ask them to run `python3 ../Judge/judge.py --update`. Its message says
  why it cannot update (e.g. a school firewall, or a macOS Python without certificates:
  `CERTIFICATE_VERIFY_FAILED` → run "Install Certificates.command" from the Python folder).
- "My correct code gets Runtime Error / Wrong Answer": ask for the problem, the test number and the lines printed
  under *First failure* (e.g. `your program crashed (signal 11 SIGSEGV: invalid memory access)` and the program's
  own stderr below it, such as `terminate called after throwing ... out_of_range`), plus any g++ warnings printed
  after "Compiled". Then run their
  file here: `python3 core/judge.py their.cpp K-N`. The judge compiles with `-O2`, which exposes uninitialised
  variables and out-of-bounds reads that pass on the student's own compile.
- To check the judge itself, run every official solution: they must all score 100
  (`python3 core/judge.py solution.cpp K-N`).

## 7. Things that go wrong, and the fix

| Symptom | Fix |
|---|---|
| CI red: "manifest.json is stale" | `python3 tools/build_manifest.py`, commit, push. |
| CI red: "every .in has an .out" | you added `NN.in` without `NN.out` (section 4a). |
| A pushed version is broken | `git revert HEAD`, bump `VERSION`, rebuild the manifest, push. Students roll forward to the fixed version; their `Judge/.backup/` also still has the previous files. |
| `build_dist.py` refuses to overwrite | it only replaces a `dist/Mock_Test` folder it made itself, so a student folder is never wiped; delete `dist/` by hand if you are sure. |
| Students on Windows see `?` boxes | they can use `--ascii`; the judge output must stay ASCII-safe. |

## 8. Never

- Edit `manifest.json` by hand, or commit without rebuilding it.
- Delete or rename a test that students already have (the updater never deletes; add a new one instead).
- Type an expected output by hand.
- Change the judge's exit codes, the manifest format or the updater's safety rules without updating the tests.
