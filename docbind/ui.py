"""DocBind's desktop interface: a paper-and-ink binding bench."""

from __future__ import annotations

import ctypes
import os
import queue
import re
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageOps
from tkinterdnd2 import DND_FILES
from tkinterdnd2.TkinterDnD import DnDWrapper
import tkinterdnd2

from . import __version__
from .core import (
    FileInfo,
    MergeCancelled,
    MergeError,
    MergeResult,
    human_size,
    inspect_file,
    merge_files,
    suggest_output,
)
from .settings import Preferences
from .theme import (
    CINNABAR,
    CINNABAR_DARK,
    CINNABAR_TINT,
    FONT_MONO,
    FONT_SERIF,
    INK,
    INK_MUTED,
    INK_SOFT,
    LINE,
    MUTED,
    PANEL,
    PAPER,
    PAPER_DEEP,
    PAPER_LIGHT,
    SUCCESS,
    SUCCESS_TINT,
    THREAD,
    WHITE,
    font,
    resource_path,
)

DROP_TINT = "#F8F3E9"
HOVER_TINT = "#EDE6D7"
NATURAL_CHUNK = re.compile(r"(\d+)")


def natural_key(path: Path) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in NATURAL_CHUNK.split(path.name)]


def ellipsize(text: str, limit: int = 32) -> str:
    if len(text) <= limit:
        return text
    suffix = Path(text).suffix
    if suffix and len(suffix) < 8 and text.lower().endswith(suffix.lower()):
        stem = text[: -len(suffix)]
        keep = limit - len(suffix) - 1
        return stem[: max(4, keep)] + "…" + suffix
    return text[: limit - 1] + "…"


def colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    red, green, blue = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return red | (green << 8) | (blue << 16)


def style_native_window(window) -> None:
    """Ask Windows 11 to paint the title bar in the app's paper palette."""
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        dark_off = ctypes.c_int(0)
        for attribute in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(dark_off), 4
            )
        for attribute, value in (
            (35, colorref(PAPER)),
            (36, colorref(INK)),
            (34, colorref(LINE)),
        ):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4
            )
    except Exception:
        pass


class ConfirmSheet(ctk.CTkToplevel):
    """A small modal confirmation that matches the app's paper palette."""

    def __init__(
        self,
        parent: "DocBindApp",
        title: str,
        message: str,
        confirm_text: str,
        on_confirm,
        *,
        danger: bool = True,
    ) -> None:
        super().__init__(parent)
        self._parent = parent
        self._on_confirm = on_confirm
        self.withdraw()
        self.title(title)
        self.configure(fg_color=PAPER)
        self.resizable(False, False)
        self.transient(parent)
        try:
            self.iconbitmap(default=str(resource_path("icon.ico")))
        except Exception:
            pass

        panel = ctk.CTkFrame(self, fg_color=PAPER, corner_radius=0)
        panel.pack(fill="both", expand=True, padx=28, pady=24)
        ctk.CTkLabel(
            panel,
            text=title,
            font=font(17, "bold"),
            text_color=INK,
            anchor="w",
        ).pack(fill="x")
        ctk.CTkLabel(
            panel,
            text=message,
            font=font(12),
            text_color=INK_MUTED,
            justify="left",
            anchor="w",
            wraplength=410,
        ).pack(fill="x", pady=(10, 22))

        actions = ctk.CTkFrame(panel, fg_color="transparent")
        actions.pack(fill="x", side="bottom")
        ctk.CTkButton(
            actions,
            text="取消",
            width=76,
            height=36,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            border_width=1,
            border_color=LINE,
            text_color=INK_MUTED,
            font=font(12),
            command=self._cancel,
        ).pack(side="right")
        ctk.CTkButton(
            actions,
            text=confirm_text,
            width=92,
            height=36,
            corner_radius=3,
            fg_color=CINNABAR if danger else INK,
            hover_color=CINNABAR_DARK if danger else INK_SOFT,
            text_color=PAPER_LIGHT,
            font=font(12, "bold"),
            command=self._confirm,
        ).pack(side="right", padx=(0, 10))

        self.geometry("470x210")
        self.update_idletasks()
        self._center()
        self.deiconify()
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _event: self._cancel())
        self.after(60, lambda: style_native_window(self))

    def _center(self) -> None:
        parent = self._parent
        scale = ctk.ScalingTracker.get_window_scaling(self)
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1:
            width = int(470 * scale)
        if height <= 1:
            height = int(210 * scale)
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _cancel(self) -> None:
        self.grab_release()
        self.destroy()

    def _confirm(self) -> None:
        callback = self._on_confirm
        self.grab_release()
        self.destroy()
        self._parent.after(10, callback)


class HelpSheet(ctk.CTkToplevel):
    def __init__(self, parent: "DocBindApp") -> None:
        super().__init__(parent)
        self.withdraw()
        self.title("使用说明")
        self.configure(fg_color=PAPER)
        self.resizable(False, False)
        self.transient(parent)
        try:
            self.iconbitmap(default=str(resource_path("icon.ico")))
        except Exception:
            pass

        body = ctk.CTkFrame(self, fg_color=PAPER)
        body.pack(fill="both", expand=True, padx=30, pady=(24, 18))
        ctk.CTkLabel(
            body, text="把散页装订成一本", font=font(20, "bold"), text_color=INK, anchor="w"
        ).pack(fill="x")
        ctk.CTkLabel(
            body,
            text="DocBind 只做一件事：按你排好的顺序，把同一种格式的文件合成一份。",
            font=font(11),
            text_color=INK_MUTED,
            anchor="w",
            wraplength=470,
        ).pack(fill="x", pady=(4, 16))

        steps = [
            ("1", "添加", "把 .docx 或 .pdf 拖进窗口，或点“选择文件”。可一次添加多份。"),
            ("2", "排序", "用每行右侧的 ↑ ↓ 调整顺序，从上到下就是成品的先后。"),
            ("3", "装订", "确认保存位置，按“开始装订”。Word 和 PDF 需要分开装订。"),
        ]
        for number, title, detail in steps:
            row = ctk.CTkFrame(body, fg_color="transparent")
            row.pack(fill="x", pady=7)
            badge = ctk.CTkLabel(
                row,
                text=number,
                width=24,
                height=24,
                corner_radius=12,
                fg_color=INK,
                text_color=PAPER_LIGHT,
                font=font(10, "bold", FONT_SERIF),
            )
            badge.pack(side="left", anchor="n")
            text_frame = ctk.CTkFrame(row, fg_color="transparent")
            text_frame.pack(side="left", fill="x", expand=True, padx=(12, 0))
            ctk.CTkLabel(
                text_frame, text=title, font=font(12, "bold"), text_color=INK, anchor="w"
            ).pack(fill="x")
            ctk.CTkLabel(
                text_frame,
                text=detail,
                font=font(10.5),
                text_color=INK_MUTED,
                justify="left",
                anchor="w",
                wraplength=430,
            ).pack(fill="x")

        ctk.CTkFrame(body, fg_color=LINE, height=1).pack(fill="x", pady=16)
        ctk.CTkLabel(
            body, text="格式说明", font=font(11, "bold"), text_color=INK, anchor="w"
        ).pack(fill="x")
        ctk.CTkLabel(
            body,
            text=(
                "Word：保留标题、正文样式、图片与表格；可选择每份之间另起一页。\n"
                "PDF：保留原页面、链接和已有书签，并可为每份文件生成一级书签。\n"
                "原文件不会被改动。遇到同名输出，会先询问是否替换。"
            ),
            font=font(10.5),
            text_color=INK_MUTED,
            justify="left",
            anchor="w",
            wraplength=470,
        ).pack(fill="x", pady=(6, 0))

        ctk.CTkFrame(body, fg_color=LINE, height=1).pack(fill="x", pady=14)
        ctk.CTkLabel(
            body,
            text="快捷键　Ctrl+O 添加文件　Ctrl+Shift+O 添加文件夹　Ctrl+Enter 开始装订",
            font=font(9.5),
            text_color=MUTED,
            anchor="w",
        ).pack(fill="x")

        footer = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=0)
        footer.pack(fill="x", side="bottom")
        ctk.CTkLabel(
            footer,
            text=f"DocBind {__version__} · 文件只在本机处理",
            font=font(9),
            text_color=MUTED,
        ).pack(side="left", padx=30, pady=12)
        ctk.CTkButton(
            footer,
            text="知道了",
            width=84,
            height=32,
            corner_radius=3,
            fg_color=INK,
            hover_color=INK_SOFT,
            text_color=PAPER_LIGHT,
            font=font(11, "bold"),
            command=self._close,
        ).pack(side="right", padx=24, pady=8)

        self.geometry("560x540")
        self.update_idletasks()
        scale = ctk.ScalingTracker.get_window_scaling(self)
        width = self.winfo_width()
        height = self.winfo_height()
        if width <= 1:
            width = int(560 * scale)
        if height <= 1:
            height = int(540 * scale)
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.deiconify()
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.bind("<Escape>", lambda _event: self._close())
        self.after(60, lambda: style_native_window(self))

    def _close(self) -> None:
        self.grab_release()
        self.destroy()


class DocBindApp(ctk.CTk, DnDWrapper):
    def __init__(self, initial_paths: list[str] | None = None) -> None:
        super().__init__()
        self.preferences = Preferences()
        self.files: list[FileInfo] = []
        self.merging = False
        self._closing = False
        self.cancel_event = threading.Event()
        self._ui_queue: queue.Queue = queue.Queue()
        self.output_touched = False
        self._setting_output = False
        self._thumb_cache: dict[tuple, ctk.CTkImage] = {}
        self._thumb_refs: list[ctk.CTkImage] = []
        self._row_action_buttons: list[ctk.CTkButton] = []
        self._error_after: str | None = None
        self._result: MergeResult | None = None
        self._base_status = "就绪 · 文件只在本机处理"
        self._last_dir = self.preferences.get("last_dir") or ""
        desktop = Path.home() / "Desktop"
        self.output_dir = (
            Path(self._last_dir)
            if self._last_dir and Path(self._last_dir).is_dir()
            else (desktop if desktop.is_dir() else Path.home())
        )

        self.title("合页 DocBind · 文档装订台")
        self.configure(fg_color=PAPER)
        self.minsize(1000, 630)
        self._place_window(1160, 720)
        try:
            self.iconbitmap(default=str(resource_path("icon.ico")))
        except Exception:
            pass
        try:
            self._window_icon = tk.PhotoImage(file=str(resource_path("icon.png")))
            self.iconphoto(True, self._window_icon)
        except Exception:
            pass

        self._build_topbar()
        self._build_statusbar()
        self._build_body()
        self._bind_events()
        self._enable_drag_and_drop()
        self._refresh_all(force_output=True)
        self.after(120, self._apply_titlebar_theme)
        if initial_paths:
            self.after(120, lambda: self._add_paths(initial_paths))
        self.after(50, self._drain_ui_queue)

    # ------------------------------------------------------------------ window

    def _place_window(self, width: int, height: int) -> None:
        # Tk reports the physical screen size once the process is DPI-aware,
        # while CustomTkinter scales the requested window dimensions.
        scale = ctk.ScalingTracker.get_window_scaling(self)
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        x = int(max(0, (screen_w - width * scale) / 2))
        y = int(max(0, (screen_h - height * scale) / 3))
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _apply_titlebar_theme(self) -> None:
        style_native_window(self)

    def _bind_events(self) -> None:
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Control-o>", lambda _event: self._choose_files())
        self.bind("<Control-O>", lambda _event: self._choose_folder())
        self.bind("<Control-Return>", lambda _event: self._start_merge())
        self.bind("<Escape>", lambda _event: self._cancel_merge())
        self.output_entry.bind("<KeyRelease>", self._on_output_key)
        self.output_entry.bind("<FocusOut>", lambda _event: self._refresh_output_hint())

    def _enable_drag_and_drop(self) -> None:
        try:
            tkinterdnd2.TkinterDnD.require(self)
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self._on_drop)
            self.dnd_bind("<<DropEnter>>", self._on_drag_enter)
            self.dnd_bind("<<DropLeave>>", self._on_drag_leave)
        except Exception:
            # Dragging remains a convenience; file pickers still work.
            pass

    # ------------------------------------------------------------------ chrome

    def _build_topbar(self) -> None:
        top = ctk.CTkFrame(self, height=74, fg_color=PAPER, corner_radius=0)
        top.pack(fill="x", side="top")
        top.pack_propagate(False)

        inner = ctk.CTkFrame(top, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=30)
        brand = ctk.CTkFrame(inner, fg_color="transparent")
        brand.pack(side="left", pady=16)

        icon_image = ctk.CTkImage(
            light_image=Image.open(resource_path("mark.png")), size=(38, 38)
        )
        self._brand_icon = icon_image
        ctk.CTkLabel(brand, image=icon_image, text="").pack(side="left", padx=(0, 12))
        ctk.CTkLabel(
            brand, text="合页", font=font(21, "bold"), text_color=INK
        ).pack(side="left", anchor="s", pady=(0, 1))
        ctk.CTkFrame(brand, width=1, height=20, fg_color=LINE).pack(
            side="left", padx=12, pady=(7, 0)
        )
        ctk.CTkLabel(
            brand, text="DocBind", font=font(12, "bold", FONT_SERIF), text_color=INK_MUTED
        ).pack(side="left", anchor="s", pady=(0, 2))
        ctk.CTkLabel(
            brand, text="文档装订台", font=font(10.5), text_color=MUTED
        ).pack(side="left", anchor="s", padx=(8, 0), pady=(0, 3))

        right = ctk.CTkFrame(inner, fg_color="transparent")
        right.pack(side="right", pady=16)
        ctk.CTkLabel(
            right, text=f"v{__version__}", font=font(9, family=FONT_MONO), text_color=THREAD
        ).pack(side="right", padx=(14, 0))
        ctk.CTkFrame(right, width=1, height=16, fg_color=LINE).pack(
            side="right", padx=(0, 14), pady=6
        )
        self.help_button = ctk.CTkButton(
            right,
            text="使用说明",
            width=66,
            height=28,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=INK_MUTED,
            font=font(10.5),
            command=self._show_help,
        )
        self.help_button.pack(side="right")

        ctk.CTkFrame(self, height=1, fg_color=LINE, corner_radius=0).pack(fill="x")

    def _build_body(self) -> None:
        self.body = ctk.CTkFrame(self, fg_color=PAPER, corner_radius=0)
        self.body.pack(fill="both", expand=True, padx=30, pady=(18, 12))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_columnconfigure(1, minsize=350)
        self.body.grid_rowconfigure(0, weight=1)

        self.left = ctk.CTkFrame(self.body, fg_color=PAPER, corner_radius=0)
        self.left.grid(row=0, column=0, sticky="nsew")
        self.left.grid_rowconfigure(2, weight=1)
        self.left.grid_columnconfigure(0, weight=1)
        self._build_left_header()
        self._build_drop_zone()
        self._build_file_list()
        self._build_left_footer()

        self.right = ctk.CTkFrame(self.body, fg_color=PANEL, corner_radius=0)
        self.right.grid(row=0, column=1, sticky="nsew", padx=(26, 0))
        self._build_right_panel()

    def _build_statusbar(self) -> None:
        wrapper = ctk.CTkFrame(self, fg_color=PAPER, corner_radius=0, height=38)
        wrapper.pack(fill="x", side="bottom")
        wrapper.pack_propagate(False)
        ctk.CTkFrame(wrapper, height=1, fg_color=LINE, corner_radius=0).pack(fill="x")
        bar = ctk.CTkFrame(wrapper, fg_color=PAPER, corner_radius=0)
        bar.pack(fill="both", expand=True, padx=30)
        self.status_dot = ctk.CTkLabel(
            bar, text="●", font=font(7), text_color=SUCCESS, width=12
        )
        self.status_dot.pack(side="left", pady=(2, 0))
        self.status_var = tk.StringVar(value=self._base_status)
        ctk.CTkLabel(
            bar, textvariable=self.status_var, font=font(9.5), text_color=MUTED
        ).pack(side="left", padx=(2, 0))
        ctk.CTkLabel(
            bar,
            text="Ctrl+O 添加　Ctrl+Enter 装订",
            font=font(9),
            text_color=THREAD,
        ).pack(side="right")

    # ------------------------------------------------------------------- left

    def _build_left_header(self) -> None:
        header = ctk.CTkFrame(self.left, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew")
        title_row = ctk.CTkFrame(header, fg_color="transparent")
        title_row.pack(fill="x")
        ctk.CTkLabel(
            title_row, text="装订顺序", font=font(17, "bold"), text_color=INK
        ).pack(side="left")
        self.count_label = ctk.CTkLabel(
            title_row,
            text="0 份",
            width=42,
            height=21,
            corner_radius=10,
            fg_color=PAPER_DEEP,
            text_color=INK_MUTED,
            font=font(9, family=FONT_MONO),
        )
        self.count_label.pack(side="left", padx=(10, 0), pady=(4, 0))
        self.clear_button = ctk.CTkButton(
            title_row,
            text="清空",
            width=46,
            height=24,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=MUTED,
            font=font(9.5),
            command=self._clear_all,
        )
        self.clear_button.pack(side="right", pady=(2, 0))
        ctk.CTkLabel(
            header,
            text="从上到下，就是装订后的先后顺序。",
            font=font(10.5),
            text_color=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

    def _build_drop_zone(self) -> None:
        self.drop_zone = ctk.CTkFrame(
            self.left,
            fg_color=DROP_TINT,
            corner_radius=4,
            border_width=1,
            border_color=THREAD,
            height=252,
        )
        self.drop_zone.grid(row=1, column=0, sticky="ew", pady=(14, 12))
        self.drop_zone.grid_propagate(False)
        self.drop_content = ctk.CTkFrame(self.drop_zone, fg_color="transparent")
        self.drop_content.pack(fill="both", expand=True)

    def _render_drop_zone(self) -> None:
        for child in self.drop_content.winfo_children():
            child.destroy()
        has_files = bool(self.files)
        if has_files:
            self.left.grid_rowconfigure(1, weight=0)
            self.left.grid_rowconfigure(2, weight=1)
            self.drop_zone.grid_configure(row=1, rowspan=1, sticky="ew", pady=(10, 8))
            self.drop_zone.configure(height=58)
            row = ctk.CTkFrame(self.drop_content, fg_color="transparent")
            row.pack(fill="both", expand=True, padx=16)
            plus = ctk.CTkLabel(
                row,
                text="+",
                width=22,
                height=22,
                corner_radius=11,
                fg_color=PAPER_DEEP,
                text_color=INK_MUTED,
                font=font(13, "bold"),
            )
            plus.pack(side="left")
            ctk.CTkLabel(
                row,
                text="拖入更多文件",
                font=font(10.5),
                text_color=INK_MUTED,
            ).pack(side="left", padx=(9, 0))
            ctk.CTkButton(
                row,
                text="选择文件",
                width=66,
                height=26,
                corner_radius=3,
                fg_color="transparent",
                hover_color=PAPER_DEEP,
                text_color=CINNABAR,
                font=font(10),
                command=self._choose_files,
            ).pack(side="right")
            return

        self.left.grid_rowconfigure(1, weight=1)
        self.left.grid_rowconfigure(2, weight=0)
        self.drop_zone.grid_configure(row=1, rowspan=2, sticky="nsew", pady=(14, 14))
        self.drop_zone.configure(height=252)
        center = ctk.CTkFrame(self.drop_content, fg_color="transparent")
        center.place(relx=0.5, rely=0.5, anchor="center")
        stack = Image.open(resource_path("loose_stack.png"))
        image = ctk.CTkImage(light_image=stack, size=(186, 129))
        self._drop_image = image
        ctk.CTkLabel(center, image=image, text="").pack(pady=(0, 2))
        ctk.CTkLabel(
            center,
            text="把待装订的文件拖到这里",
            font=font(15.5, "bold"),
            text_color=INK,
        ).pack()
        ctk.CTkLabel(
            center,
            text="支持 Word（.docx）和 PDF，可一次添加多份",
            font=font(10),
            text_color=MUTED,
        ).pack(pady=(4, 12))
        buttons = ctk.CTkFrame(center, fg_color="transparent")
        buttons.pack()
        ctk.CTkButton(
            buttons,
            text="选择文件",
            width=104,
            height=32,
            corner_radius=3,
            fg_color=INK,
            hover_color=INK_SOFT,
            text_color=PAPER_LIGHT,
            font=font(10.5, "bold"),
            command=self._choose_files,
        ).pack(side="left")
        ctk.CTkButton(
            buttons,
            text="选择文件夹",
            width=96,
            height=32,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            border_width=1,
            border_color=LINE,
            text_color=INK_MUTED,
            font=font(10),
            command=self._choose_folder,
        ).pack(side="left", padx=(8, 0))

    def _build_file_list(self) -> None:
        self.list_frame = ctk.CTkScrollableFrame(
            self.left,
            fg_color=PAPER,
            corner_radius=0,
            scrollbar_button_color=THREAD,
            scrollbar_button_hover_color=CINNABAR,
            scrollbar_fg_color=PAPER,
        )
        self.list_frame.grid(row=2, column=0, sticky="nsew")

    def _build_left_footer(self) -> None:
        self.footer = ctk.CTkFrame(self.left, fg_color="transparent", height=42)
        self.footer.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        self.footer.grid_propagate(False)
        self.footer.grid_columnconfigure(0, weight=1)
        self.total_var = tk.StringVar(value="共 0 份")
        ctk.CTkLabel(
            self.footer,
            textvariable=self.total_var,
            font=font(9.5),
            text_color=MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.folder_button = ctk.CTkButton(
            self.footer,
            text="文件夹",
            width=58,
            height=30,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=MUTED,
            font=font(9.5),
            command=self._choose_folder,
        )
        self.folder_button.grid(row=0, column=1, padx=(0, 6))
        self.add_button = ctk.CTkButton(
            self.footer,
            text="＋ 添加文件",
            width=92,
            height=30,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            border_width=1,
            border_color=INK,
            text_color=INK,
            font=font(9.5, "bold"),
            command=self._choose_files,
        )
        self.add_button.grid(row=0, column=2)

    # ------------------------------------------------------------------ right

    def _build_right_panel(self) -> None:
        self.right.grid_columnconfigure(0, weight=1)
        self.right.grid_rowconfigure(0, weight=1)

        content = ctk.CTkFrame(self.right, fg_color=PANEL, corner_radius=0)
        content.grid(row=0, column=0, sticky="nsew", padx=(24, 24), pady=(18, 0))
        content.grid_columnconfigure(0, weight=1)
        self.right_content = content

        head = ctk.CTkFrame(content, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            head, text="输出设置", font=font(16, "bold"), text_color=INK, anchor="w"
        ).pack(fill="x")
        ctk.CTkLabel(
            head,
            text="装订完成后保存为一份新文件。",
            font=font(9.5),
            text_color=MUTED,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        self.error_slot = ctk.CTkFrame(content, fg_color=CINNABAR_TINT, corner_radius=3)
        self.error_label = ctk.CTkLabel(
            self.error_slot,
            text="",
            font=font(9.5),
            text_color=CINNABAR_DARK,
            justify="left",
            anchor="w",
            wraplength=292,
        )
        self.error_label.pack(fill="x", padx=10, pady=8)

        self.output_section = ctk.CTkFrame(content, fg_color="transparent")
        self.output_section.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.output_section.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self.output_section,
            text="保存为",
            font=font(9.5, "bold"),
            text_color=INK_MUTED,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 5))
        self.output_var = tk.StringVar(value="")
        self.output_entry = ctk.CTkEntry(
            self.output_section,
            textvariable=self.output_var,
            height=37,
            corner_radius=3,
            fg_color=PAPER_LIGHT,
            border_color=LINE,
            border_width=1,
            text_color=INK,
            font=font(9.5),
        )
        self.output_entry.grid(row=1, column=0, sticky="ew")
        self.browse_button = ctk.CTkButton(
            self.output_section,
            text="浏览",
            width=54,
            height=37,
            corner_radius=3,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            border_width=1,
            border_color=LINE,
            text_color=INK_MUTED,
            font=font(10),
            command=self._browse_output,
        )
        self.browse_button.grid(row=1, column=1, padx=(8, 0))
        self.output_hint = ctk.CTkLabel(
            self.output_section,
            text="",
            font=font(8.5),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=292,
        )
        self.output_hint.grid(row=2, column=0, columnspan=2, sticky="w", pady=(5, 0))

        ctk.CTkFrame(content, fg_color=LINE, height=1).grid(
            row=3, column=0, sticky="ew", pady=(10, 0)
        )

        options = ctk.CTkFrame(content, fg_color="transparent")
        options.grid(row=4, column=0, sticky="ew", pady=(9, 0))
        ctk.CTkLabel(
            options, text="装订选项", font=font(10.5, "bold"), text_color=INK, anchor="w"
        ).pack(fill="x", pady=(0, 2))

        self.pagebreak_var = tk.IntVar(
            value=1 if self.preferences.get("page_break") else 0
        )
        self.pagebreak_row, self.pagebreak_switch, self.pagebreak_title, self.pagebreak_desc = (
            self._option_row(
                options,
                "每份之间另起一页",
                "仅对 Word 有效；PDF 每份文件天然分页。",
                self.pagebreak_var,
                self._on_pagebreak_toggle,
            )
        )
        self.bookmarks_var = tk.IntVar(
            value=1 if self.preferences.get("bookmarks") else 0
        )
        self.bookmarks_row, self.bookmarks_switch, self.bookmarks_title, self.bookmarks_desc = (
            self._option_row(
                options,
                "生成 PDF 书签",
                "按文件名生成一级书签，并保留原有目录。",
                self.bookmarks_var,
                self._on_bookmarks_toggle,
            )
        )
        self.open_var = tk.IntVar(value=1 if self.preferences.get("open_after") else 0)
        self.open_row, self.open_switch, self.open_title, self.open_desc = self._option_row(
            options,
            "完成后打开文件",
            "装订成功后直接打开成品。",
            self.open_var,
            self._on_open_toggle,
        )

        ctk.CTkFrame(content, fg_color=LINE, height=1).grid(
            row=5, column=0, sticky="ew", pady=(8, 0)
        )

        self.summary = ctk.CTkFrame(
            content,
            fg_color=PAPER_LIGHT,
            corner_radius=3,
            border_width=1,
            border_color=LINE,
        )
        self.summary.grid(row=6, column=0, sticky="ew", pady=(12, 0))
        self.summary.grid_columnconfigure(0, weight=1)
        self.summary_main_var = tk.StringVar(value="— · 0 份")
        self.summary_sub_var = tk.StringVar(value="添加文件后显示预计页数与大小")
        ctk.CTkLabel(
            self.summary,
            text="装订内容",
            font=font(9, "bold"),
            text_color=INK_MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(7, 0))
        ctk.CTkLabel(
            self.summary,
            textvariable=self.summary_main_var,
            font=font(9.5, "bold"),
            text_color=INK,
            anchor="e",
        ).grid(row=0, column=1, sticky="e", padx=12, pady=(7, 0))
        ctk.CTkLabel(
            self.summary,
            textvariable=self.summary_sub_var,
            font=font(8.5),
            text_color=MUTED,
            anchor="e",
        ).grid(row=1, column=0, columnspan=2, sticky="e", padx=12, pady=(0, 7))

        # Bottom actions live outside the scrolling settings area.
        self.bottom = ctk.CTkFrame(self.right, fg_color=PANEL, corner_radius=0)
        self.bottom.grid(row=1, column=0, sticky="ew", padx=(24, 24), pady=(8, 12))
        self.bottom.grid_columnconfigure(0, weight=1)

        self.progress_frame = ctk.CTkFrame(self.bottom, fg_color=PANEL, corner_radius=0)
        self.progress_frame.grid_columnconfigure(0, weight=1)
        self.progress_var = tk.StringVar(value="")
        ctk.CTkLabel(
            self.progress_frame,
            textvariable=self.progress_var,
            font=font(9),
            text_color=INK_MUTED,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.cancel_button = ctk.CTkButton(
            self.progress_frame,
            text="取消",
            width=38,
            height=20,
            corner_radius=2,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=CINNABAR,
            font=font(9),
            command=self._cancel_merge,
        )
        self.cancel_button.grid(row=0, column=1, sticky="e")
        self.progress_bar = ctk.CTkProgressBar(
            self.progress_frame,
            height=3,
            corner_radius=0,
            fg_color=PAPER_DEEP,
            progress_color=CINNABAR,
        )
        self.progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 8))
        self.progress_bar.set(0)

        self.cta = ctk.CTkButton(
            self.bottom,
            text="开始装订",
            height=47,
            corner_radius=3,
            fg_color=CINNABAR,
            hover_color=CINNABAR_DARK,
            text_color=PAPER_LIGHT,
            text_color_disabled="#6F6A60",
            font=font(14, "bold"),
            command=self._start_merge,
        )
        self.cta.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self.cta_hint = ctk.CTkLabel(
            self.bottom,
            text="Ctrl + Enter",
            font=font(8.5),
            text_color=THREAD,
        )
        self.cta_hint.grid(row=2, column=0)

        self.success_row = ctk.CTkFrame(self.bottom, fg_color="transparent")
        self.success_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            self.success_row,
            text="✓ 已装订",
            font=font(9, "bold"),
            text_color=SUCCESS,
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.open_file_button = ctk.CTkButton(
            self.success_row,
            text="打开文件",
            width=58,
            height=19,
            corner_radius=2,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=SUCCESS,
            font=font(8.5),
            command=lambda: self._open_path(self._result.output) if self._result else None,
        )
        self.open_file_button.grid(row=0, column=1, padx=(2, 2))
        self.open_folder_button = ctk.CTkButton(
            self.success_row,
            text="打开文件夹",
            width=70,
            height=19,
            corner_radius=2,
            fg_color="transparent",
            hover_color=PAPER_DEEP,
            text_color=SUCCESS,
            font=font(8.5),
            command=lambda: self._open_path(self._result.output.parent) if self._result else None,
        )
        self.open_folder_button.grid(row=0, column=2)

        self._render_summary()

    def _option_row(self, parent, title, description, variable, command):
        row = ctk.CTkFrame(parent, fg_color="transparent", height=38)
        row.pack(fill="x", pady=(2, 0))
        row.pack_propagate(False)
        text_frame = ctk.CTkFrame(row, fg_color="transparent")
        text_frame.pack(side="left", fill="both", expand=True)
        title_label = ctk.CTkLabel(
            text_frame, text=title, font=font(10.5), text_color=INK, anchor="w"
        )
        title_label.pack(fill="x")
        desc_label = ctk.CTkLabel(
            text_frame,
            text=description,
            font=font(8.5),
            text_color=MUTED,
            anchor="w",
            justify="left",
            wraplength=255,
        )
        desc_label.pack(fill="x")
        switch = ctk.CTkSwitch(
            row,
            text="",
            width=36,
            height=18,
            switch_width=34,
            switch_height=17,
            corner_radius=9,
            border_width=0,
            fg_color=LINE,
            progress_color=CINNABAR,
            button_color=PAPER_LIGHT,
            button_hover_color=WHITE,
            variable=variable,
            onvalue=1,
            offvalue=0,
            command=command,
        )
        switch.pack(side="right", padx=(10, 0))
        return row, switch, title_label, desc_label

    # ------------------------------------------------------------------ render

    def _render_file_list(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._thumb_refs.clear()
        self._row_action_buttons.clear()
        if not self.files:
            self.list_frame.grid_remove()
            self.footer.grid_remove()
            return

        self.list_frame.grid()
        self.footer.grid()
        for index, info in enumerate(self.files):
            self._render_row(index, info)

    def _render_row(self, index: int, info: FileInfo) -> None:
        row = ctk.CTkFrame(
            self.list_frame,
            fg_color=PAPER,
            corner_radius=0,
            height=78,
        )
        row.pack(fill="x")
        row.grid_propagate(False)
        row.grid_columnconfigure(2, weight=1)

        gutter = ctk.CTkFrame(row, fg_color="transparent", width=44, height=78)
        gutter.grid(row=0, column=0, sticky="ns")
        gutter.grid_propagate(False)
        if len(self.files) == 1:
            line_place = None
        elif index == 0:
            line_place = {"rely": 0.5, "relheight": 0.5}
        elif index == len(self.files) - 1:
            line_place = {"rely": 0.0, "relheight": 0.5}
        else:
            line_place = {"rely": 0.0, "relheight": 1.0}
        if line_place is not None:
            ctk.CTkFrame(gutter, width=2, fg_color=THREAD, corner_radius=0).place(
                relx=0.5,
                anchor="n",
                **line_place,
            )
        badge = ctk.CTkFrame(
            gutter,
            width=30,
            height=30,
            corner_radius=15,
            fg_color=PAPER,
            border_width=1,
            border_color=THREAD,
        )
        badge.place(relx=0.5, rely=0.5, anchor="center")
        ctk.CTkLabel(
            badge,
            text=f"{index + 1:02d}",
            fg_color="transparent",
            text_color=INK_MUTED,
            font=font(9, "bold", FONT_SERIF),
        ).place(relx=0.5, rely=0.5, anchor="center")

        thumb = ctk.CTkLabel(row, text="", image=self._thumbnail_for(info), width=46, height=60)
        thumb.grid(row=0, column=1, padx=(0, 11), pady=9)

        detail = ctk.CTkFrame(row, fg_color="transparent", height=56)
        detail.grid(row=0, column=2, sticky="nsew", pady=(12, 8))
        detail.grid_propagate(False)
        detail.grid_columnconfigure(0, weight=1)
        name = ctk.CTkLabel(
            detail,
            text=ellipsize(info.path.name, 34),
            font=font(11.5, "bold"),
            text_color=INK,
            anchor="w",
        )
        name.grid(row=0, column=0, sticky="ew")
        meta = ctk.CTkFrame(detail, fg_color="transparent")
        meta.grid(row=1, column=0, sticky="w", pady=(5, 0))
        tag_color = CINNABAR_TINT if info.kind == "pdf" else "#DCE7E8"
        tag_text = CINNABAR if info.kind == "pdf" else INK_SOFT
        ctk.CTkLabel(
            meta,
            text=info.kind_label.upper(),
            width=38,
            height=17,
            corner_radius=2,
            fg_color=tag_color,
            text_color=tag_text,
            font=font(7.5, "bold", FONT_MONO),
        ).pack(side="left")
        ctk.CTkLabel(
            meta,
            text=f"{info.pages_label} · {human_size(info.size)}",
            font=font(8.5),
            text_color=MUTED,
        ).pack(side="left", padx=(7, 0))

        actions = ctk.CTkFrame(row, fg_color="transparent")
        actions.grid(row=0, column=3, sticky="e", padx=(8, 4))
        for symbol, delta, enabled in (
            ("↑", -1, index > 0),
            ("↓", 1, index < len(self.files) - 1),
        ):
            button = ctk.CTkButton(
                actions,
                text=symbol,
                width=25,
                height=25,
                corner_radius=3,
                fg_color="transparent",
                hover_color=PAPER_DEEP,
                text_color=INK_MUTED if enabled else LINE,
                font=font(11),
                state="normal" if enabled else "disabled",
                command=lambda d=delta, i=index: self._move_file(i, d),
            )
            button.pack(side="left")
            self._row_action_buttons.append(button)
        remove = ctk.CTkButton(
            actions,
            text="✕",
            width=25,
            height=25,
            corner_radius=3,
            fg_color="transparent",
            hover_color=CINNABAR_TINT,
            text_color=MUTED,
            font=font(9),
            command=lambda i=index: self._remove_file(i),
        )
        remove.pack(side="left")
        self._row_action_buttons.append(remove)

        ctk.CTkFrame(row, height=1, fg_color=LINE, corner_radius=0).place(
            relx=0, rely=1.0, relwidth=1, anchor="sw"
        )
        for widget in (row, gutter, badge, thumb, detail, name, meta, actions):
            widget.bind("<Button-1>", lambda _event, p=info.path: self._show_path(p))
            widget.bind("<Enter>", lambda _event, p=info.path: self._show_path(p))
        row.bind("<Leave>", lambda _event: self._restore_status())

    def _thumbnail_for(self, info: FileInfo) -> ctk.CTkImage:
        try:
            stat = info.path.stat()
        except OSError:
            stat = None
        key = (str(info.path), info.kind, stat.st_mtime_ns if stat else 0)
        cached = self._thumb_cache.get(key)
        if cached is not None:
            self._thumb_refs.append(cached)
            return cached

        canvas = Image.new("RGB", (88, 116), (246, 241, 230))
        try:
            if info.kind == "pdf":
                import pymupdf

                document = pymupdf.open(info.path)
                try:
                    page = document[0]
                    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.7, 1.7), alpha=False)
                    preview = Image.frombytes(
                        "RGB", (pixmap.width, pixmap.height), pixmap.samples
                    )
                finally:
                    document.close()
            else:
                preview = Image.open(resource_path("word_thumb.png")).convert("RGB")
            fitted = ImageOps.contain(preview, (80, 108), Image.Resampling.LANCZOS)
            canvas.paste(
                fitted,
                ((88 - fitted.width) // 2, (116 - fitted.height) // 2),
            )
            draw = ImageDraw.Draw(canvas)
            draw.rectangle((1, 1, 86, 114), outline=(214, 204, 187), width=1)
        except Exception:
            preview = Image.open(resource_path("pdf_thumb.png")).convert("RGB")
            fitted = ImageOps.contain(preview, (80, 108), Image.Resampling.LANCZOS)
            canvas.paste(fitted, ((88 - fitted.width) // 2, (116 - fitted.height) // 2))

        image = ctk.CTkImage(light_image=canvas, size=(44, 58))
        self._thumb_cache[key] = image
        self._thumb_refs.append(image)
        return image

    def _render_summary(self) -> None:
        kind = self._batch_kind()
        if not self.files:
            self.summary_main_var.set("— · 0 份")
            self.summary_sub_var.set("添加文件后显示预计页数与大小")
        else:
            format_label = {"pdf": "PDF", "docx": "Word"}.get(kind, "混合")
            self.summary_main_var.set(f"{format_label} · {len(self.files)} 份")
            self.summary_sub_var.set(
                f"{self._pages_text()} · {human_size(sum(info.size for info in self.files))}"
            )
        total = f"共 {len(self.files)} 份"
        if self.files:
            total += f" · {self._pages_text()} · {human_size(sum(i.size for i in self.files))}"
        self.total_var.set(total)
        self.count_label.configure(text=f"{len(self.files)} 份")
        self.clear_button.configure(state="normal" if self.files else "disabled")

    def _pages_text(self) -> str:
        if not self.files:
            return "—"
        if any(info.pages is None for info in self.files):
            return "页数未知"
        total = sum(info.pages or 0 for info in self.files)
        approximate = any(info.pages_approximate for info in self.files) or self._batch_kind() == "docx"
        return f"{'约 ' if approximate else ''}{total} 页"

    def _refresh_all(self, force_output: bool = False) -> None:
        self._render_drop_zone()
        self._render_file_list()
        self._render_summary()
        self._refresh_options()
        self._refresh_output(force=force_output)
        self._refresh_cta()
        if not self.files:
            self._hide_result()

    def _refresh_options(self) -> None:
        kind = self._batch_kind()

        def style(switch: ctk.CTkSwitch, enabled: bool) -> None:
            switch.configure(
                state="normal" if enabled else "disabled",
                progress_color=CINNABAR if enabled else "#D6CCB9",
                button_color=PAPER_LIGHT if enabled else "#F0EADD",
            )

        if kind == "pdf":
            style(self.pagebreak_switch, False)
            self.pagebreak_title.configure(text_color=MUTED)
            self.pagebreak_desc.configure(text="PDF 每份文件天然分页，无需设置。")
            style(self.bookmarks_switch, True)
            self.bookmarks_title.configure(text_color=INK)
            self.bookmarks_desc.configure(text="按文件名生成一级书签，并保留原有目录。")
        elif kind == "docx":
            style(self.pagebreak_switch, True)
            self.pagebreak_title.configure(text_color=INK)
            self.pagebreak_desc.configure(text="仅对 Word 有效；每份文档从新页开始。")
            style(self.bookmarks_switch, False)
            self.bookmarks_title.configure(text_color=MUTED)
            self.bookmarks_desc.configure(text="Word 不支持 PDF 书签。")
        else:
            for switch, title in (
                (self.pagebreak_switch, self.pagebreak_title),
                (self.bookmarks_switch, self.bookmarks_title),
            ):
                style(switch, False)
                title.configure(text_color=MUTED)

    def _refresh_output(self, force: bool = False) -> None:
        if not self.files:
            self._set_output_name("文档合集.pdf")
            self.output_touched = False
            self.output_hint.configure(text="添加文件后会自动生成文件名。", text_color=MUTED)
            return
        kind = self._batch_kind()
        suffix = ".pdf" if kind != "docx" else ".docx"
        if force or not self.output_touched:
            directory = self.files[0].path.parent
            suggestion = suggest_output(self.files, directory=directory)
            self.output_dir = suggestion.parent
            self._set_output_name(suggestion.name)
            self.output_touched = False
        elif kind in ("pdf", "docx"):
            current = Path(self.output_var.get().strip())
            if current.suffix.lower() != suffix:
                path = self._output_path_unchecked().with_suffix(suffix)
                self.output_dir = path.parent
                self._set_output_name(path.name)
        self._refresh_output_hint()

    def _set_output_name(self, name: str) -> None:
        self._setting_output = True
        self.output_var.set(name)
        self._setting_output = False

    def _output_path_unchecked(self) -> Path:
        raw = self.output_var.get().strip().strip('"')
        path = Path(os.path.expandvars(raw)).expanduser()
        if not path.is_absolute():
            path = self.output_dir / path
        return path

    def _refresh_output_hint(self) -> None:
        if not self.files:
            return
        raw = self.output_var.get().strip().strip('"')
        if not raw:
            self.output_hint.configure(text="还没有填写文件名。", text_color=CINNABAR)
            return
        path = self._output_path_unchecked()
        if any(char in path.name for char in '<>:"/\\|?*') or path.name.endswith((" ", ".")):
            self.output_hint.configure(text="文件名包含 Windows 不支持的字符。", text_color=CINNABAR)
            return
        if self._result is not None and path == self._result.output:
            self.output_hint.configure(text=f"已保存到 {path.parent}", text_color=SUCCESS)
        elif path.exists():
            self.output_hint.configure(
                text=f"同名文件已存在 · 保存到 {path.parent}", text_color=CINNABAR
            )
        else:
            self.output_hint.configure(text=f"保存到 {path.parent}", text_color=MUTED)

    def _refresh_cta(self) -> None:
        if self.merging:
            self.cta.configure(state="disabled", text="正在装订…")
            return
        if not self.files:
            self.cta.configure(state="disabled", text="先添加文件", fg_color="#C9BEB0")
            self.cta_hint.configure(text="支持 .docx 和 .pdf")
            return
        if self._batch_kind() is None:
            self.cta.configure(state="disabled", text="请统一文件格式", fg_color="#C9BEB0")
            self.cta_hint.configure(text="Word 与 PDF 需要分开装订")
            return
        self.cta.configure(
            state="normal",
            text="再次装订" if self._result else "开始装订",
            fg_color=CINNABAR,
        )
        self.cta_hint.configure(text="Ctrl + Enter")

    # ------------------------------------------------------------------ actions

    def _batch_kind(self) -> str | None:
        kinds = {info.kind for info in self.files}
        return kinds.pop() if len(kinds) == 1 else None

    def _choose_files(self) -> None:
        if self.merging:
            return
        paths = filedialog.askopenfilenames(
            parent=self,
            title="选择要装订的文件",
            initialdir=self._initial_dir(),
            filetypes=(("Word 与 PDF", "*.docx *.pdf"), ("Word 文档", "*.docx"), ("PDF 文档", "*.pdf")),
        )
        if paths:
            self._add_paths(paths)

    def _choose_folder(self) -> None:
        if self.merging:
            return
        folder = filedialog.askdirectory(parent=self, title="选择包含文档的文件夹", initialdir=self._initial_dir())
        if folder:
            self._add_paths([folder])

    def _initial_dir(self) -> str:
        if self.files:
            return str(self.files[0].path.parent)
        if self._last_dir and Path(self._last_dir).is_dir():
            return self._last_dir
        desktop = Path.home() / "Desktop"
        return str(desktop if desktop.is_dir() else Path.home())

    def _add_paths(self, raw_paths) -> None:
        if self.merging:
            return
        candidates: list[Path] = []
        for raw in raw_paths:
            path = Path(raw).expanduser()
            if path.is_dir():
                try:
                    found = sorted(
                        [
                            item
                            for item in path.iterdir()
                            if item.is_file() and item.suffix.lower() in {".pdf", ".docx"}
                        ],
                        key=natural_key,
                    )
                except OSError:
                    found = []
                if not found:
                    self._flash_error(f"文件夹里没有 Word 或 PDF：{path.name}")
                    continue
                candidates.extend(found)
            else:
                candidates.append(path)

        known = {os.path.normcase(str(info.path.resolve())) for info in self.files}
        added = 0
        skipped = 0
        errors: list[str] = []
        for path in candidates:
            try:
                resolved = path.resolve()
            except OSError:
                resolved = path
            key = os.path.normcase(str(resolved))
            if key in known:
                skipped += 1
                continue
            try:
                info = inspect_file(resolved)
            except MergeError as exc:
                errors.append(str(exc))
                continue
            self.files.append(info)
            known.add(key)
            added += 1

        if added:
            self._hide_result()
            self._refresh_all(force_output=not self.output_touched)
            self._last_dir = str(self.files[0].path.parent)
            if self._batch_kind() is None and len(self.files) > 1:
                self._flash_error("Word 与 PDF 已加入列表，但它们需要分开装订。")
            else:
                self._set_status(f"已添加 {added} 份文件", "success")
        if errors:
            self._flash_error(errors[0] if len(errors) == 1 else f"{errors[0]}（另有 {len(errors) - 1} 个文件无法读取）")
        elif skipped and not added:
            self._set_status(f"已跳过 {skipped} 个重复文件")
        self._refresh_output_hint()

    def _on_drop(self, event) -> None:
        try:
            raw = self.tk.splitlist(event.data)
        except Exception:
            raw = [event.data]
        self._on_drag_leave(event)
        self._add_paths(raw)

    def _on_drag_enter(self, _event=None) -> None:
        if not self.merging:
            self.drop_zone.configure(border_color=CINNABAR)
            self._set_status("松开鼠标，把文件加入装订列表", "busy")

    def _on_drag_leave(self, _event=None) -> None:
        self.drop_zone.configure(border_color=THREAD)
        self._restore_status()

    def _move_file(self, index: int, delta: int) -> None:
        if self.merging:
            return
        target = index + delta
        if 0 <= target < len(self.files):
            self.files[index], self.files[target] = self.files[target], self.files[index]
            self._hide_result()
            self._refresh_all()
            self._set_status(f"已调整为第 {target + 1} 位", "success")

    def _remove_file(self, index: int) -> None:
        if self.merging or not (0 <= index < len(self.files)):
            return
        removed = self.files.pop(index)
        self._hide_result()
        self._refresh_all()
        self._set_status(f"已移除 {ellipsize(removed.path.name, 26)}")

    def _clear_all(self) -> None:
        if self.merging or not self.files:
            return

        def clear() -> None:
            self.files.clear()
            self.output_touched = False
            self._hide_result()
            self._refresh_all(force_output=True)
            self._set_status("列表已清空")

        ConfirmSheet(
            self,
            "清空装订列表？",
            f"列表中的 {len(self.files)} 份文件不会被删除，只是从装订顺序中移除。",
            "清空",
            clear,
        )

    def _show_path(self, path: Path) -> None:
        self.status_var.set(str(path))

    def _restore_status(self) -> None:
        if self.merging:
            return
        self.status_var.set(self._base_status)
        self.status_dot.configure(text_color=SUCCESS)

    def _set_status(self, text: str, tone: str = "normal") -> None:
        self.status_var.set(text)
        self.status_dot.configure(
            text_color={"success": SUCCESS, "busy": CINNABAR, "error": CINNABAR}.get(tone, MUTED)
        )

    def _flash_error(self, message: str) -> None:
        self.error_label.configure(text=message)
        self.error_slot.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.output_section.grid_configure(pady=(10, 0))
        if self._error_after:
            try:
                self.after_cancel(self._error_after)
            except Exception:
                pass
        self._error_after = self.after(10000, self._hide_error)
        self._set_status(message, "error")

    def _hide_error(self) -> None:
        self.error_slot.grid_remove()
        self.output_section.grid_configure(pady=(12, 0))
        self._error_after = None

    def _on_output_key(self, event) -> None:
        if event.keysym in {
            "Left",
            "Right",
            "Up",
            "Down",
            "Home",
            "End",
            "Tab",
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Escape",
        }:
            return
        if not self._setting_output:
            self.output_touched = True
        self._refresh_output_hint()

    def _browse_output(self) -> None:
        if self.merging or not self.files:
            return
        kind = self._batch_kind()
        suffix = ".pdf" if kind != "docx" else ".docx"
        current = self._output_path_unchecked()
        path = filedialog.asksaveasfilename(
            parent=self,
            title="保存装订后的文件",
            initialdir=str(current.parent if current.parent.is_dir() else self._initial_dir()),
            initialfile=current.name,
            defaultextension=suffix,
            filetypes=(("PDF 文档", "*.pdf"),) if suffix == ".pdf" else (("Word 文档", "*.docx"),),
        )
        if path:
            chosen = Path(path)
            self.output_dir = chosen.parent
            self._set_output_name(chosen.name)
            self.output_touched = True
            self._refresh_output_hint()

    def _on_pagebreak_toggle(self) -> None:
        self.preferences.set("page_break", bool(self.pagebreak_var.get()))
        self.preferences.save()

    def _on_bookmarks_toggle(self) -> None:
        self.preferences.set("bookmarks", bool(self.bookmarks_var.get()))
        self.preferences.save()

    def _on_open_toggle(self) -> None:
        self.preferences.set("open_after", bool(self.open_var.get()))
        self.preferences.save()

    # ------------------------------------------------------------------- merge

    def _output_path(self) -> Path:
        raw = self.output_var.get().strip().strip('"')
        if not raw:
            raise MergeError("请先填写输出文件名。")
        path = self._output_path_unchecked()
        kind = self._batch_kind()
        suffix = ".pdf" if kind == "pdf" else ".docx"
        if path.suffix.lower() != suffix:
            path = path.with_suffix(suffix)
        if any(char in path.name for char in '<>:"/\\|?*') or path.name.endswith((" ", ".")):
            raise MergeError("文件名包含 Windows 不支持的字符。")
        if not path.parent.exists():
            raise MergeError(f"保存文件夹不存在：{path.parent}")
        return path

    def _start_merge(self) -> None:
        if self.merging:
            return
        if not self.files:
            self._flash_error("请先添加要装订的文件。")
            return
        if self._batch_kind() is None:
            self._flash_error("Word 与 PDF 不能直接装订在一起，请先移除一种格式。")
            return
        try:
            output = self._output_path()
        except MergeError as exc:
            self._flash_error(str(exc))
            return
        self._hide_error()
        if output.exists():
            ConfirmSheet(
                self,
                "替换已有文件？",
                f"{output.name} 已经存在。继续装订会用新文件替换它。",
                "替换",
                lambda: self._begin_merge(output),
            )
            return
        self._begin_merge(output)

    def _begin_merge(self, output: Path) -> None:
        if self.merging:
            return
        self.merging = True
        self.cancel_event.clear()
        self._hide_result()
        self._hide_error()
        self._set_locked(True)
        self.progress_frame.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.progress_bar.set(0)
        self.progress_var.set("准备装订…")
        self.cta.configure(state="disabled", text="正在装订…", fg_color="#C9BEB0")
        self._set_status("正在装订，请稍候…", "busy")

        paths = [info.path for info in self.files]
        options = {
            "page_break": bool(self.pagebreak_var.get()),
            "bookmarks": bool(self.bookmarks_var.get()),
            "open_after": bool(self.open_var.get()),
        }
        thread = threading.Thread(
            target=self._merge_worker,
            args=(paths, output, options),
            daemon=True,
        )
        thread.start()

    def _post_to_ui(self, callback, *args) -> None:
        if self._closing:
            return
        self._ui_queue.put((callback, args))

    def _drain_ui_queue(self) -> None:
        """Run worker results on the Tk thread only."""
        if self._closing:
            return
        while True:
            try:
                callback, args = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback(*args)
            except Exception:
                # One bad UI update must not stop later queue processing.
                pass
        if not self._closing:
            try:
                self.after(50, self._drain_ui_queue)
            except tk.TclError:
                pass

    def _merge_worker(self, paths, output, options) -> None:
        try:
            result = merge_files(
                paths,
                output,
                page_break=options["page_break"],
                bookmarks=options["bookmarks"],
                progress=self._progress_from_thread,
                cancel=self.cancel_event,
            )
        except MergeCancelled as exc:
            self._post_to_ui(self._on_cancelled, str(exc))
        except MergeError as exc:
            self._post_to_ui(self._on_merge_error, str(exc))
        except Exception as exc:  # keep the interface usable on unexpected errors
            self._post_to_ui(self._on_merge_error, f"装订时出现意外错误：{exc}")
        else:
            self._post_to_ui(self._on_merge_done, result, options)

    def _progress_from_thread(self, done: int, total: int, name: str) -> None:
        self._post_to_ui(self._on_progress, done, total, name)

    def _on_progress(self, done: int, total: int, name: str) -> None:
        if not self.merging:
            return
        self.progress_bar.set(min(1.0, max(0.0, done / max(1, total))))
        self.progress_var.set(f"正在装订 {min(done + 1, total)}/{total} · {ellipsize(name, 24)}")

    def _cancel_merge(self) -> None:
        if not self.merging:
            return
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled", text="取消中…")
        self.progress_var.set("正在取消，当前文件完成后停止…")
        self._set_status("正在取消装订…", "busy")

    def _on_cancelled(self, message: str) -> None:
        self._finish_merge()
        self._hide_error()
        self._set_status(message)

    def _on_merge_error(self, message: str) -> None:
        self._finish_merge()
        self._flash_error(message)

    def _on_merge_done(self, result: MergeResult, options: dict) -> None:
        self._finish_merge()
        self._result = result
        self._last_dir = str(result.output.parent)
        self.preferences.set("last_dir", self._last_dir)
        self.preferences.save()
        self._show_result(result)
        pages = f"约 {result.pages} 页" if result.pages_approximate else f"{result.pages} 页"
        self._set_status(
            f"装订完成 · {pages} · {human_size(result.size)} · {result.elapsed:.1f} 秒",
            "success",
        )
        self.status_dot.configure(text_color=SUCCESS)
        if options.get("open_after"):
            self.after(350, lambda: self._open_path(result.output))

    def _finish_merge(self) -> None:
        self.merging = False
        self.progress_frame.grid_remove()
        self.cancel_button.configure(state="normal", text="取消")
        self._set_locked(False)
        self._refresh_cta()
        self._refresh_output_hint()

    def _set_locked(self, locked: bool) -> None:
        state = "disabled" if locked else "normal"
        for widget in (
            self.add_button,
            self.folder_button,
            self.clear_button,
            self.browse_button,
            self.output_entry,
            self.help_button,
            self.pagebreak_switch,
            self.bookmarks_switch,
            self.open_switch,
        ):
            try:
                widget.configure(state=state)
            except Exception:
                pass
        for button in self._row_action_buttons:
            try:
                button.configure(state=state)
            except Exception:
                pass
        if not locked:
            self._refresh_options()
            self._render_file_list()

    def _show_result(self, result: MergeResult) -> None:
        self.cta_hint.grid_remove()
        self.success_row.grid(row=2, column=0, sticky="ew", pady=(0, 2))
        self._refresh_cta()
        self._refresh_output_hint()

    def _hide_result(self) -> None:
        self._result = None
        self.success_row.grid_remove()
        self.cta_hint.grid(row=2, column=0)
        self._refresh_cta()

    def _open_path(self, path: Path) -> None:
        try:
            os.startfile(str(path))
        except OSError as exc:
            self._flash_error(f"无法打开：{exc}")

    def _show_help(self) -> None:
        HelpSheet(self)

    def _on_close(self) -> None:
        if self.merging:
            def close_anyway() -> None:
                self._closing = True
                self.cancel_event.set()
                self.preferences.save()
                self.after(100, self.destroy)

            ConfirmSheet(
                self,
                "正在装订，确定退出？",
                "退出会停止装订并删除未完成的临时文件。已经保存的原文件不受影响。",
                "退出",
                close_anyway,
            )
            return
        self.preferences.set(
            "page_break", bool(self.pagebreak_var.get())
        )
        self.preferences.set("bookmarks", bool(self.bookmarks_var.get()))
        self.preferences.set("open_after", bool(self.open_var.get()))
        if self._last_dir:
            self.preferences.set("last_dir", self._last_dir)
        self.preferences.save()
        self._closing = True
        self.destroy()
