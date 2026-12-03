from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(r"D:\DeepSeekHarness\DocBind")
SITE = Path(r"D:\DeepSeekHarness\DocBind-site")
ASSETS = SITE / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

for name in ("mark.png", "icon.png", "icon.ico"):
    src = ROOT / "docbind" / "resources" / name
    if src.exists():
        Image.open(src).save(ASSETS / name)

INK = (21, 40, 43)
PAPER = (244, 239, 228)
PAPER_LIGHT = (250, 246, 236)
CINNABAR = (180, 67, 46)
THREAD = (185, 169, 142)
MUTED = (109, 112, 104)


def font(size, bold=False):
    paths = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\seguisb.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for path in paths:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


# --- Open Graph cover -------------------------------------------------------
cover = Image.new("RGB", (1200, 630), PAPER)
draw = ImageDraw.Draw(cover)
# Paper grain: very faint horizontal fibres.
for y in range(0, 630, 7):
    draw.line((0, y, 1200, y), fill=(240, 235, 224), width=1)
# Left stitch rule.
for y in range(54, 590, 46):
    draw.rounded_rectangle((38, y, 42, y + 24), radius=2, fill=CINNABAR)

mark = Image.open(ASSETS / "mark.png").convert("RGBA").resize((42, 42), Image.Resampling.LANCZOS)
cover.paste(mark, (66, 46), mark)
draw.text((120, 52), "合页 DocBind", font=font(28, True), fill=INK)

draw.text((66, 132), "把散页，", font=font(62, True), fill=INK)
draw.text((66, 206), "装订成一本。", font=font(62, True), fill=INK)
draw.text(
    (66, 300),
    "Word / PDF 合集，拖进来，排好序，一键装订。",
    font=font(21),
    fill=(52, 66, 68),
)
for index, item in enumerate(("保留样式与图片", "保留 PDF 书签", "只在你的电脑处理")):
    y = 366 + index * 40
    draw.ellipse((68, y + 7, 78, y + 17), fill=CINNABAR)
    draw.text((92, y), item, font=font(19), fill=MUTED)

# Screenshot mounted like a page on a binding board.
shot = Image.open(ASSETS / "feature-pdf.png").convert("RGB")
sw, sh = 620, 395
shot = shot.resize((sw, sh), Image.Resampling.LANCZOS)
card_x, card_y = 535, 112
shadow = Image.new("RGBA", (sw + 40, sh + 40), (0, 0, 0, 0))
ImageDraw.Draw(shadow).rounded_rectangle((18, 22, sw + 20, sh + 22), radius=6, fill=(0, 0, 0, 60))
shadow = shadow.filter(ImageFilter.GaussianBlur(12))
cover.paste(shadow, (card_x - 20, card_y - 20), shadow)
draw.rectangle(
    (card_x - 10, card_y - 10, card_x + sw + 10, card_y + sh + 10),
    fill=PAPER_LIGHT,
    outline=(208, 196, 176),
    width=2,
)
cover.paste(shot, (card_x, card_y))
for y in range(card_y + 28, card_y + sh - 24, 52):
    draw.rounded_rectangle(
        (card_x - 5, y, card_x - 2, y + 22), radius=1, fill=CINNABAR
    )
# Small bound label.
draw.text(
    (card_x, card_y + sh + 24),
    "实际界面 · PDF 合集",
    font=font(14),
    fill=MUTED,
)
draw.text(
    (66, 566),
    "Windows 10 / 11  ·  免安装  ·  开源",
    font=font(16),
    fill=(75, 85, 83),
)
draw.text(
    (1000, 570),
    "v1.0.1",
    font=font(14),
    fill=(150, 137, 117),
)
cover.save(ASSETS / "og-cover.png", optimize=True)

# Favicons.
icon = Image.open(ASSETS / "icon.png").convert("RGBA")
icon.resize((64, 64), Image.Resampling.LANCZOS).save(ASSETS / "favicon.png")
icon.save(ASSETS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])
print("assets ready", [p.name for p in sorted(ASSETS.iterdir())])
