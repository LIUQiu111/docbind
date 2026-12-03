"""Generate neutral demo files and high-DPI feature screenshots for the site."""

from __future__ import annotations

import ctypes
import os
import time
import shutil
import zipfile
from ctypes import wintypes
from pathlib import Path

import customtkinter as ctk
import pymupdf
from PIL import Image, ImageDraw

from docbind.ui import DocBindApp

DEMO = Path(r"D:\DocBindDemo")
SHOTS = Path(r"D:\DeepSeekHarness\DocBind-site\assets")
DEMO.mkdir(exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)


def make_pdfs() -> list[Path]:
    docs = [
        ("2026年度项目周报.pdf", "WEEKLY REPORT", (25, 52, 65), 4),
        ("产品需求评审.pdf", "DESIGN REVIEW", (117, 62, 48), 3),
        ("会议纪要_1203.pdf", "MEETING NOTES", (46, 84, 72), 2),
        ("预算汇总.pdf", "BUDGET SUMMARY", (78, 70, 98), 5),
    ]
    paths = []
    for name, title, color, pages in docs:
        path = DEMO / name
        doc = pymupdf.open()
        for page_no in range(pages):
            page = doc.new_page(width=595, height=842)
            page.draw_rect(
                pymupdf.Rect(0, 0, 595, 170),
                color=None,
                fill=tuple(c / 255 for c in color),
            )
            page.insert_text((48, 82), title, fontsize=30, color=(0.96, 0.94, 0.89))
            page.insert_text(
                (48, 120),
                f"Section {page_no + 1} / Internal working document",
                fontsize=11,
                color=(0.85, 0.82, 0.76),
            )
            page.insert_text(
                (48, 240),
                f"{name} | Page {page_no + 1}",
                fontsize=15,
                color=(0.14, 0.16, 0.17),
            )
            y = 290
            for row in range(7):
                page.draw_line((48, y), (540, y), color=(0.86, 0.84, 0.80), width=1)
                page.draw_rect(
                    pymupdf.Rect(48, y + 10, 250 + (row % 3) * 50, y + 17),
                    color=None,
                    fill=(0.78, 0.76, 0.72),
                )
                y += 46
        doc.set_metadata({"title": name, "author": "DocBind Demo"})
        doc.save(path, garbage=3, deflate=True)
        doc.close()
        paths.append(path)
    return paths


def make_docx() -> list[Path]:
    from docx import Document

    image_path = DEMO / "chart.png"
    image = Image.new("RGB", (900, 360), (244, 239, 228))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 900, 90), fill=(25, 52, 65))
    for index, height in enumerate((120, 210, 170, 260, 300)):
        x = 90 + index * 150
        draw.rectangle((x, 330 - height, x + 78, 330), fill=(180, 67, 46))
    draw.line((55, 330, 850, 330), fill=(120, 110, 95), width=3)
    image.save(image_path)

    docs = [
        ("项目周报_第12周.docx", "项目周报 · 第 12 周", "本周完成登录流程联调，下周进入灰度。", 3),
        ("需求评审_登录改版.docx", "需求评审 · 登录改版", "评审结论：保留手机号登录，补充异常态。", 2),
        ("复盘记录_11月.docx", "复盘记录 · 11 月", "问题集中在排队与重试策略，已拆分跟进。", 4),
    ]
    paths = []
    for index, (name, title, note, page_count) in enumerate(docs, start=1):
        doc = Document()
        doc.add_heading(title, level=1)
        doc.add_paragraph(note)
        table = doc.add_table(rows=3, cols=3)
        table.style = "Table Grid"
        for col, value in enumerate(("事项", "负责人", "状态")):
            table.cell(0, col).text = value
        for row, values in enumerate((("登录联调", "A", "完成"), ("灰度名单", "B", "进行中")), start=1):
            for col, value in enumerate(values):
                table.cell(row, col).text = value
        for row in range(3 + index * 2):
            doc.add_paragraph(
                f"{index}.{row + 1} 说明：这是用于展示 Word 合并效果的示例正文，包含中文、English 与数字 2026。"
            )
        doc.add_picture(str(image_path))
        doc.add_paragraph("备注：本文件仅用于 DocBind 界面演示。")
        path = DEMO / name
        doc.save(path)
        set_page_count(path, page_count)
        paths.append(path)
    return paths


def set_page_count(path: Path, pages: int) -> None:
    """Set Word's cached page count so the UI shows a realistic estimate."""
    temporary = path.with_suffix(".tmp.docx")
    with zipfile.ZipFile(path) as source, zipfile.ZipFile(temporary, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/app.xml":
                for old in (b"<Pages>1</Pages>", b"<Pages>2</Pages>", b"<Pages>3</Pages>", b"<Pages>4</Pages>"):
                    data = data.replace(old, f"<Pages>{pages}</Pages>".encode("ascii"))
            target.writestr(item, data)
    os.replace(temporary, path)


def capture(app: DocBindApp, name: str) -> None:
    app.update_idletasks()
    app.update()
    time.sleep(0.35)
    app.update()
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    user32.SetProcessDPIAware()
    hwnd = user32.FindWindowW(None, "合页 DocBind · 文档装订台")
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    wdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(wdc)
    bmp = gdi32.CreateCompatibleBitmap(wdc, width, height)
    old = gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)

    class BIH(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BI(ctypes.Structure):
        _fields_ = [("bmiHeader", BIH), ("bmiColors", wintypes.DWORD * 3)]

    info = BI()
    info.bmiHeader.biSize = ctypes.sizeof(BIH)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mdc, bmp, 0, height, buffer, ctypes.byref(info), 0)
    image = Image.frombuffer(
        "RGBA", (width, height), buffer, "raw", "BGRA", 0, 1
    ).convert("RGB")
    image.save(SHOTS / name, optimize=True)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, wdc)
    print("captured", name, image.size)


def main() -> None:
    pdfs = make_pdfs()
    docx = make_docx()

    ctk.set_appearance_mode("light")
    ctk.set_window_scaling(1.5)
    ctk.set_widget_scaling(1.5)
    app = DocBindApp()
    app.update()

    capture(app, "feature-empty.png")

    app._add_paths([str(path) for path in pdfs])
    app.update()
    capture(app, "feature-pdf.png")

    app.files.clear()
    app.output_touched = False
    app._refresh_all(force_output=True)
    app.update()
    app._add_paths([str(path) for path in docx])
    app.update()
    capture(app, "feature-word.png")

    # A finished merge, using only the neutral demo files.
    app.files.clear()
    app.output_touched = False
    app._refresh_all(force_output=True)
    app._add_paths([str(path) for path in pdfs[:3]])
    app.update()
    app.open_var.set(0)
    output = DEMO / "演示合集.pdf"
    output.unlink(missing_ok=True)
    app.output_dir = DEMO
    app._set_output_name(output.name)
    app.output_touched = True
    app._start_merge()
    deadline = time.time() + 30
    while app.merging and time.time() < deadline:
        app.update()
        time.sleep(0.1)
    app.update()
    if app._result is None:
        raise SystemExit(f"demo merge did not finish: {app.status_var.get()}")
    capture(app, "feature-done.png")
    app.destroy()


if __name__ == "__main__":
    main()
