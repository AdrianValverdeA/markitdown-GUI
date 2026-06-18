#!/usr/bin/env python3
"""
PDF to Markdown
===============

A tiny cross-platform desktop app (Windows / Linux / macOS) that converts PDFs
(and other documents) to Markdown using Microsoft's `markitdown` library.

How it works:
  - Drag & drop files onto the window, or click the drop zone to browse.
  - The files pile up in a list.
  - Click "Convert All" and every file is written as <name>.md next to the app
    (the same folder as the .exe, or this script when run with Python).

Run:  python app.py
"""

from __future__ import annotations

import os
import re
import sys
import queue
import threading
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from tkinterdnd2 import DND_FILES, TkinterDnD

# markitdown is imported lazily inside the worker thread so the window opens
# instantly (loading magika's model takes a moment).
try:
    import markitdown  # noqa: F401  (validate install only)
    from markitdown._exceptions import (
        MissingDependencyException,
        UnsupportedFormatException,
    )
    _MARKITDOWN_OK = True
    _MARKITDOWN_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover
    _MARKITDOWN_OK = False
    _MARKITDOWN_IMPORT_ERROR = str(exc)
    MissingDependencyException = Exception  # type: ignore
    UnsupportedFormatException = Exception  # type: ignore


APP_TITLE = "PDF to Markdown"

# Extensions we offer in the file dialog and accept when a folder is dropped.
SUPPORTED_EXTS = {
    ".pdf", ".docx", ".pptx", ".xlsx", ".xls", ".html", ".htm",
    ".csv", ".json", ".xml", ".txt", ".epub", ".msg", ".rtf",
}

STATUS_PENDING, STATUS_OK, STATUS_ERROR = "pending", "ok", "error"
STATUS_ICON = {
    STATUS_PENDING: ("•", "#9aa0a6"),
    STATUS_OK: ("✓", "#2ecc71"),
    STATUS_ERROR: ("✕", "#e74c3c"),
}


def get_output_dir() -> str:
    """Folder where .md files are written: next to the .exe, or this script."""
    if getattr(sys, "frozen", False):  # packaged with PyInstaller
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


@dataclass
class FileItem:
    path: str
    status: str = STATUS_PENDING
    error: str = ""
    name: str = field(init=False)

    def __post_init__(self) -> None:
        self.name = os.path.basename(self.path)


class App(ctk.CTk, TkinterDnD.DnDWrapper):
    """CustomTkinter window with native drag-and-drop support."""

    def __init__(self) -> None:
        super().__init__()
        self.TkdndVersion = TkinterDnD._require(self)

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("560x620")
        self.minsize(460, 520)

        self.output_dir = get_output_dir()
        self.files: list[FileItem] = []
        self.rows: list[ctk.CTkFrame] = []
        self._queue: "queue.Queue[tuple]" = queue.Queue()
        self._engine = None
        self._converting = False

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_ui()
        self._enable_drop()

        if not _MARKITDOWN_OK:
            self.after(300, lambda: messagebox.showerror(
                "markitdown not found",
                "Could not import the 'markitdown' library.\n\n"
                f"Detail: {_MARKITDOWN_IMPORT_ERROR}"))

    # --------------------------------------------------------------- UI ---
    def _build_ui(self) -> None:
        ctk.CTkLabel(
            self, text=APP_TITLE,
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=20, pady=(18, 8))

        # Drop zone (click to browse).
        self.drop_zone = ctk.CTkFrame(
            self, height=140, corner_radius=14, border_width=2,
            border_color=("#9aa0a6", "#555a60"),
            fg_color=("#f0f3f7", "#23272e"))
        self.drop_zone.grid(row=1, column=0, sticky="ew", padx=20, pady=6)
        self.drop_zone.grid_propagate(False)
        self.drop_zone.grid_columnconfigure(0, weight=1)
        self.drop_zone.grid_rowconfigure(0, weight=1)

        self.drop_label = ctk.CTkLabel(
            self.drop_zone,
            text="⬇  Drag & drop files here\nor click to browse",
            font=ctk.CTkFont(size=16),
            text_color=("gray35", "gray70"), justify="center")
        self.drop_label.grid(row=0, column=0)

        for w in (self.drop_zone, self.drop_label):
            w.bind("<Button-1>", lambda e: self.browse_files())
            w.configure(cursor="hand2")

        # File list header.
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=2, column=0, sticky="nsew", padx=20, pady=(10, 0))
        header.grid_columnconfigure(0, weight=1)
        header.grid_rowconfigure(1, weight=1)

        bar = ctk.CTkFrame(header, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        self.count_label = ctk.CTkLabel(
            bar, text="No files yet", anchor="w",
            font=ctk.CTkFont(size=13, weight="bold"))
        self.count_label.grid(row=0, column=0, sticky="w")
        self.clear_btn = ctk.CTkButton(
            bar, text="Clear all", width=80, height=26,
            fg_color="transparent", border_width=1, command=self.clear_files)
        self.clear_btn.grid(row=0, column=1, sticky="e")

        self.list_frame = ctk.CTkScrollableFrame(header, fg_color=("#fafbfc", "#1c1f24"))
        self.list_frame.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        self.list_frame.grid_columnconfigure(0, weight=1)

        # Bottom: convert button, progress, status, output path.
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=3, column=0, sticky="ew", padx=20, pady=(8, 16))
        bottom.grid_columnconfigure(0, weight=1)

        self.convert_btn = ctk.CTkButton(
            bottom, text="Convert All", height=46,
            font=ctk.CTkFont(size=17, weight="bold"),
            command=self.start_conversion)
        self.convert_btn.grid(row=0, column=0, sticky="ew")

        self.progress = ctk.CTkProgressBar(bottom)
        self.progress.set(0)
        self.progress.grid(row=1, column=0, sticky="ew", pady=(10, 4))

        self.status_label = ctk.CTkLabel(
            bottom, text="Ready", text_color=("gray40", "gray65"))
        self.status_label.grid(row=2, column=0, sticky="w")

        ctk.CTkLabel(
            bottom, text=f"Output folder:  {self.output_dir}",
            text_color=("gray50", "gray55"), anchor="w",
            font=ctk.CTkFont(size=11)).grid(row=3, column=0, sticky="w", pady=(2, 0))

        self._render_list()

    def _enable_drop(self) -> None:
        # Accept drops anywhere on the window and on the drop zone.
        for widget in (self, self.drop_zone, self.drop_label, self.list_frame):
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)
        self.dnd_bind("<<DropEnter>>", self._on_drop_enter)
        self.dnd_bind("<<DropLeave>>", self._on_drop_leave)

    # ------------------------------------------------------------ drop ---
    def _on_drop_enter(self, event):
        self.drop_zone.configure(border_color=("#1f6aa5", "#1f6aa5"),
                                 fg_color=("#e1ecf7", "#2a3340"))
        return event.action

    def _on_drop_leave(self, event):
        self.drop_zone.configure(border_color=("#9aa0a6", "#555a60"),
                                 fg_color=("#f0f3f7", "#23272e"))
        return event.action

    @staticmethod
    def _parse_drop_data(data: str) -> list[str]:
        """Parse tkinterdnd2 drop data into file paths.

        tkinterdnd2 wraps paths containing spaces in {braces}. We parse with a
        regex instead of Tcl's splitlist so Windows backslashes in unbraced
        paths (e.g. C:\\Users\\file.pdf) aren't mangled as escape sequences.
        """
        return [m.group(1) if m.group(1) is not None else m.group(2)
                for m in re.finditer(r"\{([^}]*)\}|(\S+)", data)]

    def _on_drop(self, event):
        self._on_drop_leave(event)
        paths = self._parse_drop_data(event.data)
        collected: list[str] = []
        for p in paths:
            if os.path.isdir(p):
                for f in sorted(os.listdir(p)):
                    fp = os.path.join(p, f)
                    if (os.path.isfile(fp)
                            and os.path.splitext(f)[1].lower() in SUPPORTED_EXTS):
                        collected.append(fp)
            elif os.path.isfile(p):
                collected.append(p)
        self.add_paths(collected)
        return event.action

    # --------------------------------------------------------- file mgmt ---
    def browse_files(self) -> None:
        if self._converting:
            return
        paths = filedialog.askopenfilenames(
            title="Select files",
            filetypes=[("PDF", "*.pdf"),
                       ("Documents", " ".join(f"*{e}" for e in SUPPORTED_EXTS)),
                       ("All files", "*.*")])
        self.add_paths(paths)

    def add_paths(self, paths) -> None:
        existing = {f.path for f in self.files}
        added = 0
        for p in paths:
            if p and p not in existing:
                self.files.append(FileItem(path=p))
                existing.add(p)
                added += 1
        if added:
            self._render_list()

    def remove_file(self, item: FileItem) -> None:
        if self._converting:
            return
        if item in self.files:
            self.files.remove(item)
            self._render_list()

    def clear_files(self) -> None:
        if self._converting:
            return
        self.files.clear()
        self._render_list()

    def _render_list(self) -> None:
        for w in self.list_frame.winfo_children():
            w.destroy()
        self.rows = []

        if not self.files:
            self.count_label.configure(text="No files yet")
            ctk.CTkLabel(self.list_frame, text="Drop files above to get started",
                         text_color=("gray55", "gray50")).grid(row=0, column=0,
                                                                pady=24)
            return

        for i, item in enumerate(self.files):
            row = ctk.CTkFrame(self.list_frame, corner_radius=6,
                               fg_color=("#ffffff", "#262b31"))
            row.grid(row=i, column=0, sticky="ew", padx=2, pady=2)
            row.grid_columnconfigure(1, weight=1)

            icon, color = STATUS_ICON[item.status]
            ctk.CTkLabel(row, text=icon, text_color=color, width=16).grid(
                row=0, column=0, padx=(8, 2), pady=5)
            label = ctk.CTkLabel(row, text=item.name, anchor="w")
            label.grid(row=0, column=1, sticky="ew", padx=2, pady=5)
            if item.status == STATUS_ERROR and item.error:
                label.configure(text=item.name + "  — error")
                label.bind("<Button-1>",
                           lambda e, it=item: messagebox.showerror(
                               f"Error: {it.name}", it.error))
            ctk.CTkButton(row, text="✕", width=26, height=26,
                          fg_color="transparent", hover_color=("#f0d0d0", "#5a2a2a"),
                          text_color=("gray40", "gray70"),
                          command=lambda it=item: self.remove_file(it)).grid(
                row=0, column=2, padx=(2, 6))
            self.rows.append(row)

        n = len(self.files)
        ok = sum(1 for f in self.files if f.status == STATUS_OK)
        err = sum(1 for f in self.files if f.status == STATUS_ERROR)
        txt = f"{n} file{'s' if n != 1 else ''}"
        extra = []
        if ok:
            extra.append(f"{ok} done")
        if err:
            extra.append(f"{err} failed")
        if extra:
            txt += "  ·  " + ", ".join(extra)
        self.count_label.configure(text=txt)

    # -------------------------------------------------------- conversion ---
    def start_conversion(self) -> None:
        if self._converting:
            return
        if not _MARKITDOWN_OK:
            messagebox.showerror("markitdown not found",
                                 "The markitdown library is not available.")
            return
        if not self.files:
            messagebox.showinfo("No files", "Add some files first.")
            return

        # Reset previous statuses so "Convert All" reconverts everything.
        for f in self.files:
            f.status, f.error = STATUS_PENDING, ""
        self._render_list()

        self._converting = True
        self.convert_btn.configure(state="disabled", text="Converting…")
        self.progress.set(0)
        self._set_status("Preparing…")

        worker = threading.Thread(
            target=self._worker, args=(list(self.files), self.output_dir),
            daemon=True)
        worker.start()
        self.after(80, self._poll)

    def _get_engine(self):
        if self._engine is None:
            from markitdown import MarkItDown
            self._engine = MarkItDown(enable_plugins=False)
        return self._engine

    def _worker(self, targets, output_dir) -> None:
        try:
            engine = self._get_engine()
        except Exception as exc:  # pragma: no cover
            self._queue.put(("fatal", f"Could not start markitdown:\n{exc}"))
            return
        total = len(targets)
        for i, item in enumerate(targets, start=1):
            self._queue.put(("progress", i, total, item.name))
            try:
                markdown = engine.convert(item.path).markdown
                stem = os.path.splitext(item.name)[0]
                os.makedirs(output_dir, exist_ok=True)
                Path(os.path.join(output_dir, stem + ".md")).write_text(
                    markdown, encoding="utf-8")
                self._queue.put(("done", item))
            except MissingDependencyException as exc:
                ext = os.path.splitext(item.name)[1].lstrip(".") or "this format"
                self._queue.put(("error", item,
                                 f"Missing support for .{ext}.\n\n"
                                 f"Install it with:\n  pip install \"markitdown[{ext}]\"\n\n"
                                 f"Detail: {exc}"))
            except UnsupportedFormatException as exc:
                self._queue.put(("error", item, f"Unsupported format.\n\n{exc}"))
            except Exception as exc:
                self._queue.put(("error", item,
                                 f"{exc}\n\n{traceback.format_exc()}"))
        self._queue.put(("finished",))

    def _poll(self) -> None:
        try:
            while True:
                msg = self._queue.get_nowait()
                kind = msg[0]
                if kind == "progress":
                    _, i, total, name = msg
                    self.progress.set((i - 1) / total)
                    self._set_status(f"Converting {i}/{total}: {name}")
                elif kind == "done":
                    msg[1].status = STATUS_OK
                    self._render_list()
                elif kind == "error":
                    _, item, err = msg
                    item.status, item.error = STATUS_ERROR, err
                    self._render_list()
                elif kind == "fatal":
                    self._finish()
                    messagebox.showerror("Error", msg[1])
                    return
                elif kind == "finished":
                    self.progress.set(1)
                    self._finish()
                    return
        except queue.Empty:
            pass
        if self._converting:
            self.after(80, self._poll)

    def _finish(self) -> None:
        self._converting = False
        self.convert_btn.configure(state="normal", text="Convert All")
        ok = sum(1 for f in self.files if f.status == STATUS_OK)
        err = sum(1 for f in self.files if f.status == STATUS_ERROR)
        if err:
            self._set_status(f"Done — {ok} converted, {err} failed "
                             f"(click a failed file to see why)")
        else:
            self._set_status(f"Done — {ok} file(s) saved to the output folder")

    def _set_status(self, text: str) -> None:
        self.status_label.configure(text=text)


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
