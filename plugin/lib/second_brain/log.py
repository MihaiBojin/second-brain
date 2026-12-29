"""The wiki's log.md: one entry for each save and each question, newest last."""

import datetime
import re

from .check import NOTES, check_secrets, git

LOG = "log.md"
HEADER = "# Log\n\n`second-brain` writes this file. The newest entry is last.\n"
QUERIES = "second-brain-queries"


def heading(kind, title):
    # Every clone writes UTC, so that sorting the entries puts them in order.
    now = datetime.datetime.now(datetime.UTC)
    return f"## [{now:%Y-%m-%d %H:%M:%S} UTC] {kind} | {title}\n"


def remember_query(private, words):
    """Keep a question until the next save, so that reading never changes the wiki."""
    words = " ".join(" ".join(words).split())
    if any(check_secrets(words, ())):
        return
    try:
        with open(private / QUERIES, "a", encoding="utf-8") as queries:
            queries.write(heading("query", words))
    except OSError:
        pass  # Codex keeps .git read-only. The answer matters more than the log.


def entries(text):
    return [part.strip() for part in re.split(r"^(?=## \[)", text, flags=re.M)[1:]]


def write_entries(root, private, message, held):
    """Add the questions and this save to the log. Expects every change to be staged."""
    author = git(root, "var", "GIT_AUTHOR_IDENT").split(" <")[0]
    lines, added = [f"By {author}."], []
    for kind, letter in (("Added", "A"), ("Changed", "M"), ("Removed", "D")):
        listed = git(
            root, "diff", "--cached", "--no-renames", "--name-only", "-z",
            f"--diff-filter={letter}", "--", *NOTES,
        )  # fmt: skip
        notes = [path.removesuffix(".md") for path in listed.split("\0") if path.endswith(".md")]
        if letter == "D":
            notes = [note for note in notes if not note.startswith("Inbox/")]
        if notes:
            lines.append(f"{kind}: {', '.join(notes)}.")
        added += notes if letter == "A" else []
    if earlier := re.findall(r"^- (.+)", held, re.M):
        lines.append(f"Also: {'; '.join(earlier)}.")
    kind = "ingest" if any(note.startswith("Sources/") for note in added) else "save"
    queries = private / QUERIES
    new = entries(queries.read_text(encoding="utf-8")) if queries.exists() else []
    new.append(heading(kind, message.splitlines()[0]) + "\n" + "\n".join(lines))
    log = root / LOG
    text = log.read_text(encoding="utf-8") if log.exists() else HEADER
    log.write_text(text.rstrip() + "\n\n" + "\n\n".join(new) + "\n", encoding="utf-8")


def merge_log(shared, base, own):
    """The shared log with this clone's new entries, in order of time."""
    known = {*entries(base), *entries(shared)}
    kept = entries(shared) + [entry for entry in entries(own) if entry not in known]
    kept.sort(key=lambda entry: entry.partition("]")[0])
    return HEADER + "\n" + "\n\n".join(kept) + "\n"
