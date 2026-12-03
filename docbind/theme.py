"""Visual tokens for DocBind's paper-and-ink workbench."""

from __future__ import annotations

from pathlib import Path
import sys

# Core palette. Ink and rice paper, with one cinnabar accent used sparingly.
INK = "#16292C"
INK_SOFT = "#244247"
INK_MUTED = "#50666A"
PAPER = "#F3EFE5"
PAPER_LIGHT = "#FAF7EF"
PAPER_DEEP = "#E8E1D2"
PANEL = "#ECE5D6"
LINE = "#D9D0BF"
THREAD = "#B7A98D"
CINNABAR = "#B4432E"
CINNABAR_DARK = "#943322"
CINNABAR_TINT = "#F0DCD4"
SUCCESS = "#2F6B57"
SUCCESS_TINT = "#DDE8DF"
MUTED = "#7A7C74"
WHITE = "#FFFDF8"

FONT_UI = "Microsoft YaHei UI"
FONT_SERIF = "Georgia"
FONT_MONO = "Consolas"


def font(size: int, weight: str = "normal", family: str = FONT_UI):
    return (family, size, weight)


def resource_path(name: str) -> Path:
    """Resolve a bundled asset both in source and in a PyInstaller build."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        candidate = Path(base) / "docbind" / "resources" / name
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent / "resources" / name
