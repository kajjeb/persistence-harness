"""Let one run play a game on another computer, or take that away again (game-link.cmd).

    python game_link.py

It asks which run, the game's address and the model's key, tries them, and writes
game-link.json in the program's data folder. Nothing in this folder or on GitHub holds them.
The run sees the game the next time it starts. See harness/game.py.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from http.client import HTTPException
from pathlib import Path
from urllib import error

# The program's own Python does not look beside the script for imports.
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "from-source")]
import harness_window as hw  # noqa: E402
from harness import game  # noqa: E402

FOLDERS = {"prepared": ("prepared", "run-"), "branch": ("branches", "branch-")}


def runs(data: Path) -> list[tuple[str, Path, bool]]:
    """(name, folder, is it the chosen one) of every run that is not in the trash."""
    registry = data / "storage" / "registry" / "run-selection.db"
    if not registry.is_file():
        return []
    db = sqlite3.connect(registry.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        chosen = db.execute("SELECT run_id FROM choices ORDER BY version DESC LIMIT 1").fetchone()
        rows = db.execute("SELECT run_key, name, kind FROM runs WHERE trashed=0 ORDER BY rowid").fetchall()
    finally:
        db.close()
    found = []
    for key, name, kind in rows:
        if kind == "initial":
            folder = data / "first-run"
        else:
            parent, prefix = FOLDERS[kind]
            folder = data / "storage" / parent / (prefix + key)
        found.append((name, folder, bool(chosen) and chosen[0] == key))
    return found


def tried(link: game.Link) -> str:
    """Why this link must not be saved, or nothing."""
    try:
        view = game.ask(link, seconds=30)
    except game.NotOwnGame:
        return ("That key opens your own games (or the game server is not updated yet).\n"
                "Use the key in model_key.txt, not web_key.txt. Nothing was saved.")
    except error.HTTPError as e:
        return f"The game did not take that key ({e.code}). Nothing was saved."
    except (OSError, ValueError, HTTPException) as e:
        return f"The game could not be reached ({getattr(e, 'reason', type(e).__name__)}). Nothing was saved."
    print("\nThe game answered:")
    print("\n".join(line for line in view.split("\n") if line.startswith(("place ", "hp ", "lv "))))
    return ""


def main(ask=input) -> int:
    data = hw.data_folder()
    file = data / game.LINK_FILE
    if file.exists():
        answer = ask("A run is linked to a game. Press Enter to change it, or type off to remove it: ")
        if answer.strip().lower() == "off":
            file.unlink()
            print("Removed. No run has the game from its next start.")
            return 0
    found = runs(data)
    if not found:
        print("No run was found. Make one on the program's page first.")
        return 1
    print("Which run may play?")
    for number, (name, _, chosen) in enumerate(found, 1):
        print(f"  {number}. {name}{'   (chosen now)' if chosen else ''}")
    typed = ask("Number (Enter = the chosen one): ").strip()
    try:
        if not typed:
            name, folder, _ = next(run for run in found if run[2])
        elif int(typed) >= 1:
            name, folder, _ = found[int(typed) - 1]
        else:
            raise ValueError
    except (ValueError, IndexError, StopIteration):
        print("That is not one of the numbers. Nothing was saved.")
        return 1
    try:
        link = game.make_link(ask("Game address (like http://computer-name:8000): "),
                              ask("The model's key (from model_key.txt): "))
    except ValueError as e:
        print(f"Nothing was saved: {e}.")
        return 1
    problem = tried(link)
    if problem:
        print(problem)
        return 1
    part = file.with_name(file.name + ".part")
    part.write_text(json.dumps({"run": str(folder), "url": link.url, "key": link.key}), "utf-8")
    os.replace(part, file)
    print(f"\nSaved. The run \"{name}\" has the game from its next start.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
