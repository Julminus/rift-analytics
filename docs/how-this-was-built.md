# How this was built, and what checked it

Moved from the [README](../README.md#how-this-was-built), which has the short version.

[Claude Code](https://claude.com/claude-code), Anthropic's coding agent running Claude Opus,
wrote this repository from a written plan (not in the repository). Sessions S13 (the data
layer), S14 (SQL analytics), S15 (the model), S16 (the API) and S17 (the stack and the
load test) ran on 2026-12-09 and 10 in one Claude Code session started by hand in the evening, at the repository owner's request; S18 (the real 2026 data, the model re-trained on it and [`ANALYSIS.md`](../ANALYSIS.md)) ran on 2026-12-11 the same way. The team-strength model in the API ran on 2026-12-12, unattended overnight, from a one-paragraph brief, the drift check on 2026-12-13 the same way, and its v2 rule on 2026-12-14. Later commits, from 2026-12-15 to 21, added the registered 2027 test and its amendments, the page of pre-registered tests and the LEC test on 2025. All 150 commits up to `v0.1.0` (2026-12-21) carry a `Co-Authored-By: Claude Opus 5.5` trailer
and were made under the owner's git identity.

**What Claude wrote:** the code, the tests, the SQL, the notebook, [`ANALYSIS.md`](../ANALYSIS.md), the model and its card, the synthetic fixture
and its generator, the migration, the CI workflow, `compose.yaml`, the Dockerfile, the README and these pages.

The commits and CI runs can be checked on GitHub; the review rounds and the local checks come
from the build log, which isn't public.

**What checked it:** a fresh Opus reviewer read the finished code and found 14 issues
(1 high: one team row without a `gameid` made the whole file fail). A second fresh
reviewer read only the fixes and found 2 medium regressions in them (rows without a
participant id counted as duplicates of each other, and "unknown team" games dropped) and
4 low issues; 3 of the 4 low ones were fixed too, and the fourth is the repeated-row item
under [Limits](design-decisions.md#limits). Each fix has a test that fails on the code before it. S18 and its two
follow-ups (team strength and staleness in [`ANALYSIS.md`](../ANALYSIS.md), each with its
method committed in `docs/prereg-*.md` before it ran) each had a fresh Opus review and then
a second one of the fixes; they caught a blue-side claim the first draft overstated, a sign
written backwards and a scale mixed up, all corrected in the commits that follow them.
Those last fixes had no reviewer of their own, so on 2026-12-15 three more fresh Opus
reviewers read them (the second round's fixes for S13 to S18, and the last fixes of S18b to
S18l), each given the findings the fix was meant to address. Every fix held, and every number
they recomputed matched its results file. One test could not fail: the 100 x 100 teams page
under the 20,000-row budget costs 1,919 rows on the fixture's 18 teams, so it would have
passed at the old 10,000. It now charges the full page (`7251a76`), and a fresh review of
that commit found nothing of medium severity or higher. A later pass added the missing test
of S18k's season-batch floor and, as amendment 2 appended to the prereg, made the re-run
guard apply before every run, not only once a `forward-2027.json` exists (`c1bc940`). An
audit of those commits on 2026-12-19 tried the guards on purpose: a file git ignores in the
output folder didn't count, and a 2027 patch name like `x/../../y` made the run write outside
it on Windows. Amendment 3 closes both (`bdd08b2`), with a test for each and for four more
hand-made breaks of the guards that no test caught.
Before each commit, the staged files were exported to an empty folder,
installed from the lockfile and run through ruff, mypy (strict) and pytest against
Postgres (`scripts/verify_staged.sh`); CI runs ruff and mypy on Python 3.12 and pytest on 3.11
to 3.13, and loads the fixture twice through `docker compose`.

**What still needs a person:** [`ANALYSIS.md`](../ANALYSIS.md) is Claude's reading of the
numbers; nobody who watched these games has checked its commentary. Every number in it is
checked against the results files, not against the games.
