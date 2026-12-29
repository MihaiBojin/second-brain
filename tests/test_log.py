import re


def headings(clone):
    return re.findall(r"^## \[[-\d]+ [:\d]+ UTC\] (.+)", clone.read_log(), re.M)


def test_each_save_adds_an_entry_that_names_its_notes(wiki):
    wiki.source("Recipes/A")
    assert wiki.run("save", "-m", "Add A\n\nCo-Authored-By: Someone") == 0
    assert headings(wiki) == ["ingest | Add A"]
    assert "By Test.\n" in wiki.read_log()
    assert "Added: Sources/Recipes/A.\n" in wiki.read_log()
    assert "Someone" not in wiki.read_log()

    wiki.later()
    wiki.write("Sources/Recipes/A.md", wiki.read("Sources/Recipes/A.md").replace("Short.", "New."))
    wiki.run("save", "-m", "Correct A")
    assert headings(wiki) == ["ingest | Add A", "save | Correct A"]
    assert "Changed: Sources/Recipes/A.\n" in wiki.read_log()
    assert wiki.git("status", "--porcelain") == ""


def test_a_question_is_logged_with_the_next_save_and_never_alone(wiki):
    wiki.run("read", "retry", "backoff")
    wiki.run("read", "ghp_" + "a" * 36)
    assert wiki.git("status", "--porcelain") == ""
    assert wiki.run("save") == 0
    assert not (wiki.root / "log.md").exists()

    wiki.later()
    wiki.source("A")
    assert wiki.run("save", "-m", "Add A") == 0
    assert headings(wiki) == ["query | retry backoff", "ingest | Add A"]


def test_a_held_save_is_named_in_the_entry_that_carries_it(wiki):
    wiki.source("A")
    wiki.run("save", "-m", "Add A")
    wiki.source("B", url="https://example.com/b")
    wiki.run("save", "-m", "Add B\n\nDetails")
    wiki.later()
    wiki.source("C", url="https://example.com/c")
    wiki.run("save", "-m", "Add C")
    assert "Also: Add B.\n" in wiki.read_log()


def test_two_clones_that_save_at_once_keep_both_entries_in_order(pair):
    one, two = pair
    one.source("A")
    two.source("B", url="https://example.com/b")
    assert one.run("save", "-m", "Add A") == 0
    assert two.run("save", "-m", "Add B") == 0, two.output
    one.later()
    two.later()
    one.source("C", url="https://example.com/c")
    two.source("D", url="https://example.com/d")
    assert two.run("save", "-m", "Add D") == 0, two.output
    assert one.run("save", "-m", "Add C") == 0, one.output

    assert sorted(headings(one)) == [f"ingest | Add {name}" for name in "ABCD"]
    times = re.findall(r"^## \[(.+?)\]", one.read_log(), re.M)
    assert times == sorted(times)
    assert "<<<<" not in one.read_log()


def test_a_save_that_fails_its_check_leaves_the_log_alone(wiki):
    wiki.source("A")
    assert wiki.run("save", "-m", "Use ghp_" + "a" * 36) == 1
    assert not (wiki.root / "log.md").exists()
