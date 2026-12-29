"""Print what a video says: its description and a transcript of the speech.

`second-brain video` runs this file through uv, with the packages it needs and a Python that has
them. The rest of the command never imports it.
"""

import json
import pathlib
import sys
import tempfile

MODEL = "large-v3-turbo"


def captions(info):
    """The label and address of the best captions: the spoken language before a translation."""
    own = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    language = (info.get("language") or "?").split("-")[0]
    own_spoken = [key for key in own if key.split("-")[0] == language]
    auto_spoken = [key for key in auto if key.endswith("-orig")]
    auto_spoken += [key for key in auto if key.split("-")[0] == language]
    choices = [("by the author", key, own[key]) for key in own_spoken]
    choices += [("automatic", key, auto[key]) for key in auto_spoken]
    choices += [("by the author", key, own[key]) for key in own]
    for kind, key, tracks in choices:
        for track in tracks:
            # shortcut: json3 is YouTube's format, read vtt too when another site needs it
            if track.get("ext") == "json3":
                return f"captions {kind}, {key.removesuffix('-orig')}", track["url"]
    return None


def spoken(text):
    """The lines of a YouTube caption file."""
    events = json.loads(text).get("events", [])
    lines = ("".join(piece.get("utf8", "") for piece in e.get("segs", [])) for e in events)
    return [line.strip() for line in lines if line.strip()]


def paragraphs(pieces):
    """Join speech into paragraphs, because `read` prints whole paragraphs."""
    done, text = [], ""
    for piece in pieces:
        text = f"{text} {piece.strip()}".strip()
        if len(text) > 1000 or (len(text) > 500 and text[-1] in ".!?…。؟"):
            done.append(text)
            text = ""
    return "\n\n".join([*done, text] if text else done)


def transcribe(file):
    from faster_whisper import WhisperModel

    model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    # The filter drops parts without speech. For music, Whisper invents words.
    # It also detects the language of each part. Otherwise it forces a video with two languages
    # into the first one and makes up the rest.
    # Without earlier text as context, it does not repeat a phrase until the end.
    pieces, _ = model.transcribe(
        file, vad_filter=True, multilingual=True, condition_on_previous_text=False
    )
    return f"Whisper {MODEL}", paragraphs(piece.text for piece in pieces)


def page(info, label, words):
    day, seconds = info.get("upload_date") or "", round(info.get("duration") or 0)
    facts = [
        info.get("channel") or info.get("uploader"),
        "-".join(filter(None, (day[:4], day[4:6], day[6:]))),
        f"{seconds // 60}:{seconds % 60:02}" if seconds else None,
    ]
    description = (info.get("description") or "").strip()
    parts = (
        f"# {info.get('title')}",
        ", ".join(filter(None, facts)),
        f"## Description\n\n{description}" if description else "No description.",
        f"## Transcript ({label})\n\n{words}" if words else "No speech.",
    )
    return "\n\n".join(filter(None, parts))


def main():
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import YoutubeDLError

    link = sys.argv[1]
    options = {"quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True}
    options |= {"format": "ba/b", "logtostderr": True}
    with tempfile.TemporaryDirectory() as folder:
        options["outtmpl"] = f"{folder}/audio.%(ext)s"
        with YoutubeDL(options) as site:
            try:
                info = site.extract_info(link, download=False, process=False)
                if info.get("_type") in ("playlist", "multi_video"):
                    sys.exit("This link holds several videos. Add the link of each one instead.")
                info = site.extract_info(link, download=False)
            except YoutubeDLError as error:
                sys.exit(f"Could not open the video: {error}")
            try:
                site.process_info(info)
                [file] = pathlib.Path(folder).iterdir()
                label, words = transcribe(str(file)) if info.get("acodec") != "none" else ("", "")
            except Exception as error:
                found = captions(info)
                if not found:
                    sys.exit(f"Could not get the speech of this video: {error}")
                print(f"No transcript, so these are the captions: {error}", file=sys.stderr)
                label = found[0]
                words = paragraphs(spoken(site.urlopen(found[1]).read()))
    print(page(info, label, words))


if __name__ == "__main__":
    main()
