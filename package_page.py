"""Export the tour independently of the workspace and its database."""
import base64
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "public" / "about"
MEDIA = SITE / "media"
TYPES = {
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".png": "image/png",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def package():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    html = html.replace('<html lang="en">', '<html lang="en" data-standalone>')
    css = (SITE / "site.css").read_text(encoding="utf-8")
    js = (SITE / "site.js").read_text(encoding="utf-8")
    style_link = '<link rel="stylesheet" href="site.css" />'
    script_link = '<script defer src="site.js"></script>'
    assert "data-standalone" in html and style_link in html and script_link in html
    with ZipFile(ROOT / "MerchPilot-page.zip", "w", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", html)
        for file in [SITE / "site.css", SITE / "site.js", *sorted(MEDIA.iterdir())]:
            if file.suffix not in {*TYPES, ".css", ".js", ".txt"}:
                raise ValueError(f"Review unexpected public file {file}")
            archive.write(file, file.relative_to(SITE).as_posix())

    # Move the inline script after the markup so its DOM hooks run at the same time.
    html = html.replace(style_link, f"<style>{css}</style>").replace(script_link, "")
    html = html.replace("</body>", f"<script>{js}</script></body>")
    for file in MEDIA.iterdir():
        if file.name.endswith("-license.txt"):
            license_text = file.read_text(encoding="utf-8")
            html = html.replace("</head>", f"<!-- {license_text} -->\n</head>")
        elif file.suffix in TYPES:
            encoded = base64.b64encode(file.read_bytes()).decode("ascii")
            uri = f"data:{TYPES[file.suffix]};base64,{encoded}"
            html = html.replace(f'"media/{file.name}"', f'"{uri}"')
    assert '"media/' not in html
    (ROOT / "MerchPilot.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    package()
