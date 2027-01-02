# ai_config 1.1.1 - edit shared/scripts/ai_config.py only; tools/sync-shared.py writes the copies
"""Settings and secrets of a plugin: one convention for every plugin of this marketplace.

Do not edit a copy inside a plugin: edit shared/scripts/ai_config.py, then run
tools/sync-shared.py. Every copy must be byte-identical (tools/validate.py).

Settings, lowest precedence first; a higher level replaces a key's whole value:

    1 code defaults          load(..., defaults={...})
    2 plugin default         <plugin>/config.json                       (committed)
    3 skill default          <plugin>/skills/<skill>/config.json        (committed)
    4 marketplace, user      ~/.config/ai/<marketplace>/config.json
    5 plugin, user           ~/.config/ai/<marketplace>/<plugin>/config.json
    6 skill, user            ~/.config/ai/<marketplace>/<plugin>/<skill>/config.json
    7 environment            a variable named like the key (JSON text for a non-string value)
    8 arguments              load(..., args={...}), None values ignored

Keys are flat UPPER_SNAKE_CASE. A key that names a secret (..._TOKEN, _API_KEY, _SECRET,
_PASSWORD, _PRIVATE_KEY) is refused in a settings file: secrets live in
~/.config/ai/<service>/<profile>.json and are read with secrets().

secrets() looks, in this order: the environment, key by key; the `accounts` command when it is
installed and knows the connection <service>/<profile>; the secret file. `accounts` is any command
of that name whose `get <service>/<profile> --json` writes one JSON object {VARIABLE: value} and
exits 0, or exits 2 when it does not know the connection. AI_ACCOUNTS names another command, or
turns it off with "off".

AI_CONFIG_HOME replaces ~/.config/ai as a whole (tests, containers). XDG_CONFIG_HOME is not read.

CLI (stdlib only, run with python3 -I):
    ai_config.py show  <marketplace> <plugin> [<skill>] [--json]   settings and the level of each
    ai_config.py init  <marketplace> <plugin> [<skill>]             create the user file, {} mode 600
    ai_config.py init  <marketplace>                                the marketplace-level user file
    ai_config.py check <marketplace> <plugin> [<skill>]             modes, JSON, key names
    ai_config.py path  <marketplace> [<plugin> [<skill>]]           the user file of that level
    ai_config.py set   <marketplace> [<plugin> [<skill>]] --key K --value V   write one setting
    ai_config.py secret-path <service> [<profile>]                  the secret file of a service
Exit codes: 0 ready, 1 error, 3 user action needed. Values of secrets are never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable, Mapping, NamedTuple

VERSION = "1.1.1"
EXIT_OK, EXIT_ERROR, EXIT_ACTION = 0, 1, 3

KEY_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]*$")
SECRET_KEY = re.compile(r"(_TOKEN|_API_KEY|_SECRET|_PASSWORD|_PRIVATE_KEY)$")
NAME_SHAPE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
LEVELS = ("marketplace", "plugin", "skill")
ACCOUNTS_TIMEOUT = 30  # seconds: a keychain may ask the user for an authorisation

_warned: set[str] = set()


class ConfigError(Exception):
    """A setting or secret file cannot be used. The message never holds a value."""


class ActionNeeded(Exception):
    """The user must fill a file in their own editor. `path` is that file."""

    def __init__(self, message: str, path: Path):
        super().__init__(message)
        self.path = path


class Legacy(NamedTuple):
    """A former location, read for one release when the new file of `level` is absent.

    rename: {old: NEW} keeps only the listed keys; a str prefix maps key -> PREFIX + KEY.UPPER();
    None keeps names as they are. fmt: "json" or "dotenv" (parsed, never sourced).
    """

    path: str
    level: str = "skill"
    rename: Mapping[str, str] | str | None = None
    fmt: str = "json"


def _warn(message: str) -> None:
    if message not in _warned:
        _warned.add(message)
        print(message, file=sys.stderr)


def config_home(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("AI_CONFIG_HOME") or "~/.config/ai").expanduser()


def _expand(path: str, env: Mapping[str, str]) -> Path:
    """~ from the given environment's HOME, so a test or a container can move it."""
    if path == "~" or path.startswith("~/"):
        home = env.get("HOME")
        if home:
            return Path(home + path[1:])
    return Path(path).expanduser()


def plugin_root() -> Path:
    """The plugin this copy ships in: <plugin>/scripts/ai_config.py."""
    return Path(__file__).resolve().parent.parent


def _check_name(kind: str, value: str | None) -> None:
    if value is not None and not NAME_SHAPE.match(value):
        raise ConfigError(f"invalid {kind} name {value!r}")


def user_path(marketplace: str, plugin: str | None = None, skill: str | None = None,
              env: Mapping[str, str] | None = None) -> Path:
    """The user settings file of the deepest level given."""
    for kind, value in (("marketplace", marketplace), ("plugin", plugin), ("skill", skill)):
        _check_name(kind, value)
    if skill and not plugin:
        raise ConfigError("a skill level needs a plugin")
    parts = [p for p in (marketplace, plugin, skill) if p]
    return config_home(env).joinpath(*parts, "config.json")


def _loose(path: Path) -> bool:
    return bool(path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO))


def _parse_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        # json's own message quotes the offending text, which may be a secret.
        raise ConfigError(f"{path}: invalid JSON at line {exc.lineno} column {exc.colno}") from None
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read ({exc.strerror})") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: must hold a JSON object")
    return data


def _parse_dotenv(path: Path) -> dict:
    out: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read ({exc.strerror})") from None
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.removeprefix("export ").partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def read_settings_file(path: Path, *, fmt: str = "json", legacy: bool = False,
                       user: bool = True) -> dict | None:
    """One settings file, checked. None when it does not exist.

    user=False for a shipped default: it is committed, so its mode is the repository's business.
    """
    if not path.is_file():
        return None
    if user and _loose(path):
        _warn(f"warning: {path} is readable by other users; run: chmod 600 {path}")
    data = _parse_dotenv(path) if fmt == "dotenv" else _parse_json(path)
    for key in list(data):
        if legacy:
            continue
        if not KEY_SHAPE.match(key):
            raise ConfigError(f"{path}: key {key!r} is not UPPER_SNAKE_CASE")
        if SECRET_KEY.search(key):
            raise ConfigError(f"{path}: {key} names a secret; move it to "
                              f"~/.config/ai/<service>/<profile>.json")
    return data


def _renamed(data: dict, rename: Mapping[str, str] | str | None) -> dict:
    if rename is None:
        out = dict(data)
    elif isinstance(rename, str):
        out = {k if k.startswith(rename) else rename + re.sub(r"[^A-Za-z0-9]", "_", k).upper(): v
               for k, v in data.items()}
    else:
        out = {rename[k]: v for k, v in data.items() if k in rename}
    # A former file may mix secrets with settings (a dotenv): secrets never enter the cascade.
    return {k: v for k, v in out.items() if KEY_SHAPE.match(k) and not SECRET_KEY.search(k)}


class Settings(Mapping[str, Any]):
    """Resolved settings, and for each key the level it came from."""

    def __init__(self, values: dict[str, Any], sources: dict[str, str]):
        self._values, self.sources = values, sources

    def __getitem__(self, key: str) -> Any:
        return self._values[key]

    def __iter__(self):
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def path(self, key: str) -> Path | None:
        value = self._values.get(key)
        return Path(str(value)).expanduser() if value not in (None, "") else None

    def __repr__(self) -> str:
        return f"Settings({sorted(self._values)})"


def _env_value(key: str, raw: str, current: Any) -> Any:
    if current is None or isinstance(current, str):
        return raw
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise ConfigError(f"environment variable {key} must be JSON text (like its "
                          f"{type(current).__name__} default)") from None


def load(marketplace: str, plugin: str, skill: str | None = None, *,
         defaults: Mapping[str, Any] | None = None,
         legacy: Iterable[Legacy] = (),
         args: Mapping[str, Any] | None = None,
         env: Mapping[str, str] | None = None,
         plugin_dir: Path | None = None) -> Settings:
    """Resolve the settings of one plugin or skill."""
    env = os.environ if env is None else env
    plugin_dir = plugin_root() if plugin_dir is None else Path(plugin_dir)
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}

    def apply(data: Mapping[str, Any] | None, source: str) -> None:
        for key, value in (data or {}).items():
            values[key] = value
            sources[key] = source

    apply(defaults, "default")
    apply(read_settings_file(plugin_dir / "config.json", user=False), "plugin default")
    if skill:
        apply(read_settings_file(plugin_dir / "skills" / skill / "config.json", user=False),
              "skill default")

    legacy = list(legacy)
    levels = [("marketplace", user_path(marketplace, env=env)),
              ("plugin", user_path(marketplace, plugin, env=env))]
    if skill:
        levels.append(("skill", user_path(marketplace, plugin, skill, env=env)))
    for level, path in levels:
        data = read_settings_file(path)
        if data is not None:
            apply(data, str(path))
            continue
        for old in (item for item in legacy if item.level == level):
            old_path = _expand(old.path, env)
            old_data = read_settings_file(old_path, fmt=old.fmt, legacy=True, user=False)
            if old_data is not None:
                _warn(f"deprecated: {old.path}, move its settings to {path}")
                apply(_renamed(old_data, old.rename), old.path)
                break

    for key in list(values):
        if key in env:
            values[key] = _env_value(key, env[key], values[key])
            sources[key] = "environment"
    for key, value in (args or {}).items():
        if value is not None:
            values[key] = value
            sources[key] = "argument"
    return Settings(values, sources)


def adopt(marketplace: str, plugin: str, skill: str | None, legacy: Iterable[Legacy], *,
          env: Mapping[str, str] | None = None) -> tuple[str, Path] | None:
    """Copy a former settings file to the new user file of the deepest level, keys renamed.

    The former file is left in place: the user deletes it. Refused when the new file exists.
    Returns (former path, new path), or None when no former file exists.
    """
    env = os.environ if env is None else env
    level = "skill" if skill else "plugin"
    target = user_path(marketplace, plugin, skill, env=env)
    if target.exists():
        raise ConfigError(f"{target} exists: nothing adopted")
    for old in (item for item in legacy if item.level == level):
        old_path = _expand(old.path, env)
        data = read_settings_file(old_path, fmt=old.fmt, legacy=True)
        if data is not None:
            write_json(target, _renamed(data, old.rename))
            return old.path, target
    return None


# --- secrets --------------------------------------------------------------------------------

class Secrets:
    """Secret values of one service. repr() and str() never show a value."""

    def __init__(self, values: dict[str, str], source: str):
        self._values, self.source = values, source

    def __getitem__(self, key: str) -> str:
        return self._values[key]

    def get(self, key: str, default: str = "") -> str:
        return self._values.get(key) or default

    def status(self) -> dict[str, str]:
        return {k: ("set" if v else "not set") for k, v in self._values.items()}

    def __repr__(self) -> str:
        return f"Secrets({self.source}: {self.status()})"

    __str__ = __repr__


def secrets_path(service: str, profile: str = "default",
                 env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    _check_name("service", service)
    _check_name("profile", profile)
    override = env.get(f"AI_{re.sub(r'[^A-Z0-9]', '_', service.upper())}_CREDENTIALS")
    return Path(override).expanduser() if override else config_home(env) / service / f"{profile}.json"


def accounts_command(env: Mapping[str, str] | None = None) -> str | None:
    """The `accounts` command to ask, or None when it is absent or turned off."""
    env = os.environ if env is None else env
    name = env.get("AI_ACCOUNTS") or "accounts"
    return None if name == "off" else shutil.which(name, path=env.get("PATH", ""))


def _from_accounts(service: str, profile: str, required: list[str],
                   env: Mapping[str, str]) -> dict[str, str] | None:
    """The variables `accounts` gives for this connection; None sends the caller to the file.

    All or nothing: when one required key is absent, nothing is taken, so that an identifier of
    one source is never used with the token of another.
    """
    command = accounts_command(env)
    if command is None:
        return None
    connection = f"{service}/{profile}"
    try:
        done = subprocess.run([command, "get", connection, "--json"], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=ACCOUNTS_TIMEOUT, env=dict(env))
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        _warn(f"warning: accounts did not answer for {connection} ({type(exc).__name__}); "
              f"reading the secret file")
        return None
    if done.returncode == 2:  # a connection it does not know: the file is the normal place
        return None
    data = None
    if done.returncode == 0:
        try:
            data = json.loads(done.stdout)
        except ValueError:
            pass
    # Neither output is quoted: this module cannot vouch that it holds no value.
    if not isinstance(data, dict):
        _warn(f"warning: accounts knows {connection} but gave no key; run: accounts status")
        return None
    values = {k: v for k, v in data.items() if isinstance(v, str) and v}
    absent = [k for k in required if k not in values]
    if absent:
        _warn(f"warning: accounts gives no {', '.join(absent)} for {connection}; "
              f"reading the secret file")
        return None
    return values


def secrets(service: str, profile: str = "default", *, required: Iterable[str] = (),
            optional: Iterable[str] = (), legacy: Iterable[Legacy] = (),
            env: Mapping[str, str] | None = None, create: bool = True) -> Secrets:
    """The keys of one connection: the environment per key, else `accounts`, else the file
    ~/.config/ai/<service>/<profile>.json.

    A required key with no value anywhere: the file is created with every key empty (mode 600),
    and ActionNeeded is raised so the caller can exit 3 and tell the user to fill it in.
    """
    env = os.environ if env is None else env
    required, optional = list(required), list(optional)
    keys = required + [k for k in optional if k not in required]
    path = secrets_path(service, profile, env)
    data: dict | None = None
    source = str(path)
    given = (None if required and all(env.get(k) for k in required)
             else _from_accounts(service, profile, [k for k in required if not env.get(k)], env))
    if given is not None:
        data, source = given, f"accounts {service}/{profile}"
    elif path.is_file():
        if _loose(path):
            raise ConfigError(f"{path} is readable by other users; run: chmod 600 {path}")
        data = _parse_json(path)
    else:
        for old in legacy:
            old_path = _expand(old.path, env)
            if old_path.is_file():
                if _loose(old_path):
                    raise ConfigError(f"{old_path} is readable by other users; "
                                      f"run: chmod 600 {old_path}")
                raw = _parse_dotenv(old_path) if old.fmt == "dotenv" else _parse_json(old_path)
                if isinstance(old.rename, Mapping):
                    raw = {old.rename[k]: v for k, v in raw.items() if k in old.rename}
                data, source = raw, old.path
                _warn(f"deprecated: {old.path}, move these secrets to {path}")
                break
    values = {k: str((data or {}).get(k) or "") for k in keys}
    from_env = False
    for key in keys:
        if env.get(key):
            values[key], from_env = env[key], True
    if from_env and data is None:
        source = "environment"
    missing = [k for k in required if not values[k]]
    if missing:
        asker = accounts_command(env)
        connect = f"run `{Path(asker).name} connect {service}/{profile}` in your own terminal, or " if asker else ""
        if data is None and create:
            write_json(path, {k: "" for k in keys})
            raise ActionNeeded(f"created {path}: {connect}open it in your own editor and fill in "
                               f"{', '.join(missing)}", path)
        raise ActionNeeded(f"{', '.join(missing)} not set in {source}: {connect}fill it in your own "
                           f"editor, or set the variable", path)
    return Secrets(values, source)


# --- writing ----------------------------------------------------------------------------------

def _make_dirs(directory: Path) -> None:
    missing = []
    current = directory
    while not current.exists():
        missing.append(current)
        current = current.parent
    for d in reversed(missing):
        d.mkdir(mode=0o700)
        os.chmod(d, 0o700)


def write_json(path: Path, data: Mapping[str, Any]) -> None:
    """Write a JSON file mode 600 from the first byte, then rename it into place."""
    path = Path(path)
    _make_dirs(path.parent)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


# --- CLI --------------------------------------------------------------------------------------

def _shipped_dir(plugin: str) -> Path:
    """This copy's plugin directory when it is `plugin`; else a path with no defaults in it.

    The install copy is <cache>/<marketplace>/<plugin>/<version>/, so the directory name is not
    the plugin name: plugin.json is.
    """
    root = plugin_root()
    try:
        name = json.loads((root / ".claude-plugin" / "plugin.json").read_text("utf-8")).get("name")
    except (OSError, json.JSONDecodeError):
        name = None
    if name == plugin:
        return root
    _warn(f"note: this ai_config.py ships in plugin {name!r}, not {plugin!r}: "
          f"shipped defaults of {plugin!r} are not shown")
    return root / ".no-defaults"

def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai_config.py", description=__doc__.split("\n")[0])
    parser.add_argument("--version", action="version", version=f"ai_config {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("show", "init", "check", "path", "set"):
        cmd = sub.add_parser(name)
        cmd.add_argument("marketplace")
        cmd.add_argument("plugin", nargs="?" if name in ("init", "path", "set") else None)
        cmd.add_argument("skill", nargs="?")
        if name == "show":
            cmd.add_argument("--json", action="store_true")
        if name == "set":
            cmd.add_argument("--key", required=True)
            cmd.add_argument("--value", required=True)
    cmd = sub.add_parser("secret-path")
    cmd.add_argument("service")
    cmd.add_argument("profile", nargs="?", default="default")
    opts = parser.parse_args(argv)
    try:
        if opts.command == "secret-path":
            print(secrets_path(opts.service, opts.profile))
            return EXIT_OK
        target = user_path(opts.marketplace, opts.plugin, opts.skill)
        if opts.command == "path":
            print(target)
        elif opts.command == "init":
            if target.exists():
                print(f"exists: {target}")
            else:
                write_json(target, {})
                print(f"created: {target}")
        elif opts.command == "set":
            if not KEY_SHAPE.match(opts.key):
                raise ConfigError(f"key {opts.key!r} is not UPPER_SNAKE_CASE")
            if SECRET_KEY.search(opts.key):
                raise ConfigError(f"{opts.key} names a secret: it goes in "
                                  f"~/.config/ai/<service>/<profile>.json, written by the user")
            data = read_settings_file(target) or {}
            data[opts.key] = opts.value
            write_json(target, data)
            print(f"set {opts.key} in {target}")
        elif opts.command in ("show", "check"):
            settings = load(opts.marketplace, opts.plugin, opts.skill,
                            plugin_dir=_shipped_dir(opts.plugin))
        if opts.command == "check":
            print("ok")
        elif opts.command == "show":
            if opts.json:
                print(json.dumps({k: {"value": settings[k], "source": settings.sources[k]}
                                  for k in settings}, indent=2, ensure_ascii=False))
            else:
                for key in sorted(settings):
                    print(f"{key} = {json.dumps(settings[key], ensure_ascii=False)}"
                          f"    [{settings.sources[key]}]")
    except ActionNeeded as exc:
        print(exc, file=sys.stderr)
        return EXIT_ACTION
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(_main())
