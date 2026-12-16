POSN Camp 1 - Mock Exam Judge
==============================
Requirements: Python 3.7+ and g++ in PATH (Linux / macOS / Windows; on Windows type python, not python3).
macOS: g++ is Apple clang without <bits/stdc++.h>; the judge adds include/ (a fallback header) automatically.

One folder per problem (since 3.0): Mock_04/5/M04-5.cpp (your code) and 5_<Title>.pdf (the
statement). A problem folder holds only these two files; Makefile and judge.bat are in the set folder.
Since 3.1 a set has 6 problems (3 hours, 600 points). From the old layout (Mock_3/5.cpp, 8 problems per set, before
3.1) the update moved your written files to their problems' new folders; a problem that left the sets keeps your
file in <set>/old/<n>_<Title>.cpp.
Do not rename the folders or the .cpp files: the judge finds the problem from them.

Inside a problem folder (e.g. Mock_04/5):
  python3 ../../Judge/judge.py            judge this problem                 (or Ctrl+Shift+B in VS Code)
Inside a set folder (e.g. Mock_04):
  python3 ../Judge/judge.py               judge the whole set                (also: make, judge)
  python3 ../Judge/judge.py 5             judge problem 5                    (also: make 5, judge 5)
Anywhere:
  python3 <path>/Judge/judge.py FILE.cpp  the problem comes from the file's name (M04-5.cpp) or its folder (.../5/)
  python3 <path>/Judge/judge.py my.cpp 4-5    judge any file as set 4, problem 5

From the Judge folder (or use ../Judge/judge.py from a set folder):
  python3 judge.py --list                 list all 15 sets and their problems, with their folders and code file names
  python3 judge.py --set 3                show set 3
  python3 judge.py --set 3 FOLDER         judge a whole set (FOLDER laid out like a set folder)

Options: --tl SECONDS  --ml MB (default 64)  --diff N  --stop  --ascii  --no-color
Test data: problems/batch/<set folder>/P/*.in|out (the first 3 to 6 tests are the samples shown in the statement);
  P/manifest.json lists the tests of the problem (older test files left in the folder are not used).
Windows: VS Code's Ctrl+Shift+B runs judge.cmd (uses the py launcher if installed, else python).
Programs are compiled in Judge/.build/ (removed after the run), never in the set or problem folder.
Updates: the judge updates itself from GitHub when online (checked at most once every 10 minutes; your .cpp files
are never changed or deleted). When an update moves a problem, your written file moves with it; when it replaces a
problem, your file goes to <set>/old/<n>_<OldTitle>.cpp; the judge prints every move.
Force a check: make update (Windows: judge update) in a set folder,
  or the long form: python3 ../Judge/judge.py --update   (version shown in the header box)
If an update fails, the judge says why in one line and judges with the installed version: run make update later
(on a faster network, or after closing a PDF that is open). Files already downloaded are kept for the next try.
  python3 ../Judge/judge.py --repair   like --update, and re-checks every installed file (slower: reads them all)
