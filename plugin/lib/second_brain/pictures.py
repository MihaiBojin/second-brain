"""Print the text in pictures and slides, and save smaller copies of the pictures.

`second-brain pictures` runs this file through uv, with the packages it needs and a Python that
has them. The rest of the command never imports it.
"""

import html
import io
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

WIDEST = 1600
AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0"
# LinkedIn has two page layouts, which name the list of a post's slides differently.
SLIDES = re.compile(r'(?:primaryM|m)anifestUrl\\*":\\*"(https://media\.licdn\.com/[^"]+?)\\*"')
PICTURES = re.compile(
    r"(https://media\.licdn\.com/dms/image/(?:v2/)?([\w-]+)/feedshare-shrink_(\d+)[^\"\s\\,]*)"
)


def get(link):
    request = urllib.request.Request(link, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read()


def slide_list(page):
    """The address of the list of slides in a LinkedIn post, or None."""
    found = SLIDES.search(html.unescape(page))
    return found and found[1].replace("\\u0026", "&")


def post_pictures(page):
    """The address of the largest copy of each picture in a LinkedIn post."""
    # Comments and other posts come after the first article.
    post = html.unescape(page).split("</article>")[0]
    largest = {}
    for link, name, size in PICTURES.findall(post):
        if int(size) > largest.get(name, (0, ""))[0]:
            largest[name] = (int(size), link)
    return [link for _, link in largest.values()]


def linkedin(link):
    page = get(link).decode(errors="replace")
    found = slide_list(page)
    if not found:
        links = post_pictures(page)
        if not links:
            sys.exit(f"Found no slides or pictures in {link}. Pass the address of each picture.")
        return [get(picture) for picture in links]
    sizes = json.loads(get(found))["perResolutions"]
    pages = json.loads(get(max(sizes, key=lambda size: size["width"])["imageManifestUrl"]))
    return [get(page) for page in pages["pages"]]


def text_layer(page):
    """The text that a PDF page contains, or "" for a scan or a page with only a few words."""
    text = page.get_textpage().get_text_range().replace("\r\n", "\n").strip()
    return text if len(text.split()) >= 20 else ""


def pictures(item):
    """Every picture of one file or link, in order, with its text if the file contains it."""
    from PIL import Image

    if re.match(r"https://([a-z]+\.)?linkedin\.com/", item):
        files = linkedin(item)
    else:
        files = [get(item) if re.match(r"https?://", item) else pathlib.Path(item).read_bytes()]
    for data in files:
        if data.startswith(b"%PDF"):
            import pypdfium2

            for page in pypdfium2.PdfDocument(data):
                picture = page.render(scale=WIDEST / max(page.get_size())).to_pil()
                yield picture.convert("RGB"), text_layer(page)
        else:
            yield Image.open(io.BytesIO(data)).convert("RGBA").convert("RGB"), ""


def blocks(lines):
    """Join lines into blocks, so that text in columns stays together.

    Each line is (left, top, right, bottom, text). Two lines belong together when one is right
    below the other, with about the same height of letters.
    """
    done = []
    for line in sorted(lines, key=lambda line: line[1]):
        left, top, right, bottom, _ = line
        height = bottom - top
        for block in reversed(done):
            a, b, c, d, _ = block[-1]
            similar = max(height, d - b) < 1.6 * min(height, d - b)
            if similar and top - d < 0.9 * height and top > (b + d) / 2 and left < c and a < right:
                block.append(line)
                break
        else:
            done.append([line])
    return "\n\n".join("\n".join(line[4] for line in block) for block in done)


def text_of(engine, picture):
    import numpy

    result = engine(numpy.asarray(picture)[:, :, ::-1])
    lines = []
    for box, text in zip(
        result.boxes if result.boxes is not None else [], result.txts or [], strict=True
    ):
        across, down = [float(x) for x, _ in box], [float(y) for _, y in box]
        lines.append((min(across), min(down), max(across), max(down), text))
    return blocks(lines)


def main():
    from rapidocr import RapidOCR

    folder, name, *items = sys.argv[1:]
    engine = RapidOCR(params={"Global.log_level": "error"})
    number = 0
    for item in items:
        try:
            for picture, words in pictures(item):
                number += 1
                words = words or text_of(engine, picture) or "No text."
                file = f"{name} {number:02}.webp"
                picture.thumbnail((WIDEST, WIDEST * 4))
                picture.save(pathlib.Path(folder) / file, quality=60)
                print(f"### {number}\n\n![{number}](attachments/{quote(file)})\n\n{words}\n")
        except (OSError, urllib.error.URLError, ValueError) as error:
            sys.exit(f"Could not read {item}: {error}")


if __name__ == "__main__":
    main()
