"""The second-brain command: create, update, check and save a wiki."""

import argparse
import difflib
import fcntl
import importlib.metadata
import importlib.resources
import pathlib
import re
import subprocess
import sys
import tempfile
import time

from .check import NOTES, find_problems, git

VERSION = importlib.metadata.version("second-brain")
TEMPLATE = importlib.resources.files(__package__) / "template"
PRISTINE = ".second-brain/instructions.md"
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Stop(Exception):
    """A reason to stop, in words for the person or agent who ran the command."""


def instructions():
    return (TEMPLATE / "AGENTS.md").read_text(encoding="utf-8").replace("{version}", VERSION)


def find_wiki(start):
    for folder in (start, *start.parents):
        if (folder / PRISTINE).is_file():
            return folder
    raise Stop(f"{start} is not inside a wiki. Create one with: second-brain init FOLDER")


def need_identity(root):
    """Without a configured name and email, git guesses them from the computer's name."""
    if not git(root, "-c", "user.useConfigOnly=true", "var", "GIT_AUTHOR_IDENT", ok=(0, 128)):
        raise Stop(
            "Git has no name and email for this folder. The owner sets them and tries again:\n"
            f"  git -C '{root}' config user.name NAME\n"
            f"  git -C '{root}' config user.email EMAIL"
        )


def init(folder):
    if folder.exists() and (
        not folder.is_dir() or any(path.name != ".git" for path in folder.iterdir())
    ):
        raise Stop(f"{folder} is not empty. Choose a new folder.")
    folder.mkdir(parents=True, exist_ok=True)
    git(folder, "init", "-q", "-b", "main")
    if git(folder, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1)):
        raise Stop(f"{folder} is a repository with history. Choose a new folder.")
    need_identity(folder)
    files = {
        "AGENTS.md": instructions(),
        PRISTINE: instructions(),
        "CLAUDE.md": "@AGENTS.md\n",
        ".gitignore": (TEMPLATE / "gitignore").read_text(encoding="utf-8"),
        ".obsidian/app.json": (TEMPLATE / "obsidian.json").read_text(encoding="utf-8"),
        **{f"{name}/.gitkeep": "" for name in NOTES},
    }
    for path, text in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", f"Create the wiki with second-brain {VERSION}")
    print(f"Created a blank wiki in {folder}. Open that folder in Obsidian.")
    print("Share it between agents through an empty private Git repository:")
    if not git(folder, "remote"):
        print(f"  git -C '{folder}' remote add origin URL")
    print(f"  second-brain -C '{folder}' save")
    return 0


def version_of(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, match.groups())) if match else (0, 0, 0)


def update(root):
    old, new = (root / PRISTINE).read_text(encoding="utf-8"), instructions()
    if version_of(old) > version_of(new):
        raise Stop("This wiki uses a newer second-brain. Run: uv tool upgrade second-brain")
    if old == new:
        print(f"The instructions are already at version {VERSION}.")
        return 0
    print("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "old", "new")))
    with tempfile.TemporaryDirectory() as folder:
        latest = pathlib.Path(folder, "new.md")
        latest.write_text(new, encoding="utf-8")
        labels = ("-L", "yours", "-L", "old", "-L", "new")
        merge = ["git", "merge-file", "-p", *labels, "AGENTS.md", PRISTINE, str(latest)]
        merged = subprocess.run(merge, cwd=root, capture_output=True, text=True)
    if merged.returncode not in range(128):
        raise Stop(merged.stderr.strip())
    (root / "AGENTS.md").write_text(merged.stdout, encoding="utf-8")
    (root / PRISTINE).write_text(new, encoding="utf-8")
    if merged.returncode:
        raise Stop(
            "Your edits clash with the new rules. Choose between them in AGENTS.md, then save."
        )
    print(f"Updated AGENTS.md to version {VERSION} and kept your edits. Review it, then save.")
    return 0


def check(root, allow_removals):
    problems = find_problems(root, allow_removals)
    for problem in problems:
        print(problem)
    if problems:
        print(f"{len(problems)} to fix.")
    return not problems


def save(root, message, final, allow_removals):
    private = pathlib.Path(git(root, "rev-parse", "--absolute-git-dir").strip())
    with open(private / "second-brain.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if any((private / name).exists() for name in UNFINISHED):
            raise Stop("A git merge or rebase is unfinished here. Finish or abort it, then save.")
        branch = git(root, "branch", "--show-current").strip()
        if not branch:
            raise Stop("This clone is not on a branch. Run: git switch main")
        need_identity(root)
        if not check(root, allow_removals):
            return 1
        marker, held = private / "second-brain-saved", private / "second-brain-held"
        if git(root, "status", "--porcelain"):
            wait = marker.stat().st_mtime + 60 - time.time() if marker.exists() else 0
            if wait > 0 and not final:
                with open(held, "a", encoding="utf-8") as messages:
                    messages.write(f"- {message}\n")
                print(
                    "Checked. The last save was under a minute ago, so the next save includes this."
                )
                print("End your work with: second-brain save --final")
                return 0
            if wait > 0:
                time.sleep(wait)
                if not check(root, allow_removals):
                    return 1
            git(root, "add", "-A")
            if held.exists():
                message += "\n\nAlso in this save:\n" + held.read_text(encoding="utf-8")
            git(root, "commit", "-q", "-m", message)
            held.unlink(missing_ok=True)
        if "origin" not in git(root, "remote").split():
            marker.touch()
            print("Saved on this computer only: the wiki has no remote named origin.")
            return 0
        return publish(root, branch, marker, allow_removals)


def publish(root, branch, marker, allow_removals):
    shared = f"refs/remotes/origin/{branch}"
    for attempt in range(5):
        try:
            git(root, "fetch", "-q", "origin")
            if git(root, "for-each-ref", shared):
                before = git(root, "rev-parse", "HEAD")
                rebase(root, branch, shared)
                if git(root, "rev-parse", "HEAD") != before and not check(root, allow_removals):
                    print("Another save changed the wiki. Your work is committed but not pushed.")
                    print("Fix these, then save again.")
                    return 1
                if git(root, "rev-list", "--count", f"{shared}..HEAD").strip() == "0":
                    print("Nothing to save. This clone is up to date.")
                    return 0
            git(root, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
        except subprocess.CalledProcessError as error:
            if error.cmd[1] == "push" and attempt < 4:
                continue  # Someone else pushed first: fetch their work and try again.
            raise Stop(
                f"Committed here but not pushed. Save again later.\n{error.stderr}"
            ) from error
        marker.touch()
        print("Saved.")
        return 0


def rebase(root, branch, shared):
    try:
        git(root, "rebase", "-q", shared)
    except subprocess.CalledProcessError:
        clashes = git(root, "diff", "--name-only", "--diff-filter=U").split("\n")
        if not any(clashes):
            raise
        git(root, "rebase", "--abort")
        rescue = "conflict-" + git(root, "rev-parse", "--short", "HEAD").strip()
        git(root, "branch", rescue)
        # --keep refuses to touch a file that someone edited since the commit.
        git(root, "reset", "-q", "--keep", shared)
        git(root, "push", "-q", "origin", rescue, ok=range(256))
        pushed = git(root, "for-each-ref", f"refs/remotes/origin/{rescue}")
        where = "here and in the shared repository" if pushed else "on this computer only"
        raise Stop(
            f"Not saved to {branch}. This work is on branch {rescue} ({where}).\n"
            "It clashes with newer versions of:\n  " + "\n  ".join(filter(None, clashes)) + "\n"
            "Tell the owner. The clone now has the newest shared version."
        ) from None


def main(argv=None):
    parser = argparse.ArgumentParser(prog="second-brain", description=__doc__)
    parser.add_argument("--version", action="version", version=f"second-brain {VERSION}")
    parser.add_argument("-C", dest="folder", default=".", help="work in this wiki folder")
    commands = parser.add_subparsers(dest="command", required=True)
    creating = commands.add_parser("init", help="create a blank wiki in a new folder")
    creating.add_argument("new", metavar="FOLDER")
    commands.add_parser("update", help="bring AGENTS.md to this version and keep your edits")
    checking = commands.add_parser("check", help="list problems that a program can prove")
    checking.add_argument(
        "--plugin", metavar="VERSION", help="also check that the plugin is recent"
    )
    saving = commands.add_parser("save", help="check, commit, pull and push, at most once a minute")
    saving.add_argument("-m", dest="message", default="Update notes", help="commit message")
    saving.add_argument("--final", action="store_true", help="wait out the minute, then save")
    for command in (checking, saving):
        command.add_argument(
            "--allow-removals",
            action="store_true",
            help="accept removed sources and inbox notes; only when the owner asked for it",
        )
    options = parser.parse_args(argv)
    try:
        if options.command == "init":
            return init(pathlib.Path(options.new).expanduser().absolute())
        root = find_wiki(pathlib.Path(options.folder).expanduser().resolve())
        if options.command == "update":
            return update(root)
        if options.command == "check":
            needed = (root / PRISTINE).read_text(encoding="utf-8")
            if options.plugin and version_of(options.plugin) < version_of(needed):
                raise Stop(
                    f"The second-brain plugin {options.plugin} is too old for this wiki. Stop here "
                    "and show the owner the update command for this client from AGENTS.md."
                )
            return 0 if check(root, options.allow_removals) else 1
        return save(root, options.message, options.final, options.allow_removals)
    except Stop as reason:
        print(reason, file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"{' '.join(error.cmd[:3])} failed: {error.stderr.strip()}", file=sys.stderr)
    return 1
