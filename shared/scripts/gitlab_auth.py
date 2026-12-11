#!/usr/bin/env python3
"""GitLab access for the skills that talk to GitLab. Standard library only.
Edit shared/scripts/gitlab_auth.py only; tools/sync-shared.py writes the copies.

One secret file for all of them: ~/.config/ai/gitlab/default.json (mode 600, filled by the user in
their own editor), one entry per GitLab instance, keyed by its base URL. $AI_GITLAB_CONFIG names
another file. A file at that path in neither form below is ignored, with a warning.

  {
    "https://gitlab.example.com": {"token": "", "user_id": 0, "default": true},
    "https://gitlab.com":         {"token": "", "user_id": 0, "default": false}
  }

The single-instance form {"url", "token", "user_id"} is also read, as one default entry.

Which instance, first match wins:
  the `url` passed to load()  >  the `origin` remote of `repo` passed to load()
  >  $GITLAB_URL  >  the entry with "default": true  >  https://gitlab.com

Which token for that instance, first match wins:
  the entry of the file for that instance
  >  $GITLAB_TOKEN, only when $GITLAB_URL names the same instance, or when no file exists (CI)
  >  `glab api` with glab's own login (the GitLab variables are removed from its environment)

A token therefore never goes to another instance than the one it was written for.
The token is never printed. Run this file directly to check access:

  python3 -I gitlab_auth.py              # the default instance
  python3 -I gitlab_auth.py --repo .     # the instance of the origin remote of this repository
  python3 -I gitlab_auth.py --url https://gitlab.com

Import from a script of the same folder (python3 -I drops the script dir from sys.path):

  sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  import gitlab_auth
  gl = gitlab_auth.load()
  me = gl.get("/user")
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

NEW_CONFIG = "~/.config/ai/gitlab/default.json"  # a secret file: one per service
CONFIG = None  # resolved by config_path(); tests set it to a file
_SAID = set()  # each warning once per process


def _say(message):
    if message not in _SAID:
        _SAID.add(message)
        print(message, file=sys.stderr)


DEFAULT_URL = "https://gitlab.com"
# Variables glab reads before its own config file; a stale one would win over the right login.
GLAB_ENV = ("GITLAB_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN", "GITLAB_HOST", "GITLAB_URI",
            "GITLAB_URL", "GL_HOST")


class ConfigError(Exception):
    """The secret file cannot be used. The message never quotes the file content."""


def norm(url):
    """Base URL of an instance: scheme and host, lowercase, no path, no trailing slash."""
    url = (url or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    p = urllib.parse.urlparse(url)
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme.lower()}://{(p.hostname or '').lower()}{port}"


def clean_env(env=None):
    """A copy of the environment without the GitLab variables glab would prefer to its config."""
    env = dict(os.environ if env is None else env)
    for name in GLAB_ENV:
        env.pop(name, None)
    return env


class GitLab:
    def __init__(self, url, token, token_source, user_id):
        self.url = url.rstrip("/")
        self.host = urllib.parse.urlparse(self.url).hostname
        self._token = token
        self.token_source = token_source  # "gitlab.json", "env" or "glab"
        self.user_id = user_id

    def __repr__(self):
        return f"GitLab(url={self.url!r}, token_source={self.token_source!r})"

    def get(self, path, timeout=60, **query):
        """GET an API path (starts with /, no /api/v4). Query args go in **query or in path."""
        if query:
            path += ("&" if "?" in path else "?") + urllib.parse.urlencode(query)
        if self._token:
            req = urllib.request.Request(self.url + "/api/v4" + path,
                                         headers={"PRIVATE-TOKEN": self._token})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        out = subprocess.run(["glab", "api", "--hostname", self.host, path], check=True,
                             capture_output=True, text=True, timeout=timeout,
                             env=clean_env()).stdout
        return json.loads(out)

    def me(self):
        """The authenticated user; fills user_id when the file lacks it."""
        user = self.get("/user")
        self.user_id = self.user_id or user["id"]
        return user

    def child_env(self, env=None):
        """Environment for a child `glab`: this instance and its token, nothing inherited.

        The token goes through the child's environment only, never through argv.
        """
        env = clean_env(env)
        env["GITLAB_HOST"] = self.url
        if self._token:
            env["GITLAB_TOKEN"] = self._token
        return env


def _known_form(path):
    """True when the file is in one of the two forms above (it may be another tool's file)."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(raw, dict):
        return False
    return ("token" in raw and not any(isinstance(v, dict) for v in raw.values())) or any(
        "://" in k and isinstance(v, dict) for k, v in raw.items())


def config_path():
    """$AI_GITLAB_CONFIG, else ~/.config/ai/gitlab/default.json (ignored when in another form)."""
    if CONFIG:
        return CONFIG
    if os.environ.get("AI_GITLAB_CONFIG"):
        return os.path.expanduser(os.environ["AI_GITLAB_CONFIG"])
    new = os.path.expanduser(NEW_CONFIG)
    if os.path.exists(new) and not _known_form(new):
        _say(f"warning: {NEW_CONFIG} is not a GitLab file in a known form; ignored")
        return new + ".ignored"
    return new


def read_config():
    """The file as {base_url: {"token", "user_id", "default"}}; {} when the file is missing."""
    CONFIG = config_path()  # noqa: N806 — same name as before, for the messages below
    try:
        with open(CONFIG, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as x:
        raise ConfigError(f"{CONFIG}: invalid JSON at line {x.lineno}, column {x.colno}") from None
    if not isinstance(raw, dict):
        raise ConfigError(f"{CONFIG}: the top level must be an object")
    if not any(isinstance(v, dict) for v in raw.values()):  # former single-instance form
        return {norm(raw.get("url") or DEFAULT_URL): {
            "token": raw.get("token") or "", "user_id": raw.get("user_id") or None,
            "default": True}}
    hosts = {}
    for url, entry in raw.items():
        if not isinstance(entry, dict):
            raise ConfigError(f"{CONFIG}: the entry of {url} must be an object")
        hosts[norm(url)] = {"token": entry.get("token") or "",
                            "user_id": entry.get("user_id") or None,
                            "default": entry.get("default") is True}
    defaults = [u for u, e in hosts.items() if e["default"]]
    if len(defaults) > 1:
        raise ConfigError(f"{CONFIG}: only one entry may have \"default\": true "
                          f"({', '.join(defaults)})")
    return hosts


def default_url(hosts):
    """The entry marked default, else the only entry, else None."""
    for url, entry in hosts.items():
        if entry["default"]:
            return url
    return next(iter(hosts)) if len(hosts) == 1 else None


def remote_url(repo=".", remote="origin"):
    """Base URL of the instance behind a Git remote, or None (no repository, no such remote)."""
    try:
        out = subprocess.run(["git", "-C", repo, "remote", "get-url", remote], check=True,
                             capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_remote(out)


def parse_remote(remote):
    """`git@host:group/p.git`, `ssh://git@host:2222/group/p.git` or `https://host/group/p` → URL.

    An SSH remote says nothing about the web scheme or port: https on the default port is assumed.
    """
    remote = (remote or "").strip()
    if not remote:
        return None
    m = re.match(r"^(?:[\w.-]+@)?([\w.-]+):(?!//)", remote)  # scp-like, no scheme
    if m:
        return norm(m.group(1))
    p = urllib.parse.urlparse(remote)
    if not p.hostname:
        return None
    if p.scheme in ("http", "https"):
        return norm(f"{p.scheme}://{p.hostname}" + (f":{p.port}" if p.port else ""))
    return norm(p.hostname)


def load(url=None, repo=None):
    """Access to one instance: `url`, else the origin of `repo`, else the default (see above)."""
    hosts = read_config()
    env_url = norm(os.environ.get("GITLAB_URL"))
    target = (norm(url) or (remote_url(repo) if repo else None) or env_url
              or default_url(hosts) or DEFAULT_URL)
    entry = hosts.get(target, {})
    env_token = os.environ.get("GITLAB_TOKEN")
    if entry.get("token"):
        token, source = entry["token"], "gitlab.json"
    elif env_token and (env_url == target or not hosts):
        token, source = env_token, "env"
    else:
        token, source = None, "glab"
    return GitLab(target, token, source, entry.get("user_id"))


def main(argv):
    url = repo = None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--url" and args:
            url = args.pop(0)
        elif a == "--repo" and args:
            repo = args.pop(0)
        else:
            sys.exit("usage: gitlab_auth.py [--url <gitlab url> | --repo <path>]")
    try:
        hosts = read_config()
        gl = load(url=url, repo=repo)
    except ConfigError as x:
        sys.exit(str(x))
    path = config_path()
    print(f"config: {path} ({'found' if os.path.exists(path) else 'missing'})")
    for u, e in hosts.items():
        print(f"  {u}: token {'set' if e['token'] else 'not set'}"
              f"{', default' if e['default'] else ''}")
    print(f"url:    {gl.url}")
    print(f"token:  {gl.token_source}")
    try:
        u = gl.me()
        print(f"user:   {u['username']} (id {u['id']})")
    except Exception as x:  # noqa: BLE001 — report any failure, never the token
        sys.exit(f"GitLab access failed: {type(x).__name__}: {x}")


if __name__ == "__main__":
    main(sys.argv[1:])
