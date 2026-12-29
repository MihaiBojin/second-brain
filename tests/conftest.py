import os
import subprocess

import pytest

from second_brain.cli import main

SUMMARY = (
    "Short.\n\n**Key points:**\n- One.\n\n**What to learn from it:** Two.\n\n**Limits:** None."
)


def git(folder, *args):
    result = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, check=True)
    return result.stdout.strip()


class Clone:
    """One agent's copy of a wiki."""

    def __init__(self, root, capsys):
        self.root = root
        self.capsys = capsys

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def read(self, path):
        return (self.root / path).read_text(encoding="utf-8")

    def read_log(self):
        return self.read("log.md")

    def source(
        self,
        name,
        url="https://example.com/a",
        text="The whole article.",
        tags="[one, two]",
        summary=SUMMARY,
    ):
        self.write(
            f"Sources/{name}.md",
            f"---\ntype: source\nurl: {url}\ncreated: 2026-12-28\ntags: {tags}\n---\n"
            f"## Summary\n\n{summary}\n\n## Full text\n\n{text}\n",
        )

    def page(self, name, kind, sources, body="Words."):
        listed = "".join(f'  - "[[Sources/{s}]]"\n' for s in sources)
        self.write(
            f"Wiki/{name}.md",
            f"---\ntype: {kind}\ncreated: 2026-12-28\nupdated: 2026-12-28\n"
            f"tags: [one, two]\nsources:\n{listed}---\n{body}\n",
        )

    def run(self, *args):
        code = main(["-C", str(self.root), *args])
        self.output = "".join(self.capsys.readouterr())
        return code

    def later(self):
        """Pretend the last save happened over a minute ago."""
        marker = self.root / ".git/second-brain-saved"
        if marker.exists():
            os.utime(marker, (0, 0))

    def git(self, *args):
        return git(self.root, *args)


@pytest.fixture(autouse=True)
def identity(monkeypatch, tmp_path):
    empty = tmp_path / "gitconfig"
    empty.write_text("[user]\nname = Test\nemail = test@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


@pytest.fixture
def wiki(tmp_path, capsys):
    assert main(["init", str(tmp_path / "one")]) == 0
    capsys.readouterr()
    return Clone(tmp_path / "one", capsys)


@pytest.fixture
def pair(wiki, tmp_path, capsys):
    """Two clones of the same wiki that share a remote."""
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    wiki.git("remote", "add", "origin", str(remote))
    wiki.git("push", "-q", "-u", "origin", "main")
    git(tmp_path, "clone", "-q", str(remote), "two")
    return wiki, Clone(tmp_path / "two", capsys)
