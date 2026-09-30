"""Shared PDF text extraction with OCR fallback. Used by corpus ingestion
(bare acts / MP HC Rules, which have a text layer) and by chargesheet intake
(which may be scanned images in Hindi/English/mixed).
"""
from __future__ import annotations

import pymupdf
import pytesseract

OCR_LANGS = "eng+hin"
OCR_MIN_CHARS = 20  # below this, treat the page as image-only and OCR it
OCR_ZOOM = 2.0  # render scale before OCR; improves accuracy on small fonts


def extract_pages(pdf_path: str) -> list[str]:
    """Returns a list of page texts (1 entry per page, in order). Falls back
    to Tesseract OCR (English + Hindi) for any page with no usable text layer."""
    doc = pymupdf.open(pdf_path)
    pages = []
    for page in doc:
        text = page.get_text()
        if len(text.strip()) < OCR_MIN_CHARS:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(OCR_ZOOM, OCR_ZOOM))
            img_bytes = pix.tobytes("png")
            import io
            from PIL import Image
            image = Image.open(io.BytesIO(img_bytes))
            text = pytesseract.image_to_string(image, lang=OCR_LANGS)
        pages.append(text)
    return pages
