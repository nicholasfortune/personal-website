#!/usr/bin/env python3
"""Build source HTML into dist/: inline CSS/font, generate gallery, add image
dimensions, and inject the shared footer."""

from pathlib import Path
import base64
import html as html_lib
import re
import shutil
import struct
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
TEMPLATES = ROOT / "templates"
CSS_PATH = ROOT / "assets/css/styles.css"
HEADERS_PATH = ROOT / "_headers"
FONT_URL = "/assets/fonts/subsets/liberation-mono-regular.woff2"
FONT_FILE = ROOT / FONT_URL.lstrip("/")
GALLERY_ULTRA_DIR = ROOT / "assets/images/gallery/ultra"

STYLESHEET_RE = re.compile(
    r'^[ \t]*<link\s+rel="stylesheet"\s+href="/assets/css/styles\.css"\s*/?>[ \t]*\n',
    re.M,
)
GALLERY_CONTAINER_RE = re.compile(
    r'(<div\s+class="gallery-container">)(.*?)(</div>)', re.S
)
IMG_RE = re.compile(r"<img\b[^>]*>", re.S | re.I)
SRC_ATTR_RE = re.compile(r'\bsrc="([^"]*)"')
EXISTING_DIM_RE = re.compile(r'\s+(?:width|height)="[^"]*"')
FOOTER_VARIANTS = {
    "presence.html": "footer-presence.html",
}
DEFAULT_FOOTER = "footer.html"
SKIP_DIRS = {".git", "dist", "templates"}


def source_html_files() -> list[Path]:
    files = []
    for path in sorted(ROOT.rglob("*.html")):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts):
            continue
        files.append(path)
    return files


def inline_font(css: str) -> str:
    """Embed the regular font as a data URI in the CSS @font-face rule."""
    marker = f'url("{FONT_URL}")'
    if css.count(marker) != 1:
        raise SystemExit(f"expected exactly one reference to {FONT_URL} in styles.css")
    encoded = base64.b64encode(FONT_FILE.read_bytes()).decode("ascii")
    return css.replace(marker, f'url("data:font/woff2;base64,{encoded}")')


def avif_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    index = 0
    while True:
        index = data.find(b"ispe", index)
        if index == -1 or index + 16 > len(data):
            break
        width, height = struct.unpack(">II", data[index + 8 : index + 16])
        if 0 < width < 100000 and 0 < height < 100000:
            return width, height
        index += 4
    raise SystemExit(f"could not read AVIF dimensions from {path.relative_to(ROOT)}")


def webp_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise SystemExit(f"invalid WebP file: {path.relative_to(ROOT)}")
    chunk = data[12:16]
    if chunk == b"VP8 ":
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8X":
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if chunk == b"VP8L":
        bits = int.from_bytes(data[21:25], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    raise SystemExit(f"unsupported WebP chunk in {path.relative_to(ROOT)}")


def image_dimensions(src: str) -> tuple[int, int]:
    """Prefer the full-resolution AVIF matching a fallback src."""
    rel = unquote(src.split("?", 1)[0].split("#", 1)[0]).lstrip("/")
    if "/fallback/" in rel and rel.endswith(".webp"):
        ultra = rel.replace("/fallback/", "/ultra/", 1)[:-5] + ".avif"
        if (ROOT / ultra).exists():
            rel = ultra
    path = ROOT / rel
    if not path.exists():
        raise SystemExit(f"image referenced in HTML does not exist: {src}")
    if path.suffix.lower() == ".avif":
        return avif_dimensions(path)
    if path.suffix.lower() == ".webp":
        return webp_dimensions(path)
    raise SystemExit(f"unsupported image format referenced in HTML: {src}")


def natural_key(value: str) -> list[tuple[int, object]]:
    return [
        (0, int(part)) if part.isdigit() else (1, part)
        for part in re.split(r"(\d+)", value)
    ]


def build_gallery() -> str:
    """Generate the gallery-container contents from assets/images/gallery/ultra."""
    if not GALLERY_ULTRA_DIR.is_dir():
        raise SystemExit("missing assets/images/gallery/ultra directory")
    files = sorted(
        (
            path
            for path in GALLERY_ULTRA_DIR.iterdir()
            if path.is_file()
            and not path.name.startswith(".")
            and path.suffix.lower() == ".avif"
        ),
        key=lambda path: natural_key(path.stem),
    )
    blocks = []
    for path in files:
        raw_name = path.stem
        encoded = quote(raw_name, safe=".~_-")
        display = html_lib.escape(raw_name, quote=True)
        width, height = avif_dimensions(path)
        blocks.append(
            "        "
            f'<a href="/assets/images/gallery/ultra/{encoded}.avif" class="sub">'
            f'<picture><source srcset="/assets/images/gallery/low/{encoded}.avif 400w, '
            f'/assets/images/gallery/medium/{encoded}.avif 800w, '
            f'/assets/images/gallery/high/{encoded}.avif 1200w, '
            f'/assets/images/gallery/ultra/{encoded}.avif 2400w" '
            f'sizes="(max-width: 768px) 90vw, (max-width: 1280px) 35.5vw, 484px" '
            f'type="image/avif" />'
            f'<img src="/assets/images/gallery/fallback/{encoded}.webp" '
            f'style="aspect-ratio: {width} / {height};" class="gallery-images" '
            f'loading="lazy" decoding="async" /></picture>'
            f'<p class="gallery-subtitle">/assets/images/gallery/ultra/{display}.avif</p>'
            f"</a>"
        )
    return "\n".join(blocks)


def add_image_dimensions(html: str) -> str:
    """Add/refresh width and height attributes on local images."""

    def replace_img(match: re.Match[str]) -> str:
        tag = match.group(0)
        src_match = SRC_ATTR_RE.search(tag)
        if not src_match:
            return tag
        src = src_match.group(1)
        # assets/images/extra/ is for unprocessed pass-through images (badges,
        # SVG, PNG, etc.); leave them untouched and use explicit HTML dimensions.
        if not src.startswith("/assets/images/") or src.startswith(
            "/assets/images/extra/"
        ):
            return tag
        width, height = image_dimensions(src)
        tag = EXISTING_DIM_RE.sub("", tag)
        return tag.replace(
            src_match.group(0),
            f'{src_match.group(0)} width="{width}" height="{height}"',
            1,
        )

    return IMG_RE.sub(replace_img, html)


def build_page(
    path: Path, css: str, footers: dict[str, str], gallery: str
) -> str:
    rel = path.relative_to(ROOT).as_posix()
    html = path.read_text(encoding="utf-8")

    # Footer must be injected by the build, not live in source pages.
    if re.search(r"<footer\b", html):
        raise SystemExit(f"{rel}: source HTML contains a <footer>; remove it from the source")

    # The regular font is embedded in the CSS, so a preload would waste a request.
    if FONT_URL in html:
        raise SystemExit(f"{rel}: remove the regular font preload; the font is inlined")

    # Inline stylesheet, replacing the render-blocking link.
    style_block = f"    <style>\n{css.rstrip()}\n    </style>\n"
    html, count = STYLESHEET_RE.subn(lambda _: style_block, html, count=1)
    if count != 1:
        raise SystemExit(f"{rel}: expected exactly one styles.css <link> to inline")

    # Generate the gallery from disk instead of keeping it in source HTML.
    if rel == "gallery.html":
        html, count = GALLERY_CONTAINER_RE.subn(
            lambda m: f"{m.group(1)}\n{gallery}\n      {m.group(3)}",
            html,
            count=1,
        )
        if count != 1:
            raise SystemExit(f"{rel}: missing gallery-container for gallery generation")

    # Add intrinsic dimensions so layout and lazy-loading positions are known early.
    html = add_image_dimensions(html)

    # Inject footer before the closing body tag.
    footer = footers[FOOTER_VARIANTS.get(rel, DEFAULT_FOOTER)]
    body_close = list(re.finditer(r"^[ \t]*</body>[ \t]*$", html, re.M))
    if not body_close:
        raise SystemExit(f"{rel}: missing </body> for footer injection")
    marker = body_close[-1]
    html = html[: marker.start()] + footer + "\n" + html[marker.start() :]

    return html


def main() -> None:
    css = inline_font(CSS_PATH.read_text(encoding="utf-8"))
    footers = {
        name: (TEMPLATES / name).read_text(encoding="utf-8").rstrip("\n")
        for name in {DEFAULT_FOOTER, *FOOTER_VARIANTS.values()}
    }
    gallery = build_gallery()

    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()

    # Copy assets, omitting original inputs that aren't served on the site.
    shutil.copytree(
        ROOT / "assets",
        DIST / "assets",
        ignore=shutil.ignore_patterns("input"),
    )

    # Cloudflare Pages reads _headers from the build output directory.
    if HEADERS_PATH.exists():
        shutil.copy2(HEADERS_PATH, DIST / "_headers")

    pages = source_html_files()
    for page in pages:
        rel = page.relative_to(ROOT)
        out = DIST / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_page(page, css, footers, gallery), encoding="utf-8")

    print(f"Built {len(pages)} pages into {DIST.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
