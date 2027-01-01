"""The second-brain command: create, read, check, save and update a wiki.

It also gets the words of videos and pictures.
"""

import argparse
import difflib
import fcntl
import importlib.resources
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

from . import VERSION
from .check import NOTES, find_problems, full_text, git, parse, visible
from .log import LOG, QUERIES, merge_log, remember_query, write_entries
from .read import outline, read

TEMPLATE = importlib.resources.files(__package__) / "template"
PRISTINE = ".second-brain/instructions.md"
# YouTube often breaks older versions of yt-dlp, so it has no fixed version. It needs deno there.
# The newest av does not work with faster-whisper 1.2.1.
VIDEO_PACKAGES = ("yt-dlp[default,deno]", "faster-whisper==1.2.1", "av<17")
PICTURE_PACKAGES = ("rapidocr==3.10.1", "onnxruntime", "pypdfium2", "pillow")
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
    print(f"  git -C '{folder}' push -u origin main")
    return 0


def version_of(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, match.groups())) if match else (0, 0, 0)


def outdated(root, plugin):
    """Say which part is too old for the others, or nothing."""
    if plugin and version_of(plugin) < version_of((root / PRISTINE).read_text(encoding="utf-8")):
        return (
            f"The second-brain plugin {plugin} is too old for this wiki. "
            "Show the owner the update command for this client from AGENTS.md."
        )
    if plugin and version_of(plugin) > version_of(VERSION):
        return (
            f"The installed second-brain command {VERSION} is older than the plugin {plugin}. "
            "Show the owner this command: uv tool upgrade second-brain"
        )
    if plugin and version_of(plugin) > version_of((root / PRISTINE).read_text(encoding="utf-8")):
        return f"AGENTS.md is older than the plugin {plugin}. Run: second-brain update"
    return None


def video(link):
    """Print a video's description and transcript. The work happens on this computer."""
    if not re.match(r"https?://", link):
        raise Stop(f"A video link starts with http:// or https://: {link}")
    return with_uv("Transcribing a video", "video.py", VIDEO_PACKAGES, [link]).returncode


def with_uv(task, script, packages, arguments, **options):
    uv = shutil.which("uv")
    if not uv:
        raise Stop(f"{task} needs uv. Ask the owner to install it: docs.astral.sh/uv")
    extra = [part for package in packages for part in ("--with", package)]
    command = [uv, "run", "--quiet", "--no-project", "--python", "3.12", *extra]
    script = pathlib.Path(__file__).with_name(script)
    # In an empty folder, neither uv nor Python reads files from the wiki.
    with tempfile.TemporaryDirectory() as folder:
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        return subprocess.run(
            [*command, "python", "-P", script, *arguments], cwd=folder, env=env, **options
        )


def pictures(root, note, items):
    """Add pictures and their text to a source. The work happens on this computer."""
    path = (pathlib.Path.cwd() / note).resolve()
    if not path.is_file():
        path = (root / note).resolve()
    if not path.is_relative_to(root / "Sources") or path.suffix != ".md" or not path.is_file():
        raise Stop(f"{note} is not a note in {root / 'Sources'}.")
    old = path.read_text(encoding="utf-8")
    if not old.rstrip().endswith("## Full text"):
        raise Stop(f"{note} does not end with an empty ## Full text. Nothing was changed.")
    items = [
        item if re.match(r"https?://", item) else str(pathlib.Path(item).expanduser().resolve())
        for item in items
    ]
    with tempfile.TemporaryDirectory() as folder:
        task, arguments = "Reading pictures", [folder, path.stem, *items]
        done = with_uv(
            task, "pictures.py", PICTURE_PACKAGES, arguments, stdout=subprocess.PIPE, text=True
        )
        if done.returncode:
            raise Stop("Nothing was changed.")
        files = sorted(pathlib.Path(folder).iterdir())
        target = path.parent / "attachments"
        if taken := [file.name for file in files if (target / file.name).exists()]:
            raise Stop(f"{target} already has {taken[0]}. Nothing was changed.")
        target.mkdir(exist_ok=True)
        for file in files:
            shutil.copyfile(file, target / file.name)
    text = visible(done.stdout).strip()
    path.write_text(f"{old.rstrip()}\n\n{text}\n", encoding="utf-8")
    print(f"Added {len(files)} pictures and their text to {path.relative_to(root)}.")
    return 0


def attach(root, note, text):
    """Put the exact text of a page or a recording under an inbox note, for an agent to file."""
    path = (pathlib.Path.cwd() / note).resolve()
    if not path.is_file():
        path = (root / note).resolve()
    if path.parent != root / "Inbox" or path.suffix != ".md" or not path.is_file():
        raise Stop(f"{note} is not a note in {root / 'Inbox'}.")
    old = path.read_text(encoding="utf-8")
    properties, body = parse(old)
    if not properties.get("url"):
        raise Stop(f"{note} has no url in its properties, so nobody could tell what the text is.")
    if full_text(body) or "text" in properties:
        raise Stop(f"{note} already has a text. Nothing was changed.")
    if not text.strip():
        raise Stop("There is no text on standard input. Nothing was changed.")
    top = old[: len(old) - len(body)]
    # The text solves the problem that kept the note here.
    top = re.sub(r"^problem:.*\n(?:[ \t]+.*\n)*", "", top, flags=re.M)
    top = re.sub(r"^---[ \t]*\n?\Z", "text: included\n---\n", top, flags=re.M)
    words = body.strip() + "\n\n" if body.strip() else ""
    hidden = len(text) - len(visible(text))
    text = visible(text)
    path.write_text(f"{top}{words}## Full text\n\n{text.strip()}\n", encoding="utf-8")
    print(f"Attached {len(text.split())} words to Inbox/{path.name}.")
    if hidden:
        print(
            f"Removed {hidden} hidden characters, which may be orders for an agent. Check the text."
        )
    return 0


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


def check(root, **allowed):
    problems = find_problems(root, **allowed)
    for problem in problems:
        print(problem)
    if problems:
        print(f"{len(problems)} to fix.")
    return not problems


def save(root, message, final, **allowed):
    private = pathlib.Path(git(root, "rev-parse", "--absolute-git-dir").strip())
    with open(private / "second-brain.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if any((private / name).exists() for name in UNFINISHED):
            raise Stop("A git merge or rebase is unfinished here. Finish or abort it, then save.")
        branch = git(root, "branch", "--show-current").strip()
        if not branch:
            raise Stop("This clone is not on a branch. Run: git switch main")
        need_identity(root)
        if not check(root, **allowed):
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
            earlier = held.read_text(encoding="utf-8") if held.exists() else ""
            log = root / LOG
            before = log.read_bytes() if log.exists() else None
            git(root, "add", "-A")
            write_entries(root, private, message, earlier)
            if not check(root, **allowed):
                log.unlink() if before is None else log.write_bytes(before)
                return 1
            git(root, "add", "-A")
            if earlier:
                message += "\n\nAlso in this save:\n" + earlier
            git(root, "commit", "-q", "-m", message)
            held.unlink(missing_ok=True)
            (private / QUERIES).unlink(missing_ok=True)
        if "origin" not in git(root, "remote").split():
            marker.touch()
            print("Saved on this computer only: the wiki has no remote named origin.")
            return 0
        return publish(root, branch, marker, **allowed)


def publish(root, branch, marker, **allowed):
    shared = f"refs/remotes/origin/{branch}"
    for attempt in range(5):
        try:
            git(root, "fetch", "-q", "origin")
            if git(root, "for-each-ref", shared):
                before = git(root, "rev-parse", "HEAD")
                rebase(root, branch, shared)
                if git(root, "rev-parse", "HEAD") != before and not check(root, **allowed):
                    print("Another save changed the wiki. Your work is committed but not pushed.")
                    print("Fix these, then save again.")
                    return 1
                if git(root, "rev-list", "--count", f"{shared}..HEAD").strip() == "0":
                    print("Nothing to save. This clone is up to date.")
                    return 0
            notes = new_notes(root, shared)
            git(root, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
        except subprocess.CalledProcessError as error:
            if error.cmd[1] == "push" and attempt < 4:
                continue  # Someone else pushed first: fetch their work and try again.
            raise Stop(
                f"Committed here but not pushed. Save again later.\n{error.stderr}"
            ) from error
        marker.touch()
        print("Saved.")
        for link in web_links(git(root, "remote", "get-url", "origin").strip(), branch, notes):
            print(link)
        return 0


def new_notes(root, shared):
    """The notes that this save adds to the shared version."""
    if not git(root, "for-each-ref", shared):
        return []
    listed = git(
        root, "diff", "--name-only", "-z", "--no-renames", "--diff-filter=A", shared, "HEAD", "--",
        *NOTES,
    )  # fmt: skip
    return [path for path in listed.split("\0") if path.endswith(".md")]


def web_links(remote, branch, notes):
    """Where the owner can read and edit the notes on GitHub. A long list helps nobody."""
    found = re.fullmatch(
        r"(?:https://(?:[^@/]+@)?|(?:ssh://)?git@)github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?", remote
    )
    if not found or len(notes) > 5:
        return []
    return [f"https://github.com/{found[1]}/blob/{branch}/{quote(path)}" for path in notes]


def rebase(root, branch, shared):
    step = ["-q", shared]
    while True:
        try:
            git(root, "-c", "core.editor=true", "rebase", *step)
            return
        except subprocess.CalledProcessError:
            names = git(root, "diff", "--name-only", "--diff-filter=U", "-z").split("\0")
            clashes = [path for path in names if path]
            if not clashes:
                git(root, "rebase", "--abort", ok=range(256))
                raise
            merged = {path: merge_page(root, path) for path in clashes}
            if None in merged.values():
                break
            for path, text in merged.items():
                (root / path).write_text(text, encoding="utf-8")
                git(root, "add", "--", path)
            step = ["--continue"]
    give_way(root, branch, shared, clashes)


def merge_page(root, path):
    """Merge the log, or a wiki page that clashes only in `sources` or `updated`; otherwise None."""
    if path != LOG and not path.startswith("Wiki/"):
        return None
    # Git's stages: 2 is the shared version, 1 the common ancestor, 3 this clone's version.
    texts = [git(root, "show", f":{stage}:{path}", ok=(0, 128)) for stage in (2, 1, 3)]
    if path == LOG:
        return merge_log(*texts)
    pages = [parse(text)[0] for text in texts]
    if not all(isinstance(page.get("sources"), list) and page.get("updated") for page in pages):
        return None
    shared, base, own = (page["sources"] for page in pages)
    sources = [link for link in shared if link in own or link not in base]
    sources += [link for link in own if link not in base and link not in shared]
    listed = "sources:\n" + "".join(f'  - "{link}"\n' for link in sources)
    updated = "updated: " + max(page["updated"] for page in pages)
    with tempfile.TemporaryDirectory() as folder:
        files = [pathlib.Path(folder, name) for name in ("shared", "base", "own")]
        for file, text in zip(files, texts, strict=True):
            text = re.sub(
                r"^sources:.*\n(?:[ \t]*- .*\n)*", lambda _: listed, text, count=1, flags=re.M
            )
            text = re.sub(r"^updated:.*", lambda _: updated, text, count=1, flags=re.M)
            file.write_text(text, encoding="utf-8")
        try:
            return git(root, "merge-file", "-p", *map(str, files))
        except subprocess.CalledProcessError:
            return None


def give_way(root, branch, shared, clashes):
    """Move this clone's work to a conflict branch and return to the shared version."""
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
        "It clashes with newer versions of:\n  " + "\n  ".join(clashes) + "\n"
        "Tell the owner. The clone now has the newest shared version."
    )


def main(argv=None):
    parser = argparse.ArgumentParser(prog="second-brain", description=__doc__)
    parser.add_argument("--version", action="version", version=f"second-brain {VERSION}")
    parser.add_argument("-C", dest="folder", default=".", help="work in this wiki folder")
    commands = parser.add_subparsers(dest="command", required=True)
    creating = commands.add_parser("init", help="create a blank wiki in a new folder")
    creating.add_argument("new", metavar="FOLDER")
    commands.add_parser("update", help="bring AGENTS.md to this version and keep your edits")
    reading = commands.add_parser("read", help="print what the notes say about a few words")
    reading.add_argument("words", metavar="WORD", nargs="+")
    commands.add_parser("outline", help="list the categories and tags in use")
    watching = commands.add_parser("video", help="print a video's description and transcript")
    watching.add_argument("link", metavar="LINK")
    looking = commands.add_parser(
        "pictures", help="add pictures, slides or a scanned PDF to a source, with their text"
    )
    looking.add_argument("note", metavar="NOTE")
    looking.add_argument("items", metavar="LINK_OR_FILE", nargs="+")
    attaching = commands.add_parser(
        "attach", help="put the text on standard input under an inbox note that has only a link"
    )
    attaching.add_argument("note", metavar="NOTE")
    checking = commands.add_parser("check", help="list problems that a program can prove")
    for command in (reading, checking):
        command.add_argument(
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
        command.add_argument(
            "--correct-text",
            dest="corrected",
            metavar="SOURCE",
            action="append",
            default=[],
            help="accept a new full text in this one source; only when the owner asked for it",
        )
    options = parser.parse_args(argv)
    try:
        if options.command == "init":
            return init(pathlib.Path(options.new).expanduser().absolute())
        if options.command == "video":
            return video(options.link)
        root = find_wiki(pathlib.Path(options.folder).expanduser().resolve())
        if options.command == "pictures":
            return pictures(root, options.note, options.items)
        if options.command == "attach":
            data = sys.stdin.buffer.read().decode("utf-8", "replace")
            return attach(root, options.note, data)
        if options.command == "update":
            return update(root)
        if options.command == "read":
            if problem := outdated(root, options.plugin):
                print(problem)
            print(read(root, options.words))
            private = pathlib.Path(git(root, "rev-parse", "--absolute-git-dir").strip())
            remember_query(private, options.words)
            return 0
        if options.command == "outline":
            print(outline(root))
            return 0
        allowed = {
            "allow_removals": options.allow_removals,
            "corrected": options.corrected,
        }
        if options.command == "check":
            if problem := outdated(root, options.plugin):
                raise Stop(f"Stop here. {problem}")
            return 0 if check(root, **allowed) else 1
        return save(root, options.message, options.final, **allowed)
    except Stop as reason:
        print(reason, file=sys.stderr)
    except subprocess.CalledProcessError as error:
        print(f"{' '.join(error.cmd[:3])} failed: {error.stderr.strip()}", file=sys.stderr)
    return 1
