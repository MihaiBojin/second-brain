"""Find mistakes in a wiki that a program can prove. Each problem is one line of text."""

import datetime
import hashlib
import itertools
import os
import posixpath
import re
import subprocess
import unicodedata
import urllib.parse

NOTES = ("Inbox", "Sources", "Wiki")
EVIDENCE = {"comparison": 2, "thesis": 2, "facts": 1}
ROLES = {"owner", "person", "agent"}
CHAT_PROPERTIES = (
    "title",
    "app",
    "chat",
    "chat_id",
    "started",
    "ended",
    "first_message",
    "last_message",
    "participants",
)
# Each pattern runs only on text that contains one of its markers, which is much faster.
SECRETS = {
    "AWS access key": ("AKIA ASIA", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": (
        "ghp_ gho_ ghu_ ghs_ ghr_ github_pat_",
        r"\bgh[pousr]_[0-9A-Za-z]{36,}|\bgithub_pat_[0-9A-Za-z_]{36,}",
    ),
    "Anthropic key": ("sk-ant-", r"\bsk-ant-[0-9A-Za-z_-]{32,}"),
    "OpenAI key": ("sk-proj- sk-svcacct-", r"\bsk-(?:proj|svcacct)-[0-9A-Za-z_-]{32,}"),
    "Slack token": ("xox", r"\bxox[abeoprs]-[0-9A-Za-z-]{20,}"),
    "Google API key": ("AIza", r"\bAIza[0-9A-Za-z_-]{35}"),
    "Stripe key": ("k_live_", r"\b[rs]k_live_[0-9A-Za-z]{20,}"),
    "Telegram bot token": (":AA", r"\b[0-9]{8,10}:AA[0-9A-Za-z_-]{33}"),
    "private key": ("-----BEGIN", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----"),
}
# Characters that no reader sees but a language model reads, so a page can hide orders in them.
# Flags such as Scotland's, emoji and scripts such as Persian use short runs of them.
HIDDEN = re.compile(
    "(\U0001f3f4[\U000e0020-\U000e007e]{1,6}\U000e007f)|[\U000e0000-\U000e007f]+"
    "|[\u200b-\u200d\u2060-\u2064\ufeff\ufe00-\ufe0f\U000e0100-\U000e01ef]{8,}"
)
DATE = r"\d{4}(?:-\d\d(?:-\d\d)?)?"
FACT = re.compile(rf"[-*] ({DATE}) to ({DATE}|now): (.+)")
TAG = re.compile(r"[^\W_]+(?:-[^\W_]+)*")
SUMMARY = ("Key points", "What to learn from it", "Limits")
MESSAGE = re.compile(r"### (\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d)?Z) \| ([^|]+) \| ([^|]+) \| ([^|]+)")


def git(root, *args, ok=(0,)):
    """Run git and return its output. An exit code outside `ok` raises CalledProcessError."""
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        # Fail instead of waiting for a password that no agent can type.
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        stdin=subprocess.DEVNULL,
    )
    if result.returncode not in ok:
        raise subprocess.CalledProcessError(
            result.returncode, ["git", *args], result.stdout, result.stderr
        )
    return result.stdout


def parse(text):
    """Split a note into its properties and its body.

    Reads the YAML that Obsidian writes for properties: text and lists of text.
    """
    match = re.match(r"---\n(.*?)^---[ \t]*(?:\n|\Z)", text, re.S | re.M)
    if not match:
        return {}, text
    properties, key = {}, None
    for line in match[1].splitlines():
        if item := re.match(r"\s*- +(.*)", line):
            if key and not isinstance(properties[key], list):
                properties[key] = []
            if key:
                properties[key].append(scalar(item[1]))
        elif pair := re.match(r"([\w-]+):(?:\s+(.*))?$", line):
            key, value = pair[1], (pair[2] or "").strip()
            if value.startswith("[") and not value.startswith("[["):
                found = re.findall(r'"([^"]*)"|\'([^\']*)\'|([^\s,\[\]][^,\]]*)', value)
                properties[key] = ["".join(parts).strip() for parts in found]
            else:
                properties[key] = scalar(value)
    return properties, text[match.end() :]


def scalar(value):
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    # YAML reads a bare [[link]] as a list inside a list, so it never works as a link.
    return "unquoted " + value if value.startswith("[[") else value


def visible(text):
    """The text without hidden characters."""
    return HIDDEN.sub(lambda match: match[1] or "", text)


def full_text(body):
    """The copied text. Hidden characters do not count, so removing them loses nothing."""
    match = re.search(r"^## Full text[ \t]*\n(.*)", body, re.M | re.S)
    return visible(match[1]).strip() if match else ""


def own_words(body):
    """The part of a source that the wiki's authors wrote, before the copied text."""
    return re.split(r"^## Full text[ \t]*$", body, maxsplit=1, flags=re.M)[0]


def without_owner(body):
    """Leave out the owner's comment, which nobody may change, but keep the answer to it."""
    return re.sub(
        r"^## Owner's comment[ \t]*\n.*?(?=^\*\*Answer:\*\*|^## |\Z)", "", body, flags=re.M | re.S
    )


def without_code(body):
    # A fence can stand inside a list or a quote.
    body = re.sub(r"^[ \t>]*(```+|~~~+).*?^[ \t>]*\1[ \t]*$", "", body, flags=re.M | re.S)
    return re.sub(r"(`+)[^\n]*?\1", "", body)


def links(text):
    """Every web link in the text, in a form where equal pages compare equal."""
    found = {}
    for link in re.findall(r"https?://[^\s<>\"'`\]|\u2018-\u201d]+", text):
        link = link.rstrip(".,;:!?*_")
        while link.endswith(")") and link.count(")") > link.count("("):
            link = link[:-1].rstrip(".,;:!?*_")
        found[same_page(link)] = link
    return found


def same_page(link):
    try:
        parts = urllib.parse.urlsplit(link)
    except ValueError:  # An example such as https://[YOUR_DOMAIN]/ is not a real address.
        return link
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not key.startswith("utm_") and key not in ("fbclid", "gclid", "mkt_tok")
    ]
    host = parts.netloc.lower().removeprefix("www.")
    return host + parts.path.rstrip("/") + ("?" + urllib.parse.urlencode(query) if query else "")


def is_date(value):
    try:
        return bool(datetime.date.fromisoformat(value)) and len(value) == 10
    except TypeError, ValueError:
        return False


def later(first, second):
    """Whether date `first` is after `second`, as far as both are precise."""
    length = min(len(first), len(second))
    return first[:length] > second[:length]


def check_facts(body):
    groups = [[]]
    for line in without_code(body).splitlines():
        if line.startswith("#"):
            groups.append([])
        elif re.match(r"[-*] ", line):
            fact = FACT.fullmatch(line.rstrip())
            if not fact:
                yield (
                    "every value needs a start and end date, like "
                    f'"- 2026-03-01 to now: 3 retries ([Name](../Sources/Name.md))": {line[:60]}'
                )
                continue
            start, end, value = fact.groups()
            if not all(is_date((d + "-01-01")[:10]) for d in (start, end) if d != "now"):
                yield f"not a real date: {line[:60]}"
                continue
            if not re.search(r"\]\(<?(?:\.\./)+Sources/", value):
                yield f"a value needs a link to its source: {line[:60]}"
            end = "9999" if end == "now" else end
            if later(start, end):
                yield f"a period ends before it starts: {line[:60]}"
            groups[-1].append((start, end))
    if not any(groups):
        yield "a facts page needs a dated history"
    for group in groups:
        group.sort()
        for (_, end), (start, _) in itertools.pairwise(group):
            if later(end, start):
                yield f"two periods for one fact overlap at {start}; close the old one first"


def check_chat(properties, log):
    for name in CHAT_PROPERTIES:
        if not properties.get(name):
            yield f"a conversation needs the property {name}"
    people = set()
    listed = properties.get("participants") or []
    for person in listed if isinstance(listed, list) else [listed]:
        parts = [part.strip() for part in person.split("|")]
        if len(parts) != 3 or parts[2] not in ROLES or not all(parts):
            yield f'participants are "name | id | role", role owner, person or agent: {person}'
        else:
            people.add(parts[1])
    ids = []
    for line in log.splitlines():
        if line.startswith("#"):
            message = MESSAGE.fullmatch(line.rstrip())
            if not message:
                yield f'a message heading is "### time | name | id | message id": {line[:60]}'
                continue
            ids.append(message[4])
            if message[3] not in people:
                yield f"participants does not list the speaker {message[2]} ({message[3]})"
        elif line.strip() and not line.startswith(">"):
            yield f'message text starts with "> " on every line: {line[:60]}'
    if not ids:
        yield "a conversation needs at least one message"
    else:
        for name, value in (("first_message", ids[0]), ("last_message", ids[-1])):
            if properties.get(name) and properties[name] != value:
                yield f"{name} is {properties[name]}, but that message is {value}"


def check_links(path, body, files):
    body = without_code(body)
    for link in re.findall(r"!?\[\[[^\]\n]+\]\]", body):
        yield f"use a relative Markdown link in the text instead of {link}"
    targets = re.findall(r"\]\((<[^>\n]+>|[^()\s]*(?:\([^()\s]*\)[^()\s]*)*)", body)
    for target in targets:
        plain = urllib.parse.unquote(target.strip("<>")).split("#")[0]
        if not plain or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", plain):
            continue
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), plain))
        if unicodedata.normalize("NFC", resolved) not in files:
            yield f"broken link to {target}"
        elif re.search(r"%(?:2[46BC]|3[BD]|40)", target, re.I):
            yield f"Obsidian cannot follow {target}; write $ & + , ; = @ unencoded"


def check_tags(properties):
    tags = properties.get("tags") or []
    tags = tags if isinstance(tags, list) else [tags]
    if not 2 <= len(set(tags)) == len(tags) <= 5:
        yield "a new note needs 2 to 5 tags, all different, like: tags: [lamb, grilling]"
    for tag in tags:
        # Obsidian does not accept a tag without a letter.
        if not TAG.fullmatch(tag) or tag != tag.lower() or tag.isdigit():
            yield f"a tag is lowercase words joined by hyphens, like slow-cooking: {tag}"


def check_summary(body):
    match = re.search(r"^## Summary[ \t]*\n(.*?)(?=^## |\Z)", own_words(body), re.M | re.S)
    names = "|".join(SUMMARY)
    parts = re.split(rf"^\*\*({names}):\*\*", match[1] if match else "", flags=re.M)
    if tuple(parts[1::2]) != SUMMARY or not all(part.strip() for part in parts[::2]):
        labels = ", ".join(f"**{name}:**" for name in SUMMARY)
        yield f"a new summary says what the source is, then has {labels}, in this order"


def check_note(path, text, files, new):
    """Check one note in Sources/ or Wiki/. A new note follows more rules than an old one."""
    properties, body = parse(text)
    kind = properties.get("type")
    folder = path.split("/")[0]
    kinds = EVIDENCE if folder == "Wiki" else ("source", "conversation", "link")
    if kind not in kinds:
        yield f"type must be one of: {', '.join(kinds)}"
    for name in ("created", "updated") if folder == "Wiki" else ("created",):
        if not is_date(properties.get(name)):
            yield f"{name} must be a date like 2026-12-28"
    if re.search(r'[#|^:\\?*"<>\[\]]|%%', posixpath.basename(path)):
        yield "the file name has a character that Obsidian cannot link to"
    if new:
        yield from check_tags(properties)
    if folder == "Sources" and path.count("/") > 3:
        yield "a category has at most two levels, like Sources/Learning/Databases/"
    if folder == "Sources" and kind == "link":
        if not properties.get("url"):
            yield "a link note needs the url of the thing"
        if not body.strip():
            yield "a link note says in a sentence what the thing is"
        if full_text(body):
            yield "a note with a full text is a source: use type: source and add a summary"
        yield from check_links(path, without_owner(body), files)
        return
    if folder == "Sources":
        if not re.search(r"^## Summary[ \t]*\n\s*(?!#)\S", own_words(body), re.M):
            yield "a source needs a short text under ## Summary"
        if not full_text(body):
            yield "a source needs the original text under ## Full text"
        if new:
            yield from check_summary(body)
        if kind == "conversation":
            yield from check_chat(properties, full_text(body))
        yield from check_links(path, without_owner(own_words(body)), files)
        return
    yield from check_links(path, body, files)
    listed = properties.get("sources") or []
    good = set()
    for link in listed if isinstance(listed, list) else [listed]:
        # Obsidian writes the ../ when someone renames the source.
        match = re.fullmatch(r"\[\[(?:\.\./)?(Sources/[^\]|#]+)\]\]", link)
        if match and unicodedata.normalize("NFC", match[1] + ".md") in files:
            good.add(match[1])
        else:
            yield f'sources lists existing notes as "[[Sources/Name]]", in quotes: {link}'
    if len(good) < EVIDENCE.get(kind, 0):
        yield f"a {kind} page needs at least {EVIDENCE[kind]} sources; else keep only the source"
    if kind == "facts":
        yield from check_facts(body)


def check_secrets(text, allowed):
    for name, (markers, pattern) in SECRETS.items():
        if not any(marker in text for marker in markers.split()):
            continue
        for match in re.finditer(pattern, text):
            code = hashlib.sha256(match[0].encode()).hexdigest()[:12]
            if "EXAMPLE" not in match[0] and code not in allowed:
                number = text.count("\n", 0, match.start()) + 1
                yield (
                    number,
                    f"looks like a real {name}; if it is an example, allow it with: {code}",
                )


def check_hidden(text):
    for match in HIDDEN.finditer(text):
        if not match[1]:
            yield (
                text.count("\n", 0, match.start()) + 1,
                f"{len(match[0])} hidden characters (U+{ord(match[0][0]):04X}) that only a program "
                "reads; delete them, and say so under **Limits:**",
            )


def base_commit(root):
    """The newest commit that is already shared, or the last one when nothing is."""
    branch = git(root, "branch", "--show-current").strip()
    shared = git(root, "merge-base", "HEAD", f"refs/remotes/origin/{branch}", ok=(0, 1, 128))
    return shared.strip() or "HEAD"


def check_history(root, base, notes, allow_removals, corrected):
    """Compare with the last shared version: nothing from the inbox or a source may get lost."""
    changed = git(
        root,
        "diff",
        "--name-only",
        "-z",
        "--no-renames",
        "--diff-filter=MD",
        base,
        "--",
        *NOTES[:2],
    )
    kept_texts = [full_text(parse(text)[1]) for path, text in notes.items() if path[0] == "S"]
    kept_links = {}
    for path, text in notes.items():
        if path[0] in "IS":
            kept_links |= links(text)
    for path in filter(None, changed.split("\0")):
        if not path.endswith(".md"):
            continue
        properties, body = parse(git(root, "show", f"{base}:{path}"))
        if path.startswith("Sources/"):
            if full_text(body) in kept_texts or (path in corrected and path in notes):
                continue
            if path in notes:
                yield path, "the full text changed; a source keeps its original words"
            elif not allow_removals:
                yield path, "this source was removed and its full text is nowhere else"
            continue
        if allow_removals:
            continue
        attached = full_text(body) if properties.get("text") == "included" else ""
        kept = kept_texts + ([full_text(parse(notes[path])[1])] if path in notes else [])
        if attached and attached not in kept:
            yield path, "its attached text changed or is gone; a source keeps every word of it"
            continue
        before = links(properties.get("url") or "") | links(body)
        if properties.get("type") == "conversation" or not before:
            if (
                path not in notes
                and body.strip()
                and not any(visible(body).strip() in t for t in kept_texts)
            ):
                yield path, "this note left the inbox, but no source has its full text"
            elif (
                path in notes
                and properties.get("type") == "conversation"
                and visible(parse(notes[path])[1]).strip() != visible(body).strip()
            ):
                yield path, "a conversation log keeps its original words"
            continue
        for page, link in before.items():
            if page not in kept_links:
                yield path, f"{link} left the inbox, but it is not a source yet"


def find_problems(root, allow_removals=False, corrected=()):
    """Every problem in the wiki, as "path: what is wrong".

    `corrected` names the sources whose full text the owner agreed to replace.
    """
    listed = git(root, "ls-files", "-z", "-co", "--exclude-standard").split("\0")
    texts, files = {}, set()
    for path in sorted(filter(None, listed)):
        file = root / path
        if file.is_symlink() or not file.is_file():
            continue
        files.add(unicodedata.normalize("NFC", path))
        data = file.read_bytes()
        if b"\0" not in data:
            texts[path] = data.decode("utf-8", "replace").replace("\r\n", "\n")
    notes = {p: t for p, t in texts.items() if p.split("/")[0] in NOTES and p.endswith(".md")}
    allowed = re.findall(
        r"^[0-9a-f]{12}\b", texts.get(".second-brain/allowed-secrets.txt", ""), re.M
    )

    base = base_commit(root)
    shared = set(git(root, "ls-tree", "-rz", "--name-only", base, ok=(0, 128)).split("\0"))
    found, names, pages, waiting = [], {}, {}, {}
    for path, text in texts.items():
        found += [f"{path}:{line}: {problem}" for line, problem in check_secrets(text, allowed)]
        if not path.startswith(("Sources/", "Inbox/")) and re.search(r"^<{7} ", text, re.M):
            found.append(f"{path}: has conflict markers; choose one version of each marked part")
    for path, text in notes.items():
        found += [f"{path}:{line}: {problem}" for line, problem in check_hidden(text)]
        properties, body = parse(text)
        page = next(iter(links(str(properties.get("url") or ""))), None)
        if path.startswith("Inbox/"):
            if page:
                waiting[page] = path
            if properties.get("type") == "conversation":
                found += [f"{path}: {problem}" for problem in check_chat(properties, body)]
            continue
        found += [
            f"{path}: {problem}" for problem in check_note(path, text, files, path not in shared)
        ]
        name = unicodedata.normalize("NFC", posixpath.basename(path)).casefold()
        if name in names:
            found.append(f"{path}: has the same name as {names[name]}")
        names[name] = path
        if page and path.startswith("Sources/"):
            if page in pages:
                found.append(f"{path}: has the same link as {pages[page]}")
            pages[page] = path
    for page in waiting.keys() & pages.keys():
        found.append(f"{waiting[page]}: is already in {pages[page]}; remove it from the inbox")
    for path in corrected:
        if not path.startswith("Sources/") or path not in notes:
            found.append(f"{path}: --correct-text needs the path of a source, like Sources/A/B.md")
    history = check_history(root, base, notes, allow_removals, corrected)
    found += [f"{path}: {problem}" for path, problem in history]
    return found
