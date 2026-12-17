# C1_MOCK: POSN Camp 1 Practice Judge

A terminal judge that students run on their own machines to practice for the POSN Computer Olympiad (Camp 1, fundamental
contest: since 3.1 15 sets x 6 problems, 3 hours, 600 points; 15 x 8 up to 2.0).
Since 3.0 the student package has one folder per problem, like C2_MOCK / C2_PRACTICE: `Mock_03/5/M03-5.cpp` + `5_<EnglishTitle>.pdf`
(names in `tools/layout.py`). Sources: the private, local-only `../C1_MOCK_SRC` (never push it to a public repo) holds
all 128 problems (statement.typ, sol, brute, naive, gen, editorials; 90 in the sets, 38 `"bank": true`, not shipped).
`python3 build.py all` there verifies every output and exports into this repo: `problems/batch/` (tests, each problem's
tests `manifest.json`, problems.json, sets.json; the set folders are rewritten from scratch) and `student/Mock_KK/`
(set PDF with cover, problem PDFs; stale slot folders removed). Never edit test data or PDFs here by hand.
`tools/split_pdfs.py` (cut each problem's page from the set PDF) was removed in 3.1: problems now span several pages
and their PDFs come from C1_MOCK_SRC.
Sibling repo `C2_MOCK` is the Camp 2 judge (same structure); fix shared bugs in both.
Today it judges batch problems (`judge.py`). We are adding interactive and communication problems,
and it updates itself from this GitHub repo so bugs can be fixed without re-sending zip files.

## Hard constraints (never break these)

1. **Python 3.7+ standard library only.** No pip packages. Students have Python and g++, nothing else.
2. **Student machines run Windows, macOS and Linux.** Every change must work on all three.
   Use `os.name == "nt"` guards like `judge.py` does. Never assume `/tmp`, `fork`, `resource`, or bash.
3. **Never touch student code.** The updater writes only files listed in `manifest.json`: inside `Judge/`,
   plus the managed package files students do not edit (PDFs, Makefile, judge.bat, READMEs, `.vscode/`) and
   missing code files `Mock_<KK>/<n>/M<KK>-<n>.cpp`. It never overwrites or deletes a student's `.cpp` or
   `progress.json`; the only thing it does with a written `.cpp` is move it once to follow its problem
   (`moves`, by English title; a replaced problem's file to `Mock_<KK>/old/`; the 3.0 move from `Mock_K/N.cpp`).
4. **Never delete files the updater does not own.** No "wipe and reinstall" step, ever.
5. **Fail safe.** If the network is down or too slow, a file is locked or a hash does not match, keep the current
   version (what is already verified stays for the next try), say why in one line, and judge as usual. A broken
   update must never stop a student from judging. (C1 before 4.3.0 / 3.2.0: 2 s per network operation and silent; in C2 this
   kept C2_PRACTICE students on 4.5.1 from ever getting 4.6.1; see "Slow networks" below.)
6. **Do not change the existing look.** New commands reuse `Style`, `box`, `rule`, `bar`, `compile_source`
   and the scoring functions from `judge.py` so everything feels the same (verdict table, score bar).
7. **Output is English, ASCII-safe.** Keep the `--ascii` and `--no-color` fallbacks working.

## Repo layout

```
C1_MOCK/
  CLAUDE.md
  core/                         # what students get inside Judge/
    judge.py                    # batch judge (existing, keep working)
    interactive_judge.py        # interactive problems (prototype exists)
    communication_judge.py      # TODO: IOI-style manager + stub
    updater.py                  # self-update from GitHub (manifest + SHA-256), see below
    report.py                   # results to the teacher, code copies (same file in all four packages)
    config.json                 # report endpoint (DumbBot /api/report; empty = off)
    include/bits/stdc++.h       # macOS fallback header
  problems/
    batch/Mock_KK/N/*.in|out    # Mock_01 ... Mock_15, N = 1 ... 6
    batch/Mock_KK/N/manifest.json   # the problem's tests (C1_PRACTICE format, all shipped): the judge runs exactly these,
                                    # so old test files the updater left in a reused folder are ignored (3.1)
    batch/problems.json         # the 90 set problems: id -> title, en, dir (Mock_KK/N), samples (no tier, no subtasks
                                # since 3.1; the judge still reads optional tier / subtasks / ml)
    batch/sets.json             # set K -> dir (Mock_KK), list of 6 problem ids (bank ids, not 100*K+N); no cover fields
    interactive/<name>/{problem.json, interactor.cpp, tests/NN.in}
    communication/<name>/{problem.json, manager.cpp, stub/, tests/}
  student/                      # student-side files outside Judge/ (copied by build_dist.py)
    README.txt, Guide.pdf (the student guide since 3.3.2; source C1_MOCK_SRC lib/guide.typ), .vscode/, Mock_KK/Mock_KK.pdf, Mock_KK/<n>/<n>_<Title>.pdf (both from C1_MOCK_SRC)
    set_files/{Makefile, judge.bat, template.cpp}   # Makefile, judge.bat in every set folder; template.cpp (empty)
                                                    # -> Mock_KK/<n>/M<KK>-<n>.cpp
  samples/                      # known-verdict programs used as regression tests
    batch/primes_ok.cpp, primes_offbyone.cpp, primes_loop.cpp, primes_crash.cpp, primes_syntax.cpp
    interactive/guess_ok.cpp, guess_noflush.cpp, guess_linear.cpp, guess_crash.cpp
    expected.json               # {"batch/primes_ok.cpp": {"problem": "5-2", "verdict": "AC", "score": 100}, ...}
                                # (5-2 = Twin, Cousin and Sexy Primes since 3.1; 1-3 before)
                                # verdict: AC/WA/TLE/RE/MLE/CE (first failing test); "score" optional (runs all tests)
  tools/
    build_manifest.py           # writes manifest.json (VERSION + SHA-256 of every file in Judge/); --check for CI
    build_dist.py               # builds the student zip (Mock_Test/ layout with Judge/ and the problem folders)
    layout.py                   # the package's names; judge.py / updater.py hold the same rules (regression compares)
    moves/problems_2.1.json     # problems.json of every release before 3.0 (1.0 - 2.1, it never changed); files follow
                                # by title. 2.1 and 3.0.0 were never released (origin/main went 2.0 -> 3.1.0), so
                                # 3.1 needs no moves file of its own; save the 3.1 problems.json before the next regroup
    retired.json                # every shipped version of Mock_K/{Makefile, judge.bat, Mock_K.pdf}, K = 1-9
    legacy_manifest.json        # the last manifest the updaters before 1.9 read (never edit)
  tests/                        # run_regression.py, report_tests.py (shared with C2), windows_update.py
    run_regression.py           # runs every sample, compares verdicts with expected.json
  .github/workflows/ci.yml      # matrix: windows-latest, macos-latest, ubuntu-latest, ubuntu-22.04 + Python 3.7
  .github/workflows/windows-update.yml  # tests/windows_update.py: a real update on Windows (locks, slow network)
  VERSION                       # e.g. 1.0; bump it with every change students should get
  manifest.json                 # generated by build_manifest.py, committed, served by GitHub raw; do not edit by hand
```

Student-side layout (what `build_dist.py` produces): `Mock_Test/Judge/` = `core/` + `problems/`, and per set
`Mock_Test/Mock_03/{Mock_03.pdf, Makefile, judge.bat, 1/ ... 6/}`; a problem folder holds exactly its code file
(`5/M03-5.cpp`, the student's) and its PDF. Programs compile in `Judge/.build/`. The judge finds the problem from the
file name (`M03-5.cpp`) or its folder. The repo layout is **not** the student layout.
`judge.py` finds batch data in the first existing of `Judge/problems/batch/` (student package),
`../problems/batch/` (repo, run from `core/`) and `Judge/tests/` (older zips, JSON files next to judge.py).

## Judging rules (batch)

- Compile: `g++ -O2 -std=c++17 -Wall -Wno-sign-compare -Wno-char-subscripts` (Windows: `-static`, 256 MB stack).
  Warnings are shown after "Compiled" (a count in set mode); they do not change the verdict.
- Limits: time `--tl` (default 1 s, hard kill at 2x+0.5 s), memory `--ml` (default 64 MB, the statements;
  `"ml"` in `problems.json` per problem). Memory = the program's peak resident size, read every millisecond while
  it runs (`/proc/<pid>/status VmHWM` on Linux, `proc_pid_rusage` on macOS, `GetProcessMemoryInfo` after exit on
  Windows); `ru_maxrss` of the child (`exited_peak`) only as a last check after the exit, because it includes the
  judge's own Python image before exec: used when it is clearly above the judge's own peak and above the readings
  (a program can grow after the last reading). On macOS the reading is `max(ri_phys_footprint,
  ri_lifetime_max_phys_footprint)`; never compare it with `ri_resident_size`, which counts shared pages too (that
  check threw away nearly every reading and made a 200 MB program AC now and then on CI).
  Verdicts in order: MLE, TLE (killed), WA (output over 64 MB), RE (exit code != 0), TLE (slow), AC/WA.
- The last 8 KB of the program's stderr are kept; after an RE the last 5 lines are shown (exception text, assert).
- Samples for the regression suite: `*_mle.cpp`, `*_throw.cpp`, `*_warn.cpp` next to the AC/WA/TLE/RE/CE ones.

## Interactive protocol (already implemented, keep compatible)

- Interactor is called as `interactor <input-file> <output-file>` and talks to the student on stdin/stdout.
- Exit code: `0` OK, `1` Wrong Answer, `2` Presentation Error (treated as WA), `3` judge failure.
  One line on stderr is the message shown to the student. This matches testlib.
- The judge relays the pipes and records the conversation, so failures show a `you` / `judge` transcript.
- A student program that hangs while the judge waits gets a flush hint
  (`cin.tie(0); ios::sync_with_stdio(0);` disables the automatic flush; the course template has it).
- Times are wall-clock on the student's machine: fine for practice, not for ranking.

## Communication problems (next, design before coding)

Manager process + one or more student processes linked by pipes, with a stub/grader header the
student includes. Reuse the pipe relay and transcript code from `interactive_judge.py`.
Propose the design and wait for approval before writing it.

## Reports to the teacher (`core/report.py`; first design `C2_PRACTICE_SRC/plans/GRADER_DESIGN.md`, Apps Script era)

- `core/report.py`, `tools/fake_report_server.py` and `tests/report_tests.py` are **the same file** in C1_PRACTICE,
  C1_MOCK, C2_PRACTICE and C2_MOCK (the regression compares them when those repos are next to this one; so is
  `tools/bot_index.py`): change all four. judge.py gives
  report.py a `report.Package` (`report_package()`: pid -> problem label, slot path, title, set, set_kind).
- Only an installed package reports (`Judge/manifest.json`, `report_ready()`), never `core/judge.py` in the repo.
  Endpoint: `core/config.json` "endpoint" (DumbBot `https://dumbgrader.petkub2543.workers.dev/api/report` as in C2,
  since C1_PRACTICE 4.3.0 / C1_MOCK 3.2.0; empty = no reports, no question);
  `JUDGE_REPORT_URL` overrides it (`off`; `http://127.0.0.1:PORT/` for tests). The regression sets
  `JUDGE_REPORT_URL=off` and `STUPIDGRADER_HOME` (a temp folder) so no test touches the real server or the real login file.
- Login file shared by all four packages (one student code per person for C1 and C2): `~/.config/stupidgrader/student.json` (Windows `%APPDATA%\stupidgrader\`),
  `Judge/.student` overrides it; `Judge/.outbox.jsonl`, `Judge/.report_state.json` (dot files: never shipped or
  touched by the updater). The first judged run asks only in a terminal that can type (code, then two consents).
- After the score (not with `--stop`, not for a CE or an empty file): one event to the outbox, then every waiting event
  is POSTed, at most 3 s, after the result is printed. DumbBot answers the POST itself (the Apps Script server
  answered with a 302, which urllib follows; report.py's comments still say so).
  Every report entry point in judge.py catches its own errors: judging must never be slower or break.
- `--pull` / `--restore` never overwrite written code: a different version goes to `<set folder>/old/<slot>_cloud_<date>.cpp`
  (`_backup_`). The server is DumbBot (private repo C2_BOT, `POST /api/report` in `src/index.ts`, same protocol).
  The old Apps Script server (Code.gs, its node tests, the setup guide) in `C2_PRACTICE_SRC/tools/apps_script/`
  is history.

- Package ids: `c1-practice` / `c1-mock` (C2: practice / mock). `bot_index.json` (tools/bot_index.py, written by
  build_manifest.py) is the bot's problem list, never in the manifest; progress is in `Judge/progress.json`.

## Self-update (implemented: `core/updater.py`, hooks in `judge.py`)

- Hosting is GitHub raw: `https://raw.githubusercontent.com/Petkub/C1_MOCK/main/` is the one
  constant (`BASE_URL` in `updater.py`; `REPO` differs between C1_MOCK and C2_MOCK). HTTPS only; the env var
  `JUDGE_UPDATE_URL` may point at `http://127.0.0.1:PORT/` for tests. `JUDGE_NO_UPDATE=1` disables checks
  (set by the regression tests and by the judge when it restarts after an update).
- `judge.py` is the entry point students already have (Makefile, judge.bat, VS Code tasks), so there is no
  separate launcher: `judge.py` imports `updater.py`, calls `updater.check()` at start-up (at most once every 10 minutes,
  stamp file `Judge/.update_check`), and after an update re-runs itself with the same arguments.
- `check()`: probe `VERSION` (a few bytes, `PROBE_TIMEOUT` 3 s, one try: offline ends here at once; an automatic
  check of an up-to-date package ends here too, without the full manifest) -> fetch `manifest.json` (`TIMEOUT`
  15 s per network operation, `TRIES` 3, also for bundles and files) -> compare hashes (files whose hash equals the
  installed `Judge/manifest.json` entry are trusted without re-reading, also with `--update`; only `--repair` and
  `python3 updater.py` re-read every file; existence comes from one directory walk, `listing`) -> download the
  changed files into `Judge/.update_tmp/` (each saved as soon as it is verified) -> verify every SHA-256, `compile()`
  every `.py`, run the new `judge.py --help` -> only then `os.replace` them in (data first, `judge.py` last), old files
  to `Judge/.backup/` -> write the new `Judge/manifest.json` -> write the stamp. Any failure: keep the current version
  and the verified downloads in `Judge/.update_tmp/` (the next try goes on; removed after 7 days), no stamp, and
  `Result.message` says why in one line (`explain`), which the judge prints (also for Ctrl+Shift+B).
- Retired PDFs: a problem PDF is named after its English title, so a re-titled problem gets a new PDF name and
  the new manifest no longer lists the old one. The updater moves the old PDF to `Judge/.backup/_package/` only when
  its bytes are exactly what it installed (the hash in the installed `Judge/manifest.json`) and the new manifest
  manages another PDF in the same problem folder (`plan_retired`, `retire`). No list of old names is needed; a file
  with other bytes stays.
- Versions: `check()` installs a release only when its `version` is **strictly newer** (`version_key`: numbers,
  4.10 > 4.9, 4.1 = 4.1.0). An older release never replaces a newer package (e.g. a build from a branch: before this
  rule a 4.0.0 on GitHub turned such a package back, retiring its PDFs), the same version is left alone, and a forced
  check of the same version only repairs missing or damaged files whose hash in the release is the installed one
  (`installed_view`). So every release must bump `VERSION`. Regression: `test_versions` (newer / same / older), and
  `test_future_update` serves `next_version(VERSION)`.
- Slow networks (field bug 2026-12-13, C2_PRACTICE students on 4.5.1 / C2_MOCK 7.x never updated; ported to C1 2026-12-17; regression `test_update_resilience`):
  `--update` printed nothing while it re-hashed all ~23,000 files of C2_PRACTICE (about 50 s at 2 ms a file, minutes on Windows with
  Defender or WSL's /mnt/c); 2 s per network operation failed on slow links (5 of 6 tries at 2 Mbit/s with a
  router queue) and always when the manifest's first byte took > 2 s; the stamp was written before the check, so a
  Ctrl+C blocked the next 10 minutes; failures were silent. Now: progress lines through `progress(text, done)`
  ("Comparing files ... n/N", "Downloading Judge vX ... MB (n/N)", one line rewritten in a terminal); a package file
  another program holds open (Windows: a PDF in a viewer) is skipped (`Locked`): the rest is installed, the update
  fails naming it and the next run finishes it; `move` retries a moment for virus scanners; downloads stop at once
  on Ctrl+C or a failure (`STOP`, `each_done`). `check()` keeps working with an older judge.py (no `progress`).
- Paths: only `Judge/`-relative, no absolute, no `..`, no `\`, no leading `.`, never `manifest.json` /
  `progress.json`. Outside `Judge/` only two kinds, each matched by a strict regex in `updater.py`:
  *managed* files students do not edit (`Mock_KK/Mock_KK.pdf`, `Mock_KK/<n>/<n>_<Title>.pdf`, the set folder's
  `Makefile` and `judge.bat`, `README.txt`, `Guide.pdf`, `Progress.md`, `.vscode/*.json`) are replaced when their
  hash changes (old copy in `Judge/.backup/_package/`); *create-only* files (`Mock_KK/<n>/M<KK>-<n>.cpp`) are added
  only when missing. A `.cpp` can never be managed. Nothing is ever deleted (a re-titled problem's old PDF is
  retired to `Judge/.backup/_package/` only when its bytes are the installed ones).
- Only a strictly newer version is installed (version_key: 3.10 > 3.9, 3.0 = 3.0.0).
- Format 3 (3.0, the move to one folder per problem): the top level is the legacy view for the updaters before 1.9,
  `full` a bootstrap view for the 1.9 - 2.x updaters (their path rules reject the new folders), `full_v3` the real
  manifest. An old judge installs its view (new judge.py + updater.py, `"bootstrap": true`), restarts, and the new
  judge's `finish_bootstrap()` installs `full_v3` at once; then `follow_moves()` moves the written `Mock_K/N.cpp`
  files (`tools/moves/`) and `tidy_old_folders()` tidies the old folders: `Mock_1` ... `Mock_9` are removed only when
  nothing of the student's is left (shipped files, by `retired` hashes, go to `Judge/.backup/_package/`), else they
  get `README_MOVED.txt`; `Mock_10` ... `Mock_15` are set folders again and lose only their empty starters.
  Only an empty file or the exact template (its `#include <bits/stdc++.h>` / `using namespace std;` lines + the
  untouched main()) is a starter (`is_starter`, strict since 3.1.2: a comment or function above main() is code).
  Regression "From the old layout" updates real 2.0, 1.4 and 1.2 packages built from git (CI checks out the full
  history), with written files in kept, moved and removed problems (pinned targets `PINNED_31`) and a 2.0 package with
  all 120 files written (each ends at its new place or in `old/`, byte for byte).
- 3.1 (C1_EASY Phase 2: 15 sets x 6, regrouped): the same format 3 manifest; the moves from 1.x / 2.0 go straight to the
  3.1 places (`moves` by English title from `problems_2.1.json`; the 30 problems that left the sets park the written
  file in `Mock_<old K, 2 digits>/old/<n>_<Title>.cpp`). Slots 7 and 8 no longer exist: their old empty starters go,
  their old test folders in `Judge/problems/batch/Mock_1x/7|8/` stay unused (the updater never deletes).
- An update stopped half-way (fix 2026-12-18, `moves_due` / `forget_moves`, the same code in all four packages): when
  a package file is locked after the Judge files are in, the previous release's manifest stays installed, and an
  updater before the fix still wrote the backed-up problems.json's hash into `Judge/.moves_done`, so the finished
  update skipped its moves for good. Now `follow_moves` neither moves nor records until the installed manifest lists
  the installed problems.json, and the run that installs a new manifest first drops that hash when the replaced
  manifest lists the backed-up problems.json itself (its moves have not run on this layout yet). Regression
  `test_interrupted_moves`: a normal update as the reference, the same update stopped by a locked file in this
  updater and in the last release's (`RELEASED_UPDATER`), each finished by one normal run, and a later release with
  the same problems.json (no second moves).
- Only an installed package updates (`Judge/judge.py` and `Judge/manifest.json` exist); `core/` in the repo never.
- `--update` forces a check and prints the result; `--repair` also re-reads every installed file; `--no-update` skips it; the header box shows `Judge vX.Y`
  (from `Judge/manifest.json`). Recovery when `judge.py` itself is broken: `python3 ../Judge/updater.py`.
- Manifest format (version in `tools/build_manifest.py`): `version`, `sources` (Judge/ prefix -> repo folder),
  `files` (Judge/ path -> sha256), `managed` and `create_only` (package path -> [sha256, repo path]).
- Speed: GitHub raw answers one file in about 0.3 s, so an updater that fetches files one
  by one needs minutes for a new set of problems (v3.0 of C1_PRACTICE: ~1,950 files, ~11 minutes, and one slow
  request aborted all of it). The updater therefore downloads in parallel (`WORKERS`), retries each file (`TRIES`),
  fetches one `bundles/<folder>.zip` per problem folder when it needs many of its files (every member is still
  checked against its own sha256 in `files`), and prints "Downloading ..." for big updates.
  `build_manifest.py` writes the bundles (deterministic zips, rewritten only when their content changes) and
  `manifest.json` lists them under `bundles`. Commit `bundles/` with the manifest.
- Legacy view (since the fast updater): `tools/legacy_manifest.json` is the last manifest the one-file-at-a-time
  updaters understood. The top level of `manifest.json` is a legacy view (that release's unchanged entries plus
  the new `judge.py` and `updater.py`). Since 3.0 the real manifest is `full_v3` and `full` is a bootstrap view
  (format 3, below/above); the updater writes the `full_v3` part as `Judge/manifest.json`. Keep `legacy_manifest.json`; never edit
  it. The regression test "From the old layout" updates real 2.0, 1.4 and 1.2 packages built from git (their own old updaters).

## Releasing a change to students

1. Make the change, add a sample/test, run `python3 tests/run_regression.py`.
2. Bump `VERSION`, run `python3 tools/build_manifest.py`, commit both with the change, push.
   CI fails if `manifest.json` is stale. Students get the new files on their next judge run (GitHub raw caches
   for up to 5 minutes; a forced `--update` adds `?t=<time>` to every URL to skip that cache).
3. For new students: `python3 tools/build_dist.py` and publish `dist/Mock_Test.zip` (GitHub Release).

## Commands

```
python3 tests/run_regression.py          # must pass before every commit
python3 tools/build_manifest.py          # after changing anything under core/, problems/ or student/ (and bump VERSION)
python3 tools/build_manifest.py --check  # CI: fails if manifest.json is stale
python3 tools/build_dist.py              # build dist/Mock_Test/ + dist/Mock_Test.zip (--out DIR, --no-zip)
python3 core/judge.py samples/batch/primes_ok.cpp 5-2      # judge one file from the repo (set 5, problem 2)
cd ../C1_MOCK_SRC && python3 build.py all  # re-export test data, problems.json, sets.json and the PDFs (teacher side)
python3 core/interactive_judge.py guess samples/interactive/guess_ok.cpp
```

## Working rules for Claude Code

- Before changing `judge.py`, run the regression tests; after changing it, run them again.
- Add a sample program + expected verdict for every new behaviour or bug fix.
- Keep functions small and readable, in the same style as `judge.py`. No new dependencies.
- If a change cannot be verified on Windows locally, say so and rely on the CI matrix.
- Ask before: changing the manifest format, the exit-code protocol, or the safety rules of the updater.
