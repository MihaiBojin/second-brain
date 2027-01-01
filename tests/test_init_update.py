import json
import os
import pathlib
import tomllib

from conftest import git
from second_brain import cli

REPO = pathlib.Path(__file__).parents[1]


def test_init_creates_a_blank_wiki_that_passes_its_own_check(wiki):
    assert {p.name for p in wiki.root.iterdir()} >= {"Inbox", "Sources", "Wiki", "AGENTS.md"}
    settings = json.loads((wiki.root / ".obsidian/app.json").read_text())
    assert settings["useMarkdownLinks"] is True
    assert settings["newLinkFormat"] == "relative"
    assert wiki.git("status", "--porcelain") == ""
    assert wiki.git("rev-list", "--count", "HEAD") == "1"
    assert wiki.run("check") == 0


def test_init_refuses_a_folder_that_has_files(tmp_path, capsys):
    (tmp_path / "mine.txt").write_text("keep me")
    assert cli.main(["init", str(tmp_path)]) == 1
    assert "not empty" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir() if p.name != "gitconfig"] == ["mine.txt"]


def test_commands_explain_a_folder_that_is_not_a_wiki(tmp_path, capsys):
    assert cli.main(["-C", str(tmp_path), "check"]) == 1
    assert "not inside a wiki" in capsys.readouterr().err


def test_commands_work_from_a_subfolder(wiki, capsys):
    assert cli.main(["-C", str(wiki.root / "Wiki"), "check"]) == 0


def test_update_brings_new_rules_and_keeps_the_owners_edits(wiki, monkeypatch):
    agents = wiki.root / "AGENTS.md"
    agents.write_text(agents.read_text() + "\n## My rules\n\nWrite in British English.\n")
    newer = cli.instructions().replace("# This wiki", "# This wiki, improved")
    monkeypatch.setattr(cli, "instructions", lambda: newer)
    assert wiki.run("update") == 0
    assert "+# This wiki, improved" in wiki.output
    assert "# This wiki, improved" in agents.read_text()
    assert "British English" in agents.read_text()
    assert wiki.run("update") == 0
    assert "already" in wiki.output


def test_update_marks_a_conflict_and_save_refuses_it(wiki, monkeypatch):
    agents = wiki.root / "AGENTS.md"
    agents.write_text(agents.read_text().replace("# This wiki", "# My own title"))
    newer = cli.instructions().replace("# This wiki", "# This wiki, improved")
    monkeypatch.setattr(cli, "instructions", lambda: newer)
    assert wiki.run("update") == 1
    assert "# My own title" in agents.read_text()
    assert wiki.run("save") == 1
    assert "AGENTS.md" in wiki.output


def test_instructions_leave_room_for_every_client():
    assert len(cli.instructions()) < 6000


def test_every_file_names_the_same_version():
    version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    for manifest in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
        assert json.loads((REPO / "plugin" / manifest).read_text())["version"] == version
    assert version == cli.VERSION
    skills = sorted((REPO / "plugin/skills").glob("*/SKILL.md"))
    assert [s.parent.name for s in skills] == ["inbox", "ingest", "ingest-chat", "query"]
    for skill in skills:
        assert f"second-brain plugin {version}" in skill.read_text()
    assert f"second-brain {version}" in cli.instructions()


def test_check_tells_an_outdated_plugin_apart_from_a_current_one(wiki):
    assert wiki.run("check", "--plugin", cli.VERSION) == 0
    assert wiki.run("check", "--plugin", "0.0.9") == 1
    assert "plugin 0.0.9 is too old" in wiki.output
    assert "AGENTS.md" in wiki.output


def test_every_skill_starts_by_checking_its_own_version():
    for skill in (REPO / "plugin/skills").glob("*/SKILL.md"):
        command = "read" if skill.parent.name == "query" else "check"
        assert f"second-brain {command} --plugin {cli.VERSION}" in skill.read_text()


def test_init_works_in_the_clone_of_an_empty_repository(tmp_path, capsys):
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "r.git")
    git(tmp_path, "clone", "-q", "r.git", "wiki")
    assert cli.main(["init", str(tmp_path / "wiki")]) == 0
    assert cli.main(["-C", str(tmp_path / "wiki"), "save"]) == 0
    assert "Wiki/.gitkeep" in git(tmp_path / "r.git", "ls-tree", "-r", "--name-only", "main")


def test_init_refuses_a_repository_with_history(tmp_path, capsys):
    git(tmp_path, "init", "-q", "old")
    git(tmp_path / "old", "commit", "-q", "--allow-empty", "-m", "Mine")
    assert cli.main(["init", str(tmp_path / "old")]) == 1
    assert "history" in capsys.readouterr().err


def test_nothing_is_committed_under_a_guessed_name(tmp_path, wiki, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    wiki.source("A")
    assert wiki.run("save") == 1
    assert "config user.email" in wiki.output
    assert wiki.git("rev-list", "--count", "HEAD") == "1"
    assert cli.main(["init", str(tmp_path / "new")]) == 1
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    assert cli.main(["init", str(tmp_path / "new")]) == 0


def test_install_commands_use_the_marketplace_name():
    for manifest in (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json"):
        name = json.loads((REPO / manifest).read_text())["name"]
        for text in ((REPO / "README.md").read_text(), cli.instructions()):
            assert f"claude plugin install second-brain@{name}`" in text
            assert f"codex plugin add second-brain@{name}`" in text
        assert f"claude plugin marketplace update {name}`" in cli.instructions()
        assert f"claude plugin update second-brain@{name}`" in cli.instructions()
        assert f"codex plugin marketplace upgrade {name}`" in cli.instructions()


def test_skill_properties_are_plain_yaml():
    # Hermes parses strictly and drops a skill whose unquoted value holds ": " or " #".
    for skill in (REPO / "plugin/skills").glob("*/SKILL.md"):
        properties = skill.read_text().split("---\n")[1].splitlines()
        assert [line.split(": ", 1)[0] for line in properties] == ["name", "description"]
        for line in properties:
            value = line.split(": ", 1)[1]
            assert ": " not in value and " #" not in value, f"{skill}: {line}"
