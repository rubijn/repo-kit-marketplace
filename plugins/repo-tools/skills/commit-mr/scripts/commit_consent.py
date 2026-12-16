#!/usr/bin/env python3
"""Whether commit-mr may skip its confirmation, as the user chose once and for all.

    commit_consent.py check --branch B --base main [--project DIR] -- FILE...
    commit_consent.py show
    commit_consent.py allow  --scope repo|all     # only on the user's own answer
    commit_consent.py revoke --scope repo|all

Run it in the repository being committed. `check` prints JSON: "ask" (true or false), "consent"
(repo, all or none) and "reasons". A remembered consent never covers a file that looks like a
secret, a public repository or one whose visibility cannot be read, a repository declared readonly
in the context.json of the project, or the default branch: those always ask.

Settings, in ~/.config/ai/repo-kit/repo-tools/commit-mr/config.json and nowhere else:

    COMMIT_MR_SKIP_CONFIRM   true: every repository
    COMMIT_MR_SKIP_REPOS     ["git.example.com/group/project"]: these repositories
    COMMIT_MR_ASK_REPOS      the same, for repositories that ask although all are allowed

The environment and the defaults shipped in a plugin are ignored on purpose: a repository can set
both, and a repository must not be able to grant this itself. For the same reason a configuration
folder inside the repository is refused.

Exit code: check 0 may skip, 3 must ask; the others 0; 2 on an error (then ask).
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # python3 -I drops the script dir
import ai_config  # noqa: E402

# The names of the marketplace this skill comes from, kept when it is vendored elsewhere.
MARKETPLACE, PLUGIN, SKILL = "repo-kit", "repo-tools", "commit-mr"
ALL, REPOS, ASK = "COMMIT_MR_SKIP_CONFIRM", "COMMIT_MR_SKIP_REPOS", "COMMIT_MR_ASK_REPOS"
EXIT_ASK = 3

SECRET_NAMES = (".env", ".env.*", "*.tfvars", "*.tfvars.json", "*.tfstate", "*.tfstate.*", "*.pem",
                "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "id_rsa*", "id_ed25519*",
                "id_ecdsa*", ".netrc", ".npmrc", ".pypirc", "*credential*", "*secret*", "*token*",
                "*.sqlite", "*.sqlite3", "*.db")
SAFE_NAMES = (".env.example", ".env.sample", ".env.template")
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bglpat-[\w-]{16,}|\bgh[pousr]_\w{30,}"
    r"|\bgithub_pat_\w{30,}|\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bxox[abpr]-[\w-]{10,}|\bsk-[\w-]{20,}")


class ConsentError(Exception):
    pass


def git(*args: str, check: bool = True) -> str:
    done = subprocess.run(["git", *args], capture_output=True, text=True, errors="replace")
    if done.returncode and check:
        raise ConsentError(f"git {args[0]}: {done.stderr.strip() or 'failed'}")
    return done.stdout if done.returncode == 0 else ""


def repo_id(url: str) -> str | None:
    """`host/group/project` of a remote URL, whatever its form; None when it has no host."""
    url = url.strip()
    match = (re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", url, re.I)
             or re.match(r"^(?:[^@/]+@)?([^/:]+):(.+)$", url))
    if not match:
        return None
    path = match.group(2).strip("/").removesuffix(".git").strip("/")
    return f"{match.group(1)}/{path}".lower() if path else None


def settings_file(top: Path) -> Path:
    path = ai_config.user_path(MARKETPLACE, PLUGIN, SKILL).resolve()
    if path.is_relative_to(top.resolve()):
        raise ConsentError(f"the configuration folder is inside the repository ({path}): ignored")
    return path


def read(path: Path) -> dict:
    data = ai_config.read_settings_file(path) or {}
    if not isinstance(data.get(ALL, False), bool):
        raise ConsentError(f"{path}: {ALL} must be true or false")
    for key in (REPOS, ASK):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ConsentError(f"{path}: {key} must be a list of strings")
    return data


def consent(data: dict, repo: str) -> str:
    if repo in data.get(ASK, []):
        return "none"
    if repo in data.get(REPOS, []):
        return "repo"
    return "all" if data.get(ALL) else "none"


def change(data: dict, action: str, scope: str, repo: str | None) -> dict:
    """The settings after `allow` or `revoke`; keys of other uses are kept."""
    skip, ask = set(data.get(REPOS, [])), set(data.get(ASK, []))
    everywhere = data.get(ALL, False)
    if scope == "all":
        everywhere = action == "allow"
        if action == "revoke":
            skip, ask = set(), set()
    elif repo is None:
        raise ConsentError("this repository has no origin remote: only --scope all applies")
    elif action == "allow":
        skip.add(repo)
        ask.discard(repo)
    else:
        skip.discard(repo)
        if everywhere:
            ask.add(repo)
    out = {k: v for k, v in data.items() if k not in (ALL, REPOS, ASK)}
    for key, value in ((ALL, everywhere), (REPOS, sorted(skip)), (ASK, sorted(ask))):
        if value:
            out[key] = value
    return out


def secret_name(path: str) -> bool:
    name = Path(path).name.lower()
    return name not in SAFE_NAMES and any(fnmatch.fnmatchcase(name, p) for p in SECRET_NAMES)


def secret_files(files: list[str], base: str, top: Path) -> list[str]:
    """Files of the change, or of commits the push would publish with it, that look like secrets."""
    start = git("merge-base", "HEAD", f"origin/{base}", check=False).strip()
    if not start:
        raise ConsentError(f"no common commit with origin/{base}: fetch it first")
    pending = git("diff", "--name-only", "-z", f"{start}..HEAD").split("\0")
    found = {f for f in [*files, *pending] if f and secret_name(f)}
    # each commit, not only the final state: a secret added then removed is pushed all the same
    patch = git("log", "-p", "--format=", f"{start}..HEAD") + git("diff", "HEAD")
    current = "?"
    for line in patch.splitlines():
        if line.startswith("+++ "):
            current = line[4:].removeprefix("b/")
        elif line.startswith("+") and SECRET_TEXT.search(line):
            found.add(current)
    for name in git("ls-files", "--others", "--exclude-standard", "-z", "--", *files).split("\0"):
        if name and SECRET_TEXT.search((top / name).read_text("utf-8", errors="replace")):
            found.add(name)
    return sorted(found)


def visibility(url: str) -> str | None:
    """public, internal or private; None when the forge cannot be asked."""
    if "github" in (repo_id(url) or "").split("/")[0]:
        command = ["gh", "repo", "view", repo_id(url) or "", "--json", "visibility"]
    else:
        command = [sys.executable, "-I", str(HERE / "glab_run.py"), "api", "projects/:id"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=30)
        return str(json.loads(done.stdout)["visibility"]).lower() if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return None


def declared_readonly(project: Path, repo: str) -> bool:
    """Whether the project's context.json (context.local.json over it) says not to write here."""
    merged: dict[str, dict] = {}
    for name in ("context.json", "context.local.json"):
        path = project / name
        if not path.is_file():
            continue
        try:
            entries = json.loads(path.read_text("utf-8")).get("dependencies", {})
            for key, entry in entries.items():
                merged[key] = {**merged.get(key, {}), **entry}
        except (OSError, ValueError, AttributeError, TypeError):
            raise ConsentError(f"{path}: cannot read its dependencies") from None
    return any(repo_id(str(e.get("url") or "")) == repo and e.get("readonly", True) is not False
               for e in merged.values())


def check(opts: argparse.Namespace, top: Path, url: str) -> dict:
    repo = repo_id(url)
    if repo is None:
        return {"ask": True, "consent": "none", "repo": None, "reasons": ["no origin remote"]}
    given = consent(read(settings_file(top)), repo)
    reasons = []
    if opts.branch == opts.base:
        reasons.append(f"{opts.branch} is the default branch")
    if not opts.files:
        reasons.append("no file listed")
    reasons += [f"looks like a secret: {f}" for f in secret_files(opts.files, opts.base, top)]
    if declared_readonly(Path(opts.project or top), repo):
        reasons.append("declared readonly in context.json")
    seen = visibility(url)
    if seen not in ("private", "internal"):
        reasons.append("public repository" if seen == "public" else "visibility unknown")
    # "rememberable": nothing but the missing consent makes this run ask
    return {"ask": bool(reasons) or given == "none", "consent": given, "repo": repo,
            "rememberable": not reasons and given == "none",
            "reasons": reasons or (["not allowed yet"] if given == "none" else [])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The remembered confirmation of commit-mr.")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("check")
    cmd.add_argument("--branch", required=True)
    cmd.add_argument("--base", required=True)
    cmd.add_argument("--project", help="where the session started, for its context.json")
    cmd.add_argument("files", nargs="*")
    sub.add_parser("show")
    for name in ("allow", "revoke"):
        sub.add_parser(name).add_argument("--scope", choices=("repo", "all"), required=True)
    opts = parser.parse_args(argv)
    try:
        top = Path(git("rev-parse", "--show-toplevel").strip())
        url = git("remote", "get-url", "origin", check=False)
        if opts.command == "check":
            result = check(opts, top, url)
            print(json.dumps(result, indent=1, ensure_ascii=False))
            return EXIT_ASK if result["ask"] else 0
        path = settings_file(top)
        data = read(path)
        if opts.command != "show":
            data = change(data, opts.command, opts.scope, repo_id(url))
            ai_config.write_json(path, data)
        print(json.dumps({"file": str(path), "settings": data}, indent=1, ensure_ascii=False))
        return 0
    except (ConsentError, ai_config.ConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
