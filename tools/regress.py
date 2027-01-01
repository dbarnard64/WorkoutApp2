#!/usr/bin/env python3
"""Behaviour regression checks for the Iron Log build.

smoke.py proves the app boots. This proves the things people actually do still
work: logging sets, ghost values, drop sets, menus, day swipe, search, themes
and the custom colours, the session sheet, and the wording of counts.

It runs against the built-in sample program with the clock pinned to
Wed 4 Nov 2026 (week 2 of 8, Tom Platz Leg Day), so results don't depend on
the day CI happens to run.

    python3 tools/regress.py http://localhost:8000/WorkoutApp.html

smoke.py calls run() after its boot check, once per browser engine (Chromium,
and WebKit - the engine behind Safari on every iPhone). Any failure stops the
deploy. Screenshot differences are warnings only: they flag a changed look on
the run page without blocking a deliberate redesign.
"""

import base64
import gzip
import json
import os
import re
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))

CLOCK = """(() => { const _D = Date; const OFF = new _D('2026-11-04T10:00:00').getTime() - _D.now();
  class D extends _D { constructor(...a) { if (a.length === 0) super(_D.now() + OFF); else super(...a); }
    static now() { return _D.now() + OFF; } }
  window.Date = D; })();"""

SWIPE = """(dx) => { const h = document.querySelector('.dayhead'); const r = h.getBoundingClientRect();
  const x0 = r.left + r.width / 2, y0 = r.top + 40;
  /* a plain event carrying touch fields: WebKit will not let a page construct Touch */
  const mk = (x, y) => ({identifier: 1, target: h, clientX: x, clientY: y, pageX: x, pageY: y, screenX: x, screenY: y});
  const fire = (type, touches, changed) => { const e = new Event(type, {bubbles: true, cancelable: true});
    Object.defineProperty(e, 'touches', {value: touches}); Object.defineProperty(e, 'changedTouches', {value: changed});
    Object.defineProperty(e, 'targetTouches', {value: touches}); h.dispatchEvent(e); };
  fire('touchstart', [mk(x0, y0)], [mk(x0, y0)]);
  fire('touchend', [], [mk(x0 + dx, y0)]); }"""


STATE = """JSON.stringify({ p: S.programs, a: S.activeId, l: S.log, o: Object.keys(S.log.weeks) },
  (k, v) => (k === 'ggRun' && v && typeof v === 'object' && !Object.keys(v).length ? undefined : v))"""


def first_diff(a, b, path=""):
    """where two JSON values first differ, for a readable failure"""
    if type(a) != type(b) or not isinstance(a, (dict, list)):
        return None if a == b else "%s: %r -> %r" % (path or "/", str(a)[:60], str(b)[:60])
    if isinstance(a, list):
        if len(a) != len(b):
            return "%s: %d items -> %d" % (path, len(a), len(b))
        pairs = [(str(i), a[i], b[i]) for i in range(len(a))]
    else:
        if list(a) != list(b):
            return "%s: keys %s -> %s" % (path, list(a)[:5], list(b)[:5])
        pairs = [(k, a[k], b[k]) for k in a]
    for k, x, y in pairs:
        d = first_diff(x, y, path + "/" + k)
        if d:
            return d
    return None


CLEAR = "Object.keys(localStorage).filter((k) => k.indexOf('ironlog') === 0).forEach((k) => localStorage.removeItem(k));"


class Checks:
    def __init__(self, engine="chromium"):
        self.failed, self.passed, self.warnings = [], 0, []
        self.engine = engine

    def warn(self, what):
        self.warnings.append(what)

    def ok(self, cond, what):
        if cond:
            self.passed += 1
        else:
            self.failed.append(what)


def fresh(browser, url, touch=False):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=touch)
    pg = ctx.new_page()
    pg.add_init_script(CLOCK)
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.dismiss())
    pg.goto(url, wait_until="load")
    pg.wait_for_timeout(900)
    pg.evaluate("setSetting({autoRest:false}); render()")
    # let that save land: the app flushes a pending save when the page is left,
    # which would otherwise overwrite data a check seeds before reloading
    pg.wait_for_timeout(400)
    return ctx, pg, errs


# iOS sometimes cancels the touch, and its end event can carry the start point:
# the move events are what tell the real distance
SWIPE_IOS = """(a) => { const h = document.querySelector('.dayhead'); const r = h.getBoundingClientRect();
  const x0 = r.left + r.width / 2, y0 = r.top + 40;
  const mk = (x, y) => ({identifier: 7, target: h, clientX: x, clientY: y, pageX: x, pageY: y, screenX: x, screenY: y});
  const fire = (type, touches, changed) => { const e = new Event(type, {bubbles: true, cancelable: true});
    Object.defineProperty(e, 'touches', {value: touches}); Object.defineProperty(e, 'changedTouches', {value: changed});
    Object.defineProperty(e, 'targetTouches', {value: touches}); h.dispatchEvent(e); };
  fire('touchstart', [mk(x0, y0)], [mk(x0, y0)]);
  for (let i = 1; i <= 5; i++) { const t = mk(x0 + a.dx * i / 5, y0 + a.dy * i / 5); fire('touchmove', [t], [t]); }
  fire(a.cancel ? 'touchcancel' : 'touchend', [], [mk(x0, y0)]); }"""


def css(pg, name):
    return pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('%s').trim()" % name).upper()


def open_card(pg, i):
    pg.locator(".card").nth(i).locator(".card-top").click()
    pg.wait_for_timeout(120)
    return pg.locator(".card:has(.detail)")


def log_set(pg, card, i, w=None, r=None):
    if w is not None:
        card.locator('input[data-in=w][data-i="%d"]' % i).fill(w)
        card.locator('input[data-in=r][data-i="%d"]' % i).fill(r)
        # auto-tick fires 700 ms after typing stops; on a slow runner it could land
        # before the tap below and the tap would then untick the set
        pg.evaluate("clearTimeout(tickTimer)")
        card.locator('input[data-in=r][data-i="%d"]' % i).press("Tab")
    pg.locator(".card:has(.detail) .setrow .disc").nth(i).click()
    pg.wait_for_timeout(100)


def train_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    c.ok(pg.locator(".dayhead .eyebrow").inner_text().upper().startswith("TODAY"), "opens on today")
    c.ok(pg.locator(".upnext").count() == 0, "no Up next banner")
    c.ok(pg.locator(".nag").count() == 0, "backup reminder is off the Train screen")
    c.ok(pg.locator(".dhside .ring").count() == 1 and pg.locator(".dhside .dmore").count() == 1, "ring + day menu in the day card")
    c.ok(pg.locator(".card").nth(0).locator(".discs").is_visible() is False, "collapsed lifts are summary pills")
    card = open_card(pg, 0)
    c.ok(pg.locator(".card:has(.detail) .setrow .disc").count() == 6, "each set row has its disc")
    c.ok(pg.locator(".card:has(.detail) .droppill").count() == 6 and pg.locator(".card:has(.detail) .cprog").count() == 1,
         "an open lift keeps a drop tag per set and its progress bar element")
    log_set(pg, card, 0, "100", "8")
    c.ok("on" in pg.locator(".card:has(.detail) .setrow .disc").nth(0).get_attribute("class"), "row disc logs a set")
    d2 = pg.locator(".card:has(.detail) .setrow .disc").nth(1)
    c.ok(d2.get_attribute("data-sw") == "100", "next set carries the ghost value")
    d2.click(); pg.wait_for_timeout(100)
    c.ok(pg.locator('.card:has(.detail) input[data-in=w][data-i="1"]').input_value() == "100", "ghost tap writes the weight")
    pg.locator(".card:has(.detail) .setrow .disc").nth(1).click(); pg.wait_for_timeout(100)
    c.ok("on" not in pg.locator(".card:has(.detail) .setrow .disc").nth(1).get_attribute("class"), "untick clears a set")
    pg.locator('.card:has(.detail) [data-act=drop-add][data-i="2"]').click(); pg.wait_for_timeout(100)
    c.ok(pg.locator(".card:has(.detail) .setrow.drop").count() >= 1, "drop set adds")
    for i in range(1, 6):
        if "on" not in pg.locator(".card:has(.detail) .setrow .disc").nth(i).get_attribute("class"):
            log_set(pg, card, i)
    c.ok(pg.locator(".ring b").inner_text() == "1/9", "ring counts finished lifts")
    pg.locator(".card:has(.detail) .card-top").click(); pg.wait_for_timeout(100)
    c.ok(pg.locator(".card").nth(0).locator(".count").inner_text().startswith("6/6"), "a done lift reads 6/6 on its right")
    pg.click("[data-act=daymenu]"); pg.wait_for_timeout(100)
    c.ok(pg.locator(".dmenu [data-act=reorder-on]").count() == 1, "day menu opens")
    c.ok(pg.locator(".dmenu [data-act=dayswap-open]").count() == 1 and pg.locator(".dmenu [data-act=day-clear]").count() == 1,
         "swap day and fresh day live in the day menu")
    c.ok(pg.locator(".list > .dash, .copylast").count() == 0 and pg.locator(".addlink[data-act=addex-open]").count() == 1,
         "the bottom of the day is just + Add an exercise and Finish")
    pg.click(".dmenu [data-act=clear-day]"); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("dayProgress(currentDay()).done") == 6, "dismissed clear keeps the log")
    pg.reload(); pg.wait_for_timeout(900)
    c.ok(pg.evaluate("dayProgress(currentDay()).done") == 6, "log survives a reload")
    # finish -> session sheet -> wording
    pg.locator("[data-act=finish]").first.click(); pg.wait_for_timeout(200)
    pg.locator("[data-act=log-session]").click(); pg.wait_for_timeout(200)
    pg.click(".dock button >> nth=2"); pg.wait_for_timeout(150)
    pg.click(".tile[data-p=calendar]"); pg.wait_for_timeout(200)
    pg.click("[data-act=sess-open]"); pg.wait_for_timeout(250)
    c.ok(pg.locator(".ssex").count() == 1 and pg.locator(".ssrow.on").count() == 6, "session sheet lists the logged sets")
    whole = pg.evaluate("document.body.innerText")
    c.ok(not re.search(r"\b1 (sets|days|weeks|lifts|exercises)\b", whole), "no '1 sets' style wording")
    c.ok(errs == [], "no page errors on Train (%s)" % "; ".join(errs[:2]))
    ctx.close()


def swipe_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url, touch=True)
    eyebrow = lambda: pg.locator(".dayhead .eyebrow").inner_text().upper()
    pg.evaluate(SWIPE, -120); pg.wait_for_timeout(250)
    c.ok("THU" in eyebrow(), "swipe left goes to the next day")
    pg.evaluate(SWIPE, 120); pg.wait_for_timeout(250)
    c.ok(eyebrow().startswith("TODAY"), "swipe right comes back")
    pg.evaluate(SWIPE, 30); pg.wait_for_timeout(200)
    c.ok(eyebrow().startswith("TODAY"), "a short drag is ignored")
    for _ in range(5):
        pg.evaluate(SWIPE, -120); pg.wait_for_timeout(120)
    c.ok("MON" in eyebrow() and "NOV 9" in pg.locator(".wknav .lbl").inner_text().upper(), "swiping past Sunday rolls to next week")
    pg.evaluate(SWIPE_IOS, {"dx": 110, "dy": 25, "cancel": True}); pg.wait_for_timeout(200)
    c.ok("SUN" in eyebrow(), "a swipe iOS cancels mid-way still changes day")
    pg.evaluate(SWIPE_IOS, {"dx": -110, "dy": 10, "cancel": False}); pg.wait_for_timeout(200)
    c.ok("MON" in eyebrow(), "a swipe whose end reports the start point still changes day")
    pg.evaluate(SWIPE_IOS, {"dx": -40, "dy": 90, "cancel": True}); pg.wait_for_timeout(200)
    c.ok("MON" in eyebrow(), "a mostly vertical drag still does nothing")
    c.ok(errs == [], "no page errors while swiping")
    ctx.close()


def contrast_ok(pg, a, b):
    return pg.evaluate("contrastOf('%s', '%s')" % (a, b)) >= 4.5


def library_and_theme_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    c.ok(css(pg, "--brass") == "#F0B43C" and css(pg, "--ink") == "#0A0A0A", "Ember on black by default")
    c.ok(pg.evaluate("document.fonts.check('800 20px \"Big Shoulders Display\"')"), "embedded display font loads")
    pg.click(".dock button >> nth=0"); pg.wait_for_timeout(250)
    pg.locator("#libq").fill("zzzz"); pg.locator("#libq").dispatch_event("input")
    c.ok(pg.locator("#libnone").is_visible(), "program search shows no-match")
    pg.locator("#libq").fill(""); pg.locator("#libq").dispatch_event("input")
    hero = pg.evaluate("[document.querySelectorAll('.phero .ph-dot').length, parsedProgram().days.length, document.querySelectorAll('.pcard').length]")
    c.ok(hero[0] == hero[1] and hero[2] == 0, "Programs: your program on top with a dot per day, no settings cards on the list %s" % (hero,))
    pg.click(".phero .ph-dot >> nth=1"); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.tab === 'train' && S.dayIdx === 1 && S.weekOff === 0"), "Programs: tapping a day dot opens that day on Train")
    pg.click(".dock button >> nth=0"); pg.wait_for_timeout(250)
    pg.click(".phero .ph-more"); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.progView === S.activeId") and pg.locator(".pday").count() > 0, "the program card opens its page with its days")
    pg.click(".progpage [data-act=edit-prog]"); pg.wait_for_timeout(250)
    c.ok(pg.locator("textarea").count() > 0, "program page Edit opens the editor")
    keys = pg.evaluate("Object.keys(THEMES)")
    fixed = pg.evaluate("Object.keys(THEMES).filter(function (k) { return THEMES[k].fixed; })")
    c.ok(len(keys) == 25 and len(fixed) == 13, "twelve themes plus thirteen fixed palettes")
    for k in keys:
        pg.evaluate("setSetting({theme:'%s', accent:null, pop:null}); applyTheme()" % k)
        light = k in ("marshmallow", "daylight")
        if k in fixed:
            c.ok(css(pg, "--ink") == pg.evaluate("THEMES['%s'].ink" % k).upper(), "%s palette background" % k)
            for fg in ("--chalk", "--mute", "--faint", "--brass", "--pop"):
                r = pg.evaluate("contrastOf(getComputedStyle(document.documentElement).getPropertyValue('%s').trim(), THEMES['%s'].ink)" % (fg, k))
                c.ok(r >= 4.5, "%s %s on background %.2f" % (k, fg, r))
        else:
            c.ok(css(pg, "--ink") == ("#FFFFFF" if light else "#0A0A0A"), "%s background" % k)
        for fg in ("--chalk", "--mute", "--faint", "--brass", "--pop"):
            r = pg.evaluate("contrastOf(getComputedStyle(document.documentElement).getPropertyValue('%s').trim(), THEMES['%s'].panel)" % (fg, k))
            c.ok(r >= 4.5, "%s %s contrast %.2f" % (k, fg, r))
    pg.evaluate("setSetting({theme:'ember', accent:'#202060', pop:'#101010'}); applyTheme()")
    a = pg.evaluate("contrastOf(getComputedStyle(document.documentElement).getPropertyValue('--brass').trim(), THEMES.ember.panel)")
    p = pg.evaluate("contrastOf(getComputedStyle(document.documentElement).getPropertyValue('--pop').trim(), THEMES.ember.panel)")
    c.ok(a >= 4.5 and p >= 4.5, "unreadable custom colours are nudged readable")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    for k in fixed:
        pg.evaluate("setSetting({theme:'%s', accent:null, pop:null}); applyTheme(); render()" % k)
        on = pg.evaluate("document.documentElement.classList.contains('fx')")
        hit = pg.evaluate("contrastOf(THEMES['%s'].onHit, THEMES['%s'].hit)" % (k, k))
        c.ok(on and hit >= 4.4, "%s palette mode on, pop fills readable (%.2f)" % (k, hit))
    pg.evaluate("setSetting({theme:'ember'}); applyTheme(); render()")
    c.ok(not pg.evaluate("document.documentElement.classList.contains('fx')"), "normal themes stay out of poster mode")
    pg.evaluate("setSetting({theme:'p_silent', accent:'#E0524A', pop:'#22FF22'}); applyTheme(); render()")
    c.ok(css(pg, "--brass") == pg.evaluate("THEMES.p_silent.brass").upper() and css(pg, "--pop") == pg.evaluate("THEMES.p_silent.pop").upper(), "fixed palette ignores custom accent and pop")
    pg.evaluate("setSetting({theme:'midnight'}); applyTheme()")
    c.ok(css(pg, "--brass") != "#5B8CFF", "custom accent comes back on a normal theme")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    flow = pg.evaluate("""(() => {
      const d = currentDay(), wk = wkNow(), pid = activeProgram().id, di = currentDayIndex();
      if (!S.log.weeks[wk]) S.log.weeks[wk] = {};
      S.log.weeks[wk][pid + ':d' + di + 'a0'] = { n: 'Cable Fly', sets: 3, reps: '12' };
      persist();
      const names = () => dayFlow(d, false).map((f) => f.it.name || f.it.label || f.it.text);
      const a = names();
      moveFlow(d, a.length - 1, -1, false);
      const b = names();
      for (let i = b.indexOf('Cable Fly'); i > 0; i--) moveFlow(d, i, -1, false);
      const c = names();
      resetFlow(d);
      const e = names();
      delete S.log.weeks[wk][pid + ':d' + di + 'a0']; persist();
      return [a[a.length - 1], b[b.length - 2], c[0], e[e.length - 1]];
    })()""")
    c.ok(flow == ["Cable Fly", "Cable Fly", "Cable Fly", "Cable Fly"], "an added exercise is in the reorder list, moves anywhere, and resets to the bottom %r" % flow)
    rest = pg.evaluate("""(() => {
      const calls = []; const real = window.tone; window.tone = function (f) { calls.push(f); };
      startRest(60); S.rest.end = Date.now() + 2500; tickRest();
      S.rest.end = Date.now() - 1; tickRest();
      const flashed = !!document.getElementById('restflash');
      window.tone = real; stopRest();
      return [calls, flashed];
    })()""")
    c.ok(rest[0] == [560, 660, 990] and rest[1], "rest timer ticks near the end, chimes and flashes when it finishes %r" % (rest,))
    pg.set_viewport_size({"width": 320, "height": 568})
    pg.evaluate("S.tab='train'; render(); window.scrollTo(0, 900)"); pg.wait_for_timeout(100)
    pg.locator('[data-act="tab"]').nth(0).click(); pg.wait_for_timeout(150)
    lib = pg.evaluate("scrollY")
    pg.evaluate("window.scrollTo(0, 120)"); pg.locator('[data-act="tab"]').nth(1).click(); pg.wait_for_timeout(150)
    back = pg.evaluate("scrollY")
    pg.locator('[data-act="tab"]').nth(0).click(); pg.wait_for_timeout(150)
    again = pg.evaluate("scrollY")
    pg.locator('[data-act="tab"]').nth(0).click(); pg.wait_for_timeout(150)
    top = pg.evaluate("scrollY")
    c.ok(lib == 0 and back > 500 and again == 120 and top == 0,
         "each tab keeps its own scroll; tapping the current tab goes to the top %r" % ([lib, back, again, top],))
    pg.set_viewport_size({"width": 390, "height": 844})
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    dots = pg.evaluate("""(() => {
      const wk = wkNow(), d = currentDay(); S.log.weeks[wk] = S.log.weeks[wk] || {};
      const ex = d.items.filter((x) => x.kind === 'ex');
      const set = (it, n) => { const e = S.log.weeks[wk][it.key] = S.log.weeks[wk][it.key] || {}; e.n = it.name; for (let i = 0; i < n; i++) e[i] = { d: true, w: '50', r: '10' }; };
      set(ex[0], 1); persist(); render();
      const part = document.querySelector('.pill.on .pdot').className;
      ex.forEach((it) => set(it, setsFor(it))); persist(); render();
      const done = document.querySelector('.pill.on .pdot').className;
      const shown = getComputedStyle(document.querySelector('.pill.on .pdot')).display;
      ex.forEach((it) => delete S.log.weeks[wk][it.key]); persist(); render();
      return [part, done, shown, document.querySelector('.pill.on .pdot').className];
    })()""")
    bars = pg.evaluate("""(() => {
      const wk = wkNow(), d = currentDay(); S.log.weeks[wk] = S.log.weeks[wk] || {};
      const it = d.items.filter((x) => x.kind === 'ex')[0];
      const e = S.log.weeks[wk][it.key] = S.log.weeks[wk][it.key] || {}; e.n = it.name; e[0] = { d: true, w: '50', r: '10' };
      persist(); S.openEx = null; render();
      const bar = document.querySelector('.card .cprog');
      const out = [getComputedStyle(bar).display, bar.firstElementChild.style.width];
      delete S.log.weeks[wk][it.key]; persist();
      S.tab = 'library'; render(); const pp = document.querySelector('.pprog');
      out.push(pp ? getComputedStyle(pp).display : 'missing');
      S.tab = 'train'; render(); return out;
    })()""")
    c.ok(bars[0] == "block" and bars[1] not in ("0%", "") and bars[2] == "block", "lift and program progress bars show %r" % (bars,))
    bars = pg.evaluate("""(() => {
      const wk = wkNow(), d = currentDay(), ex = d.items.filter((x) => x.kind === 'ex');
      S.log.weeks[wk] = S.log.weeks[wk] || {}; const e = S.log.weeks[wk][ex[0].key] = { n: ex[0].name, 0: { d: true, w: '50', r: '10' } };
      S.openEx = null; persist(); render();
      const bar = document.querySelector('.card .cprog'), fill = bar && bar.querySelector('i');
      const out = [bar ? getComputedStyle(bar).display : 'none', fill ? fill.style.width : ''];
      delete S.log.weeks[wk][ex[0].key]; persist(); S.tab = 'library'; render();
      const pp = document.querySelector('.pprog'); out.push(pp ? getComputedStyle(pp).display : 'none'); S.tab = 'train'; render();
      return out;
    })()""")
    c.ok(bars[0] == "block" and bars[1] not in ("", "0%") and bars[2] == "block", "lift and program progress bars show %r" % (bars,))
    c.ok(dots == ["pdot part", "pdot done", "block", "pdot"], "week strip dot: ring when started, filled when done, empty otherwise %r" % (dots,))
    pg.evaluate("pagerOpen(); pagerMove(1.5)")
    c.ok(pg.evaluate("document.querySelectorAll('.pager .pane').length === 3 && document.getElementById('app').classList.contains('paging')"),
         "dock drag shows all three pages side by side")
    pg.evaluate("pagerClose()")
    c.ok(pg.evaluate("!document.querySelector('.pager') && !document.getElementById('app').classList.contains('paging')"),
         "pager cleans up and the live page returns")
    pg.evaluate("setSetting({accent:null, pop:null}); applyTheme()")
    c.ok(pg.evaluate("[plu(1,'set'),plu(2,'set'),plu(1,'day')].join('|')") == "1 set|2 sets|1 day", "count wording helper")
    c.ok(errs == [], "no page errors in Programs/Style")
    ctx.close()


def pb_moment_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    # last week: Back Squat 100 x 8, so there is something on record to beat
    card = open_card(pg, 0)
    log_set(pg, card, 0, "100", "8")
    pg.evaluate("""(() => { const cur = wkNow(); const d = new Date(cur + 'T00:00:00'); d.setDate(d.getDate() - 7);
      S.log.weeks[ymd(d)] = S.log.weeks[cur]; delete S.log.weeks[cur]; S.pbFlash = null; persist(); render(); })()""")
    pg.wait_for_timeout(150)
    card = pg.locator(".card:has(.detail)")
    if not card.count():
        card = open_card(pg, 0)
    log_set(pg, card, 0, "105", "8")
    c.ok(pg.locator(".setrow.pbflash").count() == 1 and pg.locator(".pbnew").count() == 1, "beating last week fires the PB moment")
    pg.wait_for_timeout(2600)
    c.ok(pg.locator(".pbnew").count() == 0 and pg.locator(".setrow.pbflash").count() == 0, "PB moment clears itself")
    log_set(pg, card, 1, "100", "8")
    c.ok(pg.locator(".pbnew").count() == 0, "a set below today's best stays quiet")
    log_set(pg, card, 2, "105", "9")
    c.ok(pg.locator(".pbnew").count() == 1, "more reps at the top weight fires again")
    pg.wait_for_timeout(2600)
    card.locator('input[data-in=w][data-i="3"]').fill("110")
    card.locator('input[data-in=r][data-i="3"]').fill("5")
    card.locator('input[data-in=r][data-i="3"]').press("Tab")
    pg.wait_for_timeout(1100)  # auto-tick waits 0.7 s after typing stops
    c.ok(pg.locator(".pbnew").count() == 1, "auto-tick also fires the PB moment")
    # typed numbers win over the ghost when the disc is tapped straight away
    pg.wait_for_timeout(2600)
    card.locator('input[data-in=w][data-i="4"]').fill("97.5")
    card.locator('input[data-in=r][data-i="4"]').fill("7")
    pg.locator(".card:has(.detail) .setrow .disc").nth(4).click(); pg.wait_for_timeout(150)
    got = pg.evaluate("(() => { const e = entriesFor(currentDay().items.find(x => x.kind === 'ex').key)[4] || {}; return [e.w, e.r, !!e.d]; })()")
    c.ok(got == ["97.5", "7", True], "a typed set is logged as typed, not as the ghost (%s)" % got)
    c.ok(errs == [], "no page errors around PBs")
    ctx.close()


def remove_and_grab_checks(browser, url, c):
    # Remove for today on a program lift, then Put back
    ctx, pg, errs = fresh(browser, url)
    k = pg.evaluate("currentDay().items.filter(x => x.kind === 'ex')[1].key")
    pg.evaluate("S.openEx = %s; render()" % json.dumps(k))
    pg.locator('[data-act=ex-remove][data-key="%s"]' % k).click(); pg.wait_for_timeout(150)
    c.ok(pg.locator('.card-top[data-key="%s"]' % k).count() == 0, "Remove hides the lift for today")
    c.ok(pg.locator('[data-act=ex-restore][data-key="%s"]' % k).count() == 1, "Removed today list offers Put back")
    pg.locator('[data-act=ex-restore][data-key="%s"]' % k).click(); pg.wait_for_timeout(150)
    c.ok(pg.locator('.card-top[data-key="%s"]' % k).count() == 1, "Put back restores the lift")
    # the same with sets on it: they count nowhere while removed, then come back
    pg.evaluate("window.confirm = () => true; window.__n = currentDay().items.find((x) => x.key === %s).name; patch(%s, 0, { w: '62,5', r: '8', d: true }); patch(%s, 1, { w: '60', r: '9' }); S.openEx = %s; render()" % ((json.dumps(k),) * 4))
    sets = "JSON.stringify([0, 1].map((i) => (S.log.weeks[wkNow()][%s] || {})[i]))" % json.dumps(k)
    before = pg.evaluate(sets)
    pg.locator('[data-act=ex-remove][data-key="%s"]' % k).click(); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("[dayProgress(currentDay()).done, (historyIndex()[nn(__n)] || []).length, bestIndex(null)[nn(__n)] || null]") == [0, 0, None],
         "a removed lift's sets count nowhere")
    pg.wait_for_timeout(400); pg.reload(wait_until="load"); pg.wait_for_timeout(900)
    pg.evaluate("convertAll('lb')")
    c.ok(pg.evaluate("S.log.weeks[wkNow()][%s].rmx[0].w" % json.dumps(k)) == "138", "changing units converts the sets of a removed lift")
    pg.evaluate("convertAll('kg'); render()")
    pg.locator('[data-act=ex-restore][data-key="%s"]' % k).click(); pg.wait_for_timeout(150)
    c.ok(pg.evaluate(sets) == before and pg.evaluate("!S.log.weeks[wkNow()][%s].rmx" % json.dumps(k)), "Put back returns the sets too (%s)" % pg.evaluate(sets))
    c.ok(errs == [], "no page errors around Remove")
    ctx.close()
    # A grab-and-go done Monday and opened again Wednesday starts clean,
    # with Monday filed under its own run and still in history
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""(() => { """ + CLEAR + """ localStorage.setItem('ironlog.v1', JSON.stringify({
      programs: [{ id: 'pG', title: 'Back Pump', raw: 'Back Pump\\nPull Day\\nLat Pulldown - 3x10\\nCable Row - 3x12' }],
      activeId: 'pG',
      log: { weeks: { '2026-11-02': { 'pG:d0e0': { 0: { d: true, w: '70', r: '10' }, n: 'Lat Pulldown' } } },
             sessions: { '2026-11-02': { 'pG:d0': { at: '2026-11-02T18:00:00Z', d: '2026-11-02', sets: 1, volume: 700,
                                                     pn: 'Back Pump', dn: '', gg: 1 } } },
             ggRun: { pG: '2026-11-02' }, settings: { autoRest: false } } })); })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    c.ok(pg.evaluate("dayProgress(currentDay()).done") == 0, "repeat grab-and-go starts clean on a new day")
    keys = pg.evaluate("Object.keys(S.log.sessions['2026-11-02'] || {})")
    c.ok(any(":run20261102:" in x for x in keys), "earlier grab-and-go session filed under its own day")
    c.ok(pg.evaluate("(historyIndex()[nn('Lat Pulldown')] || []).length") == 1, "earlier run still counts as history")
    c.ok(errs == [], "no page errors around grab-and-go runs")
    ctx.close()
    # A grab-and-go done yesterday instead of the program day: swap the day to it,
    # then bring yesterday's sets in. They move (counted once), fill the swap's
    # own copies of those lifts, and the session record follows with its date.
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""(() => { """ + CLEAR + """ localStorage.setItem('ironlog.v1', JSON.stringify({
      programs: [{ id: 'pP', title: 'Eight Week Build', start: '2026-11-01',
                   raw: 'Eight Week Build - 8 weeks\\nDay 1 - Upper\\nBench Press - 4x8\\nDay 2 - Lower\\nSquat - 4x6\\nDay 3 - Push\\nOverhead Press - 3x8\\nDay 4 - Pull\\nDeadlift - 3x5\\nBarbell Row - 3x8' },
                 { id: 'pG', title: 'Back Pump', raw: 'Back Pump\\nLat Pulldown - 3x10\\nCable Row - 3x12' }],
      activeId: 'pP',
      log: { weeks: { '2026-11-02': { 'pG:d0e0': { 0: { d: true, w: '70', r: '10' }, 1: { d: true, w: '70', r: '9' }, n: 'Lat Pulldown' },
                                      'pG:d0e1': { 0: { d: true, w: '50', r: '12' }, n: 'Cable Row' } } },
             sessions: { '2026-11-02': { 'pG:d0': { at: '2026-11-03T18:00:00Z', d: '2026-11-03', sets: 3, volume: 1990,
                                                     pn: 'Back Pump', dn: '', gg: 1 } } },
             ggRun: { pG: '2026-11-03' }, settings: { autoRest: false } } })); })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    pg.evaluate("S.tab = 'train'; S.weekOff = 0; S.dayIdx = 3; S.sheet = { type: 'dayswap', di: currentDayIndex(), dayId: currentDay().id, orig: 'Pull' }; render()")
    pg.locator('[data-act=dayswap-pick][data-pid=pG]').click(); pg.wait_for_timeout(150)
    btn = pg.locator('[data-act=gg-bring]')
    c.ok(btn.count() == 1 and "3 sets" in btn.inner_text().lower(), "a swapped day offers yesterday's grab-and-go sets (%s)" % (btn.all_inner_texts(),))
    pg.evaluate("window.confirm = () => true")
    btn.click(); pg.wait_for_timeout(200)
    got = pg.evaluate("""(() => { const w = S.log.weeks[wkNow()] || {}, old = S.log.weeks['2026-11-02'] || {};
      const ex = dayExtras(currentDayIndex()).map((it) => [w[it.key].n, setIdx(w[it.key]).length, w[it.key][0] && w[it.key][0].w]);
      const ss = S.log.sessions[wkNow()] || {}, rec = ss[scopedDay(currentDay().id)];
      return { ex: ex, left: Object.keys(old).filter((k) => k.indexOf('pG:') === 0).length,
        oldS: Object.keys(S.log.sessions['2026-11-02'] || {}).length, rec: rec && [rec.d, rec.pn, rec.gg],
        hist: Object.keys(S.log.weeks).reduce((n, wk) => n + Object.values(S.log.weeks[wk]).filter((e) => e && e.n === 'Lat Pulldown' && e[0] && e[0].d).length, 0),
        undo: !!undoInfo(),
        btn: document.querySelectorAll('[data-act=gg-bring]').length }; })()""")
    c.ok(got["ex"] == [["Lat Pulldown", 2, "70"], ["Cable Row", 1, "50"]], "brought-in sets fill the swapped day's lifts (%s)" % got["ex"])
    c.ok(got["left"] == 0 and got["oldS"] == 0, "the grab-and-go run leaves its own history (%s)" % got)
    c.ok(got["rec"] == ["2026-11-03", "Eight Week Build", 0], "the session moves to the program day with its date (%s)" % got["rec"])
    c.ok(got["hist"] == 1, "the moved sets count once in history (%s)" % got["hist"])
    c.ok(got["undo"] and got["btn"] == 0, "the move keeps an undo and the offer goes")
    c.ok(errs == [], "no page errors bringing in a grab-and-go run")

    # Remove on a lift of the swapped-in workout: Put back returns it, sets and all
    got = pg.evaluate("""(() => { window.__d = () => dayExtras(currentDayIndex()).map((x) => x.name);
      window.__ks = dayExtras(currentDayIndex()).map((x) => x.key); S.openEx = __ks[0]; render();
      return [JSON.stringify(S.log.weeks[wkNow()][__ks[0]]), dayProgress(currentDay()).done]; })()""")
    pg.evaluate("window.confirm = () => true")
    pg.locator("[data-act=extra-remove]").first.click(); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("__d()") == ["Cable Row"] and pg.locator("[data-act=extra-restore]").count() == 1,
         "swapped day: a removed lift goes to Removed today")
    c.ok(pg.evaluate("[dayProgress(currentDay()).done, (historyIndex()[nn('Lat Pulldown')] || []).length]") == [1, 0],
         "swapped day: a removed lift counts nowhere")
    pg.wait_for_timeout(400); pg.reload(wait_until="load"); pg.wait_for_timeout(900)
    pg.evaluate("S.tab = 'train'; S.weekOff = 0; S.dayIdx = 3; S.sheet = null; render()")
    pg.evaluate("convertAll('lb'); convertAll('kg'); render()")
    pg.locator("[data-act=extra-restore]").click(); pg.wait_for_timeout(150)
    now = pg.evaluate("(() => { const d = dayExtras(currentDayIndex()); return [JSON.stringify(S.log.weeks[wkNow()][d[0].key]), dayProgress(currentDay()).done, d.map((x) => x.name)]; })()")
    c.ok(now == got + [["Lat Pulldown", "Cable Row"]], "swapped day: Put back returns it with its sets, in its place, after a reload (%s)" % now)
    pg.evaluate("S.openEx = dayExtras(currentDayIndex())[1].key; window.confirm = () => true; render()")
    pg.locator("[data-act=extra-remove]").first.click(); pg.wait_for_timeout(150)
    pg.locator("[data-act=dayswap-off]").first.click(); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("daySwap(currentDay()) === null && goneExtras(currentDayIndex()).length === 0"),
         "swapped day: going back to the program clears its removed lifts")
    c.ok(errs == [], "no page errors removing a swapped-in lift (%s)" % errs[:2])
    ctx.close()


LEGDAY = """Seth Feroce Leg Day – 90 Min

Day 1 – Legs

Quads:
Leg Press – 4 x 8-12 (drop set)
Reps 12, 10, 10, 8. Heavy, controlled reps. Last set drops for 12-15.
Leg Extensions – 4 x 10-15 (double drop set)
Reps 15, 12, 12, 10. 2-sec squeeze at the top.
Single-Leg Press – 3 x 12-15 each leg
Slow negatives, full comfortable range.

Intensity rules
Heavy sets: 1-2 reps from failure.
Rest: 60-90 sec on isolation, 90-120 sec on leg press.
"""


LEGDAY2 = 'SETH FEROCE-INSPIRED LEG DAY – 90 MINUTES\n\nOld-school bodybuilding | High intensity | Maximum pump | No squats or deadlifts\n\nQUADS\n\n1. Leg Press – 4 × 12, 10, 10, 8\n\nHeavy, controlled reps.\nFinal set drop set × 12–15.\n\n2. Leg Extensions – 4 × 15, 12, 12, 10\n\n2-second squeeze at the top.\nFinal set double drop set + 10 partial reps.\n\n3. Single-Leg Press – 3 × 12–15 each leg\n\nSlow negatives.\nFull comfortable range of motion.\n\nHAMSTRINGS & GLUTES\n\n4. Seated Leg Curls – 4 × 15, 12, 10, 10\n\n2-second squeeze.\nFinal set drop set.\n\n5. Lying Leg Curls – 4 × 12–15\n\nSlow eccentric.\nFinal set + 8–10 partial reps.\n\n6. Machine Hip Thrusts – 3 × 12–15\n\nHard glute contraction.\nControlled lowering.\n\nGLUTES & ADDUCTORS\n\n7. Seated Hip Adductor – 3 × 15–20\n\nControlled stretch.\n2-second squeeze.\n\n8. Cable Glute Kickbacks – 2 × 15 each leg\n\nStrict form.\nNo swinging.\n\nCALVES\n\n9. Seated Calf Raises – 4 × 15–20\n\nDeep stretch.\n2-second contraction.\nFinal set + 10 partial reps.\n\nINTENSITY:\n\nHeavy sets: 1–2 reps from failure.\nIsolation exercises: Last set to technical failure.\nRest: 60–90 seconds on isolation, 90–120 seconds on leg press.\nTempo: Controlled negatives, explosive but controlled concentric.\n\nTOTAL: 31 WORKING SETS\n\nGoal: Massive quad pump, thick hamstrings, developed glutes and full calves. Leave nothing in the tank on your final isolation sets. 💪\n'


CHESTDAY = 'Afternoon bud! \U0001f4aa\nAbsolutely. Let\u2019s put together a chest-dominant bodybuilding chest & back session with a serious chest pump, upper-chest development, lower-pec thickness and enough back volume to maintain width, density and symmetry.\nI\u2019m keeping it aligned with your previous Golden Era / FST-7-inspired training style, with no deadlifts and no unnecessary supersets.\nCHEST & BACK \u2013 CHEST DOMINANT\nChest: 65% emphasis | Back: 35% emphasis\n1. Chest \u2013 Heavy foundation\nExercise\nSets\nReps\nRest\nIncline Smith Machine Press\n4\n6\u201310\n2 min\nFlat Dumbbell Press\n3\n8\u201312\n90 sec\nWeighted Chest Dips\n3\n8\u201312\n90 sec\nIntensity:\nFirst exercise: Last set to technical failure.\nFlat DB press: Controlled negative, explosive concentric.\nDips: Slight forward lean to emphasise lower chest. Use assisted dips if shoulders become uncomfortable.\n2. Chest \u2013 Isolation & stretch\nExercise\nSets\nReps\nRest\nIncline Cable Fly\n3\n12\u201315\n60 sec\nPec Deck Fly\n3\n12\u201315\n60 sec\nIntensity:\n2\u20133 second eccentric.\nDeep controlled stretch.\nSqueeze hard for 2 seconds.\nLast pec deck set: Drop set once.\n3. Back \u2013 Width & thickness\nExercise\nSets\nReps\nRest\nWide-Grip Lat Pulldown\n3\n8\u201312\n90 sec\nChest-Supported T-Bar Row\n3\n8\u201312\n90 sec\nSingle-Arm Cable Lat Pulldown\n2\n12\u201315\n60 sec\nIntensity:\nFocus on full lat stretch.\nDrive elbows down rather than pulling with your arms.\nHold contractions for 1 second.\nKeep torso controlled.\n4. FST-7 Chest finisher\nStanding Cable Chest Fly\n7 sets \xd7 10\u201312 reps\n30\u201340 seconds rest\n1-second squeeze on every repetition.\nControlled stretch and contraction.\nKeep the weight moderate. The goal is to accumulate an enormous chest pump without sacrificing technique.\n5. Optional finisher \u2013 Back\nIf you have another 5 minutes:\nStraight-Arm Cable Pulldown\n2 sets \xd7 15\u201320 reps\n45 seconds rest.\nTraining intensity guidelines\nExercise type\nIntensity\nHeavy presses\n1\u20132 reps in reserve initially\nIsolation movements\nLast set to technical failure\nBack exercises\n1\u20132 reps in reserve\nFST-7 finisher\nNear failure on final sets\nProgression: When you achieve the top of the rep range on every working set with good form, increase the weight slightly next session.\nA few important points:\nWarm up your shoulders and perform 2\u20133 progressive warm-up sets before heavy pressing.\nDon\u2019t force deep dips if they irritate your shoulders.\nGiven your previous palpitations during intense training, avoid forced reps, prolonged breath-holding and excessive stimulant use. Keep your breathing controlled and stop if palpitations or chest discomfort return.\nMy coaching recommendation\nThis is a chest-focused session, so don\u2019t turn the back exercises into another heavy workout. Your priority is progressive overload on the presses, excellent pec contractions and sufficient recovery.\nThe target: Leave the gym with a properly stimulated chest, not a completely exhausted nervous system.\nLet\u2019s build that upper-chest shelf! \U0001f4aa\n'


def swap_notes_checks(browser, url, c):
    # Swapping a program day to a grab-and-go (or another program day) brings
    # the workout's notes, headings, rep targets and drop sets along, not just
    # its lifts; swaps saved before that read them from the source.
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""((g) => { """ + CLEAR + """ localStorage.setItem('ironlog.v1', JSON.stringify({
      programs: [{ id: 'pP', title: 'Eight Week Build', start: '2026-11-01',
                   raw: 'Eight Week Build - 8 weeks\\nDay 1 - Upper\\nBench Press - 4x8\\nPause at the bottom.\\nDay 2 - Lower\\nSquat - 4x6\\nDay 3 - Push\\nOverhead Press - 3x8\\nDay 4 - Pull\\nDeadlift - 3x5\\nBarbell Row - 3x8' },
                 { id: 'pG', title: 'Leg Day', raw: g }],
      activeId: 'pP', log: { weeks: {}, settings: { autoRest: false } } })); })""" , LEGDAY2)
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    pg.evaluate("S.tab = 'train'; S.weekOff = 0; S.dayIdx = 3; S.sheet = { type: 'dayswap', di: currentDayIndex(), dayId: currentDay().id, orig: 'Pull' }; render()")
    pg.locator('[data-act=dayswap-pick][data-pid=pG]').click(); pg.wait_for_timeout(150)
    def look():
        return pg.evaluate("""(() => {
          const notes = [...document.querySelectorAll('.wrap .note')].map((e) => e.textContent);
          const secs = [...document.querySelectorAll('.wrap .sec .eyebrow')].map((e) => e.textContent);
          const lp = dayExtras(currentDayIndex()).find((it) => it.name === 'Leg Press');
          S.openEx = lp && lp.key; render();
          const card = document.querySelector('[data-key="' + (lp && lp.key) + '"]');
          const box = card ? card.closest('.card') || card.parentElement : null;
          const ph = box ? [...box.querySelectorAll('input')].map((i) => i.placeholder) : [];
          const drop = box ? box.querySelectorAll('.droppill.on').length : 0;
          S.openEx = null; render();
          return { notes: notes, secs: secs, ph: ph, drop: drop }; })()""")
    got = look()
    c.ok("Heavy, controlled reps." in got["notes"] and "No swinging." in got["notes"], "a swapped-in grab-and-go keeps its notes (%d)" % len(got["notes"]))
    n = got["notes"]
    c.ok("Heavy, controlled reps." in n and "No swinging." in n and n.index("Heavy, controlled reps.") < n.index("No swinging."),
         "the notes keep the workout's order")
    c.ok(any("QUADS" in s.upper() for s in got["secs"]) and any("CALVES" in s.upper() for s in got["secs"]), "a swapped-in grab-and-go keeps its headings (%s)" % got["secs"])
    c.ok("12" in got["ph"] and "8" in got["ph"], "a swapped-in lift keeps its per-set rep targets (%s)" % got["ph"])
    c.ok(got["drop"] == 1, "a swapped-in lift keeps its drop set (%s)" % got["drop"])
    # a swap saved before notes were kept reads them from the grab-and-go
    pg.evaluate("delete S.log.weeks[wkNow()][daySwapKey(currentDay().id)].fl; render()")
    old = look()
    c.ok(old["notes"] == got["notes"] and old["secs"] == got["secs"], "an older swap shows the notes too")
    # a day swapped for another program day keeps that day's notes
    pg.evaluate("S.log.weeks = {}; S.dayIdx = 2; S.sheet = { type: 'dayswap', di: currentDayIndex(), dayId: currentDay().id, orig: 'Push' }; render()")
    pg.locator('[data-act=dayswap-pickday][data-i="0"]').click(); pg.wait_for_timeout(150)
    c.ok("Pause at the bottom." in pg.evaluate("[...document.querySelectorAll('.wrap .note')].map((e) => e.textContent)"),
         "a day swapped for another program day keeps its notes")
    c.ok(errs == [], "no page errors around swapped-day notes")
    ctx.close()


def swap_paste_checks(browser, url, c):
    # "Swap this whole day" takes a pasted workout, one day only, and puts it on that day
    ctx, pg, errs = fresh(browser, url)
    pg.locator(".dmore").first.click(); pg.wait_for_timeout(150)
    pg.locator("[data-act=dayswap-open]").click(); pg.wait_for_timeout(150)
    pg.locator("[data-act=dayswap-paste]").click(); pg.wait_for_timeout(150)
    box, go = pg.locator("[data-in=swap-text]"), pg.locator("[data-act=dayswap-paste-go]")
    was = pg.evaluate("[S.programs.length, S.activeId, S.dayIdx]")
    c.ok(go.is_disabled(), "nothing pasted, nothing to use")
    box.fill("Day 1 - Push\nBench Press 3x8\nDay 2 - Pull\nCable Row 3x10"); pg.wait_for_timeout(500)
    c.ok(go.is_disabled() and "2 days" in pg.locator("#swap-preview").inner_text(), "two days are refused, and it says why")
    box.fill("see you at the gym"); pg.wait_for_timeout(500)
    c.ok(go.is_disabled(), "text with no lifts is refused")
    # this one mentions weeks, which must not turn it into a program
    text = CHESTDAY + "\nRepeat for 4 weeks.\n"
    box.fill(text); pg.wait_for_timeout(500)
    c.ok(go.is_enabled() and "10 lifts" in pg.locator("#swap-preview").inner_text(), "one day is read and offered")
    go.click(); pg.wait_for_timeout(200)
    state = """(() => { const g = S.programs[S.programs.length - 1], ex = dayExtras(currentDayIndex());
      return { n: S.programs.length, at: [S.activeId, S.dayIdx], single: isSingle(g), title: g.title, sheet: !!S.sheet,
        ex: ex.map((x) => x.name), t: (daySwap(currentDay()) || {}).t, src: (daySwap(currentDay()) || {}).src === g.id,
        notes: [...document.querySelectorAll('.wrap .note')].map((e) => e.textContent) }; })()"""
    got = pg.evaluate(state)
    c.ok(got["t"] == "CHEST & BACK \u2013 CHEST DOMINANT" and got["src"] and len(got["ex"]) == 10 and not got["sheet"],
         "the pasted workout takes the day's place (%s)" % got)
    c.ok("Rest: 2 min." in got["notes"], "with its notes")
    c.ok(got["at"] == was[1:] and got["n"] == was[0] + 1 and got["single"], "the program stays active and the workout is saved as a one-day workout")
    pg.evaluate("window.confirm = () => true")
    pg.locator("[data-act=dayswap-off]").first.click(); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("!daySwap(currentDay()) && dayExtras(currentDayIndex()).length === 0"), "Back to the program restores the day")
    pg.evaluate("(t) => { S.sheet = { type: 'dayswap', di: currentDayIndex(), dayId: currentDay().id, orig: 'x', paste: 1, text: t }; render(); }", text)
    go.click(); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("S.programs.length") == was[0] + 1, "the same text pasted again isn't saved twice")
    c.ok(errs == [], "no page errors pasting onto a day (%s)" % errs[:2])
    ctx.close()


def paste_and_day_checks(browser, url, c):
    # a chat-written leg day: numbered lifts, "4 x 12, 10, 10, 8", capitals for groups,
    # drop sets only in the notes, the rules block after the lifts
    ctx, pg, errs = fresh(browser, url)
    r = pg.evaluate("""(t) => { const dp = parseProgram(t); const d = dp.days[0];
      return { title: dp.title, n: dp.days.length,
        ex: d.items.filter((x) => x.kind === 'ex').map((x) => x.name + '|' + x.sets + '|' + (x.drop || 0)),
        sec: d.items.filter((x) => x.kind === 'sec').map((x) => x.label),
        per: (d.items.find((x) => x.kind === 'ex') || {}).repsPer, dr: (d.items.find((x) => x.kind === 'ex') || {}).dropReps,
        info: dp.info.map((s) => s.heading) }; }""", LEGDAY2)
    c.ok(r["title"].startswith("SETH FEROCE") and r["n"] == 1, "a chat-written leg day keeps its title (%s)" % r["title"])
    c.ok(r["ex"] == ["Leg Press|4|1", "Leg Extensions|4|2", "Single-Leg Press|3|0", "Seated Leg Curls|4|1", "Lying Leg Curls|4|0",
                     "Machine Hip Thrusts|3|0", "Seated Hip Adductor|3|0", "Cable Glute Kickbacks|2|0", "Seated Calf Raises|4|0"],
         "a chat-written leg day reads all nine lifts with their drop sets (%s)" % r["ex"])
    c.ok(r["sec"] == ["QUADS", "HAMSTRINGS & GLUTES", "GLUTES & ADDUCTORS", "CALVES"], "capitalised muscle groups head their lifts (%s)" % r["sec"])
    c.ok(r["per"] == ["12", "10", "10", "8"] and r["dr"] == "12–15", "sets x a list of reps, and the drop's reps from its note (%s %s)" % (r["per"], r["dr"]))
    c.ok("INTENSITY" in r["info"], "the rules after the lifts go to the workout's notes (%s)" % r["info"])
    ctx.close()
    # the paste preview lists each lift as read, with notes beside them
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("(t) => { S.editing = 'new'; S.draft = { text: t, start: mondayISO() }; S.sheet = null; render(); }", LEGDAY)
    pg.wait_for_timeout(200)
    rows = pg.evaluate("[...document.querySelectorAll('.pvex')].map((r) => r.innerText.replace(/\\s+/g, ' ').trim())")
    c.ok(len(rows) == 3 and "12/10/10/8" in rows[0] and "drop" in rows[0], "paste preview lists the lifts as read (%s)" % rows)
    c.ok(pg.locator(".pvnote").count() == 3, "paste preview shows the notes under their lifts")
    pg.locator('[data-act=paste-save]').first.click(); pg.wait_for_timeout(300)
    gid = pg.evaluate("S.activeId")
    # a grab-and-go's day card names the session and counts it
    c.ok(pg.evaluate("document.querySelector('.dayhead h1') && document.querySelector('.dayhead h1').textContent") == "Legs",
         "a grab-and-go day card shows the session name")
    c.ok("3 lifts" in pg.locator(".dayhead .dhsub").inner_text(), "a grab-and-go day card counts its lifts")
    # per-set targets from the note sit in the reps boxes; the note stays
    pg.evaluate("S.openEx = currentDay().items.find((x) => x.kind === 'ex').key; render()")
    ph = pg.evaluate("[...document.querySelectorAll('.card:has(.detail) input[data-in=r]')].map((x) => x.placeholder)")
    c.ok(ph == ["12", "10", "10", "8"], "per-set rep targets fill the reps boxes (%s)" % ph)
    c.ok(pg.locator(".note", has_text="Reps 12, 10, 10, 8").count() == 1, "the per-set note stays on screen")
    pg.locator(".card:has(.detail) .droppill").last.click(); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("document.querySelector('.card:has(.detail) input[data-in=dq]').placeholder") == "12-15", "the drop's reps come from the note")
    # the program's rules, one line at the foot of the day
    c.ok(pg.locator(".dayrules summary", has_text="Intensity rules").count() == 1, "the day shows the workout's rules line")
    # starting a grab-and-go when the program has an untouched session today asks first
    pg.evaluate("S.activeId = S.programs[0].id; S.log.wo = null; S.openEx = null; seedToday(); S.tab = 'train'; render()")
    pg.evaluate("(id) => { const b = document.createElement('button'); b.dataset.act = 'pick-prog'; b.dataset.id = id; document.body.appendChild(b); b.click(); }", gid)
    pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.sheet && S.sheet.type") == "ggask" and pg.locator("[data-act=ggask-swap]").count() == 1,
         "starting a grab-and-go on a program day asks first")
    pg.locator("[data-act=ggask-swap]").click(); pg.wait_for_timeout(200)
    got = pg.evaluate("[S.activeId === S.programs[0].id, (daySwap(currentDay()) || {}).src, dayExtras(currentDayIndex()).length]")
    c.ok(got == [True, gid, 3], "Swap it in swaps today's program day for the workout (%s)" % got)
    # once the day is swapped, starting it again doesn't ask
    pg.evaluate("(id) => { const b = document.createElement('button'); b.dataset.act = 'pick-prog'; b.dataset.id = id; document.body.appendChild(b); b.click(); }", gid)
    pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.activeId") == gid and pg.evaluate("S.sheet") is None, "no question once the day is already swapped")
    c.ok(errs == [], "no page errors around paste preview, targets, rules and the ask")
    ctx.close()


def data_safety_checks(browser, url, c):
    # moving a numbered program's start later re-labels weeks but never folds them together
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""(() => { clearTimeout(saveTimer); saveTimer = null; """ + CLEAR + """ localStorage.setItem('ironlog.v1', JSON.stringify({
      programs: [{ id: 'pA', title: 'Numbered', start: '2026-10-21',
        raw: 'Numbered\\nDay 1 - Push\\nBench - 3x8\\nDay 2 - Pull\\nRow - 3x8' }],
      activeId: 'pA',
      log: { weeks: { '2026-10-21': { 'pA:d0e0': { 0: { d: true, w: '80', r: '8' }, n: 'Bench' } },
                      '2026-10-28': { 'pA:d0e0': { 0: { d: true, w: '85', r: '8' }, n: 'Bench' } } },
             sessions: {}, settings: { autoRest: false } } })); })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    pg.evaluate("setStart('pA', '2026-10-23'); saveNow()")
    ws = pg.evaluate("""Object.keys(S.log.weeks).filter(k => S.log.weeks[k]['pA:d0e0']).map(k => S.log.weeks[k]['pA:d0e0'][0].w).sort()""")
    c.ok(ws == ["80", "85"], "moving the start date keeps every logged week (%s)" % ws)
    c.ok(errs == [], "no page errors moving the start date")
    ctx.close()

    ctx, pg, errs = fresh(browser, url)
    # two entries parked under one name both survive
    got = pg.evaluate("""(() => { const out = { 'p:x:bench': { n: 'Bench', 0: { d: true, w: '100', r: '5' } } };
      parkEntry(out, 'p:x:bench', { n: 'Bench', 0: { d: true, w: '60', r: '12' } });
      return Object.keys(out).map(k => out[k][0].w).sort(); })()""")
    c.ok(got == ["100", "60"], "parking never overwrites a parked entry (%s)" % got)
    # undo puts the set back in the week it was cleared in
    got = pg.evaluate("""(() => { const it = currentDay().items.find(x => x.kind === 'ex');
      const wk0 = wkNow();
      patch(it.key, 0, { w: '50', r: '5', d: true }, it.name);
      const prev = JSON.parse(JSON.stringify(entriesFor(it.key)[0]));
      patch(it.key, 0, { w: '', r: '', d: false }, it.name);
      offerUndo(it.key, 0, it.name, prev);
      S.weekOff = -1; takeUndo(); S.weekOff = 0;
      const back = S.log.weeks[wk0][it.key][0];
      const other = Object.keys(S.log.weeks).filter(k => k !== wk0 && S.log.weeks[k][it.key]).length;
      return [back.w, !!back.d, other]; })()""")
    c.ok(got == ["50", True, 0], "undo restores into the week it came from (%s)" % got)
    # kg -> lb -> kg leaves weights exactly as logged
    got = pg.evaluate("""(() => { const it = currentDay().items.find(x => x.kind === 'ex');
      patch(it.key, 1, { w: '82,5', r: '8', d: true }, it.name);
      convertAll('lb'); const lb = entriesFor(it.key)[1].w; convertAll('kg');
      return [lb, entriesFor(it.key)[1].w]; })()""")
    c.ok(got == ["182", "82,5"], "switching units and back keeps logged weights (%s)" % got)
    # a malformed backup is refused before anything is replaced
    got = pg.evaluate("""(() => { const before = JSON.stringify(S.programs);
      const r1 = restoreBackup(JSON.stringify({ programs: [{ x: 1 }] }));
      const r2 = restoreBackup(JSON.stringify({ programs: 'x' }));
      const r3 = restoreBackup(JSON.stringify({ programs: [{ id: 'q', raw: 'Q' }], log: { weeks: [] } }));
      return [r1, r2, r3, JSON.stringify(S.programs) === before]; })()""")
    c.ok(got == [False, False, False, True], "malformed backups are refused and nothing changes (%s)" % got)
    c.ok(pg.evaluate("buildNewer('2026.12.08.10', '2026.12.08.9') && !buildNewer('2026.12.07.3', '2026.12.08.1')"),
         "build stamps compare as numbers")
    c.ok(errs == [], "no page errors in data safety checks")
    ctx.close()


def rest_day_checks(browser, url, c):
    # a numbered program anchored on a Saturday has a rest slot on Friday;
    # its next session is next week's Day 1
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""(() => { """ + CLEAR + """ localStorage.setItem('ironlog.v1', JSON.stringify({
      programs: [{ id: 'pS', title: 'Six', start: '2026-10-24',
        raw: 'Six\\nDay 1 - Chest\\nBench - 4x8\\nDay 2 - Back\\nRow - 4x8\\nDay 3 - Legs\\nSquat - 4x6\\nDay 4 - Arms\\nCurl - 3x12\\nDay 5 - Shoulders\\nPress - 4x8\\nDay 6 - Full\\nDeadlift - 3x5' }],
      activeId: 'pS', log: { weeks: {}, sessions: {}, settings: { autoRest: false } } })); })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(900)
    pg.locator(".pill").nth(6).click(); pg.wait_for_timeout(200)
    c.ok(pg.locator(".dayhead h1").inner_text().upper() == "REST", "rest slot shows the REST card")
    c.ok("rest day" not in pg.locator(".list").inner_text().lower(), "no duplicate rest-day line under the card")
    c.ok(pg.locator(".nextses b").inner_text().upper() == "CHEST", "next session is next week's first day")
    pg.click(".nextses"); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("S.weekOff") == 1 and pg.locator(".dayhead h1").inner_text().upper() == "CHEST", "next-session strip opens it")
    c.ok(errs == [], "no page errors on rest days")
    ctx.close()


PROGRAMME = """8-WEEK BODYBUILDING PROGRAMME

Goal: Aesthetic physique, muscle size, strength and cardiovascular fitness
Session duration: 75\u201390 minutes

DAY 1 \u2014 CHEST & BACK A

Chest dominant \u2014 strength and size

Incline Dumbbell Press \u2014 4 \u00d7 6\u201310 (Rest: 2\u20133 min)
Chest-Supported Row \u2014 4 \u00d7 6\u201310 (Rest: 2\u20133 min)

DAY 3 \u2014 LEGS A

Strength and foundational development

Hack Squat \u2014 4 \u00d7 6\u201310 (Rest: 2\u20133 min)
Seated Calf Raise \u2014 3 \u00d7 12\u201315 (Rest: 60\u201390 sec; only if heel is comfortable)

DAY 7 \u2014 REST

Full recovery. Prioritise sleep, nutrition and hydration.
"""


def parser_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    r = pg.evaluate("""(t) => parseProgram(t).days.map(d => [d.title, !!d.rest,
        d.items.filter(x => x.kind === 'ex').map(x => x.name + '|' + x.sets + '|' + x.reps),
        d.items.filter(x => x.kind === 'note').map(x => x.text)])""", PROGRAMME)
    c.ok(r[0][2] == ["Incline Dumbbell Press|4|6\u201310", "Chest-Supported Row|4|6\u201310"], "day description isn't read as a lift (%s)" % r[0][2])
    c.ok(any("Chest dominant" in n for n in r[0][3]), "day description kept as a note")
    c.ok("Seated Calf Raise|3|12\u201315" in r[1][2], "a long rest note in brackets doesn't hide the lift (%s)" % r[1][2])
    c.ok(r[2][1] is True and r[2][2] == [], "a day headed REST is a rest day")
    # the ways lifts get written in pastes: each line must come out as name / sets / reps
    lines = pg.evaluate("""(ls) => ls.map((l) => { const e = parseProgram('Test\\n' + l).days[0];
      const x = e && e.items.find((i) => i.kind === 'ex'); return x ? x.name + '|' + x.sets + '|' + x.reps : null; })""", [
        "**1. Bench Press** – 4 sets × 6–8 reps", "Squat 5x5 @ 100kg", "Leg Press 4 x 10 @ RPE 8",
        "Barbell Row 4×8 – rest 90 sec", "Seated Cable Row 3 x 10-12, rest 60-90s", "Hammer Curl 3 x 12 - 60s rest",
        "Bench Press: 4 sets, 8-10 reps", "Barbell Curl – 10 reps x 3 sets", "Overhead Press (4x8)",
        "A1. EZ Bar Curl 3x10", "Bench Press 5,5,3,3,1", "Side Plank – 3 sets x 30s each side",
        "DB Row — 3 × 10/arm", "Seated Row 3 x 8 to 12", "Squat 4x6 tempo 3-1-1",
        "Hip Thrust – 4 sets x 8-10 reps, 2 sec pause at top", "Exercise 2: Hip Thrust 4x10"])
    want = ["Bench Press|4|6–8", "Squat|5|5", "Leg Press|4|10", "Barbell Row|4|8", "Seated Cable Row|3|10-12",
            "Hammer Curl|3|12", "Bench Press|4|8-10", "Barbell Curl|3|10", "Overhead Press|4|8", "EZ Bar Curl|3|10",
            "Bench Press|5|5/5/3/3/1", "Side Plank|3|30s each side", "DB Row|3|10 per arm", "Seated Row|3|8-12",
            "Squat|4|6", "Hip Thrust|4|8-10", "Hip Thrust|4|10"]
    for g, w in zip(lines, want):
        c.ok(g == w, "pasted lift reads as %s (got %s)" % (w, g))
    drops = pg.evaluate("""(ls) => ls.map((l) => { const e = parseProgram('Leg Day\\n' + l).days[0];
      const x = e && e.items.find((i) => i.kind === 'ex'); return x ? x.name + '|' + x.sets + '|' + x.reps + '|' + x.drop : null; })""", [
        "Leg Press - 4 x 8-12 (dropset)", "Leg Press - 4 x 8-12 (dropset on final set)", "Leg Press - 4 x 8-12 (last set dropset)",
        "Leg Press - 4 x 8-12 (drop set to failure)", "Leg Press - 4 x 8-12 (DS)", "Leg Press - 4 x 8-12 last set dropset",
        "Drop set: Leg Press 4x8-12", "Leg Press - 4 x 8-12 (double drop set)"])
    c.ok(drops == ["Leg Press|4|8-12|1"] * 7 + ["Leg Press|4|8-12|2"], "drop-set wordings keep the lift and mark the drop (%s)" % drops)
    # numbered, timed blocks ("4. CHEST \u2013 STRETCH & FINISHER (12\u201315 MIN)") head their lifts, never become one
    tb = pg.evaluate("""(t) => { const dp = parseProgram(t); return [dp.title,
        dp.days[0].items.filter((x) => x.kind !== 'note').map((x) => x.kind === 'ex' ? x.name + '|' + x.sets : '# ' + x.label)]; }""",
        "Afternoon bud! \U0001f4aa\n\nGreat session today.\n\nBACK & CHEST \u2013 BACK DOMINANT\n\n"
        "1. BACK \u2013 WIDTH & HEAVY DENSITY (25 MIN)\n\n1. Neutral-Grip Lat Pulldowns \u2013 4 sets x 8\u201312 reps\n\n"
        "Pull elbows down towards your hips.\nRest: 75 sec.\n\n2. BACK \u2013 LAT WIDTH & DETAIL (15 MIN)\n\n"
        "2. Straight-Arm Cable Pulldowns \u2013 3 sets x 12\u201315 reps\n\nLast set: Drop set.\n\n"
        "3. CHEST \u2013 STRETCH & FINISHER (12\u201315 MIN)\n\n3. Pec Deck Flyes \u2013 3 sets x 12\u201315 reps\n\n"
        "4. FINAL BACK PUMP (8\u201310 mins)\n\n4. Machine Lat Pullover \u2013 2 sets x 15 reps\n\n"
        "TRAINING GUIDELINES\n\nRest: Follow prescribed rest periods.\n")
    # the same blocks without a time in brackets, numbered or with keycaps
    read = """(t) => { const dp = parseProgram(t); return [dp.title,
        dp.days[0].items.filter((x) => x.kind !== 'note').map((x) => x.kind === 'ex' ? x.name + '|' + x.sets + '|' + x.reps : '# ' + x.label),
        dp.days[0].items.filter((x) => x.kind === 'note').map((x) => x.text), dp.info.map((s) => s.heading)]; }"""
    blocks = ("Back Focus Session\n\n%s BACK \u2013 WIDTH & HEAVY DENSITY\n\n1. Lat Pulldown \u2013 4 sets x 8 reps\n\nRest: 75 sec.\n\n"
              "%s CHEST \u2013 STRETCH & FINISHER\n\n2. Pec Deck Flyes \u2013 3 sets x 12 reps\n\n%s Final Back Pump\n\n3. Pullover \u2013 2 sets x 15 reps\n")
    for ns in (("1.", "2.", "3."), ("1\ufe0f\u20e3", "2\ufe0f\u20e3", "3\ufe0f\u20e3")):
        nt = pg.evaluate(read, blocks % ns)
        c.ok(nt[0] == "Back Focus Session" and nt[1] == ["# BACK \u2013 WIDTH & HEAVY DENSITY", "Lat Pulldown|4|8",
             "# CHEST \u2013 STRETCH & FINISHER", "Pec Deck Flyes|3|12", "# Final Back Pump", "Pullover|2|15"],
             "blocks without a time head their lifts (%s)" % nt[:2])
    # a numbered list whose line breaks were lost in the copy
    gl = pg.evaluate(read, "BACK & CHEST \u2013 BACK DOMINANT Seth-inspired bodybuilding session Duration: 1 hour 30 minutes of work\n\n"
        "BACK \u2013 HEAVY THICKNESS\n\nT-bar row \u2013 3 \u00d7 8\u201310\n\n"
        "CHEST \u2013 HEAVY PRESSING 4. Incline press \u2013 3 \u00d7 8\u201310 5. Flat press \u2013 3 \u00d7 8\u201312\n\n"
        "BACK \u2013 WIDTH 6. Lat pulldown \u2013 2 \u00d7 12\u201315 each arm\n\n"
        "REST PERIODS:\n\nHeavy compound movements: 120 seconds\n\nTOTAL:\n\nBack: 17 working sets.\n")
    c.ok(gl == ["BACK & CHEST \u2013 BACK DOMINANT", ["# BACK \u2013 HEAVY THICKNESS", "T-bar row|3|8\u201310", "# CHEST \u2013 HEAVY PRESSING",
         "Incline press|3|8\u201310", "Flat press|3|8\u201312", "# BACK \u2013 WIDTH", "Lat pulldown|2|12\u201315 each arm"], [],
         ["Intro", "REST PERIODS", "TOTAL"]], "lifts run onto their headings are split out (%s)" % gl)
    same = pg.evaluate("""(ls) => ls.map((l) => unglue([l]).length)""",
        ["Bench Press 4x8 at 80. Then rest", "Squat 5x5 2. Keep the back tight", "Rest 90 sec, week 2. Add weight", "1. Bench Press 4x8"])
    c.ok(same == [1, 1, 1, 1], "ordinary lines with a number in them are left whole (%s)" % same)
    # a chat table copied one cell per line, with cues between the blocks
    want = ["# Chest \u2013 Heavy foundation", "Incline Smith Machine Press|4|6\u201310", "Flat Dumbbell Press|3|8\u201312",
            "Weighted Chest Dips|3|8\u201312", "# Chest \u2013 Isolation & stretch", "Incline Cable Fly|3|12\u201315",
            "Pec Deck Fly|3|12\u201315", "# Back \u2013 Width & thickness", "Wide-Grip Lat Pulldown|3|8\u201312",
            "Chest-Supported T-Bar Row|3|8\u201312", "Single-Arm Cable Lat Pulldown|2|12\u201315", "# FST-7 Chest finisher",
            "Standing Cable Chest Fly|7|10\u201312", "# Optional finisher \u2013 Back", "Straight-Arm Cable Pulldown|2|15\u201320"]
    for how, t in (("as pasted", CHESTDAY), ("with blank lines", CHESTDAY.replace("\n", "\n\n")),
                   ("without its numbers", re.sub(r"(?m)^\d\. ", "", CHESTDAY))):
        cd = pg.evaluate(read, t)
        c.ok(cd[0] == "CHEST & BACK \u2013 CHEST DOMINANT", "chest day %s keeps its title (%s)" % (how, cd[0]))
        c.ok(cd[1] == want, "chest day %s reads as 5 blocks and 10 lifts (%s)" % (how, cd[1]))
        c.ok(cd[2][:1] == ["Rest: 2 min."] and "Keep torso controlled." in cd[2] and "Training intensity guidelines" in cd[3]
             and not any("reps in reserve" in x for x in cd[2]), "chest day %s keeps rests and cues on the day, guidelines apart (%s)" % (how, cd[2]))
    # numbered lifts with no sets, and lifts with a dash in the name, are still lifts
    plain = pg.evaluate(read, "Pull day\n1. Cable Row 3x10\n2. Row \u2013 Upper Back\n3. Curl 3x10")
    c.ok(plain[1] == ["Cable Row|3|10", "Row \u2013 Upper Back|null|", "Curl|3|10"], "a lift with a dash isn't a heading (%s)" % plain[1])
    # a workout saved while the heading still read as a lift: logged sets follow their lift by name
    raw = blocks % ("1.", "2.", "3.")
    kept = pg.evaluate("""(t) => { S.programs.push({ id: 'pR', title: 'R', raw: t }); const wk = '2026-10-26';
        S.log.weeks[wk] = { 'pR:d0e2': { n: 'Pec Deck Flyes', 0: { d: true, w: '40', r: '12' } },
                            'pR:d0e4': { n: 'Pullover', 0: { d: true, w: '30', r: '15' } } };
        const was = S.activeId; S.activeId = 'pR'; parsedProgram(); S.activeId = was;
        return Object.keys(S.log.weeks[wk]).sort().map((k) => k + '=' + S.log.weeks[wk][k].n + '|' + S.log.weeks[wk][k][0].w); }""", raw)
    c.ok(kept == ["pR:d0e1=Pec Deck Flyes|40", "pR:d0e2=Pullover|30"], "logged sets follow their lift when a heading stops being one (%s)" % kept)
    c.ok(tb[0] == "BACK & CHEST \u2013 BACK DOMINANT", "a timed block heading isn't taken for the title (%s)" % tb[0])
    c.ok(tb[1] == ["# BACK \u2013 WIDTH & HEAVY DENSITY (25 MIN)", "Neutral-Grip Lat Pulldowns|4",
                   "# BACK \u2013 LAT WIDTH & DETAIL (15 MIN)", "Straight-Arm Cable Pulldowns|3",
                   "# CHEST \u2013 STRETCH & FINISHER (12\u201315 MIN)", "Pec Deck Flyes|3",
                   "# FINAL BACK PUMP (8\u201310 mins)", "Machine Lat Pullover|2"],
         "numbered, timed blocks head their lifts, not lifts with no sets (%s)" % tb[1])
    shapes = pg.evaluate("""(ts) => ts.map((t) => parseProgram(t).days.map((d) => d.title + ':' + d.items.filter((x) => x.kind === 'ex').length).join(' / '))""", [
        "Full Body\n\nWorkout A\nSquat 3x5\nBench Press 3x5\n\nWorkout B\nDeadlift 1x5\nOverhead Press 3x5",
        "PPL\nPush Day:\nBench 4x8\nPull Day:\nRow 4x8\nLeg Day:\nSquat 4x8",
        "Mon – Chest\nBench 4x8\nWed – Back\nRow 4x8",
        "Upper\nBench Press\nSets: 4\nReps: 8-10\nRest: 90s\nPull Ups\nSets: 3\nReps: AMRAP",
        "Pull\n| Exercise | Sets | Reps | Rest |\n|---|---|---|---|\n| Deadlift | 3 | 5 | 3 min |\n| Pull Ups | 4 | 6-8 | 2 min |",
        "Leg Day\nSquat 4x8\nLeg Press 3x12"])
    c.ok(shapes == ["Workout A:2 / Workout B:2", "Push Day:1 / Pull Day:1 / Leg Day:1", "Chest:1 / Back:1", ":2", ":2", ":2"],
         "split headings, field lines and sets/reps columns read as days and lifts (%s)" % shapes)
    c.ok(errs == [], "no page errors in the parser checks")
    ctx.close()


def sw_checks(browser, url, c):
    # The page only registers sw.js on https, so nothing above touches the
    # offline worker. Here it runs on a private copy of the served page and
    # sw.js (localhost counts as secure), where builds can be swapped freely
    # without touching the files under test.
    import http.server, shutil, socketserver, tempfile, threading, urllib.request

    base_url = url.rsplit("/", 1)[0] + "/"
    name = url.rsplit("/", 1)[1].split("?")[0]
    page = urllib.request.urlopen(url).read()
    try:
        swjs = urllib.request.urlopen(base_url + "sw.js").read()
    except Exception:  # testing src/WorkoutApp.html: the worker lives in the repo root
        import os
        swjs = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sw.js"), "rb").read()
    m = re.search(rb'<meta name="build" content="([^"]+)"', page)
    if not m:
        c.ok(False, "sw checks: page has no build stamp")
        return
    cur = m.group(0)
    root = tempfile.mkdtemp(prefix="ironlog-sw-")
    open(root + "/sw.js", "wb").write(swjs)

    import os, time
    served = [int(time.time()) - 3600]

    def serve(stamp, cut=False):
        data = page.replace(cur, ('<meta name="build" content="%s"' % stamp).encode())
        path = root + "/" + name
        open(path, "wb").write(data[: len(data) // 2] if cut else data)
        # the test server dates files to the second and answers "not modified"
        # to anything no newer, so a swap inside one second would go unseen;
        # give every build its own, later, modification time
        served[0] += 10
        os.utime(path, (served[0], served[0]))

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(s, *a, **k):
            super().__init__(*a, directory=root, **k)

        def log_message(s, *a):
            pass

    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    u = "http://localhost:%d/%s" % (httpd.server_address[1], name)

    KEYS = """async () => { const c = await caches.open('ironlog-v3');
      return (await c.keys()).map(r => r.url.replace(location.origin, '')); }"""
    STORED = """async () => { const c = await caches.open('ironlog-v3');
      const r = await c.match(location.href.split('?')[0]); if (!r) return null;
      return (/<meta name="build" content="([^"]+)"/.exec(await r.text()) || [])[1] || null; }"""

    def until(js, want, secs=15):
        # poll rather than sleep: a CI runner is slower than a laptop
        got = None
        for _ in range(int(secs * 5)):
            got = pg.evaluate(js)
            if got == want:
                break
            pg.wait_for_timeout(200)
        return got

    ctx = browser.new_context()
    pg = ctx.new_page()
    # count as touched from the first moment, so a newer build found early is
    # offered rather than auto-applied mid-check
    pg.add_init_script("document.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new KeyboardEvent('keydown')))")
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.dismiss())
    try:
        serve("2026.12.08.1")
        pg.goto(u, wait_until="load")
        pg.evaluate("navigator.serviceWorker.register('sw.js').then(() => navigator.serviceWorker.ready)")
        pg.goto(u + "?fbclid=abc", wait_until="load")
        until(KEYS, ["/" + name])
        c.ok(pg.evaluate("!!navigator.serviceWorker.controller"), "sw: the worker controls the page")
        keys = pg.evaluate(KEYS)
        c.ok(keys == ["/" + name], "sw: page stored once, without its query (%s)" % keys)

        # a newer build is stored behind the open page and offered
        serve("2026.12.08.10")
        pg.reload(wait_until="load")
        c.ok(pg.evaluate("ownBuild()") == "2026.12.08.1", "sw: opens instantly from the stored build")
        got = until(STORED, "2026.12.08.10")
        c.ok(got == "2026.12.08.10", "sw: newer build stored in the background (%s)" % got)
        pg.evaluate("checkStoredBuild()")
        got = until("updateReady", "2026.12.08.10", 5)
        c.ok(got == "2026.12.08.10", "sw: newer build offered (%r)" % got)
        pg.reload(wait_until="load")
        c.ok(pg.evaluate("ownBuild()") == "2026.12.08.10", "sw: reload lands on the newer build (%s)" % pg.evaluate("ownBuild()"))

        # a rollback is stored but never offered as an update
        serve("2026.12.08.9")
        pg.reload(wait_until="load")
        got = until(STORED, "2026.12.08.9")
        c.ok(got == "2026.12.08.9", "sw: a rollback is still stored (%s)" % got)
        pg.evaluate("checkStoredBuild()"); pg.wait_for_timeout(500)
        c.ok(not pg.evaluate("updateReady"), "sw: a rollback is not offered (%r)" % pg.evaluate("updateReady"))

        # form library files are fetched once per ?v=, apart from the page
        os.makedirs(root + "/form/c", exist_ok=True)
        FF = "async (v) => (await fetch('form/c/x.gz?v=' + v)).text()"
        FK = "async () => (await (await caches.open('ironlog-form')).keys()).map(r => r.url.split('/form/')[1])"
        open(root + "/form/c/x.gz", "w").write("one")
        pg.evaluate(FF, 1)
        until(FK, ["c/x.gz?v=1"])
        open(root + "/form/c/x.gz", "w").write("two")
        c.ok(pg.evaluate(FF, 1) == "one", "sw: a form file is opened from the phone once fetched")
        c.ok(pg.evaluate(FF, 2) == "two", "sw: a new form version is fetched")
        got = until(FK, ["c/x.gz?v=2"])
        c.ok(got == ["c/x.gz?v=2"], "sw: and replaces the old one (%s)" % got)
        c.ok(pg.evaluate(KEYS) == ["/" + name], "sw: form files stay out of the page's store")

        # a page cut short is never stored; the app still opens offline
        serve("2026.12.10.1", cut=True)
        pg.reload(wait_until="load"); pg.wait_for_timeout(3000)  # nothing to poll for: it must not change
        c.ok(pg.evaluate(STORED) == "2026.12.08.9", "sw: a half-downloaded page is not stored (%s)" % pg.evaluate(STORED))
        ctx.set_offline(True)
        pg.reload(wait_until="load")
        alive = until("typeof appAlive !== 'undefined' && appAlive === true", True)
        c.ok(alive is True, "sw: the app opens offline")
        ctx.set_offline(False)
        c.ok(errs == [], "sw: no page errors (%s)" % errs[:2])
    finally:
        ctx.close()
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(root, ignore_errors=True)


STUBS = """(() => {
  window.__shared = []; window.__shareMode = 'ok';
  Object.defineProperty(navigator, 'canShare', { configurable: true, value: (d) => !!(d && d.files) });
  Object.defineProperty(navigator, 'share', { configurable: true, value: (d) => {
    window.__shared.push({ text: d.text || null, files: (d.files || []).map((f) => f.name) });
    return window.__shareMode === 'ok' ? Promise.resolve() : Promise.reject(new DOMException('cancelled', 'AbortError')); } });
  window.__wake = { asked: 0, released: 0 };
  Object.defineProperty(navigator, 'wakeLock', { configurable: true, value: { request: () => { window.__wake.asked++;
    const l = new EventTarget(); l.release = () => { window.__wake.released++; return Promise.resolve(); };
    return Promise.resolve(l); } } });
})()"""


def feature_checks(browser, url, c):
    # storage is asked to be kept, once, at launch
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    pg.add_init_script("""(() => { window.__p = 0; if (!navigator.storage) return;
      const a = navigator.storage.persisted && navigator.storage.persisted.bind(navigator.storage);
      if (a) navigator.storage.persisted = () => { window.__p++; return a(); }; })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(600)
    c.ok(pg.evaluate("!navigator.storage || !navigator.storage.persisted || window.__p >= 1"),
         "asks the browser to keep the app's storage")
    ctx.close()

    ctx, pg, errs = fresh(browser, url)
    pg.evaluate(STUBS)

    # backup goes through the share sheet; only a finished share counts
    pg.evaluate("S.tab = 'profile'; S.page = 'settings'; render()")
    c.ok(pg.locator("[data-act=backup-file]").text_content().strip() == "Save backup",
         "backup button says Save where the share sheet takes files")
    pg.evaluate("window.__shareMode = 'abort'")
    pg.click("[data-act=backup-file]"); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("!settings().lastBackup"), "backing out of the share sheet is not a backup")
    pg.evaluate("window.__shareMode = 'ok'")
    pg.click("[data-act=backup-file]"); pg.wait_for_timeout(200)
    got = pg.evaluate("[window.__shared.length, (window.__shared[1] || {files: []}).files[0] || '', !!settings().lastBackup]")
    c.ok(got[0] == 2 and re.match(r"iron-log-backup-\d{4}-\d{2}-\d{2}\.json$", got[1]) and got[2],
         "a shared backup file is named by date and marks the backup done (%s)" % got)

    # screen-on: off by default, held only on Train, let go elsewhere
    c.ok(pg.locator("[data-act=awake]").count() == 1, "screen-on toggle offered where supported")
    pg.evaluate("S.tab = 'train'; S.page = null; render()"); pg.wait_for_timeout(100)
    c.ok(pg.evaluate("__wake.asked") == 0, "screen is not kept on by default")
    pg.evaluate("S.tab = 'profile'; S.page = 'settings'; render()")
    pg.click("[data-act=awake]"); pg.wait_for_timeout(100)
    c.ok(pg.evaluate("settings().awake === true && __wake.asked === 0"), "turning it on in Settings holds nothing yet")
    pg.evaluate("S.tab = 'train'; S.page = null; render()"); pg.wait_for_timeout(100)
    pg.evaluate("render()"); pg.wait_for_timeout(100)
    c.ok(pg.evaluate("__wake.asked") == 1, "Train keeps the screen on, once (%s)" % pg.evaluate("__wake.asked"))
    pg.evaluate("S.tab = 'profile'; render()"); pg.wait_for_timeout(100)
    c.ok(pg.evaluate("__wake.released") == 1, "leaving Train lets the screen sleep")

    # the session summary shares to a partner, in the lifter's own unit
    pg.evaluate("S.tab = 'train'; render()")
    name = pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '100', r: '5', d: true }, it.name);
      S.sheet = { type: 'summary', dateLabel: currentDateLabel() }; render(); return it.name; })()""")
    c.ok(pg.locator("[data-act=copy-summary]").text_content().strip() == "Share", "summary button says Share")
    pg.click("[data-act=copy-summary]"); pg.wait_for_timeout(200)
    txt = pg.evaluate("(__shared[__shared.length - 1] || {}).text || ''")
    c.ok(name in txt, "the shared summary names the lift (%r)" % txt[:80])
    pg.evaluate("setSetting({ unit: 'lb' }); render()")
    html = pg.evaluate("document.getElementById('app').innerHTML")
    c.ok(" kg × " not in html and " lb × " in html, "summary best set is in the chosen unit")
    pg.evaluate("setSetting({ unit: 'kg' }); S.sheet = null; render()")

    # a lift's PB sheet charts its estimated 1RM week by week
    got = pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      S.weekOff = -1; patch(it.key, 0, { w: '90', r: '5', d: true }, it.name); S.weekOff = 0;
      const k = nn(it.name);
      const vs = liftSeries(k).map((p) => p.v);
      S.sheet = { type: 'pb', key: k, name: it.name, w: '', r: '', isNew: false, cat: 'other', catAuto: true };
      render();
      const chart = /Estimated 1RM by week/.test(document.getElementById('app').textContent) && !!document.querySelector('.chart polyline');
      S.sheet = { type: 'pb', key: null, name: '', w: '', r: '', isNew: true, cat: 'other', catAuto: true };
      render();
      const none = !/Estimated 1RM by week/.test(document.getElementById('app').textContent);
      S.sheet = null; render();
      return [vs, chart, none]; })()""")
    c.ok(got[0] == [105, 117], "per-lift trend is the best estimated 1RM each week (%s)" % got[0])
    c.ok(got[1], "a lift's PB sheet shows its trend chart")
    c.ok(got[2], "a new PB entry has no chart")
    c.ok(errs == [], "no page errors in the feature checks (%s)" % errs[:2])
    ctx.close()


DESIGN = """() => {
  const buttons = [...document.querySelectorAll('button')].filter((b) => b.offsetParent);
  /* flat "fade up" buttons: an inset line or ring is fine, a raised outer shadow is not */
  const raised = buttons.filter((b) => {
    const s = getComputedStyle(b).boxShadow;
    return s && s !== 'none' && s.split(/,(?![^(]*\\))/).some((layer) => !/inset/.test(layer));
  }).map((b) => b.className || b.textContent.trim().slice(0, 20));
  const display = [...document.querySelectorAll('#app *')].some((e) =>
    /^"?Big Shoulders Display/.test(getComputedStyle(e).fontFamily));
  return { raised, display, upnext: /up next/i.test(document.body.innerText) };
}"""

SCREENS = (
    ("train", "S.tab = 'train'; S.page = null; S.sheet = null; render(); window.scrollTo(0, 0)"),
    ("summary", "S.tab = 'train'; S.sheet = { type: 'summary', dateLabel: currentDateLabel() }; render()"),
    ("settings", "S.sheet = null; S.tab = 'profile'; S.page = 'settings'; render(); window.scrollTo(0, 0)"),
    ("pbs", "S.tab = 'profile'; S.page = 'pbs'; render(); window.scrollTo(0, 0)"),
    ("light", "setSetting({ theme: 'daylight' }); applyTheme(); S.tab = 'train'; S.page = null; render(); window.scrollTo(0, 0)"),
)

DIFF = """async ([a, b]) => {
  const load = (s) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no;
    i.src = 'data:image/png;base64,' + s; });
  const [x, y] = await Promise.all([load(a), load(b)]);
  if (x.width !== y.width || x.height !== y.height) return 1;
  const px = (n) => { const c = document.createElement('canvas'); c.width = n.width; c.height = n.height;
    const g = c.getContext('2d'); g.drawImage(n, 0, 0); return g.getImageData(0, 0, n.width, n.height).data; };
  const p = px(x), q = px(y);
  let d = 0;
  for (let i = 0; i < p.length; i += 4)
    if (Math.abs(p[i] - q[i]) + Math.abs(p[i + 1] - q[i + 1]) + Math.abs(p[i + 2] - q[i + 2]) > 48) d++;
  return d / (p.length / 4);
}"""


def design_checks(browser, url, c):
    # Ember v2 rules that must hold on every screen, then screenshots compared
    # with the last published build. A changed look is a warning, not a failure:
    # it shows on the run page so an accidental change is seen.
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '100', r: '5', d: true }, it.name); render(); })()""")
    pg.wait_for_timeout(200)
    base_dir = os.path.join(TOOLS, "shots", c.engine)
    new_dir = os.path.join(base_dir, "new")
    os.makedirs(new_dir, exist_ok=True)
    for name, js in SCREENS:
        pg.evaluate(js); pg.wait_for_timeout(250)
        d = pg.evaluate(DESIGN)
        c.ok(d["raised"] == [], "%s: no raised (3D) buttons %s" % (name, d["raised"][:3]))
        c.ok(not d["upnext"], "%s: no Up next banner" % name)
        if name in ("train", "summary", "pbs", "light"):
            c.ok(d["display"], "%s: Big Shoulders Display is in use" % name)
        mask = [pg.locator(s) for s in ("#offline-state", ".tnum:has-text('Build ')")]
        shot = pg.screenshot(mask=mask, animations="disabled")
        open(os.path.join(new_dir, name + ".png"), "wb").write(shot)
        base = os.path.join(base_dir, name + ".png")
        if not os.path.exists(base):
            c.warn("%s/%s: no baseline screenshot yet (made on the next publish)" % (c.engine, name))
            continue
        ratio = pg.evaluate(DIFF, [base64.b64encode(open(base, "rb").read()).decode(),
                                   base64.b64encode(shot).decode()])
        if ratio > 0.002:
            c.warn("%s/%s looks different from the last published build (%.1f%% of pixels) - "
                   "expected if the design changed; see the screenshots artifact" % (c.engine, name, ratio * 100))
    c.ok(errs == [], "no page errors in the design checks (%s)" % errs[:2])
    ctx.close()


# the indexes as they were before per-week caching, run in the page, to prove
# the cached ones give exactly the same answers
REFERENCE = """(() => {
  window.__refBest = function (beforeWeek) {
    const map = {};
    Object.keys(S.log.weeks || {}).forEach((week) => {
      const w = S.log.weeks[week];
      Object.keys(w).forEach((k) => {
        if (beforeWeek && week >= beforeWeek && !runOf(k)) return;
        const e = w[k];
        if (!e || !logName(e)) return;
        setIdx(e).forEach((i) => {
          const s = e[i];
          if (!s || !s.d || repsBad(s)) return;
          const ww = numOf(s.w);
          if (isNaN(ww)) return;
          const rr = numOf(s.r);
          const key = nn(logName(e));
          const cur = map[key];
          if (!cur || ww > cur.w || (ww === cur.w && (rr || 0) > (cur.r || 0)))
            map[key] = { w: ww, r: isNaN(rr) ? null : rr, week: week };
        });
      });
    });
    return map;
  };
  window.__refRec = function (beforeWeek) {
    const map = {};
    Object.keys(S.log.weeks || {}).forEach((week) => {
      const w = S.log.weeks[week];
      Object.keys(w).forEach((k) => {
        if (beforeWeek && week >= beforeWeek && !runOf(k)) return;
        const e = w[k];
        if (!e || !logName(e)) return;
        const key = nn(logName(e));
        const m = map[key] || (map[key] = { maxW: -Infinity, reps: {} });
        setIdx(e).forEach((i) => {
          const s2 = e[i];
          if (!s2 || !s2.d || repsBad(s2)) return;
          const ww = numOf(s2.w);
          if (isNaN(ww)) return;
          if (ww > m.maxW) m.maxW = ww;
          const rr = numOf(s2.r);
          if (!isNaN(rr) && (m.reps[ww] == null || rr > m.reps[ww])) m.reps[ww] = rr;
        });
      });
    });
    const man = manualPBs();
    Object.keys(man).forEach(function (k) {
      const m = man[k];
      if (!m || m.hidden) return;
      const w = numOf(m.w);
      if (isNaN(w)) return;
      const r = numOf(m.r);
      const e = map[k] || (map[k] = { maxW: -Infinity, reps: {} });
      if (w > e.maxW) e.maxW = w;
      if (!isNaN(r) && (e.reps[w] == null || r > e.reps[w])) e.reps[w] = r;
    });
    return map;
  };
  window.__refHist = function () {
    const map = {};
    const cur = wkNow();
    Object.keys(S.log.weeks || {}).forEach((week) => {
      const w = S.log.weeks[week];
      Object.keys(w).forEach((k) => {
        const run = runOf(k);
        if (week >= cur && !run) return;
        const e = w[k];
        if (!e || !logName(e)) return;
        const sets = setIdx(e).map((x) => e[x]).filter((s) => s && s.d && (s.w || s.r) && !repsBad(s));
        if (!sets.length) return;
        const key = nn(logName(e));
        (map[key] = map[key] || []).push({ week, sets, run });
      });
    });
    Object.keys(map).forEach((k) =>
      map[k].sort((a, b) => (a.week !== b.week ? (a.week < b.week ? 1 : -1) : a.run < b.run ? 1 : a.run > b.run ? -1 : 0)));
    return map;
  };
  /* JSON turns -Infinity into null; compare with it spelled out */
  window.__same = (a, b) => JSON.stringify(a, (k, v) => (v === -Infinity ? '-inf' : v)) ===
                            JSON.stringify(b, (k, v) => (v === -Infinity ? '-inf' : v));
})()"""

# three years of a seven-day program, every set ticked: a heavy upper bound
SEED_YEARS = """(() => { const dp = parsedProgram(); const weeks = S.log.weeks;
  for (let wk = 0; wk < 156; wk++) { S.weekOff = -wk; const key = wkNow(); const w = weeks[key] = weeks[key] || {};
    dp.days.forEach((d) => d.items.filter((x) => x.kind === 'ex').forEach((it) => {
      const e = w[it.key] = { n: it.name };
      for (let i = 0; i < 4; i++) e[i] = { d: true, w: String(60 + i * 2.5 + wk * 0.5).replace('.', ','), r: String(8 - (i % 3)) }; })); }
  S.weekOff = 0; persist(); saveNow(); })()"""


def storage_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("window.confirm = () => true")

    # a log in the old single record moves in, and the old record is left alone
    pg.evaluate("""(() => { clearTimeout(saveTimer); saveTimer = null; """ + CLEAR + """
      localStorage.setItem('ironlog.v1', JSON.stringify({ programs: [{ id: 'pM', title: 'Move', start: '2026-10-26',
        raw: 'Move\\nDay 1 - A\\nBench - 3x8\\nDay 2 - B\\nRow - 3x8' }], activeId: 'pM',
        log: { weeks: { '2026-10-26': { 'pM:d0e0': { 0: { d: true, w: '82,5', r: '8' }, n: 'Bench' } },
                        '2026-11-02': { 'pM:d1e0': { 0: { d: true, w: '70', r: '10' }, n: 'Row' } } },
               sessions: {}, settings: { autoRest: false }, body: { '2026-11-01': '81,2' } } })); })()""")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(700)
    v1 = pg.evaluate("localStorage.getItem('ironlog.v1')")
    got = pg.evaluate("""(() => { persist(); saveNow();
      return [S.programs[0].title, S.log.weeks['2026-10-26']['pM:d0e0'][0].w, S.log.body['2026-11-01'],
              !!localStorage.getItem('ironlog.v2'), !!localStorage.getItem('ironlog.v2.w.2026-11-02')]; })()""")
    c.ok(got == ["Move", "82,5", "81,2", True, True], "the old single record moves into the week store (%s)" % got)
    c.ok(pg.evaluate("localStorage.getItem('ironlog.v1')") == v1, "the old record is left exactly as it was")
    c.ok(pg.evaluate("localStorage.getItem('ironlog.v2').slice(0, 3)") == "LZ1", "stored text is packed")

    # what goes in comes back: every field, every week, in the same order
    before = pg.evaluate("""(() => { const it = parsedProgram().days.flatMap((d) => d.items).find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '100', r: '5', d: true }, it.name); S.log.wo = { id: 'x', resume: null };
      S.log.weeks['2026-01-05'] = { 'z:d0e0': { n: 'Ünïcode lift — test', 0: { d: true, w: '1', r: '1' } } };
      persist(); saveNow(); })()""")
    before = pg.evaluate(STATE)
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    after = pg.evaluate(STATE)
    c.ok(before == after, "a reload brings back exactly what was saved (%s)" % first_diff(json.loads(before), json.loads(after)))

    # a tick writes the week it changed, not the whole log
    writes = pg.evaluate("""(() => { const seen = []; const set = Storage.prototype.setItem;
      Storage.prototype.setItem = function (k, v) { seen.push(k); return set.call(this, k, v); };
      const it = parsedProgram().days.flatMap((d) => d.items).find((x) => x.kind === 'ex'); patch(it.key, 1, { w: '90', r: '5', d: true }, it.name);
      saveNow(); Storage.prototype.setItem = set; return seen; })()""")
    c.ok(len(writes) >= 1 and all(k.startswith("ironlog.v2.w.") or k == "ironlog.v2" for k in writes) and len(writes) <= 2,
         "a tick rewrites only its own week (%s)" % writes)

    # a week saved just before a crash, never listed by the root, is still found
    pg.evaluate("""localStorage.setItem('ironlog.v2.w.2025-03-03', packText(JSON.stringify(
      { 'q:d0e0': { n: 'Orphan', 0: { d: true, w: '5', r: '5' } } })))""")
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    c.ok(pg.evaluate("!!(S.log.weeks['2025-03-03'] && S.log.weeks['2025-03-03']['q:d0e0'])"), "an unlisted week is picked up")

    # a damaged week is set aside for the rescue page, the rest loads
    pg.evaluate("localStorage.setItem('ironlog.v2.w.2025-03-03', 'LZ1999:' + 'x'.repeat(40))")
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    got = pg.evaluate("""[!S.log.weeks['2025-03-03'], !!localStorage.getItem('ironlog.v2.bad.2025-03-03'),
      !localStorage.getItem('ironlog.v2.w.2025-03-03'), !!S.log.weeks['2026-10-26'], /set aside/.test(document.body.innerText)]""")
    c.ok(got == [True, True, True, True, True], "a damaged week is set aside and named, the rest loads (%s)" % got)
    pg.evaluate("localStorage.removeItem('ironlog.v2.bad.2025-03-03')")

    # an unreadable root: the app opens, says so, and never saves over it
    good = pg.evaluate("localStorage.getItem('ironlog.v2')")
    pg.evaluate("localStorage.setItem('ironlog.v2', 'LZ1999:broken')")
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    got = pg.evaluate("""(() => { const it = parsedProgram().days.flatMap((d) => d.items).find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '1', r: '1', d: true }, it.name); saveNow();
      return [appAlive === true, localStorage.getItem('ironlog.v2'), /could not be read/.test(document.body.innerText),
              !!document.querySelector('.nag a[href="rescue.html"]')]; })()""")
    c.ok(got == [True, "LZ1999:broken", True, True], "an unreadable store is never saved over (%s)" % (got,))
    pg.evaluate("localStorage.setItem('ironlog.v2', %s)" % json.dumps(good))
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)

    # full: the frozen old record goes first, and the save then lands
    got = pg.evaluate("""(() => { localStorage.setItem('ironlog.v1', '{"programs":[]}');
      const set = Storage.prototype.setItem;
      Storage.prototype.setItem = function (k, v) {
        if (k.indexOf('ironlog.v2') === 0 && localStorage.getItem('ironlog.v1') != null)
          throw new DOMException('full', 'QuotaExceededError');
        return set.call(this, k, v); };
      const it = parsedProgram().days.flatMap((d) => d.items).find((x) => x.kind === 'ex'); patch(it.key, 2, { w: '77', r: '7', d: true }, it.name);
      saveNow(); Storage.prototype.setItem = set;
      return [localStorage.getItem('ironlog.v1'), unpackText(localStorage.getItem('ironlog.v2.w.' + wkNow())).indexOf('"77"') > 0]; })()""")
    c.ok(got == [None, True], "when full, the old record is dropped and the save lands (%s)" % got)

    # Settings says how much room is used
    pg.evaluate("S.tab = 'profile'; S.page = 'settings'; render()")
    c.ok(re.search(r"Using (under 0\.1|\d+\.\d) of about 5 MB", pg.evaluate("document.getElementById('app').textContent") or ""),
         "Settings shows the room used")
    c.ok(errs == [], "no page errors in the storage checks (%s)" % errs[:2])
    ctx.close()


def undo_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("window.confirm = () => true")
    snap = pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '123', r: '4', d: true }, it.name); persist(); saveNow(); })()""")
    # as the app sees it after an ordinary reload, which fills in empty defaults
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    pg.evaluate("window.confirm = () => true")
    snap = pg.evaluate(STATE)
    # restore a backup, then undo it
    ok = pg.evaluate("""restoreBackup(JSON.stringify({ programs: [{ id: 'pR', title: 'Restored', raw: 'Restored\\nMonday - A\\nCurl - 3x10' }],
      activeId: 'pR', log: { weeks: {}, sessions: {}, settings: {} } }))""")
    pg.wait_for_timeout(400)
    c.ok(ok and pg.evaluate("S.programs[0].title") == "Restored", "a backup restores")
    pg.evaluate("S.tab = 'profile'; S.page = 'settings'; render()")
    c.ok(pg.locator("[data-act=undo-big]").count() == 1, "Settings offers to undo the restore")
    pg.click("[data-act=undo-big]"); pg.wait_for_load_state("load"); pg.wait_for_timeout(800)
    got = pg.evaluate(STATE)
    c.ok(got == snap, "undo puts back exactly what was there before the restore (%s)" % first_diff(json.loads(snap), json.loads(got)))
    c.ok(pg.evaluate("undoInfo() === null"), "the undo copy is used up")

    # delete a program, bring it back
    pg.evaluate("window.confirm = () => true")
    n0 = pg.evaluate("S.programs.length")
    pg.evaluate("""(() => { S.programs.push({ id: 'pX', title: 'Extra', raw: 'Extra\\nMonday - A\\nCurl - 3x10' }); persist(); saveNow();
      S.tab = 'library'; S.progView = 'pX'; render(); })()""")
    pg.click('.progpage [data-act=del-prog][data-id=pX]'); pg.wait_for_timeout(400)
    c.ok(pg.evaluate("S.progView") is None, "deleting from its page goes back to the list")
    c.ok(pg.evaluate("S.programs.length") == n0, "the program is deleted")
    c.ok((pg.evaluate("undoInfo()") or {}).get("label") == 'Bring back "Extra"', "the undo is named for it")
    pg.evaluate("takeBigUndo()"); pg.wait_for_load_state("load"); pg.wait_for_timeout(800)
    c.ok(pg.evaluate("S.programs.some((p) => p.id === 'pX')"), "undo brings the program back")

    # kg -> lb, undone
    pg.evaluate("window.confirm = () => true")
    w0 = pg.evaluate("JSON.stringify(S.log.weeks)")
    pg.evaluate("S.tab = 'profile'; S.page = 'settings'; render()")
    pg.click("[data-act=unit][data-u=lb]"); pg.wait_for_timeout(400)
    c.ok(pg.evaluate("unit()") == "lb" and pg.evaluate("JSON.stringify(S.log.weeks)") != w0, "converted to lb")
    pg.evaluate("takeBigUndo()"); pg.wait_for_load_state("load"); pg.wait_for_timeout(800)
    c.ok(pg.evaluate("unit()") == "kg" and pg.evaluate("JSON.stringify(S.log.weeks)") == w0, "undo puts every weight back in kg")

    # kept for 7 days only
    pg.evaluate("keepUndo('tested', 'Undo the test'); const m = JSON.parse(localStorage.getItem(UNDO_META)); m.at -= 8 * 86400000; localStorage.setItem(UNDO_META, JSON.stringify(m))")
    pg.reload(wait_until="load"); pg.wait_for_timeout(700)
    c.ok(pg.evaluate("undoInfo() === null && localStorage.getItem(UNDO) === null"), "an undo copy older than 7 days is dropped")
    c.ok(errs == [], "no page errors in the undo checks (%s)" % errs[:2])
    ctx.close()


def link_and_rescue_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    # a program survives the trip through a link, accents and all
    got = pg.evaluate("""(() => { const p = { title: 'Pëak — Week', raw: 'Pëak — Week\\nMonday – Push\\nBench Press – 4×8\\n' };
      const u = progLink(p); const r = readProgLink(u);
      return [u.indexOf('#p=') > 0, !!r && r.r === p.raw && r.t === p.title, readProgLink('nothing here') === null,
              readProgLink(u.slice(0, -6) + '!!!!!!') === null]; })()""")
    c.ok(got == [True, True, True, True], "program links carry the text exactly and reject junk (%s)" % got)
    link = pg.evaluate("progLink({ title: 'Linked', raw: 'Linked\\nMonday - Push\\nBench - 3x8\\nTuesday - Pull\\nRow - 3x8' })")
    pg.goto("about:blank")
    pg.goto(url + "#p=" + link.split("#p=")[1], wait_until="load"); pg.wait_for_timeout(800)
    got = pg.evaluate("[S.editing, S.draft && S.draft.text.split('\\n')[0], location.hash]")
    c.ok(got == ["new", "Linked", ""], "opening a link puts the program in the editor and clears the address (%s)" % got)
    pg.evaluate("S.editing = 'new'; S.draft = { text: '', start: defaultStart() }; render()")
    ta = pg.locator("textarea[data-in=paste-text]")
    ta.fill("Here you go: " + link); ta.dispatch_event("input"); pg.wait_for_timeout(200)
    c.ok(pg.evaluate("S.draft.text.split('\\n')[0]") == "Linked", "pasting a link fills in the program it carries")
    pg.evaluate("S.editing = null; render()")

    # a lift's PB sheet lists its recent weeks, newest first
    got = pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      S.weekOff = -1; patch(it.key, 0, { w: '82,5', r: '6', d: true }, it.name); S.weekOff = 0;
      patch(it.key, 0, { w: '85', r: '5', d: true }, it.name); patch(it.key, 1, { w: '85', r: '4', d: true }, it.name);
      const r = liftRecent(nn(it.name), 5).map((x) => x.sets.join(' / '));
      S.sheet = { type: 'pb', key: nn(it.name), name: it.name, w: '', r: '', isNew: false, cat: 'other', catAuto: true };
      render(); const shown = /Recent weeks/.test(document.getElementById('app').textContent);
      S.sheet = null; render(); return [r, shown]; })()""")
    c.ok(got[0][:2] == ["85 × 5 / 85 × 4", "82,5 × 6"] and got[1], "PB sheet lists recent weeks as logged (%s)" % got)

    # the rescue page reads the packed store and hands back a backup Restore takes
    pg.evaluate("persist(); saveNow()")
    app = pg.evaluate("JSON.stringify({ p: S.programs, w: S.log.weeks, b: S.log.body || {} })")
    rescue = url.rsplit("/", 1)[0] + "/rescue.html"
    try:
        import urllib.request
        urllib.request.urlopen(rescue)
    except Exception:  # testing src/WorkoutApp.html: the page lives in the repo root
        here = os.path.join(TOOLS, "..", "rescue.html")
        ctx.route("**/rescue.html", lambda route: route.fulfill(path=here, content_type="text/html"))
    pg.goto(rescue, wait_until="load"); pg.wait_for_timeout(300)
    text = pg.input_value("#out")
    try:
        d = json.loads(text)
        same = json.dumps({"p": d["programs"], "w": d["log"]["weeks"], "b": d["log"].get("body", {})}, separators=(",", ":"), ensure_ascii=False)
    except Exception as e:
        d, same = None, "unreadable: %s" % e
    c.ok(d is not None and json.loads(same) == json.loads(app), "the rescue page reads back everything the app stored")
    pg.goto(url, wait_until="load"); pg.wait_for_timeout(700)
    pg.evaluate("window.confirm = () => true")
    c.ok(pg.evaluate("restoreBackup", text), "what the rescue page gives back restores")
    c.ok(errs == [], "no page errors in the link and rescue checks (%s)" % errs[:2])
    ctx.close()


def cache_checks(browser, url, c):
    # the cached indexes agree with the originals through a run of edits
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate(REFERENCE)
    bad = pg.evaluate("""(() => { let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      const days = parsedProgram().days; const fails = [];
      for (let step = 0; step < 300; step++) {
        S.weekOff = -Math.floor(rnd() * 6);
        const d = days[Math.floor(rnd() * days.length)]; const exs = d.items.filter((x) => x.kind === 'ex');
        if (!exs.length) continue;
        const it = exs[Math.floor(rnd() * exs.length)];
        const r = rnd();
        const v = r < 0.6 ? { w: String(40 + Math.floor(rnd() * 80)), r: String(1 + Math.floor(rnd() * 12)), d: true }
                : r < 0.8 ? { w: '', r: '', d: false } : { w: 'x', r: '0', d: true };
        patch(it.key, Math.floor(rnd() * 4), v, it.name);
        if (rnd() < 0.1) { const m = manualPBs(); m[nn(it.name)] = { name: it.name, w: String(200 + step), r: '1' }; persist(); }
        if (rnd() < 0.05) S.log = JSON.parse(JSON.stringify(S.log));
        const wk = wkNow(); S.weekOff = 0;
        const checks = [['best', bestIndex(null), __refBest(null)], ['best<', bestIndex(wk), __refBest(wk)],
          ['rec', recordIndex(null), __refRec(null)], ['rec<', recordIndex(wkNow()), __refRec(wkNow())],
          ['hist', historyIndex(), __refHist()]];
        checks.forEach((x) => { if (!__same(x[1], x[2])) fails.push(step + ':' + x[0]); });
        if (fails.length > 3) break;
      }
      return fails; })()""")
    c.ok(bad == [], "cached PB and history indexes match the originals over 300 edits (%s)" % bad[:4])
    c.ok(errs == [], "no page errors in the cache checks (%s)" % errs[:2])
    ctx.close()


# per-engine ceiling for one tick (save, PB check, full redraw) with three
# years logged; CI runners are slower than a laptop, so this is generous
TICK_BUDGET_MS = {"chromium": 150, "webkit": 250}  # measured 52 / 72 ms on a laptop; ~300 before caching


def scale_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate(SEED_YEARS)
    stored = pg.evaluate("storageBytes()")
    raw = pg.evaluate("JSON.stringify({ programs: S.programs, log: S.log }).length * 2")
    c.ok(stored < raw / 4 and stored < 1.5 * 1048576,
         "three years of logs pack small (%d KB stored, %d KB unpacked)" % (stored // 1024, raw // 1024))
    before = pg.evaluate("JSON.stringify(S.log.weeks)")
    pg.reload(wait_until="load"); pg.wait_for_timeout(1500)
    c.ok(pg.evaluate("JSON.stringify(S.log.weeks)") == before, "three years come back intact after a reload")
    ms = pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex'); const t = [];
      for (let i = 0; i < 7; i++) { const a = performance.now();
        patch(it.key, i % 4, { w: String(100 + i), r: '5', d: true }, it.name); render(); saveNow();
        t.push(performance.now() - a); }
      t.sort((a, b) => a - b); return Math.round(t[3]); })()""")
    budget = TICK_BUDGET_MS.get(c.engine, 200)
    c.ok(ms <= budget, "a tick with three years logged takes %d ms (budget %d)" % (ms, budget))
    c.ok(errs == [], "no page errors at scale (%s)" % errs[:2])
    ctx.close()



XP_UNIT = r"""(() => {
  const out = {};
  out.lv = [levelOf(0).level, levelOf(1049).level, levelOf(1050).level, levelOf(1050 + 1099).level, levelOf(1050 + 1100).level];
  out.st = [1, 3, 4, 10, 46, 54, 55, 58].map((L) => { const s = stageOf(L); return [s.raw, s.rank, s.div, s.prestige]; });
  out.names = [stageName(stageOf(1)), stageName(stageOf(19)), stageName(stageOf(54)), stageName(stageOf(58))];
  out.toNext = xpToNextStage(Object.assign(levelOf(0), { st: stageOf(1) }));
  const dp = parsedProgram(), pid = activeProgram().id;
  const exDays = dp.days.filter((d) => d.items.some((x) => x.kind === 'ex'));
  const day = exDays[0], ex = day.items.filter((x) => x.kind === 'ex');
  const k0 = pid + ':' + day.id + 'e0', k1 = pid + ':' + day.id + 'e1', sk = pid + ':' + day.id;
  const lift = ex[0].name;
  const put = (wk, key, name, sets) => { const e = { n: name };
    sets.forEach((s, i) => (e[i] = Object.assign({ d: true }, s))); (S.log.weeks[wk] = S.log.weeks[wk] || {})[key] = e; };
  const W = [wkKey(-5), wkKey(-4), wkKey(-3), wkKey(-2), wkKey(-1)];
  S.log.weeks = {}; S.log.sessions = {}; S.log.pbs = {};
  put(W[0], k0, lift, [{ w: '100', r: '5' }, { w: '100', r: '5', d: false }, { w: '', r: '5' }]);   // first time: 1 set, no PB
  put(W[1], k0, lift, [{ w: '100', r: '6' }]);                       // rep PB
  put(W[2], k0, lift, [{ w: '105', r: '3' }]);                       // weight PB
  put(W[3], k0, lift, [{ w: '90', r: '10' }]);                       // nothing
  put(W[4], k0, lift, Array.from({ length: 45 }, () => ({ w: '20', r: '5' })));  // capped at 40
  forgetWeekText();
  const g = (wk) => { const p = progressState(); const x = p.per[wk + '|' + sk]; return x ? [x.sets, x.pbs.map((b) => b.kind).join(''), x.xp, x.capped] : null; };
  out.weeks = W.map(g);
  manualPBs()[nn(lift)] = { w: '500', r: '1' }; forgetWeekText();
  out.manual = progressState().xp;
  (S.log.sessions[W[3]] = {})[sk] = { at: W[3] + 'T10:00:00Z', sets: 1, volume: 900 }; forgetWeekText();
  out.session = g(W[3]);
  // the fourth session of a calendar week brings the bonus
  const WB = wkKey(-6); S.log.sessions[WB] = {};
  const ks = [0, 1, 2, 3].map((i) => pid + ':d9' + i);
  ks.forEach((k, i) => (S.log.sessions[WB][k] = { at: '2026-06-0' + (i + 1) + 'T09:00:00Z', d: '2026-06-0' + (i + 1), sets: 0 }));
  forgetWeekText();
  const pw = progressState();
  out.week = ks.map((k) => !!(pw.per[WB + '|' + k] || {}).week);
  delete S.log.sessions[WB][ks[1]]; forgetWeekText();
  const pw2 = progressState();
  out.weekMissing = ks.some((k) => !!(pw2.per[WB + '|' + k] || {}).week);
  out.total = progressState().xp;
  return out;
})()"""

XP_FLOW = r"""(() => {
  const out = {};
  const pid = activeProgram().id, day = parsedProgram().days.find((d) => d.items.some((x) => x.kind === 'ex'));
  const it = day.items.find((x) => x.kind === 'ex');
  S.log.weeks = {}; S.log.sessions = {}; delete S.log.settings.xpSeen; delete S.log.settings.medalSeen;
  forgetWeekText();
  S.sheet = null; checkStageUp();
  out.quiet = [S.sheet, settings().xpSeen];                      // nothing logged: no reveal, set silently
  delete S.log.settings.xpSeen;
  const wk = wkKey(-1);
  S.log.weeks[wk] = {}; S.log.sessions[wk] = {};
  for (let i = 0; i < 80; i++) {                                  // 80 full days: enough XP to pass a rank
    const dk = pid + ':run2026010' + (i % 9 + 1) + ':d' + (100 + i);
    const e = { n: it.name };
    for (let j = 0; j < 40; j++) e[j] = { w: '50', r: '5', d: true };
    S.log.weeks[wk][dk + 'e0'] = e;
    S.log.sessions[wk][dk] = { at: wk + 'T10:00:00Z', sets: 40 };
  }
  forgetWeekText();
  S.sheet = null; checkStageUp();
  out.reveal = [S.sheet && S.sheet.type, settings().xpSeen === progressState().st.raw];
  S.sheet = null; checkStageUp();
  out.intro = S.sheet && S.sheet.type;
  S.sheet = null; checkStageUp();
  out.once = S.sheet;
  const raw = progressState().st.raw;
  setSetting({ xpSeen: raw - 1 }); checkStageUp();
  out.stage = [S.sheet && S.sheet.type, settings().xpSeen];
  S.sheet = null; setSetting({ xpSeen: 0 }); checkStageUp();
  out.rank = S.sheet && S.sheet.type;
  render();
  out.rankHtml = !!document.querySelector('.rankup .emb');
  S.sheet = null; setSetting({ xpSeen: raw + 4 }); checkStageUp();
  out.down = [S.sheet, settings().xpSeen === raw];                // sets deleted: follows down, no sheet
  S.log.weeks = {}; S.log.sessions = {}; delete S.log.settings.xpSeen; delete S.log.settings.medalSeen; forgetWeekText();
  (S.log.sessions[wk] = {})[pid + ':' + day.id] = { at: wk + 'T10:00:00Z', sets: 1 };
  S.sheet = null; checkStageUp(true);
  out.first = S.sheet;                                            // a brand-new user's first session: no reveal
  out.raw = raw;
  return out;
})()"""


def xp_checks(browser, url, c):
    # Levels and ranks are worked out from the log: check each XP rule on a
    # hand-built log, then the once-only celebration flow and the screens.
    ctx, pg, errs = fresh(browser, url)
    u = pg.evaluate(XP_UNIT)
    c.ok(u["lv"] == [1, 1, 2, 2, 3], "xp: level boundaries (cost 1000 + 50L) %s" % (u["lv"],))
    c.ok(u["st"] == [[0, 0, 0, 0], [0, 0, 0, 0], [1, 0, 1, 0], [3, 1, 0, 0], [15, 5, 0, 0], [17, 5, 2, 0], [18, 5, 2, 1], [19, 5, 2, 2]],
         "xp: stage every 3 levels, prestige past Meteorite III %s" % (u["st"],))
    c.ok(u["names"] == ["Ore I", "Wrought I", "Meteorite III", "Meteorite III \u26052"], "xp: stage names %s" % (u["names"],))
    c.ok(u["toNext"] == 1050 + 1100 + 1150, "xp: XP to next stage from zero %s" % (u["toNext"],))
    w = u["weeks"]
    c.ok(w[0] == [1, "", 5, False], "xp: first time a lift is logged sets the bar, unticked/blank sets earn nothing %s" % (w[0],))
    c.ok(w[1] == [1, "", 5, False], "xp: more reps at the record weight is not a PB %s" % (w[1],))
    c.ok(w[2] == [1, "w", 105, False], "xp: heavier than ever is a weight PB %s" % (w[2],))
    c.ok(w[3] == [1, "", 5, False], "xp: a lighter set is no PB %s" % (w[3],))
    c.ok(w[4] == [40, "", 200, True], "xp: sets capped at 40 a day %s" % (w[4],))
    c.ok(u["manual"] == 320, "xp: hand-entered PBs earn nothing %s" % (u["manual"],))
    c.ok(u["session"] == [1, "", 55, False], "xp: a logged session adds 50 %s" % (u["session"],))
    c.ok(u["week"] == [False, False, False, True], "xp: week bonus lands on the 4th session of the week %s" % (u["week"],))
    c.ok(not u["weekMissing"], "xp: no week bonus with three sessions")
    f = pg.evaluate(XP_FLOW)
    c.ok(f["quiet"][0] is None and f["quiet"][1] == 0, "xp: empty log gets no reveal %s" % (f["quiet"],))
    c.ok(f["reveal"] == ["reveal", True], "xp: a log from before levels gets the reveal once %s" % (f["reveal"],))
    c.ok(f["intro"] == "medals", "medals: medals already earned are shown once after the reveal %s" % f["intro"])
    c.ok(f["once"] is None, "xp: the reveal is not shown twice")
    c.ok(f["raw"] >= 4, "xp: flow seed passes a rank (stage %s)" % f["raw"])
    c.ok(f["raw"] % 3 != 0, "xp: flow seed lands mid-rank (stage %s)" % f["raw"])
    c.ok(f["stage"] == ["stageup" if f["raw"] % 3 else "rankup", f["raw"]], "xp: a new division shows the stage-up sheet %s" % (f["stage"],))
    c.ok(f["rank"] == "rankup" and f["rankHtml"], "xp: a new rank shows the rank-up screen")
    c.ok(f["first"] is None, "xp: a first-ever session gets no reveal")
    c.ok(f["down"] == [None, True], "xp: after sets are deleted the level drops quietly %s" % (f["down"],))
    # screens: Profile card, Progress page, summary XP, all without errors
    pg.evaluate("S.sheet = null; S.tab = 'profile'; S.page = null; render()")
    c.ok(pg.locator(".rankcard .emb").count() == 1, "xp: rank card on Profile")
    pg.locator(".rankcard").click()
    pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.page") == "progress" and pg.locator(".road-row").count() == 6, "xp: rank card opens Progress with the road")
    pg.evaluate("""(() => { S.tab = 'train'; S.page = null; const it = currentDay().items.find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '999', r: '5', d: true }, it.name); S.sheet = { type: 'summary', dateLabel: currentDateLabel() }; render(); })()""")
    c.ok("XP" in (pg.locator(".sumxp").inner_text() if pg.locator(".sumxp").count() else ""), "xp: summary shows what logging brings")
    pg.locator("[data-act=log-session]").click()
    pg.wait_for_timeout(150)
    c.ok(pg.evaluate("S.sheet === null || ['stageup', 'rankup', 'medals', 'reveal'].includes(S.sheet.type)"), "xp: logging closes the summary or celebrates")
    c.ok(not errs, "xp: no page errors %s" % errs[:2])
    ctx.close()


MEDAL_UNIT = r"""(() => {
  const out = {};
  const pid = activeProgram().id, wk = wkKey(-2);
  S.log.weeks = {}; S.log.sessions = {}; S.log.body = { '2026-01-01': '80' };
  const put = (k, name, w, r) => { S.log.weeks[wk] = S.log.weeks[wk] || {}; S.log.weeks[wk][k] = { n: name, 0: { w: w, r: r, d: true } }; };
  put(pid + ':d1e0', 'Bench Press', '100', '5');
  put(pid + ':d1e1', 'Back Squat', '110', '3');
  put(pid + ':d1e2', 'Romanian Deadlift', '200', '5');
  put(pid + ':d1e3', 'Incline Bench Press', '150', '5');
  const at = new Date(2026, 0, 5, 6, 15).toISOString();
  (S.log.sessions[wk] = {})[pid + ':d1'] = { at: at, d: wk, sets: 4 };
  forgetWeekText();
  const tier = () => { const m = {}; medalState().list.forEach((x) => (m[x.id] = x.tier)); return m; };
  let t = tier();
  out.first = [t['plate-bench'], t['plate-squat'], t['plate-dead'], t['bw-bench'], t['bw-squat'], t['early'], t['late'], t.sessions];
  const ms = medalState();
  out.total = ms.total;
  out.hidden = ms.list.filter((m) => m.hidden).map((m) => m.name);
  // the sheet: seen now, then a heavier bench is gold
  setSetting({ xpSeen: 999, medalSeen: tier() }); S.sheet = null;
  put(pid + ':d1e0', 'Bench Press', '140', '1'); forgetWeekText();
  checkStageUp();
  out.sheet = S.sheet && [S.sheet.type, S.sheet.ids.join(',')];
  render();
  out.svg = document.querySelectorAll('.sheet svg.medal').length;
  S.sheet = null; checkStageUp();
  out.again = S.sheet;
  S.tab = 'profile'; S.page = 'progress'; S.progTab = 'badges'; render();
  out.cells = document.querySelectorAll('.mcell').length;
  return out;
})()"""


def medal_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    m = pg.evaluate(MEDAL_UNIT)
    c.ok(m["first"] == [2, 1, 0, 3, 0, 3, 0, 0],
         "medals: plate tiers, variations excluded, bodyweight ratio, early session %s" % (m["first"],))
    c.ok(m["total"] == 31, "medals: 31 in all (%s)" % m["total"])
    c.ok(m["hidden"] == ["Hidden", "Hidden", "Hidden"], "medals: unearned hidden ones stay hidden %s" % (m["hidden"],))
    c.ok(m["sheet"] == ["medals", "plate-bench"], "medals: a new tier shows the medal sheet %s" % (m["sheet"],))
    c.ok(m["svg"] >= 1, "medals: the sheet draws the medal")
    c.ok(m["again"] is None, "medals: shown once")
    c.ok(m["cells"] == 15, "medals: the Medals tab lists every medal (%s)" % m["cells"])
    c.ok(not errs, "medals: no page errors %s" % errs[:2])
    ctx.close()


PB_MEAS = r"""(() => {
  const out = {};
  const pid = activeProgram().id;
  S.log.weeks = {}; S.log.sessions = {}; S.log.pbs = {};
  const put = (wk, k, name, w, r) => { (S.log.weeks[wk] = S.log.weeks[wk] || {})[k] = { n: name, 0: { w: w, r: r, d: true } }; };
  const W = [wkKey(-10), wkKey(-9), wkKey(-8), wkKey(-1)];
  put(W[0], pid + ':d1e0', 'Bench Press', '80', '5');
  put(W[1], pid + ':d1e0', 'Bench Press', '85', '5');
  put(W[2], pid + ':d1e0', 'Bench Press', '85', '6');
  put(W[3], pid + ':d1e0', 'Bench Press', '85', '6');
  put(W[0], pid + ':d1e1', 'Leg Press', '100', '10');
  put(W[3], pid + ':d1e1', 'Leg Press', '120', '10');
  S.log.body = { [W[0]]: '82', [W[3]]: '80' };
  forgetWeekText();
  const p = progressState();
  out.hist = (p.hist[nn('Bench Press')] || []).map((x) => [x.w, x.r, x.pb]);
  out.log = p.pbLog.map((x) => [x.name, x.add]);
  out.stall = stallWeeks(p.hist[nn('Bench Press')]);
  S.tab = 'profile'; S.page = 'pbs'; render();
  out.big = document.querySelectorAll('.b3row .b3').length;
  out.bw = (document.querySelector('.b3 .b3-bw') || {}).textContent || '';
  out.recent = document.querySelectorAll('[data-act=lift-open].gl-row').length;
  document.querySelector('.b3[data-act=lift-open]').click();
  out.lift = [S.page, document.querySelectorAll('.trend .tr-dot').length, document.querySelectorAll('.liftpage .gl-row').length,
    !!document.querySelector('[data-act=pb-edit]')];
  document.querySelector('.backbtn').click();
  out.back = S.page;
  S.page = 'measures'; setSetting({ goalW: '78' }); render();
  out.meas = [!!document.querySelector('.bwcard .trend'), !!document.querySelector('.tr-goal'), document.querySelectorAll('.bw-chip').length,
    document.querySelectorAll('.tg-row').length > 0, !!document.querySelector('input[data-in=bodyw]')];
  out.goal = document.querySelector('.bw-goal .gl-s').textContent;
  return out;
})()"""


def pb_measures_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    m = pg.evaluate(PB_MEAS)
    c.ok(m["hist"] == [[80, 5, False], [85, 5, True], [85, 6, False], [85, 6, False]], "bests: a lift's history, PB only when heavier %s" % (m["hist"],))
    c.ok(m["log"] == [["Bench Press", 5], ["Leg Press", 20]], "bests: recent PBs with what was added %s" % (m["log"],))
    c.ok(m["stall"] >= 6, "bests: a lift with no heavier set for 6+ weeks is flagged (%s)" % m["stall"])
    c.ok(m["big"] == 3 and "BW" in m["bw"], "bests: big three with x body weight %s" % m["bw"])
    c.ok(m["recent"] == 2, "bests: recent PBs listed")
    c.ok(m["lift"] == ["lift", 1, 4, True], "bests: lift page with chart, PB dot, sessions and edit %s" % (m["lift"],))
    c.ok(m["back"] == "pbs", "bests: back from a lift returns to Personal bests")
    c.ok(m["meas"] == [True, True, 3, True, True], "measures: chart, goal line, changes, tonnage by group, today's entry %s" % (m["meas"],))
    c.ok("to go" in m["goal"], "measures: goal says how far to go (%s)" % m["goal"])
    c.ok(not errs, "bests/measures: no page errors %s" % errs[:2])
    ctx.close()


FOCUS = r"""(() => {
  const out = {};
  const pid = activeProgram().id;
  S.log.weeks = {}; S.log.sessions = {}; S.log.pbs = {};
  const put = (wk, k, name, w, r, n) => { const e = { n: name };
    for (let i = 0; i < (n || 1); i++) e[i] = { w: w, r: r, d: true }; (S.log.weeks[wk] = S.log.weeks[wk] || {})[k] = e; };
  const W = [wkKey(-6), wkKey(-5), wkKey(-4), wkKey(0)];
  put(W[0], pid + ':d1e0', 'Hip Thrust', '100', '8');
  put(W[1], pid + ':d1e0', 'Hip Thrust', '100', '10');
  put(W[2], pid + ':d1e0', 'Hip Thrust', '105', '6');
  put(W[0], pid + ':d1e1', 'Romanian Deadlift', '70', '8');
  put(W[0], pid + ':d1e2', 'Bulgarian Split Squat', '16', '10');
  put(W[0], pid + ':d1e3', 'Bench Press', '60', '5');
  put(W[3], pid + ':d1e0', 'Hip Thrust', '60', '12', 3);
  put(W[3], pid + ':d1e1', 'Romanian Deadlift', '40', '10', 2);
  (S.log.sessions[W[3]] = S.log.sessions[W[3]] || {})[pid + ':d1'] = { at: todayISO() + 'T09:00:00', d: todayISO() };
  S.log.body = { [W[0]]: '62' };
  forgetWeekText(); progMemo = null;
  let p = progressState();
  out.strength = [p.pbs, p.pbLog.map((x) => x.reps || 0).join(','), trainFocus(), RK()[0].name, stageName(stageOf(1))];
  const ids = () => medalState().list.map((m) => m.id);
  out.sMedals = [ids().includes('plate-bench'), ids().some((x) => x.indexOf('glute-') === 0)];
  S.tab = 'profile'; S.page = 'pbs'; render();
  out.sCards = [...document.querySelectorAll('.b3row .b3 .b3-top > span')].map((e) => e.textContent);
  out.sChart = document.querySelectorAll('.mus').length;
  setSetting({ xpSeen: 0, medalSeen: {} });
  S.page = 'settings'; render();
  out.setRow = document.querySelectorAll('[data-act=focus-set]').length;
  document.querySelector('[data-act=focus-set][data-f=shape]').click();
  checkStageUp(false);
  out.silent = [S.sheet, settings().xpSeen === progressState().st.raw, 'glute-hip' in settings().medalSeen];
  p = progressState();
  out.shape = [p.pbs, p.pbLog.map((x) => x.reps || 0).join(','), trainFocus(), RK()[0].name, stageName(stageOf(1))];
  const ms = medalState().list;
  out.tiers = ['glute-hip', 'glute-rdl', 'glute-bss'].map((id) => (ms.find((m) => m.id === id) || {}).tier);
  out.noPlate = !ms.some((m) => m.id.indexOf('plate-') === 0 || m.id.indexOf('bw-') === 0);
  S.page = 'pbs'; render();
  out.cards = [...document.querySelectorAll('.b3row .b3 .b3-top > span')].map((e) => e.textContent);
  out.chart = [...document.querySelectorAll('.mus')].slice(0, 2).map((e) => e.textContent);
  out.recent = [...document.querySelectorAll('.rp-r b')].map((e) => e.textContent);
  document.querySelector('[data-act=sig-open]').click();
  out.sheet = [S.sheet && S.sheet.type, document.querySelectorAll('.sigmark.on').length];
  document.querySelector('.sigmark.on').closest('button').click();
  document.querySelector('[data-act=sig-done]').click();
  out.picked = [settings().sig.shape.length, document.querySelectorAll('.b3row .b3').length];
  document.querySelector('[data-act=sig-open]').click();
  document.querySelector('[data-act=sig-reset]').click();
  out.reset = [settings().sig.shape, document.querySelectorAll('.b3row .b3').length];
  S.page = 'progress'; S.progTab = null; render();
  out.road = [...document.querySelectorAll('.road-name')].map((e) => e.textContent).join(',');
  out.rkn = document.querySelectorAll('[data-act=rank-names]').length;
  out.rknOn = document.querySelector('[data-act=rank-names].on').dataset.v;
  document.querySelector('[data-act=rank-names][data-v=forge]').click();
  out.forge = [document.querySelector('.road-name').textContent, document.querySelector('[data-act=rank-names].on').dataset.v];
  /* a new focus brings its own names back */
  setSetting({ focus: 'strength' });
  { const bt = document.createElement('button'); bt.dataset.act = 'focus-set'; bt.dataset.f = 'shape';
    document.body.appendChild(bt); bt.click(); bt.remove(); }
  out.refocus = [settings().rankNames == null, gemsOn()];
  setSetting({ rankNames: null });
  S.pbFlash = { k: 'x', i: 0, at: Date.now(), reps: 2 };
  out.chip = pbChip();
  /* the hint: mostly glute work over three weeks, no focus chosen */
  setSetting({ focus: null, focusTip: null });
  put(W[3], pid + ':d1e4', 'Cable Kickback', '15', '15', 30);
  forgetWeekText(); progMemo = null;
  S.page = 'pbs'; render();
  out.tip = !!document.querySelector('.focustip');
  document.querySelector('[data-act=focus-tip-no]').click();
  out.tipGone = [!document.querySelector('.focustip'), settings().focusTip, trainFocus()];
  return out;
})()"""


def focus_checks(browser, url, c):
    ctx, pg, errs = fresh(browser, url)
    m = pg.evaluate(FOCUS)
    c.ok(m["strength"] == [1, "0", "strength", "Ore", "Ore I"], "focus: strength by default, a PB is heavier, Forge names %s" % (m["strength"],))
    c.ok(m["sMedals"] == [True, False], "focus: strength keeps the plate clubs %s" % (m["sMedals"],))
    c.ok(m["sCards"] == ["Bench", "Squat", "Deadlift"] and m["sChart"] == 0, "focus: strength signature lifts are the big three, no muscle chart %s" % (m["sCards"],))
    c.ok(m["setRow"] == 2, "focus: Settings offers Strength / Shape")
    c.ok(m["silent"] == [None, True, True], "focus: switching moves level and medals quietly %s" % (m["silent"],))
    c.ok(m["shape"] == [2, "2,0", "shape", "Quartz", "Quartz I"], "focus: shape counts rep PBs, Gem names %s" % (m["shape"],))
    c.ok(m["tiers"] == [2, 2, 1] and m["noPlate"], "focus: glute clubs against body weight replace plate clubs %s" % (m["tiers"],))
    c.ok(m["cards"] == ["Hip Thrust", "RDL", "Split Squat"], "focus: shape signature lifts %s" % (m["cards"],))
    c.ok(len(m["chart"]) == 2 and m["chart"][0].startswith("Glutes") and m["chart"][0].endswith("3") and m["chart"][1].endswith("2"),
         "focus: sets per muscle this week %s" % (m["chart"],))
    c.ok("+2 reps" in m["recent"], "focus: recent PBs name a rep PB %s" % (m["recent"],))
    c.ok(m["sheet"] == ["sig", 3] and m["picked"] == [2, 2] and m["reset"] == [None, 3], "focus: choose signature lifts, reset to defaults %s %s %s" % (m["sheet"], m["picked"], m["reset"]))
    c.ok(m["road"] == "Quartz,Rose Quartz,Amethyst,Sapphire,Emerald,Diamond" and m["rkn"] == 2 and m["rknOn"] == "gems"
         and m["forge"] == ["Ore", "forge"] and m["refocus"] == [True, True],
         "focus: gem road, rank names Forge/Gems, new focus resets them %s / %s %s %s" % (m["road"], m["rknOn"], m["forge"], m["refocus"]))
    c.ok("+2 reps" in m["chip"], "focus: the PB chip says how many more reps (%s)" % m["chip"])
    c.ok(m["tip"] and m["tipGone"] == [True, 1, "strength"], "focus: the shape hint shows once and Not now keeps it away %s" % (m["tipGone"],))
    c.ok(not errs, "focus: no page errors %s" % errs[:2])
    ctx.close()


def layout_checks(browser, url, c):
    # Profile, Settings and Style as grouped in 2026.12.09.1
    ctx, pg, errs = fresh(browser, url)
    pg.evaluate("S.tab = 'profile'; S.page = null; render()")
    c.ok(pg.locator(".tgrid .tile").count() == 5 and pg.locator(".glist [data-p=settings]").count() == 1,
         "profile: four training tiles and the form library, Style and Settings in the app list")
    c.ok(pg.locator(".rk-stat").count() == 3, "profile: sessions, this week and PBs sit in the rank card")
    c.ok(pg.locator(".bkdue").count() == 0, "profile: no backup prompt with nothing logged")
    pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex');
      patch(it.key, 0, { w: '50', r: '5', d: true }, it.name); render(); })()""")
    c.ok(pg.locator(".bkdue").count() == 1, "profile: backup prompt once there is a log and no backup")
    pg.evaluate("markBackedUp(); render()")
    c.ok(pg.locator(".bkdue").count() == 0, "profile: backup prompt gone after a backup")
    pg.evaluate("S.page = 'settings'; setSetting({ autoRest: false }); render()")
    c.ok(pg.locator("[data-act=restsec]").count() == 0, "settings: rest lengths hidden while the timer is off")
    pg.click("[data-act=autorest]"); pg.wait_for_timeout(100)
    c.ok(pg.locator("[data-act=restsec]").count() == 4, "settings: rest lengths shown once it is on")
    c.ok(pg.locator(".warn").count() == 0, "settings: the storage warning goes after the first backup")
    c.ok(pg.locator("#offline-state").count() == 1 and pg.locator("[data-act=refresh-app]").count() == 1, "settings: version and update row")
    pg.evaluate("setSetting({ theme: 'ember' }); S.page = 'style'; S.styleTab = null; render()")
    c.ok(pg.locator(".sw").count() == 12 and pg.locator(".custom").count() == 0, "style: opens on themes, one set at a time")
    pg.click("[data-act=style-tab][data-k=pal]"); pg.wait_for_timeout(100)
    c.ok(pg.locator(".sw.fx").count() == 13, "style: palettes tab")
    pg.click("[data-act=style-tab][data-k=custom]"); pg.wait_for_timeout(100)
    c.ok(pg.locator(".custom .cdot").count() > 0 and pg.locator(".stprev").count() == 1, "style: custom tab, preview on top")
    pg.evaluate("setSetting({ theme: 'p_silent' }); S.page = null; render(); S.page = 'style'; S.styleTab = null; render()")
    c.ok(pg.locator(".sw.fx.on").count() == 1, "style: opens on the palettes tab when a palette is picked")
    c.ok(not errs, "layout: no page errors %s" % errs[:2])
    ctx.close()


def reach_checks(browser, url, c):
    # controls used mid-set are big enough to hit, and nothing is cut off
    ctx, pg, errs = fresh(browser, url)
    box = "((s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.width, r.height, r.right, r.bottom]; })"
    pg.evaluate("""(() => { S.weekOff = -1; const wk = wkNow(); S.weekOff = 0;
      const it = currentDay().items.find((x) => x.kind === 'ex'); const w = S.log.weeks[wk] = {}; const e = w[it.key] = { n: it.name };
      for (let i = 0; i < 6; i++) e[i] = { d: true, w: '112,5', r: '10' };
      forgetWeekText(); S.openEx = it.key; render(); })()""")
    for act in ("sets-minus", "sets-plus"):
        w, h = pg.evaluate(box + "('.detail [data-act=%s]')" % act)[:2]
        c.ok(w >= 40 and h >= 40, "%s is at least 40 px each way (%d x %d)" % (act, w, h))
    c.ok(pg.evaluate("""(() => { const t = [...document.querySelectorAll('.htab td')];
      return t.length > 6 && t.every((x) => x.scrollWidth <= x.clientWidth + 1); })()"""), "six sets of history show in full")
    for width in (390, 375):
        pg.set_viewport_size({"width": width, "height": 844})
        c.ok(pg.evaluate("[...document.querySelectorAll('.pill')].pop().getBoundingClientRect().right <= document.querySelector('.dayhead').getBoundingClientRect().right + 1"),
             "the seven days fit the page at %d px" % width)
    pg.evaluate("S.tab = 'library'; render()")
    c.ok(pg.evaluate(box + "('.libpage .libq')")[1] >= 44, "the program search box is full height")
    pg.evaluate("S.tab = 'train'; S.sheet = { type: 'summary', dateLabel: currentDateLabel() }; render()")
    pg.wait_for_timeout(500)
    c.ok(pg.evaluate(box + "('[data-act=log-session]')")[3] <= 844, "Log this session is on screen when the summary opens")
    c.ok(errs == [], "no page errors in the reach checks (%s)" % errs[:2])
    ctx.close()


def target_checks(browser, url, c):
    # today's targets, the finish comparison and the calendar by week
    ctx, pg, errs = fresh(browser, url)
    got = pg.evaluate("""(() => { const T = (sets, reps, n, more) => {
        const h = [{ week: '2026-10-26', sets: sets.map((s) => ({ w: s[0], r: s[1], d: true })) }];
        const t = liftTargets(Object.assign({ kind: 'ex', name: 'Bench Press', reps: reps, sets: n, key: 'x' }, more), h, n);
        return t && [t.up, t.sets.map((s) => s.w + 'x' + s.r).join(' ')]; };
      return [
        T([['115','10'],['115','9'],['115','8']], '6-10', 3),
        T([['115','10'],['115','10'],['115','10']], '6-10', 3),
        T([['112,5','8'],['112,5','8']], '8', 2),
        T([['100','10'],['100','10']], '6-10', 3),
        T([['100','5'],['110','3']], '5/3', 2, { repsPer: ['5', '3'] }),
        T([['100','12']], 'to failure', 1),
        T([['0','10']], '10', 1),
        T([['','10']], '10', 1)]; })()""")
    want = [[False, "115x10 115x10 115x9"], [True, "117,5x6 117,5x6 117,5x6"], [True, "115x8 115x8"],
            [False, "100x10 100x10 100x10"], [True, "102,5x5 112,5x3"], [False, "100x13"], [False, "0x10"], None]
    for g, w, what in zip(got, want, ("holds until every set is there", "goes up when every set is there", "keeps comma weights",
                                      "a skipped set holds the weight", "reps set by set", "no rep target: one more rep",
                                      "no weight: never adds any", "no weight written: no target")):
        if g and w: g[1] = g[1].replace(".", ",")
        c.ok(g == w, "targets: %s (%s)" % (what, g))
    c.ok(pg.evaluate("""(() => { const s = (w, r) => ({ week: '2026-10-26', sets: [{ w: w, r: r, d: true }] });
      const h = [s('60', '12'), s('100', '5')]; return lastSession(h, 5).sets[0].w + '/' + lastSession(h, 12).sets[0].w; })()""") == "100/60",
         "a lift trained heavy and light in one week compares like with like")

    # on the card: a tap logs the target; leaving the plan's weight drops the plan
    pg.evaluate("""(() => { const it = currentDay().items.find((x) => x.kind === 'ex'); S.weekOff = -1; const wk = wkNow(); S.weekOff = 0;
      const e = (S.log.weeks[wk] = {})[it.key] = { n: it.name };
      for (let i = 0; i < setsFor(it); i++) e[i] = { d: true, w: '100', r: i ? '6' : '7' };
      forgetWeekText(); S.openEx = it.key; render(); window.__k = it.key; })()""")
    c.ok(pg.locator(".aim").count() == 1, "the open lift says what to aim for")
    pg.locator(".detail .disc").first.click(); pg.wait_for_timeout(120)
    c.ok(pg.evaluate("(({ w, r, d }) => [w, r, d])(entriesFor(__k)[0])") == ["100", "8", True], "a tap logs the target")
    c.ok(pg.evaluate("[...document.querySelectorAll('.detail input[data-in=r]')][1].placeholder") == "7", "the next set shows its own target")
    pg.evaluate("patch(__k, 0, { w: '90', r: '8', d: true }); render()")
    got = pg.evaluate("[document.querySelectorAll('.aim').length, [...document.querySelectorAll('.detail input[data-in=w]')][1].placeholder]")
    c.ok(got == [0, "90"], "after a weight change the sets follow it (%s)" % got)

    # finish: against the last time
    def finish(w, r):
        pg.evaluate("([w, r]) => { patch(__k, 0, { w: w, r: r, d: true }); S.sheet = { type: 'summary', dateLabel: 'x' }; render(); }", [w, r])
        return pg.evaluate("[document.querySelector('.sumdiff').textContent.replace(',', '.'), document.querySelectorAll('.sumhead').length]")
    got = finish("102,5", "6")
    c.ok(got == ["+2.5 kg", 1], "finish: a heavier top set counts as up (%s)" % got)
    got = finish("95", "8")
    c.ok(got[0].endswith("5 kg") and got[0][0] != "+" and got[1] == 0, "finish: lighter is said plainly, with no headline (%s)" % got)
    pg.evaluate("S.sheet = null; S.openEx = null; setSetting({ nudge: false }); S.openEx = __k; render()")
    c.ok(pg.locator(".aim").count() == 0, "targets go away with the setting off")

    # calendar: 4 sessions in each of the last 3 weeks, 2 this week
    pg.evaluate("""(() => { const s = S.log.sessions = {}; const day = new Date(); day.setDate(day.getDate() - (day.getDay() + 6) % 7);
      for (let k = 0; k < 5; k++) { const m = new Date(day); m.setDate(m.getDate() - 7 * k); const wk = ymd(m); s[wk] = {};
        for (let j = 0; j < (k === 0 ? 2 : k === 4 ? 3 : 4); j++) { const d = new Date(m); d.setDate(d.getDate() + j);
          s[wk][activeProgram().id + ':d' + j] = { at: ymd(d) + 'T10:00:00Z', d: ymd(d), sets: 5, volume: 1000 + j, pn: 'P', dn: 'D', gg: 0 }; } }
      forgetWeekText(); S.tab = 'profile'; S.page = 'calendar'; S.calV = null; render(); })()""")
    got = pg.evaluate("[...document.querySelectorAll('.wkstat b')].map((x) => x.textContent).concat(document.querySelector('.wkgoal').textContent)")
    c.ok(got == ["3 weeks", "17", "2 more this week keeps the run2/4"], "calendar: the run of 4-session weeks (%s)" % got)
    c.ok(pg.locator(".wkd.full, .wkd.lite").count() == 17, "calendar: one square per training day")
    pg.locator(".wkd.full, .wkd.lite").first.click(); pg.wait_for_timeout(120)
    c.ok(pg.locator(".caldetail [data-act=sess-open]").count() == 1, "calendar: tapping a day opens it")
    pg.click("[data-act=cal-view][data-k=month]"); pg.wait_for_timeout(120)
    c.ok(pg.locator(".cal .cald").count() > 27, "calendar: the month view is still there")
    c.ok(errs == [], "no page errors in the target checks (%s)" % errs[:2])
    ctx.close()


def muscle_checks(browser, url, c):
    """Build from muscles: the picker's rules, then both ways in."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "form")
    lifts = json.load(open(os.path.join(root, "lifts.json"), encoding="utf-8"))
    ctx, pg, errs = fresh(browser, url)
    def give(route):
        path = os.path.join(root, *route.request.url.split("/form/")[1].split("?")[0].split("/"))
        return route.fulfill(body=open(path, "rb").read(), content_type="application/json" if path.endswith("json") else "image/webp") if os.path.exists(path) else route.abort()
    pg.route("**/form/**", give)

    # every mix of up to three muscles, each kind, time and place
    bad = pg.evaluate("""(() => { const M = Object.keys(MK.MUS), bad = {}, no = (k, o) => { (bad[k] = bad[k] || []).push(JSON.stringify(o)); };
      const sets = []; const rec = (s, a) => { if (a.length) sets.push(a); if (a.length < 3) for (let i = s; i < M.length; i++) rec(i + 1, a.concat(M[i])); }; rec(0, []);
      sets.forEach((muscles) => ['heavy', 'volume', 'hybrid'].forEach((type) => [45, 60, 75, 90].forEach((time) => [false, true].forEach((home) => {
        const o = { muscles, type, time, home }, w = MK.build(o), x = w.lifts;
        if (!x.length) no('empty', o);
        if (new Set(x.map((l) => l.slot)).size < x.length) no('a movement twice', o);
        if (x.some((l) => l.sets < 3 || l.sets > 4)) no('sets', o);
        if (x.some((l) => { const h = type === 'heavy' || (type === 'hybrid' && l.comp); return h ? l.reps[0] < 6 || l.reps[1] > 10 : l.reps[0] < 10 || l.reps[1] > 15; })) no('reps', o);
        if (x.filter((l) => l.back === 2).length > 1 || x.reduce((t, l) => t + l.back, 0) > 3) no('lower back', o);
        if (x.some((l, i) => i && l.comp && !x[i - 1].comp)) no('a small lift before a big one', o);
        if (w.minutes > time) no('too long', o);
        if (home && x.some((l) => !l.home)) no('not at home', o);
        if (muscles.length < 3 && w.missed.length) no('a muscle left out', o);
      })))); return Object.keys(bad).map((k) => k + ' x' + bad[k].length + ' ' + bad[k][0]); })()""")
    c.ok(bad == [], "muscles: every workout keeps the rules (%s)" % bad[:3])
    names = pg.evaluate("MK_NAME")
    wrong = [i for i, (n, at) in names.items() if at >= len(lifts) or lifts[at][:2] != [n, i]]
    c.ok(wrong == [] and pg.evaluate("Object.keys(MK.LIFT).every((i) => MK_NAME[i])"), "muscles: names and pictures match the form library (%s)" % wrong[:3])
    c.ok(pg.evaluate("Object.values(MK_NAME).filter((x) => !mkReads(x[0]))") == [], "muscles: every lift name reads back as written")
    need = pg.evaluate("['f', 'b'].flatMap((f) => [f].concat(MK_MUS.filter((m) => mkHas(f, m)).map((m) => f + '-' + m)))")
    c.ok(len(need) > 20 and all(os.path.exists(os.path.join(root, "b", n + ".webp")) for n in need), "muscles: the body pictures are there")

    # parts of a muscle: alone and beside every other muscle
    bad = pg.evaluate("""(() => { const M = Object.keys(MK.MUS), bad = {}, no = (k, o) => { (bad[k] = bad[k] || []).push(JSON.stringify(o)); };
      Object.keys(MK.PART).forEach((m) => { const P = Object.keys(MK.PART[m]); P.map((p) => [p]).concat([P]).forEach((ps) => M.forEach((m2) => [45, 60, 90].forEach((time) => ['heavy', 'hybrid'].forEach((type) => [false, true].forEach((home) => {
        const muscles = m2 === m ? [m] : [m2, m], o = { muscles, parts: { [m]: ps }, type, time, home }, w = MK.build(o), x = w.lifts, a = x.filter((l) => l.m === m);
        const rest = a.filter((l) => /^Rest of/.test(l.sec)).length, heads = x.map((l) => l.sec).filter((s, i, t) => s !== t[i - 1]);
        if (ps.length === 1 && w.missed.length) no('left out', o);
        if (!a.length || /^Rest of/.test(a[0].sec) || rest > a.length - rest) no('the part is not the focus', o);
        if (x.some((l) => !l.sec) || new Set(heads).size < heads.length) no('headings', o);
        if (new Set(x.map((l) => l.slot)).size < x.length) no('a movement twice', o);
        if (x.filter((l) => l.back === 2).length > 1 || x.reduce((t, l) => t + l.back, 0) > 3) no('lower back', o);
        if (w.minutes > time || (home && x.some((l) => !l.home)) || x.some((l) => l.sets < 3 || l.sets > 4)) no('time, place or sets', o);
        if (x.some((l) => { const h = type === 'heavy' || l.comp; return h ? l.reps[0] < 6 || l.reps[1] > 10 : l.reps[0] < 10 || l.reps[1] > 15; })) no('reps', o);
      }))))); }); return Object.keys(bad).map((k) => k + ' x' + bad[k].length + ' ' + bad[k][0]); })()""")
    c.ok(bad == [], "parts: every workout puts the chosen part first (%s)" % bad[:3])
    c.ok(pg.evaluate("Object.keys(MK.PART).every((m) => Object.keys(MK.PART[m]).every((k) => ['f', 'b'].some((f) => mkClip(m, [k], f) !== undefined)))")
         and pg.evaluate("Object.keys(MK.SLOTS).every((s) => MK_SLOT_OF[s])"), "parts: each one shows on the body, each movement has a muscle")
    lost = pg.evaluate("""(() => { const L = []; Object.keys(MK.MUS).forEach((m) => { L.push(mkMus(m), 'Rest of ' + mkMus(m)); Object.values(MK.PART[m] || {}).forEach((x) => L.push(x[0])); });
      return L.filter((a) => L.some((b) => { const d = parseProgram(a + ' Hybrid\\n\\n' + a.toUpperCase() + ':\\nBarbell Curl \\u2013 3 \\u00d7 8\\u201310\\n\\n' + b.toUpperCase() + ':\\nLat Pulldown \\u2013 3 \\u00d7 8\\u201310').days;
        return d.length !== 1 || d[0].items.map((x) => x.kind).join() !== 'sec,ex,sec,ex'; })); })()""")
    c.ok(lost == [], "parts: every heading reads back as a heading (%s)" % lost[:3])
    pg.evaluate("S.tab = 'library'; S.libTab = 'workouts'; mkOpen(null); render()")
    pg.click("[data-act=mk-m][data-m=chest]"); pg.click("[data-act=mk-p][data-k=upper]")
    c.ok(pg.evaluate("S.sheet.parts.chest") == ["upper"] and "polygon" in pg.evaluate("document.querySelector('.mkfig[data-f=f] i[data-m=chest]').style.clipPath"), "parts: the body lights up that part only")
    pg.click("[data-act=mk-k][data-k=hybrid]")
    c.ok("polygon" in pg.evaluate("document.querySelector('.mkfig[data-f=f] i[data-m=chest]').style.clipPath"), "parts: changing the day keeps it lit")
    pg.click("[data-act=mk-m][data-m=triceps]"); pg.click("[data-act=mk-build]")
    c.ok(pg.locator(".mksec").all_text_contents() == ["Upper chest", "Triceps"] and "Incline" in pg.locator(".mkl b").first.text_content(), "parts: the workout has a heading for each")
    pg.click("[data-act=mk-save]"); pg.wait_for_timeout(100)
    got = pg.evaluate("(() => { const p = S.programs[S.programs.length - 1]; return [isSingle(p), p.title, parseProgram(p.raw).days[0].items.filter((x) => x.kind === 'sec').map((x) => x.label)]; })()")
    c.ok(got == [True, "Upper chest & Triceps Hybrid", ["UPPER CHEST", "TRICEPS"]], "parts: and the saved workout keeps them (%s)" % got)
    pg.evaluate("S.programs.pop(); persist()")

    # a lift already logged comes back under the name it was logged with
    pg.evaluate("""S.log.weeks['2020-01-06'] = { 'pX:d0e0': { n: 'Pec Deck', 0: { w: '60', r: '12', d: true } } }; persist();
      S.tab = 'library'; S.libTab = 'workouts'; render()""")
    pg.click("[data-act=muscles-open]")
    c.ok(pg.locator("[data-act=mk-build]").is_disabled(), "muscles: nothing to build before a muscle is chosen")
    def tap(f, x, y):
        r = pg.locator(".mkfig[data-f=%s]" % f).bounding_box()
        pg.mouse.click(r["x"] + r["width"] * x, r["y"] + r["height"] * y)
    tap("f", .5, .23); tap("b", .18, .3)
    c.ok(pg.evaluate("S.sheet.muscles") == ["chest", "triceps"] and pg.locator(".mkm .on").count() == 2, "muscles: tapping the body picks them")
    pg.click("[data-act=mk-m][data-m=triceps]")
    c.ok(pg.evaluate("S.sheet.muscles") == ["chest"] and pg.locator(".mkfig i.on").count() == 1, "muscles: a button takes one off the body too")
    tap("b", .18, .3)
    pg.click("[data-act=mk-t][data-k='90']"); pg.click("[data-act=mk-k][data-k=volume]")
    c.ok(pg.evaluate("[settings().mk.time, settings().mk.kind, S.sheet.muscles.length]") == [90, "volume", 2], "muscles: the kind of day and time are remembered")
    pg.click("[data-act=mk-build]")
    shown = pg.locator(".mkl b").all_text_contents()
    c.ok(len(shown) == 8 and "Pec Deck" in shown, "muscles: 90 minutes, and a logged lift keeps its own name (%s)" % shown)
    c.ok(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "muscles: it fits the screen")
    pg.locator("[data-act=mk-lift]").nth(1).click()
    to = pg.locator("[data-act=mk-to] b").first.text_content(); pg.locator("[data-act=mk-to]").first.click()
    c.ok(pg.locator(".mkl b").nth(1).text_content() == to, "muscles: a lift can be swapped")
    before = pg.locator(".mkl b").all_text_contents()
    pg.locator("[data-act=mk-lift]").nth(2).click(); pg.click("[data-act=mk-rm]")
    c.ok(pg.locator(".mkl").count() == 7, "muscles: a lift can be removed")
    pg.click("[data-act=mk-un]")
    c.ok(pg.locator(".mkl b").all_text_contents() == before, "muscles: and put back in its place")
    pg.click("[data-act=mk-mix]")
    c.ok(pg.locator(".mkl b").all_text_contents() != before, "muscles: a different mix is different")
    pg.locator("[data-act=mk-lift]").nth(0).click(); pg.click("[data-act=mk-rm]")
    want = pg.locator(".mkl b").all_text_contents()
    n = pg.evaluate("S.programs.length")
    pg.click("[data-act=mk-save]"); pg.wait_for_timeout(100)
    got = pg.evaluate("(() => { const p = S.programs[S.programs.length - 1], d = parseProgram(p.raw).days; return [isSingle(p), p.title, d[0].items.filter((x) => x.kind === 'ex').map((x) => x.name)]; })()")
    c.ok(pg.evaluate("S.programs.length") == n + 1 and got == [True, "Chest & Triceps Volume", want], "muscles: Save keeps the workout as shown (%s)" % got)

    # in place of a program day
    pg.evaluate("S.tab = 'train'; S.dayIdx = 1; S.sheet = null; render(); S.sheet = { type: 'dayswap', di: currentDayIndex(), dayId: currentDay().id, orig: 'Back day' }; render()")
    pg.click("[data-act=muscles-swap]"); pg.click("[data-act=mk-m][data-m=quads]"); pg.click("[data-act=mk-build]")
    want = pg.locator(".mkl b").all_text_contents()
    pg.click("[data-act=mk-go]"); pg.wait_for_timeout(150)
    c.ok(pg.evaluate("[S.sheet, daySwap(currentDay()).t, dayExtras(currentDayIndex()).map((x) => x.name)]") == [None, "Quads Volume", want], "muscles: it can stand in for a program day")

    # on its own
    pg.evaluate("S.tab = 'library'; render()")
    pg.click("[data-act=muscles-open]"); pg.click("[data-act=mk-m][data-m=biceps]"); pg.click("[data-act=mk-build]"); pg.click("[data-act=mk-go]"); pg.wait_for_timeout(150)
    if pg.evaluate("!!S.sheet && S.sheet.type === 'ggask'"):
        pg.evaluate("startProgram(S.sheet.gid, true); render()")
    c.ok(pg.evaluate("[S.tab, activeIsSingle(), activeProgram().title, !!S.log.wo.resume]") == ["train", True, "Biceps Volume", True], "muscles: Start opens it on Train, the program waits")
    # Swap on a lift in Train offers the same movement, even with nothing logged
    pg.evaluate("S.log.wo = null; S.activeId = S.programs[0].id; S.tab = 'train'; S.sheet = null; S.openEx = null; seedToday(); const q = { id: 'pswap', title: 'Chest', raw: 'Chest Hybrid\\n\\nUPPER CHEST:\\nCable Low-to-High Fly \\u2013 3 \\u00d7 12\\u201315\\nDumbbell Incline Bench Press \\u2013 4 \\u00d7 6\\u20138' }; S.programs.push(q); startProgram('pswap', true); render()")
    pg.get_by_text("Cable Low-to-High Fly").first.click(); pg.locator("[data-act=swap-open]").first.click()
    c.ok(pg.locator("[data-act=swap-save]").is_disabled(), "swap: Save waits for a choice")
    first = pg.locator("#nsug .mkl b").all_text_contents()
    c.ok(first[0] == "Dumbbell Incline Chest Fly" and len(first) == 5 and "Dumbbell Incline Bench Press" not in first, "swap: the same movement is offered (%s)" % first)
    pg.locator("#nsug .mkl").first.click()
    c.ok(pg.evaluate("S.sheet.name") == first[0] and pg.locator("#nsug .mknew").count() == 1, "swap: the choice is marked")
    c.ok("Not on file" not in pg.locator("#nsug").text_content(), "swap: and not called unknown")
    box = pg.locator("[data-act=swap-save]").bounding_box()
    c.ok(box["y"] + box["height"] <= pg.viewport_size["height"], "swap: Save stays on the screen")
    pg.click("[data-act=swap-save]"); pg.wait_for_timeout(100)
    c.ok(pg.get_by_text("Dumbbell Incline Chest Fly").count() > 0 and pg.evaluate("S.sheet") is None, "swap: and takes the lift's place")
    pg.locator("[data-act=swap-open]").first.click(); pg.click("[data-act=swap-revert]"); pg.wait_for_timeout(100)
    c.ok(pg.get_by_text("Cable Low-to-High Fly").count() > 0, "swap: Undo swap brings it back")
    pg.locator("[data-act=swap-open]").first.click(); pg.fill("[data-in=swap-name]", "pec fly")
    c.ok("Machine Pec Fly" in pg.locator("#nsug .mkl b").all_text_contents() and pg.locator("[data-act=swap-save]").is_enabled(), "swap: typing finds lifts that were never logged")
    pg.evaluate("S.sheet = null; render(); mkOpen(null); S.sheet.muscles = ['chest', 'back']; render()")
    pg.click("[data-act=mk-build]"); pg.evaluate("document.querySelector('.sheet').scrollTop = 220")
    at = pg.evaluate("document.querySelector('.sheet').scrollTop"); pg.evaluate("document.querySelectorAll('[data-act=mk-lift]')[3].click()"); pg.locator("[data-act=mk-to]").first.click()
    c.ok(at > 100 and pg.evaluate("document.querySelector('.sheet').scrollTop") == at and pg.evaluate("document.querySelectorAll('#mk .mkl')[3].classList.contains('mknew')"), "swap: the builder keeps its place and marks the new lift")
    c.ok(errs == [], "no page errors building from muscles (%s)" % errs[:2])
    ctx.close()


def form_checks(browser, url, c):
    """The form library: files whole, names matched, a wrong match corrected."""
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "form")
    lifts = json.load(open(os.path.join(root, "lifts.json"), encoding="utf-8"))

    # every lift has its movement, and everything that movement asks for
    def header(path):
        with gzip.open(os.path.join(root, path)) as fh:
            head = fh.read(8)
            size = int.from_bytes(head[4:], "little")
            return head[:4] == b"TTF1" and json.loads(fh.read(size - 8))
    missing = []
    for l in lifts:
        try:
            h = header("c/%s.gz" % l[1])
            need = ["r/" + h["rig"]] + ["e/" + x for x in [h.get("prop"), h.get("stationary")] if x]
            need += ["e/" + x[0] for x in h.get("pieces", [])] + ["e/" + x for x in h.get("rigid", [])]
            missing += [x for x in need if not os.path.exists(os.path.join(root, x + ".gz"))]
        except Exception as e:
            missing.append("%s (%s)" % (l[1], e))
    c.ok(len(lifts) == 682 and not missing, "form: all 682 lifts have their files (%s)" % missing[:3])
    c.ok(all(os.path.exists(os.path.join(root, "s%d.webp" % i)) for i in range(7)), "form: the pictures are there")

    ctx, pg, errs = fresh(browser, url)
    # the build under test may be served from src/, which has no form/ beside it
    down = {"on": False}
    def give(route):
        path = os.path.join(root, *route.request.url.split("/form/")[1].split("?")[0].split("/"))
        if down["on"] or not os.path.exists(path):
            return route.abort()
        kind = {"js": "text/javascript", "json": "application/json", "jpg": "image/jpeg", "webp": "image/webp"}
        route.fulfill(body=open(path, "rb").read(), content_type=kind.get(path.split(".")[-1], "application/gzip"))
    pg.route("**/form/**", give)

    pg.evaluate("S.tab = 'profile'; S.page = null; render()")
    pg.click("[data-act=page][data-p=forms]")
    pg.wait_for_selector(".frow")
    c.ok("633 lifts" in pg.inner_text("#formlist").lower() and "in your program" in pg.inner_text("#formlist").lower(),
         "form: the library lists the gym lifts, yours first")
    c.ok(pg.evaluate("document.documentElement.scrollWidth <= innerWidth"), "form: the library fits the screen")
    bad = pg.evaluate("Object.keys(FORM_MATCH).filter((id) => !formById[id])")
    c.ok(bad == [], "form: every match points at a real lift (%s)" % bad)
    bad = pg.evaluate("""(() => { const a = {}, d = []; Object.keys(FORM_MATCH).forEach((id) => FORM_MATCH[id].split('|').forEach((x) => {
      const k = nn(x); if (a[k] && a[k] !== id) d.push(x); a[k] = id;
      const l = formList.find((q) => q.k === k); if (l && l.id !== id) d.push(x + ' is ' + l.name); })); return d; })()""")
    c.ok(bad == [], "form: no name is matched two ways (%s)" % bad)
    got = pg.evaluate("""['Pec deck', 'Reverse Pec Deck', 'Deadlift (Weeks 1,3,5,7)', 'Farmer carries', 'Dumbbell RDL', 'Incline cable fly', 'Smith Machine Press', 'High-to-Low Cable Fly', 'Low-to-High Cable Fly'].map(formIdFor)""")
    c.ok(got == ["machine-pec-fly", "reverse-pec-deck", "barbell-deadlift", "dumbbell-farmer-carry", None, None, None, "cable-high-to-low-fly", "cable-low-to-high-fly"],
         "form: known names match, unsure ones ask (%s)" % got)
    for q, want in (("pec deck", "Machine Pec Fly"), ("back squat", "Barbell Squat"), ("rdl", "Barbell Romanian Deadlift"), ("pull down", None)):
        pg.fill(".formq", q); pg.wait_for_timeout(60)
        got = pg.locator(".frow b").first.text_content() if pg.locator(".frow").count() else ""
        c.ok(got == want if want else "ull" in got, "form: searching %s finds it (%s)" % (q, got))
    pg.fill(".formq", "zzz"); pg.wait_for_timeout(60)
    c.ok(pg.locator(".frow").count() == 0 and "Nothing matches" in pg.inner_text("#formlist"), "form: an empty search says so")
    pg.fill(".formq", "")
    pg.click(".fchips [data-g=Legs]"); pg.wait_for_timeout(60)
    c.ok(0 < pg.evaluate("document.querySelectorAll('.frow').length") < 300, "form: a muscle narrows the list")

    # from a workout: right lift, then a correction that sticks
    pg.evaluate("""S.tab = 'train'; S.dayIdx = 0; window.__it = currentDay().items.find((x) => x.kind === 'ex'); S.openEx = __it.key; render()""")
    c.ok(pg.locator(".exctl [data-act=form-show]").count() == 1, "form: the open lift has a Form button")
    before = pg.evaluate("JSON.stringify(S.log.weeks)")
    pg.click("[data-act=form-show]"); pg.wait_for_timeout(150)
    c.ok(pg.text_content("#fx-t") == "Barbell Incline Bench Press", "form: it opens on that lift")
    if pg.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
        pg.wait_for_function("document.querySelector('#formbox .fmsg').hidden", timeout=30000)
        c.ok(pg.evaluate("FX.player.frames > 0 && FX.player.playing"), "form: the 3D plays")
        pg.locator(".fforms button").nth(1).click(); pg.wait_for_timeout(100)
        c.ok(pg.evaluate("FX.player.wrong === true"), "form: a mistake can be shown")
    else:
        c.warn("form: no WebGL in this browser, the 3D itself was not tried")
    pg.click("[data-act=form-wrong]"); pg.wait_for_timeout(100)
    c.ok(pg.evaluate("[...document.querySelectorAll('.fpl .frow')].slice(0, 5).every((x) => x.dataset.id !== 'barbell-incline-bench-press')"),
         "form: closest matches leave out the wrong one")
    pg.fill("#formbox .formq", "smith incline"); pg.wait_for_timeout(80)
    pg.locator(".fpl .frow").first.click(); pg.wait_for_timeout(80)
    pg.click("[data-act=form-use]"); pg.click("[data-act=form-close]"); pg.wait_for_timeout(500)
    c.ok(pg.evaluate("document.getElementById('formbox').hidden"), "form: closes")
    pg.reload(wait_until="load"); pg.wait_for_timeout(900)
    got = pg.evaluate("[formIdFor('Incline Barbell Press'), formIdFor('Barbell Incline Press'), JSON.stringify(S.log.weeks)]")
    c.ok(got[:2] == ["smith-machine-incline-bench-press"] * 2, "form: the correction is kept, however the name is written (%s)" % got[:2])
    c.ok(got[2] == before, "form: a correction never touches logged sets")
    pg.evaluate("S.log.forms = {}; formFor('Incline Barbell Press')"); pg.wait_for_selector("#fx-view:not([hidden])")
    pg.click("[data-act=form-wrong]"); pg.click("[data-act=form-none]")
    c.ok(pg.evaluate("formIdFor('Incline Barbell Press')") == "", "form: no lift fits is remembered")
    pg.evaluate("formFor('Incline Barbell Press')"); pg.wait_for_timeout(100)
    c.ok(pg.text_content("#fx-t") == "Pick the right form", "form: and can still be changed later")
    pg.keyboard.press("Escape")
    c.ok(errs == [], "no page errors in the form checks (%s)" % errs[:2])

    # no signal and nothing stored
    pg.reload(wait_until="load"); pg.wait_for_timeout(900)
    down["on"] = True
    pg.evaluate("S.tab = 'profile'; S.page = 'forms'; render()")
    pg.wait_for_selector("[data-act=form-retry]")
    down["on"] = False
    pg.click("[data-act=form-retry]"); pg.wait_for_selector(".frow")
    c.ok(True, "form: a list that failed to load can be tried again")
    ctx.close()


def run(url, engine="chromium"):
    from playwright.sync_api import sync_playwright

    c = Checks(engine)
    with sync_playwright() as pw:
        browser = getattr(pw, engine).launch()
        for fn in (train_checks, swipe_checks, pb_moment_checks, remove_and_grab_checks, data_safety_checks, rest_day_checks, parser_checks, library_and_theme_checks, sw_checks, feature_checks, design_checks, storage_checks, undo_checks, link_and_rescue_checks, cache_checks, scale_checks, xp_checks, layout_checks, medal_checks, pb_measures_checks, paste_and_day_checks, swap_notes_checks, swap_paste_checks, focus_checks, reach_checks, target_checks, muscle_checks, form_checks):
            try:
                fn(browser, url, c)
            except Exception as e:  # a crashed check is a failed check
                c.failed.append("%s crashed: %s" % (fn.__name__, str(e).splitlines()[0][:200]))
        browser.close()
    return c


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: regress.py <url> [chromium|webkit]")
    res = run(sys.argv[1], *sys.argv[2:])
    print("%d passed, %d failed" % (res.passed, len(res.failed)))
    for w in res.warnings:
        print("  ~ " + w)
    for f in res.failed:
        print("  - " + f)
    sys.exit(1 if res.failed else 0)
