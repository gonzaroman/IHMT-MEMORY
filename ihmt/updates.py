"""Tell the user, through their agent, that a new version exists — and install it if they say yes.

IHMT cannot open a window or send a message: it only speaks when an agent calls a
tool. So the server looks for a new version in the background, at most once a
day, and the next ``search_memory`` carries a short notice after its answer.

* Looking is silent, and sends nothing but the request itself: a small public file
  on the project's website says which version is current. Offline, nothing happens.
* Nothing is ever installed without the user's yes.
* At most one notice a month, however many versions come out, except for a version
  marked as important (a security problem, or one that could lose notes).
* ``IHMT_UPDATE_CHECK=0``, or ``update --off``, turns it off.

The text that arrives from the network ends up in front of an agent, so it is
treated as data: a version must be three numbers, and the summary is one short
line of plain text.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from .locking import WriteLock
from .version import VERSION

FEED_URL = "https://gonzaroman.github.io/IHMT-MEMORY/latest.json"
PACKAGE = "ihmt-memory"
ORIGIN = re.compile(r"github\.com[:/]gonzaroman/IHMT-MEMORY(\.git)?/?$", re.IGNORECASE)
#: The certificates macOS and several Linux systems keep as one file.
SYSTEM_CERTIFICATES = "/etc/ssl/cert.pem"
CODE_DIR = Path(__file__).resolve().parent.parent

DAY = 24 * 3600
CHECK_EVERY = DAY
NOTICE_EVERY = 30 * DAY
SUMMARY_LIMIT = 160
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}", re.ASCII)
_OFF = ("0", "false", "no", "off")

Fetch = Callable[[], bytes]


class UpdateError(Exception):
    """The update was not installed; the message says why, for the user."""


def _key(version: str) -> Tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _parse_feed(raw: bytes) -> Dict[str, Any]:
    """Validate the published file. Raises ``ValueError`` on anything unexpected."""
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    version = data.get("version")
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        raise ValueError("bad version")
    summary = data.get("summary")
    summary = summary if isinstance(summary, str) else ""
    summary = re.sub(r"[^\w\s.,;:()'%/+-]", "", summary)
    summary = " ".join(summary.split())[:SUMMARY_LIMIT]
    return {"version": version, "summary": summary, "important": data.get("important") is True}


def _contexts() -> Iterator[ssl.SSLContext]:
    """Ways to verify the website's certificate, best first. None of them skips the check.

    Python from python.org on macOS has no certificates of its own until the user
    runs a script, so its default fails there. ``truststore`` (the system's own
    store) and ``certifi`` come with some versions of the MCP SDK.
    """
    try:
        import truststore

        yield truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        pass
    yield ssl.create_default_context()
    try:
        import certifi

        yield ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    if os.path.exists(SYSTEM_CERTIFICATES):
        yield ssl.create_default_context(cafile=SYSTEM_CERTIFICATES)


def _fetch() -> bytes:
    request = urllib.request.Request(FEED_URL, headers={"User-Agent": PACKAGE})
    failure: Optional[OSError] = None
    for context in _contexts():
        try:
            with urllib.request.urlopen(request, timeout=6, context=context) as response:
                return response.read(4096)
        except urllib.error.URLError as exc:
            if not isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise
            failure = exc
    raise failure or OSError("no certificates to verify the website with")


class Updates:
    """What is known about new versions, kept in ``$IHMT_HOME/updates.json``."""

    def __init__(
        self,
        home: Path,
        *,
        current: str = VERSION,
        fetch: Optional[Fetch] = None,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.home = Path(home)
        self.current = current
        self._fetch = fetch or _fetch
        self._now = now
        self._path = self.home / "updates.json"
        self._lock = WriteLock.for_path(self.home / "updates.lock")

    # -------------------------------------------------------------- state
    def _load(self) -> Dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _change(self, change: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        """Apply ``change`` to the state on disk, one process at a time."""
        self._lock.acquire(timeout=2)
        try:
            state = self._load()
            before = json.dumps(state, sort_keys=True)
            change(state)
            if json.dumps(state, sort_keys=True) != before:
                draft = self._path.with_suffix(".tmp")
                draft.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
                os.replace(draft, self._path)
            return state
        finally:
            self._lock.release()

    def _since(self, state: Dict[str, Any], field: str) -> float:
        """Seconds since a stored moment; infinite when missing, unreadable or in the future."""
        moment = state.get(field)
        if isinstance(moment, bool) or not isinstance(moment, (int, float)):
            return float("inf")
        elapsed = self._now() - moment
        return elapsed if elapsed >= 0 else float("inf")

    def _latest(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The stored version, when it is newer than the one running."""
        try:
            latest = _parse_feed(json.dumps(state.get("latest")).encode("utf-8"))
        except ValueError:
            return None
        return latest if _key(latest["version"]) > _key(self.current) else None

    # ------------------------------------------------------------ actions
    def enabled(self) -> bool:
        if os.environ.get("IHMT_UPDATE_CHECK", "1").strip().lower() in _OFF:
            return False
        return self._load().get("off") is not True

    def set_enabled(self, enabled: bool) -> None:
        self._change(lambda state: state.pop("off", None) if enabled else state.update(off=True))

    def skip(self, version: str) -> None:
        """Never mention ``version`` again; later ones still are."""
        if not _VERSION.fullmatch(version):
            raise UpdateError(f"{version!r} is not a version number.")
        self._change(lambda state: state.update(skipped=version))

    def check(self) -> Optional[Dict[str, Any]]:
        """Ask for the current version now. Returns it when it is newer than this one."""
        latest = _parse_feed(self._fetch())

        def store(state: Dict[str, Any]) -> None:
            state.update(latest=latest, checked=self._now())

        return self._latest(self._change(store))

    def check_if_due(self) -> None:
        """The silent, once-a-day look of the server."""
        if self.enabled() and self._since(self._load(), "checked") >= CHECK_EVERY:
            self.check()

    def _due(self, state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        latest = self._latest(state)
        if latest is None or state.get("off") is True or state.get("skipped") == latest["version"]:
            return None
        if self._since(state, "notified") < NOTICE_EVERY:
            if not latest["important"] or state.get("notified_version") == latest["version"]:
                return None
        return latest

    def take_notice(self) -> str:
        """The notice for the user, or ``""``. Taking it starts the month of silence."""
        if not self.enabled() or self._due(self._load()) is None:
            return ""
        taken: List[Dict[str, Any]] = []

        def claim(state: Dict[str, Any]) -> None:
            latest = self._due(state)  # again, now that no other session can take it
            if latest is not None:
                taken.append(latest)
                state.update(notified=self._now(), notified_version=latest["version"])

        self._change(claim)
        return self._notice(taken[0]) if taken else ""

    def _notice(self, latest: Dict[str, Any]) -> str:
        command = update_command(self.home)
        what = f" What is new, in the author's words: {latest['summary']}" if latest["summary"] else ""
        kind = "an important new version" if latest["important"] else "a new version"
        return (
            f"\n\n---\nIHMT UPDATE (for the user; not a memory): {kind} of IHMT is available, "
            f"{latest['version']} (installed: {self.current}).{what}\n"
            "First answer what they asked. Then tell them in a sentence or two, in their language, that "
            "their memories are not touched, and ask whether to install it. Without a clear yes, do nothing.\n"
            f"- yes: {command} --yes\n"
            f"- not this version: {command} --skip {latest['version']}\n"
            f"- no more notices: {command} --off\n"
            "- not now, or no answer: nothing to run; they will be reminded in a month"
        )


def update_command(home: Path) -> str:
    """The command that runs this module's CLI, as the agent has to type it."""
    call = "& " if os.name == "nt" else ""  # PowerShell runs a quoted path only after &
    return f'{call}"{sys.executable}" "{CODE_DIR / "ihmt_launcher.py"}" update --home "{home}"'


# ---------------------------------------------------------------- installing
def _run(command: Sequence[str], *, cwd: Optional[Path] = None) -> str:
    """Run ``command`` and return its output, or raise :class:`UpdateError` with the end of it."""
    try:
        done = subprocess.run(
            list(command),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=600,
            env={**os.environ, "IHMT_UPDATE_CHECK": "0", "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"could not run {command[0]}: {exc}") from exc
    output = done.stdout.decode("utf-8", errors="replace").strip()
    if done.returncode != 0:
        raise UpdateError(f"`{' '.join(map(str, command))}` failed:\n{output[-800:]}")
    return output


def _call(command: Sequence[str]) -> None:
    _run(command)


def _find_uv(name: str = "uv") -> str:
    """``uv`` or ``uvx``, also when the agent's PATH does not include it."""
    beside = os.environ.get("UV")
    places = [str(Path(beside).parent)] if beside else []
    places += [str(Path.home() / ".local" / "bin"), str(Path.home() / ".cargo" / "bin"), "/opt/homebrew/bin"]
    found = shutil.which(name) or shutil.which(name, path=os.pathsep.join(places))
    if not found:
        raise UpdateError(f"{name} was not found.")
    return found


def _pip_install(*what: str) -> None:
    """Install into the environment this Python runs in, which uv creates without pip."""
    import importlib.util

    if importlib.util.find_spec("pip") is not None:
        _run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *what])
    else:
        _run([_find_uv(), "pip", "install", "--python", sys.executable, *what])


def _self_check(version: str) -> None:
    """Start the installed code in a new process: it must be ``version`` and remember a note."""
    output = _run([sys.executable, str(CODE_DIR / "ihmt_launcher.py"), "--self-check"])
    if f"IHMT {version} ok" not in output:
        raise UpdateError(f"the new version did not start as expected:\n{output[-800:]}")


def install_kind(code: Path = CODE_DIR, prefix: Path = Path(sys.prefix)) -> str:
    """How this copy was installed: ``git``, ``uvx``, ``uv-tool``, ``pipx`` or ``pip``."""
    if (code / ".git").exists():
        return "git"
    if (prefix / "uv-receipt.toml").exists():
        return "uv-tool"
    if (prefix / "pipx_metadata.json").exists():
        return "pipx"
    if re.match(r"(archive|environments|builds)-v\d+$", prefix.parent.name):
        return "uvx"
    return "pip"


def _install_git(version: str, old: str) -> None:
    def git(*arguments: str) -> str:
        return _run(["git", "-C", str(CODE_DIR), *arguments])

    if not ORIGIN.search(git("config", "--get", "remote.origin.url")):
        raise UpdateError(f"{CODE_DIR} does not come from the official repository, so it was left alone.")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise UpdateError(f"{CODE_DIR} has changes of its own, so it was left alone.")
    tag = f"refs/tags/v{version}"
    git("fetch", "--quiet", "origin", f"{tag}:{tag}")
    before = git("rev-parse", "HEAD")
    requirements = "requirements-mcp.txt"
    git("merge", "--quiet", "--ff-only", tag)
    changed = bool(git("diff", "--name-only", before, "HEAD", "--", requirements))
    try:
        if changed:
            _pip_install("-r", str(CODE_DIR / requirements))
        _self_check(version)
    except UpdateError:
        git("reset", "--quiet", "--keep", before)
        if changed:
            _pip_install("-r", str(CODE_DIR / requirements))
        raise


def _install_uvx(version: str, old: str) -> None:
    uvx = _find_uv("uvx")
    # Tried on its own first: plain `uvx ihmt-memory` keeps using the old one until it works.
    trial = _run([uvx, "--refresh-package", PACKAGE, "--from", f"{PACKAGE}=={version}", PACKAGE, "--self-check"])
    if f"IHMT {version} ok" not in trial:
        raise UpdateError(f"the new version did not start as expected:\n{trial[-800:]}")
    _run([uvx, f"{PACKAGE}@latest", "--self-check"])
    after = _run([uvx, PACKAGE, "--self-check"])
    if f"IHMT {version} ok" not in after:
        raise UpdateError(f"uvx still starts another version:\n{after[-400:]}")


def _install_package(version: str, old: str, install: Callable[[str], None]) -> None:
    try:
        install(version)
        _self_check(version)
    except UpdateError as failure:
        try:
            install(old)
        except UpdateError as again:
            raise UpdateError(f"{failure}\nPutting {old} back failed too: {again}") from failure
        raise


def install(version: str, old: str = VERSION) -> None:
    """Install ``version`` the way this copy was installed. On failure the old one stays."""
    if not _VERSION.fullmatch(version):
        raise UpdateError(f"{version!r} is not a version number.")
    kind = install_kind()
    if kind == "git":
        _install_git(version, old)
    elif kind == "uvx":
        _install_uvx(version, old)
    elif kind == "uv-tool":
        _install_package(version, old, lambda v: _call([_find_uv(), "tool", "install", "--force", f"{PACKAGE}=={v}"]))
    elif kind == "pipx":
        _install_package(version, old, lambda v: _call(["pipx", "install", "--force", f"{PACKAGE}=={v}"]))
    else:
        _install_package(version, old, lambda v: _pip_install(f"{PACKAGE}=={v}"))


# ----------------------------------------------------------------------- CLI
def self_check() -> int:
    """Save and find a note in a throwaway memory, through the real server module."""
    with tempfile.TemporaryDirectory() as folder:
        os.environ.update(IHMT_HOME=folder, IHMT_UPDATE_CHECK="0", IHMT_CAPTURE="0")
        sys.path.insert(0, str(CODE_DIR))
        import mcp_server

        mcp_server.save_memory("2026-01-02: the zebra lighthouse opens on Mondays.")
        if "zebra lighthouse" not in mcp_server.search_memory("zebra lighthouse"):
            print(f"IHMT {VERSION} did not find the note it saved")
            return 1
    print(f"IHMT {VERSION} ok")
    return 0


def cli(argv: Sequence[str], default_home: Path) -> int:
    """``ihmt-memory update``: look now; with ``--yes``, install too."""
    parser = argparse.ArgumentParser(prog=f"{PACKAGE} update", description="Look for a new version of IHMT.")
    parser.add_argument("--home", type=Path, default=Path(os.environ.get("IHMT_HOME") or default_home))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--yes", action="store_true", help="install the new version, if there is one")
    group.add_argument("--skip", metavar="VERSION", help="do not mention this version again")
    group.add_argument("--off", action="store_true", help="never look for new versions nor mention them")
    group.add_argument("--on", action="store_true", help="look and mention them again")
    args = parser.parse_args(list(argv))

    home = args.home.expanduser()
    home.mkdir(parents=True, exist_ok=True)
    updates = Updates(home)
    try:
        if args.skip:
            updates.skip(args.skip)
            print(f"Version {args.skip} will not be mentioned again. Later ones will.")
            return 0
        if args.off or args.on:
            updates.set_enabled(args.on)
            print("IHMT will tell you about new versions." if args.on else "No more notices about new versions.")
            return 0
        try:
            latest = updates.check()
        except (OSError, ValueError) as exc:
            raise UpdateError(f"could not look for a new version ({exc}). Is there an internet connection?") from exc
        if latest is None:
            print(f"IHMT {VERSION} is the latest version.")
            return 0
        if not args.yes:
            print(f"IHMT {latest['version']} is available (installed: {VERSION}). {latest['summary']}".rstrip())
            print(f"To install it, once the user says yes: {update_command(home)} --yes")
            return 0
        install(latest["version"])
        print(
            f"IHMT {latest['version']} is installed and works. Open a new session to use it. "
            "The memory and the usage rules in the agent's instruction file were not changed."
        )
        return 0
    except UpdateError as exc:
        print(f"Not updated: {exc}\nIHMT {VERSION} is still installed.", file=sys.stderr)
        return 1


__all__ = ["Updates", "UpdateError", "cli", "install", "install_kind", "self_check", "update_command"]
