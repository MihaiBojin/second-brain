import threading

from second_brain import cli


def commits(clone, ref="HEAD"):
    return int(clone.git("rev-list", "--count", ref))


def test_save_never_makes_an_empty_commit(pair):
    one, _ = pair
    assert one.run("save") == 0
    assert commits(one) == 1
    assert "Nothing to save" in one.output


def test_a_failed_check_commits_nothing(pair):
    one, _ = pair
    one.write("Wiki/P.md", "Just words.\n")
    assert one.run("save") == 1
    assert commits(one) == 1


def test_save_commits_at_most_once_a_minute_and_final_waits(pair, monkeypatch):
    one, _ = pair
    one.source("A")
    assert one.run("save", "-m", "Add A") == 0, one.output
    one.source("B", "https://example.com/b")
    assert one.run("save") == 0
    assert commits(one, "origin/main") == 2
    assert "next save" in one.output
    waited = []
    monkeypatch.setattr(cli.time, "sleep", waited.append)
    assert one.run("save", "--final") == 0
    assert commits(one, "origin/main") == 3
    assert 50 < waited[0] <= 60


def test_two_clones_that_save_different_notes_both_land(pair):
    one, two = pair
    one.source("A")
    two.source("B", "https://example.com/b")
    assert one.run("save") == 0, one.output
    assert two.run("save") == 0, two.output
    assert "Sources/A.md" in two.git("ls-tree", "-r", "--name-only", "origin/main")
    one.later()
    assert one.run("save") == 0
    assert (one.root / "Sources/B.md").exists()


def test_a_push_race_is_retried(pair, monkeypatch):
    one, two = pair
    two.source("B", "https://example.com/b")
    real, raced = cli.git, []

    def racing(root, *args, **kwargs):
        if args[0] == "push" and root == one.root and not raced:
            raced.append(True)
            two.git("add", "-A")
            two.git("commit", "-qm", "B")
            two.git("push", "-q")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(cli, "git", racing)
    one.source("A")
    assert one.run("save") == 0, one.output
    assert raced
    names = one.git("ls-tree", "-r", "--name-only", "origin/main")
    assert "Sources/A.md" in names
    assert "Sources/B.md" in names


def test_a_conflict_keeps_the_work_on_a_branch(pair):
    one, two = pair
    one.source("A")
    assert one.run("save") == 0
    two.source("A", text="A different copy.")
    assert two.run("save") == 1
    branch = two.output.split("branch ")[1].split()[0].rstrip(".,")
    assert "A different copy." in two.git("show", f"origin/{branch}:Sources/A.md")
    assert "Sources/A.md" in two.output
    assert two.git("status", "--porcelain") == ""
    assert two.git("rev-parse", "main") == two.git("rev-parse", "origin/main")


def test_notes_that_clash_only_after_the_pull_are_not_pushed(pair):
    one, two = pair
    one.source("A")
    assert one.run("save") == 0
    two.source("Same link", "https://example.com/a")
    assert two.run("save") == 1
    assert "same link" in two.output
    assert commits(two, "origin/main") == 2
    (two.root / "Sources/Same link.md").unlink()
    assert two.run("save") == 0, two.output
    assert "Same link" not in two.git("ls-tree", "-r", "--name-only", "origin/main")


def test_a_save_that_could_not_push_goes_out_next_time(pair):
    one, _ = pair
    remote = one.git("remote", "get-url", "origin")
    one.git("remote", "set-url", "origin", remote + ".gone")
    one.source("A")
    assert one.run("save") == 1
    assert "not pushed" in one.output
    one.git("remote", "set-url", "origin", remote)
    assert one.run("save") == 0, one.output
    assert "Sources/A.md" in one.git("ls-tree", "-r", "--name-only", "origin/main")


def test_a_wiki_without_a_remote_saves_locally(wiki):
    wiki.source("A")
    assert wiki.run("save") == 0, wiki.output
    assert commits(wiki) == 2
    assert "no remote" in wiki.output


def test_the_first_save_after_adding_a_remote_pushes(wiki, tmp_path):
    from conftest import git

    git(tmp_path, "init", "-q", "--bare", "-b", "main", "new.git")
    wiki.git("remote", "add", "origin", str(tmp_path / "new.git"))
    assert wiki.run("save") == 0, wiki.output
    assert wiki.git("rev-parse", "origin/main") == wiki.git("rev-parse", "HEAD")


def test_save_refuses_a_half_finished_merge(pair):
    one, _ = pair
    (one.root / ".git/MERGE_HEAD").write_text(one.git("rev-parse", "HEAD") + "\n")
    one.source("A")
    assert one.run("save") == 1
    assert "merge" in one.output


def test_saves_in_one_folder_take_turns(pair):
    one, _ = pair
    one.source("A")
    codes = []
    threads = [
        threading.Thread(target=lambda: codes.append(cli.main(["-C", str(one.root), "save"])))
        for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes == [0, 0, 0]
    assert commits(one, "origin/main") == 2


def test_a_held_message_reaches_the_commit_that_carries_its_change(pair):
    one, _ = pair
    one.source("A")
    assert one.run("save", "-m", "Add A") == 0
    one.source("B", "https://example.com/b")
    assert one.run("save", "-m", "Add B") == 0
    one.source("C", "https://example.com/c")
    one.later()
    assert one.run("save", "-m", "Add C") == 0
    assert one.git("log", "-1", "--format=%B").split("\n") == [
        "Add C",
        "",
        "Also in this save:",
        "- Add B",
    ]
    one.source("D", "https://example.com/d")
    one.later()
    assert one.run("save", "-m", "Add D") == 0
    assert one.git("log", "-1", "--format=%B") == "Add D"
