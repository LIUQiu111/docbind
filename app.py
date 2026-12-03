"""Launch the DocBind desktop application."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import traceback
from pathlib import Path

def _enable_dpi_awareness() -> None:
    """Match the source run's crisp 150%-DPI rendering in the frozen app."""
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_enable_dpi_awareness()

import customtkinter as ctk

from docbind.ui import DocBindApp


def _log_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    return base / "DocBind" / "docbind.log"


def _configure_logging() -> None:
    path = _log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(path),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )
    except OSError:
        logging.basicConfig(level=logging.INFO)


def main() -> int:
    _configure_logging()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DocBind.DocumentBinder")
    except Exception:
        pass
    ctk.set_appearance_mode("light")
    try:
        app = DocBindApp(initial_paths=sys.argv[1:])
    except Exception:
        logging.exception("DocBind failed to start")
        try:
            import tkinter.messagebox as messagebox

            root = ctk.CTk()
            root.withdraw()
            messagebox.showerror(
                "DocBind 启动失败",
                "程序启动时遇到问题。\n\n"
                f"{traceback.format_exc(limit=2)}\n"
                f"日志：{_log_path()}",
                parent=root,
            )
            root.destroy()
        except Exception:
            pass
        return 1
    logging.info(
        "Tk %s | tk scaling %s | 1i=%s px | screen %sx%s | CTk window scaling %s",
        app.tk.call("info", "patchlevel"),
        app.tk.call("tk", "scaling"),
        app.winfo_fpixels("1i"),
        app.winfo_screenwidth(),
        app.winfo_screenheight(),
        ctk.ScalingTracker.get_window_scaling(app),
    )
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
