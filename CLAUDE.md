# Iron Log (WorkoutApp2) — notes for Claude Code

Single-file vanilla-JS PWA workout tracker. Owner: Dylan (uses it on iPhone, kg, comma decimals). A training partner and friends use it too.

- Live: https://dbarnard64.github.io/WorkoutApp2/WorkoutApp.html
- Repo: dbarnard64/WorkoutApp2, branch `main`
- Rollback copy: `previous.html` (written by CI on each publish)

## Source of truth

`src/WorkoutApp.html` — the whole app in one file. Dylan uploads it there.
`WorkoutApp.html` (repo root) is the **live** page, written only by CI after the upload passes its tests — never edit or upload over it directly. `previous.html` is the rollback copy CI writes on each publish.

Build stamp format `YYYY.MM.DD.N`, in `<meta name="build">`. Shown in Settings → Offline. Every upload must bump it: CI refuses a stamp that isn't newer than the live one, and phones are only offered newer builds.

## Tools

- `python tools/publish.py stage|check` — stage the upload as the live file (keeping the old one as previous.html), or report what's live vs uploaded
- `python tools/smoke.py src/WorkoutApp.html` — boot test then `tools/regress.py` (regression suite), in Chromium and WebKit (Safari's engine). `IRONLOG_ENGINES=chromium` runs one engine only.
- Screenshots: `tools/shots/<engine>/*.png` are the last published build's screens; a run writes `new/` beside them (gitignored). A difference is a warning only, and CI makes the new screens the baseline on publish.
- Playwright is needed locally: `python -m pip install playwright` then `python -m playwright install chromium webkit`
- `.github/workflows/deploy.yml` — on push to `main`: publish.py stage (stamp gate) → smoke + regress in both engines → screenshots become the baseline → commit the live `WorkoutApp.html`

## Workflow rules

1. Edit `src/WorkoutApp.html`. Update the build stamp.
2. Patch byte-exact: Python `bytes.replace()` with `assert b.count(old) == 1`. No line-number offsets. Never retype existing content by hand — escape sequences like `\u2014` inside JS strings get corrupted.
3. Before shipping: `node --check` on extracted JS, smoke + regress all green.
4. `sw.js` only caches the page if `</html>` sits within the last 200 bytes. Never append anything after `</html>`.
5. Service worker is stale-while-revalidate for the page: the phone opens the stored copy instantly and fetches a fresh one behind it. A new build is applied automatically if found in the first 3 s after launch, otherwise offered as a reload button. Only builds newer than the running one are offered (`buildNewer`). Non-page files are network-first.
6. Data lives in localStorage on the device. Any change to stored data shapes or name keys (`nn()` versioning) needs a one-time migration; never touch logged sets.
7. `persist()` is debounced 300 ms and flushed on pagehide/hidden (`saveNow`). Tests that seed localStorage and reload must let a pending save land first.
8. Storage layout (from 2026.12.08.3): `ironlog.v2` root (programs, settings, sessions, everything but weeks) + one `ironlog.v2.w.<week>` key per week, each packed with `packText`/`unpackText` (LZW, "LZ1<len>:" prefix; plain JSON also accepted). A save writes only keys whose JSON changed. `ironlog.v1` is the pre-migration single record, left frozen so a rollback build still finds a log; dropped only when storage is full. Unreadable weeks move to `ironlog.v2.bad.<week>`; an unreadable root blocks all saves. `ironlog.undo` + `.meta` hold the 7-day undo copy for restore / unit conversion / program delete. `rescue.html` carries its own copy of `lzUnpack`/`unpackText` — change both together.
9. PB/history indexes (`bestIndex`, `recordIndex`, `historyIndex`) are built from per-week parts cached by week JSON (`weekPart`); `forgetWeekText()` runs in `render`, `patch` and `persist`. `regress.py` cache_checks compares them against the original implementations.

10. Levels & ranks (from 2026.12.09.1, "The Forge"): XP is computed from the log by `progressState()` (cached per week via `weekPart('xp', ...)`) and never stored, so edits move the level both ways. Only `settings().xpSeen` (last stage celebrated) is saved. XP rules live in `XP`; level cost 1000 + 50L; a stage every 3 levels, 18 stages over 6 `RANKS`, prestige stars after. Hand-entered PBs earn nothing. Week bonus = 4th logged session in a calendar week. Medals (`medalState()`, 15 medals / 31 tiers) are computed the same way; `settings().medalSeen` ({id: tier}) is the only stored part. `progressState()` is memoized until `forgetWeekText()` — call it after mutating `S.log` directly in tests. `regress.py` xp_checks / medal_checks pin the rules.

11. Form library (from 2026.12.29.1): 3D demos of 682 lifts in `form/` (81 MB, loaded one lift at a time; see `tools/form3d/README.md`). `sw.js` keeps each file for good in its own cache `ironlog-form`, so after changing anything in `form/` bump `FORM_V` in the app. Which demo belongs to a lift: `S.log.forms` (the user's correction, keyed by `nn()`, "" = none fits), then `FORM_MATCH`, then an identical name; never guess, ask. A new `nn()` version must rekey `S.log.forms` too. The viewer (`#formbox`) lives outside `#app`, so `render()` never restarts it. `src/` alone is not enough to publish this: `form/` and `sw.js` must be on `main` as well.

12. Removed lifts (from 2027.01.01.2): a program lift keeps its entry with `rm` = date and its sets moved to `rmx`; an added or swapped-in lift (`...aN` slot) is replaced by `{rm, rmx: <whole entry>}`. Put back restores either. Anything that rewrites every stored set (like `convertAll`) must cover `rmx` too; anything that counts sets must not.

13. Build from muscles (from 2027.01.01.4): `MK` is the picker, 144 lifts sorted by hand into movement slots; a workout never uses a slot twice, has at most one lift that is hard on the lower back, and keeps Dylan's ranges (Heavy 6-10, Volume 10-15, Hybrid big lifts 6-10 and the rest 10-15, always 3-4 sets). `regress.py` muscle_checks pins these for every mix. Lifts already logged are used under the name they were logged with, so history and targets carry over. Body pictures are `form/b/`; only the last choices are stored (`settings().mk`). `PART` holds the parts of a muscle (upper chest, teardrop...): a chosen part comes first under its own heading, the rest of the muscle never outgrows it, and `MK_AREA` cuts the body picture down to it. Headings are written in capitals because the reader only keeps those wherever they stand; do not loosen the reader for it, stored programs are re-read on every launch. Swap on a lift in Train (from 2027.01.01.5) offers the same movement from `MK` (`swapSame`), so it is never empty for a lift that was never logged.

## Product rules (from Dylan)

- UI changes only unless he asks: don't change functionality or interactions without flagging and asking first.
- Current design is "Ember v2": amber accent, finished lifts dimmed grey, lifts-done ring in day card, numeral date picker, Big Shoulders Display font, no "Up next" banner, flat "fade up" buttons (no 3D/raised).
- Dark themes keep pure black backgrounds; light themes keep white.
- Rest timer must keep working but don't design around it.
- End each session with a commit name + description in the repo's established style.
