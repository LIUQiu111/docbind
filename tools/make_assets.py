"""Generate DocBind's small, self-contained visual assets."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "docbind" / "resources"
RES.mkdir(parents=True, exist_ok=True)

INK = (22, 41, 44, 255)
INK_SOFT = (36, 66, 71, 255)
PAPER = (246, 241, 230, 255)
PAPER_DEEP = (231, 222, 206, 255)
CINNABAR = (180, 67, 46, 255)
THREAD = (183, 169, 141, 255)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        Path("C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/seguisb.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf"),
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size)
            except OSError:
                continue
    return ImageFont.load_default()


def rounded_square(size: int, radius: int, fill) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=fill)
    return image


def make_icon(size: int = 512) -> Image.Image:
    scale = size / 512
    image = rounded_square(size, int(112 * scale), INK)
    draw = ImageDraw.Draw(image)

    # Three loose sheets, bound along the left edge.
    left = int(152 * scale)
    top = int(112 * scale)
    width = int(236 * scale)
    height = int(292 * scale)
    for offset, alpha in ((int(22 * scale), 90), (int(11 * scale), 150), (0, 255)):
        sheet = Image.new("RGBA", (width + 8, height + 8), (0, 0, 0, 0))
        sheet_draw = ImageDraw.Draw(sheet)
        sheet_draw.rounded_rectangle(
            (4, 4, width + 2, height + 2),
            radius=int(18 * scale),
            fill=(0, 0, 0, 34),
        )
        sheet_draw.rounded_rectangle(
            (0, 0, width - 2, height - 2),
            radius=int(16 * scale),
            fill=(PAPER[0], PAPER[1], PAPER[2], alpha),
        )
        # Faint ruled lines on the top sheet only.
        if offset == 0:
            line_color = (196, 185, 166, 210)
            for row in range(3):
                y = int((190 + row * 38) * scale)
                sheet_draw.rounded_rectangle(
                    (
                        int(62 * scale),
                        y,
                        int((62 + (150 if row != 2 else 96)) * scale),
                        y + max(2, int(5 * scale)),
                    ),
                    radius=2,
                    fill=line_color,
                )
        image.alpha_composite(sheet, (left + offset, top + offset))

    # Cinnabar binding stitches.
    stitch_x = left + int(16 * scale)
    for offset in range(4):
        y = top + int((52 + offset * 58) * scale)
        draw.rounded_rectangle(
            (
                stitch_x,
                y,
                stitch_x + int(7 * scale),
                y + int(24 * scale),
            ),
            radius=int(3 * scale),
            fill=CINNABAR,
        )

    # Small red seal in the lower-right, like a binder's mark.
    seal_size = int(92 * scale)
    seal_x = size - int(118 * scale)
    seal_y = size - int(130 * scale)
    draw.rounded_rectangle(
        (seal_x, seal_y, seal_x + seal_size, seal_y + seal_size),
        radius=int(10 * scale),
        fill=CINNABAR,
    )
    seal_font = font(int(52 * scale), bold=True)
    draw.text(
        (seal_x + seal_size / 2, seal_y + seal_size / 2 - int(2 * scale)),
        "合",
        font=seal_font,
        fill=PAPER,
        anchor="mm",
    )
    return image


def make_mark(size: int = 128) -> Image.Image:
    """A simplified mark that still reads at 32–40 px."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=int(size * 0.23), fill=INK)
    margin = int(size * 0.25)
    sheet = (margin, int(size * 0.18), size - margin, size - int(size * 0.18))
    draw.rounded_rectangle(sheet, radius=int(size * 0.035), fill=PAPER)
    for row in range(3):
        y = int(size * (0.36 + row * 0.14))
        draw.rounded_rectangle(
            (int(size * 0.44), y, int(size * 0.72), y + max(2, int(size * 0.045))),
            radius=2,
            fill=(204, 192, 173, 255),
        )
    for row in range(3):
        y = int(size * (0.33 + row * 0.14))
        draw.rounded_rectangle(
            (int(size * 0.33), y, int(size * 0.39), y + int(size * 0.09)),
            radius=int(size * 0.018),
            fill=CINNABAR,
        )
    return image


def make_loose_stack(width: int = 520, height: int = 360) -> Image.Image:
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (110, 120, 430, 330), radius=18, fill=(65, 58, 45, 46)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    image.alpha_composite(shadow)

    for index, (dx, dy, angle) in enumerate(((-28, 22, -5), (14, 10, 3), (0, 0, 0))):
        sheet = Image.new("RGBA", (270, 300), (0, 0, 0, 0))
        draw = ImageDraw.Draw(sheet)
        draw.rounded_rectangle((0, 0, 269, 299), radius=12, fill=PAPER)
        draw.rounded_rectangle((0, 0, 269, 299), radius=12, outline=(216, 205, 186), width=2)
        for row in range(5):
            y = 100 + row * 30
            draw.rounded_rectangle((38, y, 214 - row * 17, y + 5), radius=2, fill=(205, 194, 175))
        if index == 2:
            draw.rounded_rectangle((0, 0, 18, 299), radius=0, fill=(240, 233, 219))
            for row in range(4):
                draw.rounded_rectangle(
                    (5, 58 + row * 62, 12, 82 + row * 62), radius=3, fill=CINNABAR
                )
        sheet = sheet.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        image.alpha_composite(
            sheet,
            (width // 2 - sheet.width // 2 + dx, height // 2 - sheet.height // 2 + dy),
        )
    return image


def make_word_thumb(size=(160, 208)) -> Image.Image:
    width, height = size
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 2, width - 5, height - 3), radius=8, fill=PAPER)
    draw.rounded_rectangle((4, 2, width - 5, height - 3), radius=8, outline=(208, 196, 177), width=2)
    draw.rectangle((4, 2, 42, height - 3), fill=(38, 82, 92, 255))
    label_font = font(26, bold=True)
    draw.text((23, height // 2), "W", font=label_font, fill=PAPER, anchor="mm")
    for row in range(5):
        y = 38 + row * 26
        draw.rounded_rectangle((58, y, width - 18 - (row % 2) * 20, y + 6), radius=2, fill=(207, 196, 178))
    draw.rounded_rectangle((58, height - 34, 106, height - 22), radius=3, fill=CINNABAR)
    return image


def make_pdf_thumb(size=(160, 208)) -> Image.Image:
    width, height = size
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((4, 2, width - 5, height - 3), radius=8, fill=(250, 247, 239))
    draw.rounded_rectangle((4, 2, width - 5, height - 3), radius=8, outline=(208, 196, 177), width=2)
    draw.rectangle((4, 2, 42, height - 3), fill=(180, 67, 46, 255))
    label_font = font(24, bold=True)
    draw.text((23, height // 2), "P", font=label_font, fill=PAPER, anchor="mm")
    for row in range(5):
        y = 38 + row * 26
        draw.rounded_rectangle((58, y, width - 18 - (row % 2) * 20, y + 6), radius=2, fill=(211, 201, 184))
    return image


def main() -> None:
    make_mark(256).save(RES / "mark.png")
    icon = make_icon(512)
    icon.save(RES / "icon.png")
    icon.resize((256, 256), Image.Resampling.LANCZOS).save(
        RES / "icon.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    make_loose_stack().save(RES / "loose_stack.png")
    make_word_thumb().resize((80, 104), Image.Resampling.LANCZOS).save(RES / "word_thumb.png")
    make_pdf_thumb().resize((80, 104), Image.Resampling.LANCZOS).save(RES / "pdf_thumb.png")
    print("assets written to", RES)


if __name__ == "__main__":
    main()
