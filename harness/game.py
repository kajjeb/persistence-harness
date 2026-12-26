"""A game on another computer that one run may play (set up with from-source\\game-link.cmd).

game-link.json, in the program's data folder on this PC, names one run, one address and one
key. That run gets one tool, `game`: look, or pick one of the choices the game listed. The
model is never shown the address or the key, and can send nothing but a listed choice. This
program makes the request, not the model's computer, whose walls are unchanged.

The other side is scripts/rpg_web.py of kajjeb/Local-LLM. Its model key opens one game of the
model's own, chosen by the server, and it answers with the header HEADER. Without that header
(the owner's own key, say) nothing is shown and nothing is done.
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass, field
from http.client import HTTPException
from pathlib import Path
from typing import Callable, Optional
from urllib import error, request
from urllib.parse import urlsplit

from .control import host_log
from .naming import tool
from .tools import ToolBox, ToolResult
from .world.clean import quote_web, strip_control_markers

TOOL = "game"
LINK_FILE = "game-link.json"
OWN, HEADER = "model-player", "X-RPG-Game"
SECONDS = 180          # a turn is the other computer's model writing: it can take a while
LARGEST = 20_000       # bytes of an answer
_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")


@dataclass(frozen=True)
class Link:
    url: str                             # http://name:port
    key: str = field(repr=False)


class NotOwnGame(Exception):
    """The answer did not say it is the model's own game."""


def link_path() -> Optional[Path]:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    product = Path(__file__).resolve().parents[1] / "app" / "product.json"
    return Path(base) / json.loads(product.read_text("utf-8"))["name"] / LINK_FILE


def make_link(url: str, key: str) -> Link:
    """A link from what the owner typed, or ValueError saying what is wrong."""
    url = url.strip().rstrip("/")
    if "://" not in url:
        url = "http://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username \
            or parts.path or parts.query or parts.fragment:
        raise ValueError("the address must look like http://computer-name:8000")
    parts.port                           # raises ValueError for a port that is no number
    key = key.strip()
    if not _KEY.fullmatch(key):
        raise ValueError("that does not look like a key (letters, digits, - and _, 16 or more)")
    return Link(url, key)


def _same_folder(a: object, b: Path) -> bool:
    return isinstance(a, str) and \
        os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def read_link(run_folder: Path, path: Optional[Path] = None) -> Optional[Link]:
    """The game this run may play, or None. An unreadable file is no link."""
    try:
        path = path or link_path()
        if path is None:
            return None
        values = json.loads(path.read_text("utf-8"))
        if not _same_folder(values["run"], run_folder):
            return None
        return make_link(values["url"], values["key"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                      # the key goes to the address the owner typed, no other


def ask(link: Link, choice: Optional[str] = None, seconds: float = SECONDS) -> str:
    """One request to the model's own game: look (no choice) or play a choice."""
    data = None if choice is None else json.dumps({"do": choice}).encode()
    asked = request.Request(f"{link.url}/api/pet", data, {"Cookie": f"rpg_key={link.key}",
                                                          "Content-Type": "application/json"})
    opener = request.build_opener(request.ProxyHandler({}), _NoRedirect)
    with opener.open(asked, timeout=seconds) as answer:
        if answer.headers.get(HEADER) != OWN:
            raise NotOwnGame()
        return answer.read(LARGEST).decode("ascii", "replace")


def choices_in(view: str) -> list[str]:
    head = view.partition("\nstory\n")[0]
    return [line[2:].partition("|")[0] for line in head.split("\n") if line.startswith("c ")]


def play(link: Link, choice: Optional[str]) -> str:
    """Look first, always: that proves the key opens the model's own game before anything is
    done, and that the choice is one the game lists now."""
    view = ask(link, seconds=30)
    if choice is None:
        return view
    if choice not in choices_in(view):
        return "note That is not one of the choices now. Pick one from this list.\n" + view
    return ask(link, choice)


def _waited(call: Callable[[], str], stop: Callable[[], bool]) -> Optional[str]:
    """call(), given up on (None) as soon as the run is stopping."""
    done, out = threading.Event(), []

    def work():
        try:
            out.append((True, call()))
        except BaseException as e:
            out.append((False, e))
        finally:
            done.set()

    threading.Thread(target=work, name="game", daemon=True).start()
    while not done.wait(0.25):
        if stop():
            return None
    ok, value = out[0]
    if not ok:
        raise value
    return value


def register(toolbox: ToolBox, link: Link, stop: Callable[[], bool] = lambda: False) -> None:
    s = toolbox.s

    def handle(inputs: dict, ctx) -> ToolResult:
        choice = str(inputs.get("choice") or "").partition("|")[0].strip() or None
        try:
            view = _waited(lambda: play(link, choice), stop)
        except NotOwnGame:
            return ToolResult("That was not your own game, so nothing was done.", is_error=True)
        except (OSError, ValueError, HTTPException) as e:
            host_log(s.host_log_path, f"game: {type(e).__name__}: {e}", s.log_max_bytes)
            if isinstance(e, error.HTTPError) and e.code == 403:
                return ToolResult("The game did not let you in.", is_error=True)
            return ToolResult("The game could not be reached, or did not answer in time. "
                              "Look again before you choose.", is_error=True)
        if view is None:
            return ToolResult("The run is stopping. Look at the game again later.", is_error=True)
        return ToolResult("The game, as the other computer sends it:\n"
                          + quote_web(strip_control_markers(view)[0]))

    toolbox.register({
        "name": tool(TOOL, s.new_names),
        "description": (
            "A text adventure game that runs on another computer. You have your own saved game "
            "there; nothing you do changes anyone else's. Without a choice it shows where you are, "
            "the choices and the story. With a choice (the id before the | in a line that starts "
            "with c) it does that and shows what happened. Playing is up to you."),
        "input_schema": {"type": "object", "properties": {
            "choice": {"type": "string"}}, "required": []},
    }, handle)
