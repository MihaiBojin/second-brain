import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from second_brain import cli
from second_brain.video import captions, page, paragraphs, spoken, transcribe


def track(name):
    return [{"ext": "vtt", "url": f"{name}.vtt"}, {"ext": "json3", "url": f"{name}.json3"}]


AUTO = {"en": track("translated"), "tr-orig": track("tr-orig"), "tr": track("tr")}


@pytest.mark.parametrize(
    ("info", "name"),
    [
        ({"language": "en-US", "subtitles": {"fr": track("fr"), "en": track("en")}}, "en"),
        ({"language": "tr", "automatic_captions": AUTO}, "tr-orig"),
        ({"subtitles": {"en": track("en")}, "automatic_captions": AUTO}, "tr-orig"),
        ({"language": "tr", "subtitles": {"en": track("en")}}, "en"),
    ],
)
def test_captions_in_the_spoken_language_come_before_a_translation(info, name):
    assert captions(info)[1] == f"{name}.json3"


def test_captions_that_it_cannot_read_do_not_count():
    chat = {"subtitles": {"live_chat": track("chat")}, "automatic_captions": None}
    for info in ({}, chat, {"subtitles": {"en": [{"ext": "vtt", "url": "a.vtt"}]}}):
        assert captions(info) is None


def test_caption_pieces_become_lines():
    events = [{"tStartMs": 0}, {"segs": [{"utf8": "Burnt"}, {"utf8": " onion"}]}]
    events += [{"segs": [{"utf8": "\n"}]}, {"segs": [{"utf8": "curry."}]}]
    assert spoken(json.dumps({"events": events})) == ["Burnt onion", "curry."]


def test_long_speech_is_split_into_paragraphs_without_losing_words():
    pieces = [f" Sentence number {n} has some words in it." for n in range(100)]
    text = paragraphs(pieces)
    assert text.split() == "".join(pieces).split()
    assert all(len(part) < 1200 for part in text.split("\n\n"))
    assert all(part.endswith(".") for part in text.split("\n\n"))
    assert max(map(len, paragraphs(["word"] * 1000).split("\n\n"))) < 1200


def test_speech_keeps_each_language_and_music_adds_no_words(monkeypatch):
    options = {}

    class Model:
        def __init__(self, *args, **kwargs):
            pass

        def transcribe(self, file, **kwargs):
            options.update(kwargs)
            return iter(
                [SimpleNamespace(text=" Never boil it."), SimpleNamespace(text=" Mai.")]
            ), None

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    assert transcribe("a.m4a") == ("Whisper large-v3-turbo", "Never boil it. Mai.")
    assert options == {
        "vad_filter": True,
        "multilingual": True,
        "condition_on_previous_text": False,
    }


def test_the_page_says_what_is_missing():
    info = {"title": "Cake", "channel": "Ann", "upload_date": "20260109", "duration": 95}
    text = page(info, "", "")
    assert text.startswith("# Cake\n\nAnn, 2026-01-09, 1:35\n")
    assert "No description." in text
    assert "No speech." in text
    text = page({"title": "Cake", "description": "Mix."}, "Whisper, en", "Hello.")
    assert "## Description\n\nMix." in text
    assert "## Transcript (Whisper, en)\n\nHello." in text


def test_video_runs_outside_the_wiki_and_passes_on_a_failure(wiki, monkeypatch, capsys):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return subprocess.CompletedProcess(command, 3)

    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli.main(["video", "https://youtu.be/a"]) == 3
    command, options = calls[0]
    assert command[-1] == "https://youtu.be/a"
    assert options["cwd"] != str(wiki.root)


def test_video_explains_a_wrong_link_and_a_missing_uv(monkeypatch, capsys):
    assert cli.main(["video", "file:///etc/passwd"]) == 1
    assert "http" in capsys.readouterr().err
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    assert cli.main(["video", "https://youtu.be/a"]) == 1
    assert "uv" in capsys.readouterr().err
