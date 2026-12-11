#!/usr/bin/env python3
"""Open a repo linked by a project's context.json in the browser, on its GitLab or GitHub page.

Works in any project set up with the `linked-repos` skill: the project root is the
nearest directory, from the current one upwards, holding a `context.json`. See
`context_picker.py` for how entries are resolved.

What opens, per entry:
- remote URL: `git remote get-url <remote>` of the local checkout; if there is none,
  the `url` declared in context.json. SSH forms (`git@host:path`, `ssh://...`) become
  `https://host/path`; credentials in an https URL are dropped.
- ref: the checkout's current branch, its commit when HEAD is detached, or the
  `branch` declared in context.json when there is no checkout. `--default` skips the
  ref and opens the project home page.
- forge, which decides the URL shape of a ref: `LINKED_REPOS_FORGES` in
  ~/.config/ai/repo-kit/repo-tools/linked-repos/config.json maps a host to `github` or `gitlab`
  (`{"LINKED_REPOS_FORGES": {"git.example.com": "github"}}`); otherwise a host containing `github`
  is GitHub, anything else GitLab.

So a repo that is declared but not cloned locally still opens, on its declared branch.

No context.json anywhere upwards: the git repo holding the current directory is opened
directly, no menu and no error — open-repo works in any checkout.

Usage
  open-repo                  pick a repo with the arrow keys
  open-repo <key|name>       open that repo directly, no menu
  open-repo --list           print every entry and the URL it opens, open nothing
  open-repo --root DIR       use DIR's context.json instead of searching upwards
  open-repo --remote NAME    git remote to read (default: origin)
  open-repo --default        open the project page, not the current branch

Keys: Up/Down (or j/k) to move, Enter to open, q/Esc to quit without opening.
"""

import argparse
import re
import sys
import webbrowser
from pathlib import Path
from urllib.parse import quote, urlsplit

from context_picker import git, git_toplevel, run

from linked_config import CONFIG, read_config

FORGES = ("github", "gitlab")
SCP_LIKE = re.compile(r"^(?:[^@/]+@)?([^:/]+):(?!//)(.+)$")  # git@host:group/repo


def web_url(remote: str) -> str:
    """Turn a git remote URL into the project's https web URL."""
    url = remote.strip().removesuffix("/").removesuffix(".git")
    if "://" in url:
        scheme, _, rest = url.partition("://")
        rest = rest.split("@", 1)[-1]  # drop user / credentials
        host, _, path = rest.partition("/")
        if scheme.startswith("ssh") or scheme == "git":
            host = host.split(":", 1)[0]  # drop the ssh port
        return f"https://{host}/{path}"
    match = SCP_LIKE.match(url)
    if match:
        return f"https://{match.group(1)}/{match.group(2)}"
    return url


def configured_forges() -> dict[str, str]:
    """`forges` from the config file (host -> github|gitlab), empty when absent."""
    forges = read_config().get("forges") or {}
    if not isinstance(forges, dict) or any(v not in FORGES for v in forges.values()):
        sys.exit(f"{CONFIG}: 'forges' must map a host to one of {', '.join(FORGES)}.")
    return {host.lower(): forge for host, forge in forges.items()}


def forge_of(base: str, forges: dict[str, str]) -> str:
    host = (urlsplit(base).hostname or "").lower()
    return forges.get(host) or ("github" if "github" in host else "gitlab")


def ref_url(base: str, forge: str, ref: str, is_branch: bool) -> str:
    """The page of `ref` (a branch or a commit) on the forge."""
    if forge == "github":
        return f"{base}/tree/{quote(ref)}"
    return f"{base}/-/tree/{quote(ref)}" + ("?ref_type=heads" if is_branch else "")


def make_target(args: argparse.Namespace):
    forges = configured_forges()

    def target(entry: dict) -> tuple[str | None, str | None]:
        path = entry["path"]
        remote = git(path, "remote", "get-url", args.remote) if path else None
        remote = remote or entry["url"]
        if not remote:
            reason = entry["error"] or f"no git remote '{args.remote}'"
            return None, f"{reason}, and no url in context.json"
        base = web_url(remote)
        if args.default:
            return base, None
        forge = forge_of(base, forges)

        if path and git(path, "rev-parse", "--git-dir"):
            branch = git(path, "symbolic-ref", "--short", "-q", "HEAD")
            if branch:
                return ref_url(base, forge, branch, is_branch=True), None
            commit = git(path, "rev-parse", "HEAD")
            return (ref_url(base, forge, commit, is_branch=False), None) if commit else (base, None)
        if entry["branch"]:
            return ref_url(base, forge, entry["branch"], is_branch=True), None
        return base, None

    return target


def main() -> int:
    parser = argparse.ArgumentParser(prog="open-repo",
                                     description="Open a repo linked by context.json on GitLab or GitHub.")
    parser.add_argument("--remote", default="origin", help="git remote to read (default: origin)")
    parser.add_argument("--default", action="store_true", help="open the project page, not the current branch")
    # `target` needs --remote/--default before run() parses, so read them first.
    known, _ = parser.parse_known_args()
    return run("open-repo", "", make_target(known), lambda url, _args: webbrowser.open(url), parser,
               standalone=git_toplevel)


if __name__ == "__main__":
    raise SystemExit(main())
