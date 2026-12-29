import pytest

from second_brain import cli


def problems(wiki):
    wiki.run("check")
    return wiki.output


def test_outline_counts_categories_and_tags(wiki):
    assert wiki.run("outline") == 0
    assert "No categories yet." in wiki.output
    wiki.source("Recipes/A", tags="[lamb, greek]")
    wiki.source("Recipes/B", url="https://example.com/b", tags="[lamb, baking]")
    wiki.source("Learning/Databases/C", url="https://example.com/c", tags="[sql, baking]")
    wiki.source("D", url="https://example.com/d", tags="[sql, lamb]")
    assert wiki.run("outline") == 0
    lines = [line.split() for line in wiki.output.splitlines()]
    assert ["2", "Recipes"] in lines
    assert ["1", "Learning/Databases"] in lines
    assert "1  (no category)" in wiki.output
    assert lines.index(["3", "lamb"]) < lines.index(["2", "baking"]) < lines.index(["1", "greek"])


@pytest.mark.parametrize(
    ("tags", "message"),
    [
        ("[]", "2 to 5 tags"),
        ("[lamb]", "2 to 5 tags"),
        ("[a, b, c, d, e, f]", "2 to 5 tags"),
        ("[lamb, lamb]", "2 to 5 tags"),
        ("[Lamb, greek]", "Lamb"),
        ("[slow cooking, greek]", "slow cooking"),
        ('["#lamb", greek]', "#lamb"),
        ("[2026, greek]", "2026"),
    ],
)
def test_a_new_note_needs_a_few_well_written_tags(wiki, tags, message):
    wiki.source("A", tags=tags)
    assert message in problems(wiki)


def test_tags_in_any_language_and_as_a_list_pass(wiki):
    wiki.source("A", tags="\n  - pâine-coaptă\n  - web3")
    assert problems(wiki) == ""


def test_a_category_has_at_most_two_levels(wiki):
    wiki.source("Learning/Databases/A")
    assert problems(wiki) == ""
    wiki.source("Learning/Databases/SQL/B", url="https://example.com/b")
    assert "two levels" in problems(wiki)


@pytest.mark.parametrize(
    "summary",
    [
        "Only a sentence.",
        "**Key points:**\n- One.\n\n**What to learn from it:** Two.\n\n**Limits:** None.",
        "It is.\n\n**Key points:**\n\n**What to learn from it:** Two.\n\n**Limits:** None.",
        "It is.\n\n**What to learn from it:** Two.\n\n**Key points:**\n- One.\n\n**Limits:** None.",
        "It is.\n\n**Key points:**\n- One.\n\n**What to learn from it:** Two.",
    ],
)
def test_a_new_summary_needs_every_part(wiki, summary):
    wiki.source("A", summary=summary)
    assert "**Key points:**" in problems(wiki)


def test_notes_from_before_these_rules_still_pass(wiki):
    wiki.source("A", tags="[]", summary="Old.")
    wiki.git("add", "-A")
    wiki.git("commit", "-qm", "Old")
    wiki.write("Sources/A.md", wiki.read("Sources/A.md").replace("Old.", "Still old."))
    assert problems(wiki) == ""


def test_the_shared_rules_show_a_summary_that_passes(wiki):
    example = cli.instructions().split("```markdown\n")[1].split("```")[0]
    wiki.source("A", summary=example.split("## Summary\n")[1].strip())
    assert problems(wiki) == ""


def test_an_older_wiki_is_told_to_update(wiki):
    path = wiki.root / ".second-brain/instructions.md"
    path.write_text(path.read_text().replace(cli.VERSION, "0.0.9"))
    assert wiki.run("check", "--plugin", cli.VERSION) == 1
    assert "second-brain update" in wiki.output
