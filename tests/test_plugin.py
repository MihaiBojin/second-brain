import os
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from second_brain import cli
from test_init_update import REPO

COMMAND = REPO / "plugin/bin/second-brain"


@pytest.fixture
def computer(tmp_path):
    """A computer that has only Git and the programs a test adds."""
    programs = tmp_path / "bin"
    programs.mkdir()

    def add(name, target=None, script=""):
        if target:
            (programs / name).symlink_to(target)
        else:
            (programs / name).write_text(f"#!/bin/sh\n{script}\n")
            (programs / name).chmod(0o755)

    def run(*args, folder=tmp_path):
        env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH")}
        return subprocess.run(
            [COMMAND, *args],
            cwd=folder,
            env=env | {"PATH": str(programs)},
            capture_output=True,
            text=True,
        )

    for name in ("git", "dirname"):
        add(name, shutil.which(name))
    return SimpleNamespace(add=add, run=run)


NO_UV = 'echo "uv was used" >&2; exit 9'


def test_the_plugin_runs_with_python_and_nothing_else(computer, tmp_path):
    computer.add("python3", sys.executable)
    before = sorted(REPO.glob("plugin/**/*.pyc"))

    result = computer.run("--version")
    assert (result.stdout, result.stderr) == (f"second-brain {cli.VERSION}\n", "")
    assert "Created a blank wiki" in computer.run("init", "wiki").stdout
    result = computer.run("check", folder=tmp_path / "wiki")
    assert result.returncode == 0, result.stderr
    assert sorted(REPO.glob("plugin/**/*.pyc")) == before


def test_the_plugin_skips_an_old_python_and_leaves_uv_alone(computer):
    computer.add("python3", script="exit 1")
    computer.add("python3.14", sys.executable)
    computer.add("uv", script=NO_UV)
    assert computer.run("--version").stdout == f"second-brain {cli.VERSION}\n"


def test_the_plugin_uses_uv_when_every_python_is_old(computer):
    computer.add("python3", script="exit 1")
    computer.add("uv", script='echo "$@"')
    assert "--python >=3.14" in computer.run("--version").stdout


def test_the_plugin_says_what_is_missing(computer):
    result = computer.run("--version")
    assert result.returncode == 1
    assert "Python 3.14 or later, or uv" in result.stderr


def test_the_plugin_never_runs_code_from_the_wiki(computer, tmp_path):
    computer.add("python3", sys.executable)
    (tmp_path / "argparse.py").write_text("raise SystemExit('ran code from the wiki')")
    assert computer.run("--version").stdout == f"second-brain {cli.VERSION}\n"


def test_every_skill_says_where_the_command_is():
    for skill in (REPO / "plugin/skills").glob("*/SKILL.md"):
        assert "`../../bin/second-brain`" in skill.read_text()
        assert (skill.parent / "../../bin/second-brain").resolve() == COMMAND


def test_a_command_older_than_the_plugin_is_named(wiki):
    assert wiki.run("check", "--plugin", "99.0.0") == 1
    assert "uv tool upgrade second-brain" in wiki.output
    assert wiki.run("read", "--plugin", "99.0.0", "word") == 0
    assert "uv tool upgrade second-brain" in wiki.output
