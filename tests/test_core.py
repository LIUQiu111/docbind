from __future__ import annotations

import tempfile
import threading
import unittest
import zipfile
from datetime import datetime
from pathlib import Path

import pymupdf
from docx import Document
from PIL import Image

from docbind.core import (
    MergeCancelled,
    MergeError,
    human_size,
    inspect_file,
    merge_files,
    suggest_output,
)


def make_pdf(path: Path, pages: int, label: str, outline: bool = True) -> Path:
    document = pymupdf.open()
    for number in range(pages):
        page = document.new_page(width=420, height=595)
        page.insert_text((50, 80), f"{label} / page {number + 1}", fontsize=18)
    if outline:
        document.set_toc([[1, f"{label} chapter", 1]])
    document.set_metadata({"title": label})
    document.save(path)
    document.close()
    return path


def make_docx(path: Path, label: str, image: Path, table: bool = True) -> Path:
    document = Document()
    document.add_heading(f"{label} heading", level=1)
    document.add_paragraph(f"{label} body 中文内容 mixed text.")
    if table:
        table_obj = document.add_table(rows=2, cols=2)
        table_obj.style = "Table Grid"
        table_obj.cell(0, 0).text = f"{label} table"
        table_obj.cell(1, 1).text = "42"
    document.add_picture(str(image))
    document.add_paragraph(f"{label} ending")
    document.save(path)
    return path


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="docbind_test_")
        self.workdir = Path(self._temp.name)
        self.image = self.workdir / "pixel.png"
        Image.new("RGB", (200, 120), (180, 60, 40)).save(self.image)
        self.pdfs = [
            make_pdf(self.workdir / "alpha.pdf", 1, "Alpha"),
            make_pdf(self.workdir / "beta.pdf", 2, "Beta"),
            make_pdf(self.workdir / "gamma.pdf", 3, "Gamma"),
        ]

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_pdf_merge_keeps_order_pages_and_bookmarks(self):
        output = self.workdir / "合集.pdf"
        result = merge_files(self.pdfs, output, bookmarks=True)

        self.assertEqual(result.output.resolve(), output.resolve())
        self.assertEqual(result.kind, "pdf")
        self.assertEqual(result.pages, 6)
        self.assertEqual(result.file_count, 3)
        self.assertGreater(result.size, 0)
        self.assertFalse(result.pages_approximate)

        merged = pymupdf.open(output)
        try:
            self.assertEqual(merged.page_count, 6)
            self.assertIn("Alpha", merged[0].get_text())
            self.assertIn("Gamma", merged[5].get_text())
            self.assertEqual(merged.metadata["title"], "合集")
            toc = merged.get_toc(simple=True)
            self.assertEqual(toc[0], [1, "alpha.pdf", 1])
            self.assertIn([1, "beta.pdf", 2], toc)
            self.assertIn([1, "gamma.pdf", 4], toc)
            self.assertIn([2, "Beta chapter", 2], toc)
        finally:
            merged.close()

    def test_pdf_merge_without_bookmarks(self):
        output = self.workdir / "no-bookmarks.pdf"
        merge_files(self.pdfs, output, bookmarks=False)
        merged = pymupdf.open(output)
        try:
            self.assertEqual(merged.get_toc(), [])
            self.assertEqual(merged.page_count, 6)
        finally:
            merged.close()

    def test_docx_merge_preserves_text_images_tables(self):
        sources = [
            make_docx(self.workdir / "one.docx", "One", self.image),
            make_docx(self.workdir / "two.docx", "Two", self.image),
            make_docx(self.workdir / "three.docx", "Three", self.image),
        ]
        output = self.workdir / "word-合集.docx"
        result = merge_files(sources, output, page_break=True, title="Word 合集")

        self.assertEqual(result.kind, "docx")
        self.assertEqual(result.file_count, 3)
        self.assertGreaterEqual(result.pages, 3)
        self.assertTrue(result.pages_approximate)

        merged = Document(output)
        text = "\n".join(paragraph.text for paragraph in merged.paragraphs)
        for label in ("One", "Two", "Three"):
            self.assertIn(f"{label} heading", text)
            self.assertIn(f"{label} body 中文内容 mixed text.", text)
            self.assertIn(f"{label} ending", text)
        self.assertEqual(len(merged.inline_shapes), 3)
        self.assertEqual(len(merged.tables), 3)
        self.assertEqual(merged.core_properties.title, "Word 合集")

        with zipfile.ZipFile(output) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
            self.assertEqual(xml.count('w:type="page"'), 2)
            media = [n for n in archive.namelist() if n.startswith("word/media/")]
            self.assertGreaterEqual(len(media), 1)

    def test_docx_merge_without_page_breaks(self):
        sources = [
            make_docx(self.workdir / "a.docx", "A", self.image),
            make_docx(self.workdir / "b.docx", "B", self.image),
        ]
        output = self.workdir / "continuous.docx"
        merge_files(sources, output, page_break=False)
        with zipfile.ZipFile(output) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
            self.assertEqual(xml.count('w:type="page"'), 0)
        text = "\n".join(p.text for p in Document(output).paragraphs)
        self.assertIn("B ending", text)

    def test_mixed_batch_is_rejected(self):
        docx = make_docx(self.workdir / "one.docx", "One", self.image)
        with self.assertRaisesRegex(MergeError, "不能直接装订"):
            merge_files([self.pdfs[0], docx], self.workdir / "mixed.pdf")
        self.assertFalse((self.workdir / "mixed.pdf").exists())

    def test_output_cannot_overwrite_source(self):
        with self.assertRaisesRegex(MergeError, "不能覆盖"):
            merge_files(self.pdfs, self.pdfs[0])
        with self.assertRaisesRegex(MergeError, "不能覆盖"):
            merge_files([self.pdfs[0]], self.pdfs[0].with_name("ALPHA.PDF"))

    def test_duplicate_paths_are_case_insensitive(self):
        duplicate = self.pdfs[0].with_name("ALPHA.PDF")
        with self.assertRaisesRegex(MergeError, "重复"):
            merge_files([self.pdfs[0], duplicate], self.workdir / "dupe.pdf")

    def test_output_parent_must_be_a_folder(self):
        blocker = self.workdir / "blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        with self.assertRaisesRegex(MergeError, "不是文件夹"):
            merge_files([self.pdfs[0]], blocker / "out.pdf")

    def test_encrypted_pdf_is_reported(self):
        document = pymupdf.open()
        document.new_page().insert_text((50, 80), "secret", fontsize=18)
        target = self.workdir / "locked.pdf"
        document.save(target, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw")
        document.close()

        with self.assertRaisesRegex(MergeError, "加密"):
            inspect_file(target)
        with self.assertRaisesRegex(MergeError, "加密"):
            merge_files([target], self.workdir / "out.pdf")

    def test_corrupt_pdf_is_reported(self):
        target = self.workdir / "broken.pdf"
        target.write_bytes(b"not a pdf")
        with self.assertRaises(MergeError):
            inspect_file(target)

    def test_progress_and_cancel(self):
        sources = [
            make_docx(self.workdir / "p1.docx", "P1", self.image),
            make_docx(self.workdir / "p2.docx", "P2", self.image),
        ]
        seen: list[tuple[int, int, str]] = []
        merge_files(
            sources, self.workdir / "ok.docx", progress=lambda *args: seen.append(args)
        )
        self.assertEqual(seen[0][0], 0)
        self.assertEqual(seen[-1][0], 2)
        self.assertEqual(seen[-1][1], 2)

        cancel = threading.Event()
        cancel.set()
        target = self.workdir / "cancelled.docx"
        with self.assertRaises(MergeCancelled):
            merge_files(sources, target, cancel=cancel)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.workdir.glob(".docbind_*")), [])

    def test_suggest_output(self):
        infos = [inspect_file(path) for path in self.pdfs]
        suggestion = suggest_output(
            infos, directory=self.workdir, now=datetime(2026, 12, 3, 9, 30)
        )
        self.assertEqual(suggestion, self.workdir / "文档合集_20261203_0930.pdf")

        single = suggest_output([infos[0]], directory=self.workdir)
        self.assertTrue(single.name.startswith("alpha_装订"))
        self.assertEqual(single.suffix, ".pdf")

    def test_single_pdf_merge(self):
        output = self.workdir / "single.pdf"
        result = merge_files([self.pdfs[0]], output)
        self.assertEqual(result.pages, 1)
        merged = pymupdf.open(output)
        try:
            self.assertEqual(merged.page_count, 1)
            self.assertEqual(merged.get_toc()[0], [1, "alpha.pdf", 1])
        finally:
            merged.close()

    def test_human_size(self):
        self.assertEqual(human_size(512), "512 B")
        self.assertEqual(human_size(2048), "2 KB")
        self.assertEqual(human_size(5 * 1024 * 1024), "5.0 MB")
        self.assertEqual(human_size(20 * 1024 * 1024), "20 MB")


if __name__ == "__main__":
    unittest.main(verbosity=2)
