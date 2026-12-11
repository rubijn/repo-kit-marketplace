#!/usr/bin/env python3
"""Run `glab` against the GitLab instance of the current repository, with that instance's token.

  python3 -I glab_run.py auth status
  python3 -I glab_run.py mr list --source-branch feat/x
  python3 -I glab_run.py mr create --source-branch feat/x --target-branch main --title "…" --yes

Edit shared/scripts/glab_run.py only; tools/sync-shared.py writes the copies.

The instance is the one of the `origin` remote of the working directory (else the default one of
the secret file). Its token comes from that file through gitlab_auth.py and is handed to
`glab` in the child's environment only: never in argv, never printed. The GitLab variables of the
calling shell (GITLAB_TOKEN, GITLAB_HOST…) are dropped first, so a token exported for another
instance cannot reach this one. With no token for the instance, `glab` uses its own login.

Only the subcommands below are accepted, and never an option that prints the token.
Exit code: glab's own; 2 when the call is refused or cannot start.
"""
import os
import sys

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


def main(argv):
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
