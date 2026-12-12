#!/usr/bin/env python3
"""Run `glab` against the GitLab instance of the current repository, with that instance's token.

  python3 -I glab_run.py auth status
  python3 -I glab_run.py mr list --source-branch feat/x
  python3 -I glab_run.py mr create --source-branch feat/x --target-branch main --title "…" --yes
  python3 -I glab_run.py wait [--sha SHA] [--timeout 900]   # the pipelines of a commit, to the end

Edit shared/scripts/glab_run.py only; tools/sync-shared.py writes the copies.

The instance is the one of the `origin` remote of the working directory (else the default one of
the secret file). Its token comes from that file through gitlab_auth.py and is handed to
`glab` in the child's environment only: never in argv, never printed. The GitLab variables of the
calling shell (GITLAB_TOKEN, GITLAB_HOST…) are dropped first, so a token exported for another
instance cannot reach this one. With no token for the instance, `glab` uses its own login.

Only the subcommands below are accepted, and never an option that prints the token.
Exit code: glab's own; 2 when the call is refused or cannot start.

`wait` follows every pipeline of one commit (HEAD by default), the branch pipeline and the merge
request one alike, until all are finished, then prints each with its failed jobs. It replaces
hand-written polling loops, which kept waiting on an error or an empty answer. It never waits on
those: three failed API calls in a row, or no pipeline within --appear seconds, end it. Run it in
the background. Exit code: 0 all succeeded (or skipped), 1 one failed or was canceled, 3 one waits
for a manual job, 4 still running at --timeout, 2 could not ask GitLab.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python3 -I drops the script dir
import gitlab_auth  # noqa: E402

ALLOWED = (("auth", "status"), ("mr",), ("issue",), ("ci",), ("release",), ("repo", "view"),
           ("api",))
FORBIDDEN = ("--show-token", "-t")  # `glab auth status -t` prints the token


def refused(args):
    """Why this glab call is not run, or None."""
    if not any(tuple(args[:len(a)]) == a for a in ALLOWED):
        return ("only these glab subcommands are run with the stored token: "
                + ", ".join(" ".join(a) for a in ALLOWED))
    if args[:2] == ["auth", "status"] and any(a in FORBIDDEN for a in args):
        return "an option that prints the token is refused"
    return None


RUNNING = {"created", "waiting_for_resource", "preparing", "pending", "running", "scheduled"}


def follow(fetch, sha, timeout, interval, appear, now=time.monotonic, sleep=time.sleep, out=print):
    """Poll fetch(path) -> (ok, data_or_error) until the pipelines of `sha` end. Returns the exit code."""
    start, errors, last = now(), 0, None
    while True:
        ok, data = fetch(f"projects/:id/pipelines?sha={sha}&per_page=20")
        if not ok or not isinstance(data, list):
            errors += 1
            last = f"error: {data}"
            out(f"{int(now() - start):>4}s error {errors}/3: {data}")
            if errors >= 3:
                out(f"error: GitLab did not answer three times in a row: {data}")
                return 2
        else:
            errors = 0
            pipes = sorted(data, key=lambda p: p.get("id", 0))
            state = " ".join(f"{p.get('id')}:{p.get('status')}" for p in pipes)
            if state != last:
                out(f"{int(now() - start):>4}s {state or 'no pipeline yet'}")
                last = state
            if not pipes and now() - start >= appear:
                out(f"error: no pipeline for {sha[:12]} after {appear}s: is it pushed, and does the "
                    "project have a CI file for this ref?")
                return 2
            if pipes and not any(p.get("status") in RUNNING for p in pipes):
                return report(fetch, pipes, out)
        if now() - start >= timeout:
            out(f"timeout: still running after {timeout}s: {last}")
            return 4
        sleep(interval)


def report(fetch, pipes, out):
    """One line per pipeline, plus its failed jobs; the exit code of the whole."""
    code = 0
    for p in pipes:
        status = p.get("status")
        out(f"{status:<8} {p.get('id')} {p.get('ref')} {p.get('web_url', '')}")
        if status in ("failed", "canceled"):
            code = 1
            ok, jobs = fetch(f"projects/:id/pipelines/{p.get('id')}/jobs?scope[]=failed&per_page=50")
            for job in jobs if ok and isinstance(jobs, list) else []:
                out(f"         failed job: {job.get('name')} ({job.get('stage')}) {job.get('web_url', '')}")
        elif status == "manual" and code == 0:
            code = 3
    return code


def wait(argv):
    ap = argparse.ArgumentParser(prog="glab_run.py wait", description="Follow the pipelines of a commit to the end.")
    ap.add_argument("--sha", help="commit to follow (default: HEAD of the working directory)")
    ap.add_argument("--timeout", type=int, default=900, help="give up after this many seconds (default 900)")
    ap.add_argument("--interval", type=int, default=15, help="seconds between two questions (default 15)")
    ap.add_argument("--appear", type=int, default=120, help="seconds for a first pipeline to appear (default 120)")
    args = ap.parse_args(argv)
    sha = args.sha
    if not sha:
        head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
        if head.returncode:
            print("glab_run: wait: not in a git repository; pass --sha", file=sys.stderr)
            return 2
        sha = head.stdout.strip()
    try:
        gl = gitlab_auth.load(repo=".")
    except gitlab_auth.ConfigError as x:
        print(f"glab_run: {x}", file=sys.stderr)
        return 2
    print(f"glab_run: {gl.url} (token: {gl.token_source}), waiting for {sha[:12]}", file=sys.stderr)
    env = gl.child_env()

    def fetch(path):
        try:
            done = subprocess.run(["glab", "api", path], capture_output=True, text=True, env=env, timeout=60)
        except (OSError, subprocess.SubprocessError) as x:
            return False, f"cannot run glab: {x}"
        if done.returncode:
            return False, (done.stderr or done.stdout).strip()[:300]
        try:
            return True, json.loads(done.stdout)
        except json.JSONDecodeError:
            return False, "glab api did not return JSON"

    return follow(fetch, sha, args.timeout, args.interval, args.appear,
                  out=lambda line: print(line, flush=True))


def main(argv):
    if argv[:1] == ["wait"]:
        return wait(argv[1:])
    why = refused(argv)
    if why:
        print(f"glab_run: {why}", file=sys.stderr)
        return 2
    try:
        gl = gitlab_auth.load(repo=".")
    except gitlab_auth.ConfigError as x:
        print(f"glab_run: {x}", file=sys.stderr)
        return 2
    print(f"glab_run: {gl.url} (token: {gl.token_source})", file=sys.stderr)
    try:
        os.execvpe("glab", ["glab", *argv], gl.child_env())
    except OSError as x:
        print(f"glab_run: cannot run glab: {x.strerror}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
