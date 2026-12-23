"""Inline site/ into one self-contained HTML file, so no separate CSS, script, font or image can fail to load.

Usage: python scripts/bundle_showcase.py <output.html>
"""
import base64
import json
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[1] / "site"
MIME = {".webp": "image/webp", ".woff2": "font/woff2"}


def uri(rel: str) -> str:
    path = SITE / rel
    return f"data:{MIME[path.suffix]};base64,{base64.b64encode(path.read_bytes()).decode()}"


def script(code: str) -> str:
    return "<script>\n" + code.replace("</script", "<\\/script") + "\n</script>"


def main(out: str) -> None:
    html = (SITE / "index.html").read_text()
    css = re.sub(r"url\((fonts/[^)]+)\)", lambda m: f"url({uri(m[1])})", (SITE / "style.css").read_text())
    images = {f"img/{p.name}": uri(f"img/{p.name}") for p in sorted((SITE / "img").glob("*.webp"))}
    app = (SITE / "app.js").read_text().replace("`img/app-${id}.webp`", "window.ASSETS[`img/app-${id}.webp`]")
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>\n{css}</style>")
    html = html.replace('src="img/board-iso.webp"', f'src="{images["img/board-iso.webp"]}"')
    scripts = "\n".join([
        script("window.ASSETS=" + json.dumps(images) + ";"),
        script((SITE / "data.js").read_text()),
        script(app),
        script((SITE / "fx.js").read_text()),
        script((SITE / "scene.js").read_text()),
    ])
    start = html.index('<script src="data.js">')
    end = html.index("</body>")
    html = html[:start] + scripts + "\n" + html[end:]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(html)


if __name__ == "__main__":
    main(sys.argv[1])
