"""Package only compiled static files for Vercel, never the ERP working folder."""

import json
import os
import re
import shutil
from pathlib import Path

base = Path(__file__).resolve().parent
dist = base / "dist"
project = json.loads((base / "vercel.json").read_text(encoding="utf8"))
target = base / project["outputDirectory"]
routes = [
    r["destination"]
    for r in project.get("rewrites", [])
    if r["source"] == "/api/:path*"
]
origin = routes[0].removesuffix("/api/:path*") if routes else ""
if not os.getenv("VERCEL"):
    origin = os.environ.get("MERCH_API_ORIGIN", origin).rstrip("/")
if origin and not re.fullmatch(r"https://[A-Za-z0-9.-]+", origin):
    raise ValueError("Expected HTTPS API origin without a path")
about = target / "about"
media = about / "media"
media.mkdir(parents=True, exist_ok=True)
assets = target / "assets"
assets.mkdir(exist_ok=True)
for file in (dist / "assets").iterdir():
    if file.suffix in {".woff2", ".css", ".js"}:
        shutil.copyfile(file, assets / file.name)
for name in (
    "inter.woff2",
    "bengali.ttf",
    "inter-license.txt",
    "bengali-license.txt",
    "polo.webp",
    "mark.svg",
):
    shutil.copyfile(dist / "about" / "media" / name, media / name)
shutil.copyfile(dist / "mark.svg", target / "mark.svg")
shutil.copyfile(dist / "about" / "site.css", about / "site.css")


def read(name):
    return (dist / name).read_text(encoding="utf8")


def write(name, value):
    (target / name).write_text(value, encoding="utf8")


# Public marketing copy is separate from the offline training walkthrough.
page = read("about/index.html")
page = (
    page[: page.index('<a class="ticket"')]
    + """
        </div>
      </section>
      <section id="tour"><div class="wrap">
        <h2 data-bn="MerchPilot যেভাবে কাজ করে">How MerchPilot works</h2>
        <div class="story" style="margin-top:2rem">
          <div><h3 data-bn="অর্ডার যাচাই করুন">Verify the order</h3>
          <p data-bn="বায়ারের চাহিদা, ফ্যাক্টরির উত্তর ও অর্ডার মিলিয়ে দেখুন। অনুমোদনের আগে পরিমাণ ও ডেলিভারির তারিখের অমিল ধরুন।">Compare buyer emails, factory replies and purchase orders. Check changes to quantities and delivery dates before approval.</p></div>
          <div><h3 data-bn="উৎপাদনের খবর রাখুন">Follow production</h3>
          <p data-bn="টেক প্যাক, কাপড়ের চাহিদা, খরচ ও স্যাম্পলের অনুমোদন দেখুন। পরিদর্শন থেকে শিপমেন্ট পর্যন্ত দায়িত্ব ভাগ করে দিন।">Track technical specifications, materials, costs and sample approvals. Assign tasks through inspection and shipment.</p></div>
        </div>
      </div></section>
      """
    + page[page.index('<section class="wrap split" id="features"') :]
)
page = page.replace(
    '<a href="#example" data-bn="কাজের ধরন">How it works</a>',
    '<a href="/?portal" data-bn="পার্টনার পোর্টাল">Partner portal</a>',
)
page = (
    page[: page.index("<a\n            download=")]
    + page[page.index("</div>", page.index("download=")) :]
)
start = page.index("<p", page.index("How do I get access?"))
info = (
    "Use the account your manager provided."
    if origin
    else "The workspace server is not connected yet. Sign-in is currently unavailable."
)
bn = (
    "ম্যানেজারের দেওয়া অ্যাকাউন্ট ব্যবহার করুন।"
    if origin
    else "ওয়ার্কস্পেস সার্ভার এখনও যুক্ত হয়নি। আপাতত লগইন বন্ধ আছে।"
)
page = (
    page[:start]
    + f'<p data-bn="{bn}">{info}</p>'
    + page[page.index("</details>", start) :]
)
page = page[: page.index("<dialog")] + "</body></html>"
page = (
    page.replace("with purchase order tag PO-7801 and", "with")
    .replace("PO-7801 ট্যাগ লাগানো ", "")
    .replace('class="story"', 'class="story overview-copy"')
)
with (about / "site.css").open("a", encoding="utf8") as css:
    css.write("\n.overview-copy > div:first-child p{color:var(--muted)}\n")
assert not any(
    x in page
    for x in ("PO-7801", "practice.xlsx", ".png", "127.0.0.1", "demo workspace")
)
write("about/index.html", page)
js = read("about/site.js")
write(
    "about/site.js",
    js[: js.index("const views =")]
    + js[js.index("const translations =") :].replace("  position();", ""),
)
app = read("index.html")
cfg = {"framework": None, "outputDirectory": ".", "headers": project["headers"]}
if origin:
    cfg["rewrites"] = [{"source": "/api/:path*", "destination": origin + "/api/:path*"}]
else:
    app = app.replace("<head>", '<head><meta name="backend-pending">')
write("index.html", app)
if not os.getenv("VERCEL"):
    write("vercel.json", json.dumps(cfg, indent=2))
print("Frontend ready", "API enabled" if origin else "sign-in disabled")
