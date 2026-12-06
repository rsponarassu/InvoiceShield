from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from typing import Literal

import fitz
import pytesseract
from PIL import Image

PageMethod = Literal["text-layer", "ocr", "unavailable"]


class PDFProcessingError(ValueError):
    """A PDF cannot be processed within the application's safety limits."""


@dataclass(frozen=True)
class PDFPageText:
    page_number: int
    text: str
    method: PageMethod
    error: str | None = None


@dataclass(frozen=True)
class PDFTextDocument:
    pages: list[PDFPageText]

    @property
    def text(self) -> str:
        return "\n".join(page.text for page in self.pages if page.text)

    @property
    def warnings(self) -> list[str]:
        return [
            f"Page {page.page_number}: {page.error}"
            for page in self.pages
            if page.error is not None
        ]


OCRRunner = Callable[[Image.Image, str, float], str]


def _tesseract_ocr(image: Image.Image, languages: str, timeout_seconds: float) -> str:
    return pytesseract.image_to_string(
        image,
        lang=languages,
        config="--psm 6",
        timeout=timeout_seconds,
    )


class PDFTextReader:
    """Extract per-page text and OCR only pages with little or no text."""

    def __init__(
        self,
        *,
        max_pages: int = 20,
        max_ocr_pages: int = 5,
        min_text_characters: int = 40,
        ocr_dpi: int = 160,
        max_rendered_pixels: int = 12_000_000,
        ocr_languages: str = "eng+hin+tam",
        ocr_timeout_seconds: float = 8.0,
        ocr_runner: OCRRunner | None = None,
    ) -> None:
        if max_pages < 1 or max_ocr_pages < 0 or max_ocr_pages > max_pages:
            raise ValueError("PDF page limits are invalid.")
        if ocr_dpi < 72 or max_rendered_pixels < 1 or ocr_timeout_seconds <= 0:
            raise ValueError("PDF rendering limits are invalid.")
        self.max_pages = max_pages
        self.max_ocr_pages = max_ocr_pages
        self.min_text_characters = min_text_characters
        self.ocr_dpi = ocr_dpi
        self.max_rendered_pixels = max_rendered_pixels
        self.ocr_languages = ocr_languages
        self.ocr_timeout_seconds = ocr_timeout_seconds
        self.ocr_runner = ocr_runner or _tesseract_ocr

    def _render_for_ocr(self, page: fitz.Page) -> Image.Image:
        rectangle = page.rect
        area = max(rectangle.width * rectangle.height, 1.0)
        target_scale = self.ocr_dpi / 72.0
        scale_limit = math.sqrt(self.max_rendered_pixels / area)
        scale = min(target_scale, scale_limit)
        if scale < 0.75:
            raise ValueError("Page dimensions exceed the OCR rendering limit.")
        pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        if pixmap.width * pixmap.height > self.max_rendered_pixels:
            raise ValueError("Page dimensions exceed the OCR rendering limit.")
        image = Image.open(BytesIO(pixmap.tobytes("png")))
        image.load()
        return image.convert("RGB")

    def extract(self, pdf_bytes: bytes) -> PDFTextDocument:
        try:
            document = fitz.open(stream=pdf_bytes, filetype="pdf")
        except (fitz.FileDataError, RuntimeError, ValueError) as exc:
            raise PDFProcessingError("The PDF is malformed or unreadable.") from exc

        try:
            if document.needs_pass:
                raise PDFProcessingError(
                    "Password-protected PDFs are not supported. Remove the password and try again."
                )
            page_count = len(document)
            if page_count == 0:
                raise PDFProcessingError("The PDF contains no pages.")
            if page_count > self.max_pages:
                raise PDFProcessingError(
                    f"The PDF exceeds the {self.max_pages}-page processing limit."
                )

            pages: list[PDFPageText] = []
            ocr_count = 0
            for index, page in enumerate(document):
                page_number = index + 1
                try:
                    text = (page.get_text("text") or "").strip()
                except (RuntimeError, ValueError):
                    text = ""

                if len(text) >= self.min_text_characters:
                    pages.append(PDFPageText(page_number, text, "text-layer"))
                    continue

                if ocr_count >= self.max_ocr_pages:
                    pages.append(
                        PDFPageText(
                            page_number,
                            text,
                            "text-layer" if text else "unavailable",
                            "OCR page limit reached; this page needs manual review.",
                        )
                    )
                    continue

                ocr_count += 1
                try:
                    image = self._render_for_ocr(page)
                    ocr_text = self.ocr_runner(
                        image,
                        self.ocr_languages,
                        self.ocr_timeout_seconds,
                    ).strip()
                    if ocr_text:
                        pages.append(PDFPageText(page_number, ocr_text, "ocr"))
                    else:
                        pages.append(
                            PDFPageText(
                                page_number,
                                text,
                                "text-layer" if text else "unavailable",
                                "No readable text was found on this page.",
                            )
                        )
                except pytesseract.TesseractNotFoundError:
                    pages.append(
                        PDFPageText(
                            page_number,
                            text,
                            "text-layer" if text else "unavailable",
                            "The OCR engine is unavailable; this page needs manual review.",
                        )
                    )
                except RuntimeError as exc:
                    message = (
                        "OCR time limit exceeded."
                        if "timeout" in str(exc).casefold()
                        else "OCR could not process this page."
                    )
                    pages.append(
                        PDFPageText(
                            page_number,
                            text,
                            "text-layer" if text else "unavailable",
                            message,
                        )
                    )
                except (ValueError, OSError, fitz.Error):
                    pages.append(
                        PDFPageText(
                            page_number,
                            text,
                            "text-layer" if text else "unavailable",
                            "OCR could not process this page.",
                        )
                    )
            return PDFTextDocument(pages)
        finally:
            document.close()
