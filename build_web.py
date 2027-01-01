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
shutil.copyfile(dist / "library-swatches.webp", target / "library-swatches.webp")
shutil.copyfile(dist / "about" / "site.css", about / "site.css")


def read(name):
    return (dist / name).read_text(encoding="utf8")


def write(name, value):
    (target / name).write_text(value, encoding="utf8")


# Public marketing copy is separate from the offline training walkthrough.
page = read("about/index.html")
page = (
    page[: page.index('<a class="ticket"')]
    + "\n        </div>\n      </section>\n"
    + page[page.index('<section class="facts-band"') : page.index('<section id="tour"')]
    + """<section id="tour" class="band-soft"><div class="wrap">
        <div class="section-head"><div>
          <h2 data-bn="MerchPilot যেভাবে কাজ করে">How MerchPilot works</h2>
          <p data-bn="প্রতিটি পিও, ফ্যাক্টরির উত্তর, স্যাম্পল ও শিপমেন্ট একই প্রমাণভিত্তিক ওয়ার্কস্পেসে থাকে।">Every purchase order, factory reply, sample and shipment stays linked in one verified workspace.</p>
        </div></div>
        <div class="story overview-copy">
          <div><h3 data-bn="অর্ডার যাচাই করুন">Verify every order</h3>
          <p data-bn="বায়ারের চাহিদা, স্ক্রিনশট বা স্ক্যানড পিডিএফ ও ফ্যাক্টরির উত্তর মিলিয়ে দেখুন। অনুমোদনের আগে পরিমাণ, সাইজ ও ডেলিভারির তারিখের অমিল ধরুন।">Compare buyer emails, screenshots or scanned PDFs against factory replies. Catch quantity, size and delivery mismatches before approval.</p></div>
          <div><h3 data-bn="উৎপাদন থেকে শিপমেন্ট অনুসরণ করুন">Follow production to shipment</h3>
          <p data-bn="টেক প্যাক, BOM, কস্টিং, স্যাম্পল অনুমোদন, AQL কিউসি ও এলসি একসাথে দেখুন। পরিদর্শন থেকে শিপমেন্ট পর্যন্ত দায়িত্ব ভাগ করে দিন।">Track tech packs, BOMs, costing, PP samples, AQL QC and L/Cs together. Assign clear owners through dispatch.</p></div>
        </div>
      </div></section>
      """
    + page[page.index('<section id="features"') : page.index('<section id="example"')]
    + page[page.index('<section id="setup"') :]
)
page = page.replace(
    '<a href="#example" data-bn="কাজের ধরন">How it works</a>',
    '<a href="/?portal" data-bn="পার্টনার পোর্টাল">Partner portal</a>',
)
page = page.replace(
    '<a href="#example" data-bn="PO-7801 উদাহরণ">PO-7801 example</a>',
    '<a href="#setup" data-bn="তিন ধাপে শুরু">Three-step setup</a>',
)
page, removed = re.subn(
    r'<a\b[^>]*download="MerchPilot-practice\.xlsx"[^>]*>.*?</a\s*>',
    "",
    page,
    count=1,
    flags=re.DOTALL,
)
assert removed == 1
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
    .replace("PO-7801_scan.png", "PO-4410_scan.jpg")
    .replace("PO-7801", "PO-4410")
    .replace("Open demo workspace", "Open workspace")
    .replace("ডেমো ওয়ার্কস্পেস দেখুন", "ওয়ার্কস্পেস খুলুন")
    .replace(
        "Open the demo workspace with sample orders or sign in to your\n              buying house.",
        "Sign in to your team’s workspace to verify orders and track production.",
    )
    .replace(
        "নমুনা অর্ডার নিয়ে ডেমো ওয়ার্কস্পেস ঘুরে দেখুন অথবা আপনার টিমের ওয়ার্কস্পেসে সাইন ইন করুন।",
        "অর্ডার যাচাই ও উৎপাদন ট্র্যাক করতে আপনার টিমের ওয়ার্কস্পেসে সাইন ইন করুন।",
    )
    .replace("Local rules &amp; demo sandbox", "Local rules · single desk")
    .replace("লোকাল রুলস ও ডেমো ওয়ার্কস্পেস", "লোকাল রুলস · একক ডেস্ক")
)
with (about / "site.css").open("a", encoding="utf8") as css:
    css.write("\n.overview-copy > div:first-child p{color:var(--secondary)}\n")
assert not any(
    x in page
    for x in ("PO-7801", "practice.xlsx", ".png", "127.0.0.1", "demo workspace")
)
write("about/index.html", page)
js = read("about/site.js")
write(
    "about/site.js",
    js[: js.index("const views =")]
    + js[js.index("// Monthly / Annual") :].replace("  position();\n", ""),
)
app = read("index.html")
cfg = {"framework": None, "outputDirectory": ".", "headers": project["headers"]}
if origin:
    cfg["rewrites"] = [{"source": "/api/:path*", "destination": origin + "/api/:path*"}]
else:
    app = app.replace("<head>", '<head><meta name="backend-pending">')
write("index.html", app)
lab = target / "lab"
lab.mkdir(exist_ok=True)
shutil.copyfile(dist / "lab" / "index.html", lab / "index.html")
for section in ("calculators", "studio", "library", "career", "market"):
    (lab / section).mkdir(exist_ok=True)
    shutil.copyfile(dist / "lab" / section / "index.html", lab / section / "index.html")
if not os.getenv("VERCEL"):
    write("vercel.json", json.dumps(cfg, indent=2))
print("Frontend ready", "API enabled" if origin else "sign-in disabled")
