"""Document merge engine for DocBind.

The module is UI-agnostic and can be used from the desktop app or a script.
It supports homogeneous batches of ``.pdf`` or ``.docx`` files.
"""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Sequence
from xml.etree import ElementTree

import pymupdf
from docx import Document
from docx.enum.text import WD_BREAK
from docxcompose.composer import Composer

SUPPORTED_SUFFIXES = {".pdf", ".docx"}
KIND_LABELS = {"pdf": "PDF", "docx": "Word"}
ProgressCallback = Callable[[int, int, str], None]


class MergeError(Exception):
    """A user-facing merge failure."""


class MergeCancelled(MergeError):
    """The user cancelled the merge between files."""


@dataclass(frozen=True)
class FileInfo:
    path: Path
    kind: str
    size: int
    pages: int | None = None
    pages_approximate: bool = False
    detail: str = ""

    @property
    def kind_label(self) -> str:
        return KIND_LABELS[self.kind]

    @property
    def pages_label(self) -> str:
        if self.pages is None:
            return "页数未知"
        prefix = "约 " if self.pages_approximate else ""
        return f"{prefix}{self.pages} 页"


@dataclass(frozen=True)
class MergeResult:
    output: Path
    kind: str
    file_count: int
    pages: int
    size: int
    elapsed: float
    pages_approximate: bool = False


def human_size(num_bytes: int) -> str:
    """Format a byte count in a compact, Chinese-friendly way."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.0f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        value = num_bytes / (1024 * 1024)
        return f"{value:.1f} MB" if value < 10 else f"{value:.0f} MB"
    return f"{num_bytes / (1024 ** 3):.2f} GB"


def kind_for(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".docx":
        return "docx"
    if suffix == ".doc":
        raise MergeError("暂不支持旧版 .doc，请先在 Word 中另存为 .docx。")
    raise MergeError(f"不支持的文件类型：{suffix or '无扩展名'}")


def _docx_page_count(path: Path) -> tuple[int | None, bool]:
    """Read Word's last known page count from docProps/app.xml, if present."""
    try:
        with zipfile.ZipFile(path) as archive:
            with archive.open("docProps/app.xml") as stream:
                root = ElementTree.parse(stream).getroot()
        ns = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
        node = root.find(f"{ns}Pages")
        if node is not None and node.text and node.text.isdigit():
            pages = int(node.text)
            if pages > 0:
                return pages, True
    except (KeyError, OSError, zipfile.BadZipFile, ElementTree.ParseError):
        pass
    return None, False


def inspect_file(path: str | Path) -> FileInfo:
    """Read metadata for a supported file without modifying it."""
    file_path = Path(path)
    try:
        stat = file_path.stat()
    except OSError as exc:
        raise MergeError(f"无法读取文件：{file_path.name}") from exc
    if not file_path.is_file():
        raise MergeError(f"文件不存在：{file_path.name}")

    kind = kind_for(file_path)
    try:
        if kind == "pdf":
            document = pymupdf.open(file_path)
            try:
                if document.needs_pass:
                    if not document.authenticate(""):
                        raise MergeError(f"PDF 已加密，需要密码：{file_path.name}")
                pages = document.page_count
                if pages <= 0:
                    raise MergeError(f"PDF 没有可合并的页面：{file_path.name}")
            finally:
                document.close()
            return FileInfo(file_path, kind, stat.st_size, pages)

        page_count, approximate = _docx_page_count(file_path)
        with zipfile.ZipFile(file_path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise MergeError(f"文件不是有效的 Word 文档：{file_path.name}")
        return FileInfo(
            file_path,
            kind,
            stat.st_size,
            page_count,
            pages_approximate=approximate,
        )
    except MergeError:
        raise
    except Exception as exc:  # corrupt or unsupported file internals
        raise MergeError(f"无法读取 {KIND_LABELS[kind]} 文件：{file_path.name}") from exc


def inspect_files(paths: Iterable[str | Path]) -> list[FileInfo]:
    return [inspect_file(path) for path in paths]


def _path_key(path: Path) -> str:
    """Windows paths are case-insensitive; compare them the same way."""
    return os.path.normcase(os.path.abspath(str(path)))


def _validate_batch(paths: Sequence[Path]) -> str:
    if not paths:
        raise MergeError("还没有添加文件。")
    kinds = {kind_for(path) for path in paths}
    if len(kinds) != 1:
        raise MergeError("Word 和 PDF 不能直接装订在一起，请先统一为一种格式。")
    if len({_path_key(path) for path in paths}) != len(paths):
        raise MergeError("列表中有重复文件，请先移除重复项。")
    return kinds.pop()


def _safe_stem(name: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return stem or "文档合集"


def suggest_output(
    files: Sequence[FileInfo | str | Path],
    directory: Path | None = None,
    now: datetime | None = None,
) -> Path:
    """Suggest a friendly output path based on the current batch."""
    paths = [Path(item.path if isinstance(item, FileInfo) else item) for item in files]
    if not paths:
        return (directory or Path.home() / "Desktop") / "文档合集.pdf"

    kind = kind_for(paths[0])
    suffix = ".pdf" if kind == "pdf" else ".docx"
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M")
    if len(paths) == 1:
        base = f"{_safe_stem(paths[0].stem)}_装订"
    else:
        base = f"文档合集_{stamp}"
    base = base[:90]
    folder = Path(directory) if directory else paths[0].parent
    candidate = folder / f"{base}{suffix}"
    index = 2
    while candidate.exists():
        candidate = folder / f"{base}_{index}{suffix}"
        index += 1
    return candidate


def _temporary_target(output: Path) -> Path:
    """Create a uniquely named sibling without relying on tempfile's retry loop.

    On Windows, ``tempfile.mkstemp`` can spend a long time retrying if an
    antivirus filter rejects the first candidate. A single, explicit probe
    gives the user a useful error instead of an apparent hang.
    """
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MergeError(f"无法创建保存文件夹：{output.parent}（{exc}）") from exc
    for _ in range(10):
        candidate = output.parent / f"docbind_tmp_{secrets.token_hex(6)}{output.suffix}"
        try:
            descriptor = os.open(
                candidate, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600
            )
        except FileExistsError:
            continue
        except OSError as exc:
            raise MergeError(
                f"无法在保存位置创建临时文件，请换一个文件夹：{output.parent}（{exc}）"
            ) from exc
        os.close(descriptor)
        return candidate
    raise MergeError("无法生成临时文件名，请换一个保存文件夹。")


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise MergeCancelled("已取消装订，原文件没有被改动。")


def _replace_output(temp: Path, output: Path) -> None:
    try:
        os.replace(temp, output)
    except OSError as exc:
        raise MergeError(
            f"无法写入输出文件，可能正被其他程序占用：{output.name}"
        ) from exc


def _merge_pdfs(
    paths: Sequence[Path],
    output: Path,
    *,
    bookmarks: bool,
    title: str,
    progress: ProgressCallback | None,
    cancel: threading.Event | None,
) -> int:
    temp = _temporary_target(output)
    merged = pymupdf.open()
    toc: list[list] = []
    expected_pages = 0
    try:
        for index, path in enumerate(paths, start=1):
            _check_cancel(cancel)
            if progress:
                progress(index - 1, len(paths), path.name)
            try:
                source = pymupdf.open(path)
            except Exception as exc:
                raise MergeError(f"无法打开 PDF：{path.name}") from exc
            try:
                if source.needs_pass and not source.authenticate(""):
                    raise MergeError(f"PDF 已加密，需要密码：{path.name}")
                if source.page_count <= 0:
                    raise MergeError(f"PDF 没有可合并的页面：{path.name}")
                start_page = merged.page_count + 1
                merged.insert_pdf(source, links=True, annots=True, widgets=True)
                expected_pages += source.page_count
                if bookmarks:
                    toc.append([1, path.name, start_page])
                    try:
                        source_toc = source.get_toc(simple=True)
                    except Exception:
                        source_toc = []
                    for level, entry_title, page in source_toc:
                        if not entry_title:
                            continue
                        target_page = start_page + max(1, int(page)) - 1
                        toc.append([min(max(1, int(level)) + 1, 6), entry_title, target_page])
            finally:
                source.close()

        if merged.page_count != expected_pages:
            raise MergeError(
                f"PDF 页数校验失败：应为 {expected_pages} 页，实际 {merged.page_count} 页。"
            )
        if bookmarks and toc:
            try:
                merged.set_toc(toc)
            except Exception:
                # Bookmarks are a convenience; never fail a valid merge for them.
                pass
        merged.set_metadata(
            {
                "title": title,
                "author": "",
                "subject": f"由 DocBind 装订，共 {len(paths)} 份文件",
                "keywords": "DocBind, 文档装订",
                "creator": "DocBind",
                "producer": "DocBind",
            }
        )
        merged.save(temp, garbage=3, deflate=True)
        if progress:
            progress(len(paths), len(paths), paths[-1].name)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    finally:
        merged.close()

    try:
        check = pymupdf.open(temp)
        try:
            if check.page_count != expected_pages:
                raise MergeError("合并后的 PDF 无法通过页数校验。")
        finally:
            check.close()
        _replace_output(temp, output)
    except Exception:
        temp.unlink(missing_ok=True)
        raise
    return expected_pages


def _merge_docx(
    paths: Sequence[Path],
    output: Path,
    *,
    page_break: bool,
    title: str,
    progress: ProgressCallback | None,
    cancel: threading.Event | None,
) -> int:
    temp = _temporary_target(output)
    try:
        try:
            master = Document(paths[0])
        except Exception as exc:
            raise MergeError(f"无法打开 Word 文档：{paths[0].name}") from exc
        composer = Composer(master)
        if progress:
            progress(0, len(paths), paths[0].name)
        for index, path in enumerate(paths[1:], start=2):
            _check_cancel(cancel)
            if progress:
                progress(index - 1, len(paths), path.name)
            try:
                document = Document(path)
            except Exception as exc:
                raise MergeError(f"无法打开 Word 文档：{path.name}") from exc
            if page_break:
                paragraph = master.add_paragraph()
                paragraph.add_run().add_break(WD_BREAK.PAGE)
            try:
                composer.append(document)
            except Exception as exc:
                raise MergeError(f"装订 {path.name} 时出错，文档可能包含损坏的内容。") from exc
        properties = master.core_properties
        properties.title = title
        properties.last_modified_by = "DocBind"
        properties.comments = f"由 DocBind 装订，共 {len(paths)} 份文件"
        try:
            composer.save(temp)
        except Exception as exc:
            raise MergeError("保存 Word 合集失败，请检查文件是否被占用。") from exc
        if progress:
            progress(len(paths), len(paths), paths[-1].name)
    except Exception:
        temp.unlink(missing_ok=True)
        raise

    try:
        try:
            with zipfile.ZipFile(temp) as archive:
                bad = archive.testzip()
                if bad:
                    raise MergeError("合并后的 Word 文档损坏。")
                if "word/document.xml" not in archive.namelist():
                    raise MergeError("合并后的 Word 文档缺少正文。")
            Document(temp)
        except MergeError:
            raise
        except Exception as exc:
            raise MergeError("合并后的 Word 文档无法打开。") from exc
        _replace_output(temp, output)
    except Exception:
        temp.unlink(missing_ok=True)
        raise

    # Word recalculates pagination when the file opens. Sum the page counts
    # each source document last reported, falling back to a paragraph estimate.
    total_pages = 0
    for path in paths:
        pages, _ = _docx_page_count(path)
        if pages is None:
            try:
                pages = max(1, len(Document(path).paragraphs) // 28 + 1)
            except Exception:
                pages = 1
        total_pages += pages
    return max(1, total_pages)


def merge_files(
    paths: Sequence[str | Path],
    output: str | Path,
    *,
    page_break: bool = True,
    bookmarks: bool = True,
    title: str | None = None,
    progress: ProgressCallback | None = None,
    cancel: threading.Event | None = None,
) -> MergeResult:
    """Merge a homogeneous batch of PDF or DOCX files into ``output``.

    The output is written atomically: an existing file is only replaced after
    the temporary result has been validated.
    """
    resolved = [Path(path).expanduser().resolve() for path in paths]
    kind = _validate_batch(resolved)
    output_path = Path(output).expanduser().resolve()
    expected_suffix = ".pdf" if kind == "pdf" else ".docx"
    if output_path.suffix.lower() != expected_suffix:
        output_path = output_path.with_suffix(expected_suffix)
    if not output_path.parent.exists():
        raise MergeError(f"保存文件夹不存在：{output_path.parent}")
    if not output_path.parent.is_dir():
        raise MergeError(f"保存位置不是文件夹：{output_path.parent}")
    if not os.access(output_path.parent, os.W_OK):
        raise MergeError(f"没有写入权限：{output_path.parent}")
    if output_path.exists() and not os.access(output_path, os.W_OK):
        raise MergeError(f"输出文件正被占用或无写入权限：{output_path.name}")
    if _path_key(output_path) in {_path_key(path) for path in resolved}:
        raise MergeError("输出文件不能覆盖列表中的原文件。")

    started = time.perf_counter()
    document_title = title or output_path.stem
    if kind == "pdf":
        total_pages = _merge_pdfs(
            resolved,
            output_path,
            bookmarks=bookmarks,
            title=document_title,
            progress=progress,
            cancel=cancel,
        )
    else:
        total_pages = _merge_docx(
            resolved,
            output_path,
            page_break=page_break,
            title=document_title,
            progress=progress,
            cancel=cancel,
        )
    elapsed = time.perf_counter() - started
    try:
        size = output_path.stat().st_size
    except OSError:
        size = 0
    return MergeResult(
        output=output_path,
        kind=kind,
        file_count=len(resolved),
        pages=total_pages,
        size=size,
        elapsed=elapsed,
        pages_approximate=(kind == "docx"),
    )
