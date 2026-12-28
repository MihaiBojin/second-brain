import os
import subprocess

from second_brain import cli
from test_init_update import REPO

COMMAND = REPO / "plugin/bin/second-brain"


def test_the_plugin_runs_its_own_command_with_nothing_installed(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "PYTHONPATH")}
    before = sorted(REPO.glob("plugin/**/*.pyc"))

    def run(*args, folder=tmp_path):
        result = subprocess.run(
            [COMMAND, *args], cwd=folder, env=env, capture_output=True, text=True
        )
        assert result.returncode == 0, result.stderr
        return result.stdout

    assert run("--version") == f"second-brain {cli.VERSION}\n"
    assert "Created a blank wiki" in run("init", "wiki")
    run("check", folder=tmp_path / "wiki")
    assert sorted(REPO.glob("plugin/**/*.pyc")) == before


def test_every_skill_says_where_the_command_is():
    for skill in (REPO / "plugin/skills").glob("*/SKILL.md"):
        assert "`../../bin/second-brain`" in skill.read_text()
        assert (skill.parent / "../../bin/second-brain").resolve() == COMMAND


def test_a_command_older_than_the_plugin_is_named(wiki):
    assert wiki.run("check", "--plugin", "99.0.0") == 1
    assert "uv tool upgrade second-brain" in wiki.output
    assert wiki.run("read", "--plugin", "99.0.0", "word") == 0
    assert "uv tool upgrade second-brain" in wiki.output
