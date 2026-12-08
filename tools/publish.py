#!/usr/bin/env python3
"""Publish the uploaded build for the Iron Log single-file app.

The app is one file. Upload it to src/WorkoutApp.html; the live page,
WorkoutApp.html in the repo root, is written only by the deploy workflow, and
only after the uploaded build has passed the smoke and regression tests. That
keeps a broken upload off the phones: GitHub Pages serves whatever is on main,
so a file uploaded straight over WorkoutApp.html would go live untested.

    python3 tools/publish.py stage   # check the upload, keep the live build as
                                     # previous.html, copy the upload into place
    python3 tools/publish.py check   # report what is live and what is uploaded

stage refuses an upload whose build stamp is not newer than the live one:
phones are only offered a build newer than the one they are running, so a
stamp that was not bumped would never reach them.
"""

import os
import re
import sys

SRC = "src/WorkoutApp.html"
TARGET = "WorkoutApp.html"
PREVIOUS = "previous.html"  # last published build, kept for one-tap rollback


def read(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        return fh.read()


def stamp(data):
    m = re.search(rb'<meta name="build" content="([^"]+)"', data or b"")
    return m.group(1).decode() if m else None


def newer(a, b):
    """Build stamps are YYYY.MM.DD.N; compare as numbers so .10 follows .9."""
    try:
        return [int(x) for x in a.split(".")] > [int(x) for x in b.split(".")]
    except ValueError:
        return a != b


def set_mode(mode):
    env = os.environ.get("GITHUB_ENV")
    if env:
        with open(env, "a") as fh:
            fh.write("MODE=%s\n" % mode)


def stage():
    new = read(SRC)
    if new is None:
        sys.exit("%s is missing - upload the app there, not over %s" % (SRC, TARGET))
    live = read(TARGET)
    if live == new:
        print("%s already matches %s - nothing to publish" % (TARGET, SRC))
        set_mode("none")
        return 0
    a, b = stamp(new), stamp(live)
    if not a:
        sys.exit('%s has no <meta name="build"> stamp' % SRC)
    if not re.fullmatch(r"\d{4}\.\d{2}\.\d{2}\.\d+", a):
        # a stamp that isn't all numbers compares as "different" to everything,
        # so phones would be offered every build after it, older ones included
        sys.exit("build stamp %s is not in the form YYYY.MM.DD.N" % a)
    if b and not newer(a, b):
        sys.exit(
            "build stamp %s is not newer than the live %s - bump it (YYYY.MM.DD.N), "
            "or phones will never be offered this build" % (a, b)
        )
    if live is not None:
        with open(PREVIOUS, "wb") as fh:
            fh.write(live)
        print("kept the outgoing build %s as %s" % (b, PREVIOUS))
    with open(TARGET, "wb") as fh:
        fh.write(new)
    print("staged build %s (%d bytes) as %s" % (a, len(new), TARGET))
    set_mode("publish")
    return 0


def check():
    new, live = read(SRC), read(TARGET)
    print("uploaded: %s (%s)" % (stamp(new), SRC if new else "missing"))
    print("live:     %s" % stamp(live))
    print("in step" if new == live else "differs - the next deploy publishes the upload")
    return 0


COMMANDS = {"stage": stage, "check": check}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit("usage: publish.py {stage|check}")
    raise SystemExit(COMMANDS[sys.argv[1]]())
