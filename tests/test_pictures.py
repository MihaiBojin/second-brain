import html
import pathlib
import subprocess

from second_brain import cli
from second_brain.pictures import blocks, post_pictures, slide_list, text_layer

MEDIA = "https://media.licdn.com/dms"


def source(wiki, text=""):
    wiki.source("Slides/Deck", text=text)
    return wiki.root / "Sources/Slides/Deck.md"


def test_columns_stay_together():
    lines = [
        (0, 0, 300, 40, "A title over both columns"),
        (0, 100, 140, 120, "left one"),
        (160, 101, 300, 121, "right one"),
        (0, 125, 140, 145, "left two"),
        (160, 126, 300, 146, "right two"),
        (0, 300, 140, 320, "far below"),
    ]
    assert blocks(lines) == (
        "A title over both columns\n\nleft one\nleft two\n\nright one\nright two\n\nfar below"
    )
    assert blocks([]) == ""


def test_the_slides_of_both_linkedin_layouts_are_found():
    link = f"{MEDIA}/document/pl/list/0/1?e=2&v=beta&t=x"
    old = html.escape(f'{{"manifestUrl":"{link}","expiresAt":1}}')
    new = rf"{{\"primaryManifestUrl\":\"{link.replace('&', chr(92) + 'u0026')}\",\"n\":1}}"
    assert slide_list(old) == slide_list(new) == link
    assert slide_list("<p>No slides</p>") is None


def test_a_post_gives_the_largest_copy_of_each_of_its_own_pictures():
    def picture(name, size):
        return f"{MEDIA}/image/v2/{name}/feedshare-shrink_{size}/0/1?e=2&amp;t={size}"

    post = " ".join(f'<img src="{picture("A", n)}">' for n in (20, 800, 480))
    page = f'{post}<img src="{picture("B", 160)}"></article><img src="{picture("C", 800)}">'
    wanted = [html.unescape(picture(*each)) for each in (("A", 800), ("B", 160))]
    assert post_pictures(page) == wanted


def test_a_pdf_page_gives_its_own_text_unless_it_is_a_scan():
    class Page:
        def __init__(self, text):
            self.get_textpage = lambda: self
            self.get_text_range = lambda: text

    assert text_layer(Page("word\r\n" * 20)) == "\n".join(["word"] * 20)
    assert text_layer(Page("page 3 of 9")) == ""


def fake(monkeypatch, code=0):
    def run(command, **options):
        folder, name, *items = command[command.index("-P") + 2 :]
        for number, _ in enumerate(items, 1):
            pathlib.Path(folder, f"{name} {number:02}.webp").write_bytes(b"picture")
        run.items = items
        return subprocess.CompletedProcess(command, code, "### 1\n\nRoast\U000e0041 it.\n")

    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(cli, "with_uv", lambda t, s, p, arguments, **o: run(["-P", s, *arguments]))
    return run


def test_pictures_go_next_to_the_source_and_their_text_into_it(wiki, monkeypatch):
    note, run = source(wiki), fake(monkeypatch)
    assert wiki.run("pictures", str(note), "https://example.com/1.png", "~/2.png") == 0
    assert note.read_text().endswith("## Full text\n\n### 1\n\nRoast it.\n")
    assert (note.parent / "attachments/Deck 02.webp").read_bytes() == b"picture"
    assert run.items[0] == "https://example.com/1.png"
    assert pathlib.Path(run.items[1]).is_absolute()
    assert wiki.run("pictures", str(note), "https://example.com/1.png") == 1


def test_a_failure_or_a_wrong_note_changes_nothing(wiki, monkeypatch):
    note = source(wiki)
    before = note.read_text()
    fake(monkeypatch, code=1)
    assert wiki.run("pictures", str(note), "a.png") == 1
    assert note.read_text() == before
    assert not (note.parent / "attachments").exists()
    wiki.write("Inbox/a.md", "## Full text\n")
    assert wiki.run("pictures", "Inbox/a.md", "a.png") == 1
    assert "not a note in" in wiki.output
