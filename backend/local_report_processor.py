"""Local document text extraction and ANC verification for OpenRouter."""

import io
import logging
import math
import re
import subprocess
import time

from PIL import Image, ImageOps, UnidentifiedImageError


logger = logging.getLogger("uvicorn.error")


class LocalInputError(ValueError):
    pass


class LocalServiceError(RuntimeError):
    pass


CBC_MARKERS = {
    "WBC": r"\b(?:WBC|white blood cells?|leukocytes?)\b",
    "RBC": r"\b(?:RBC|red blood cells?|erythrocytes?)\b",
    "hemoglobin": r"\b(?:HGB|H?b|haemoglobin|hemoglobin)\b",
    "hematocrit": r"\b(?:HCT|PCV|haematocrit|hematocrit)\b",
    "platelets": r"\b(?:PLT|platelets?|thrombocytes?)\b",
    "neutrophils": r"\b(?:ANC|NEUT(?:ROPHILS?)?|neutrophils?)\b",
}


def _looks_like_cbc_page(text: str) -> bool:
    markers = len(detected_markers(text))
    heading = re.search(r"\b(?:cbc|complete blood count|hemogram|haemogram)\b", text, re.I)
    return markers >= 2 or bool(heading and markers >= 1)


def select_cbc_pdf_pages(contents: bytes) -> bytes:
    """Reduce multi-page PDFs to matching CBC pages before OCR or vision upload."""
    try:
        import pymupdf
    except ImportError as exc:
        raise LocalServiceError("Install PyMuPDF to read PDFs locally.") from exc
    try:
        with pymupdf.open(stream=contents, filetype="pdf") as doc:
            if doc.needs_pass:
                raise LocalInputError("Please upload an unlocked PDF.")
            if len(doc) <= 1:
                return contents
            if len(doc) > 100:
                raise LocalInputError("Please upload a PDF of up to 100 pages or the CBC pages only.")
            page_texts = [page.get_text("text", sort=True) for page in doc]
            matches = [i for i, text in enumerate(page_texts) if _looks_like_cbc_page(text)]
            method = "pdf_text"
            # A PDF can mix selectable text and scanned CBC pages.
            preview_pages = [i for i, text in enumerate(page_texts)
                             if i not in matches and (len(re.sub(r"\W", "", text)) < 30
                                                      or (not matches and len(doc) > 10))]
            if preview_pages:
                method = "pdf_text+tesseract_preview" if matches else "tesseract_preview"
                deadline = time.monotonic() + 90
                for number in preview_pages:
                    page = doc[number]
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise LocalInputError("CBC page search timed out. Please upload the CBC pages only.")
                    scale = min(1.5, 1600 / max(page.rect.width, page.rect.height, 1))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                    try:
                        result = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"],
                                                input=pix.tobytes("png"), capture_output=True,
                                                timeout=min(8, remaining), check=False)
                    except FileNotFoundError as exc:
                        raise LocalServiceError("Tesseract is required to search scanned PDFs.") from exc
                    except subprocess.TimeoutExpired:
                        raise LocalInputError("CBC page search timed out. Please upload the CBC pages only.")
                    if result.returncode != 0:
                        raise LocalServiceError("Local OCR failed while searching PDF pages.")
                    if _looks_like_cbc_page(result.stdout.decode("utf-8", errors="replace")):
                        matches.append(page.number)
            if not matches:
                if len(doc) <= 10:
                    logger.info("CBC page search: total=%d no match; retaining pages for fallback", len(doc))
                    return contents
                raise LocalInputError("No CBC page could be identified in this PDF. Please upload the CBC pages only.")
            if len(matches) > 10:
                raise LocalInputError("Multiple CBC pages were found. Please upload the relevant report of up to 10 pages.")
            matches.sort()
            logger.info("CBC page search: total=%d selected=%s method=%s", len(doc),
                        [number + 1 for number in matches], method)
            with pymupdf.open() as selected:
                for number in matches:
                    selected.insert_pdf(doc, from_page=number, to_page=number)
                return selected.tobytes()
    except (LocalInputError, LocalServiceError):
        raise
    except Exception as exc:
        raise LocalInputError("The PDF could not be read. Please upload a clear CBC report.") from exc


def _ocr_png(image: Image.Image) -> str:
    if image.width * image.height > 40_000_000:
        raise LocalInputError("The image is too large to read. Please upload a smaller clear image.")
    buf = io.BytesIO()
    ImageOps.exif_transpose(image).convert("RGB").save(buf, format="PNG")
    logger.info("OCR method=tesseract; reading image locally")
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "--psm", "3"],
            input=buf.getvalue(), capture_output=True, timeout=30, check=False,
        )
    except FileNotFoundError as exc:
        raise LocalServiceError("Tesseract is required for local report reading.") from exc
    except subprocess.TimeoutExpired as exc:
        raise LocalServiceError("Local OCR timed out. Please try a clearer, smaller file.") from exc
    if result.returncode != 0:
        raise LocalServiceError("Local OCR failed. Check the Tesseract installation.")
    return result.stdout.decode("utf-8", errors="replace")


def extract_ocr_text(contents: bytes, content_type: str) -> str:
    if content_type == "application/pdf":
        try:
            import pymupdf
        except ImportError as exc:
            raise LocalServiceError("Install PyMuPDF to read PDFs locally.") from exc
        try:
            with pymupdf.open(stream=contents, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise LocalInputError("Please upload an unlocked PDF.")
                if len(doc) > 10:
                    raise LocalInputError("Please upload a CBC report of up to 10 pages.")
                pages = []
                for page in doc:
                    text = page.get_text("text", sort=True)
                    if len(re.sub(r"\W", "", text)) < 30:
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False)
                        with Image.open(io.BytesIO(pix.tobytes("png"))) as image:
                            text = _ocr_png(image)
                    else:
                        logger.info("OCR method=pdf_text; reading embedded text locally")
                    pages.append(text)
                return "\n".join(pages)
        except (LocalInputError, LocalServiceError):
            raise
        except Exception as exc:
            raise LocalInputError("The PDF could not be read. Please upload a clear CBC report.") from exc
    try:
        with Image.open(io.BytesIO(contents)) as image:
            return _ocr_png(image)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise LocalInputError("The image could not be read. Please upload a clear CBC report.") from exc


def vision_page_images(contents: bytes, content_type: str) -> list[bytes]:
    """Render bounded PNG pages for an explicitly enabled vision request."""
    def encode(image: Image.Image) -> bytes:
        if image.width * image.height > 40_000_000:
            raise LocalInputError("The image is too large to read.")
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((2200, 2200), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()

    try:
        if content_type == "application/pdf":
            import pymupdf
            with pymupdf.open(stream=contents, filetype="pdf") as doc:
                if doc.needs_pass or not 1 <= len(doc) <= 10:
                    raise LocalInputError("Please upload an unlocked PDF of up to 10 pages.")
                pages = []
                for page in doc:
                    scale = min(2, 2200 / max(page.rect.width, page.rect.height, 1))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                    with Image.open(io.BytesIO(pix.tobytes("png"))) as image:
                        pages.append(encode(image))
                return pages
        with Image.open(io.BytesIO(contents)) as image:
            return [encode(image)]
    except ImportError as exc:
        raise LocalServiceError("Install PyMuPDF to read PDFs locally.") from exc
    except LocalInputError:
        raise
    except Exception as exc:
        raise LocalInputError("The document could not be rendered for vision reading.") from exc


def _normalize_line(text: str) -> str:
    return " ".join(text.lower().replace("µ", "u").replace("μ", "u").split())


def _anc_parts(line: str, label_override: str | None = None) -> tuple[float, str, float] | None:
    """Return reported value, normalized unit spelling and cells per µL."""
    text = line.lower().replace("µ", "u").replace("μ", "u")
    text = text.translate(str.maketrans({"³": "^3", "⁶": "^6", "⁹": "^9", "²": "^2"}))
    label = (r"(?:\banc\b(?:\s*\(absolute\s+neutrophil\s+count\))?"
             r"|\babsolute\s+neutrophils?(?:\s+count)?\b"
             r"|\babs\.?\s+neutrophils?\b"
             r"|\bneutrophils?\s*[,(:]?\s*(?:absolute|abs\.?)(?:\s+count)?\s*\)?"
             r"|\bneut(?:rophils?)?\s*#|\bneutrophils?\b)")
    if label_override is not None:
        label = label_override
    number = r"(?P<value>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    unit = (r"(?P<unit>(?:(?:[x×]?\s*10\s*[\^*]?\s*[369])"
            r"|(?:thou(?:s(?:and)?)?\.?|k|cells?))?\s*/\s*(?:ul|ml|mm\^?3|cu\s*mm|cmm|l))")
    patterns = (
        label + r"\s*(?:\(anc\))?\s*[:=|]?\s*" + number + r"\s*" + unit + r"(?![a-z0-9])",
        label + r"\s*\(\s*" + unit + r"\s*\)\s*[:=|]?\s*" + number + r"(?![\d.%])",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        value = float(match.group("value").replace(",", ""))
        reported_unit = re.sub(r"\s+", "", match.group("unit"))
        numerator, denominator = reported_unit.split("/")
        if numerator in ("thou", "thou.", "thous", "thous.", "thousand", "thousand.", "k"):
            count_scale = 1000
        elif numerator in ("", "cell", "cells"):
            count_scale = 1
        else:
            power = re.fullmatch(r"[x×]?10[\^*]?([369])", numerator)
            if not power:
                return None
            count_scale = 10 ** int(power.group(1))
        volume_scale = {"l": 0.000001, "ml": 0.001, "ul": 1, "mm3": 1, "mm^3": 1,
                        "cumm": 1, "cmm": 1}[denominator]
        normalized = value * count_scale * volume_scale
        if math.isfinite(normalized) and 0 <= normalized <= 1_000_000:
            return value, reported_unit, normalized
    return None


def _anc_from_line(line: str) -> float | None:
    parts = _anc_parts(line)
    return parts[2] if parts else None


def _wbc_and_neutrophil_percent(text: str) -> tuple[set[float], set[float]]:
    wbc_label = (r"(?:\btotal\s+leu[ck]ocyte\s+count|\bwhite\s+blood\s+cell(?:s|\s+count)?"
                 r"|\b(?:wbc|tlc)\b)(?:\s*\((?:wbc|tlc)\))?")
    wbc_values = set()
    percentages = set()
    percent_pattern = r"\bneutrophils?\b\s*[:=|]?\s*(\d+(?:\.\d+)?)\s*%"
    for line in text.splitlines():
        parts = _anc_parts(line, wbc_label)
        if parts:
            wbc_values.add(parts[2])
        for match in re.finditer(percent_pattern, line, re.I):
            percent = float(match.group(1))
            if 0 <= percent <= 100:
                percentages.add(percent)
    return wbc_values, percentages


def calculated_anc(text: str) -> float | None:
    # Separate bands require review to avoid counting them twice.
    if re.search(r"\b(?:bands?|band\s+neutrophils?)\s*[:=|]?\s*\d+(?:\.\d+)?\s*%", text, re.I):
        logger.info("Calculated ANC unavailable: separate bands need review")
        return None
    wbc_values, percentages = _wbc_and_neutrophil_percent(text)
    if len(wbc_values) != 1 or len(percentages) != 1:
        logger.info("Calculated ANC unavailable: missing or conflicting inputs")
        return None
    anc = next(iter(wbc_values)) * next(iter(percentages)) / 100
    logger.info("Calculated ANC from WBC and neutrophil percentage")
    return anc


def _corroborate_unscaled_anc(text: str, anc: float) -> float | None:
    """Resolve a fractional, unscaled ANC only when WBC and neutrophil % agree."""
    wbc_values, percentages = _wbc_and_neutrophil_percent(text)
    if len(wbc_values) != 1 or len(percentages) != 1:
        logger.info("ANC scale unresolved: missing or conflicting WBC/neutrophil percentage")
        return None
    expected = next(iter(wbc_values)) * next(iter(percentages)) / 100
    if expected <= 0:
        return None
    if math.isclose(anc, expected, rel_tol=0.01, abs_tol=1):
        return anc
    if math.isclose(anc * 1000, expected, rel_tol=0.01, abs_tol=1):
        logger.info("ANC scale corrected by 1000 using WBC and neutrophil percentage")
        return anc * 1000
    logger.info("ANC scale unresolved: count disagrees with WBC and neutrophil percentage")
    return None


def validated_anc(text: str, data: dict) -> float | None:
    # Require a unique absolute count with an explicit unit in the OCR text.
    lines = text.splitlines()
    candidates = set()
    for index in range(len(lines)):
        for size in (1, 2, 3):
            excerpt = "\n".join(lines[index:index + size])
            if len(excerpt) > 160:
                continue
            parts = _anc_parts(excerpt)
            if parts:
                candidates.add(parts[2])
    if len(candidates) != 1:
        label_present = bool(re.search(r"\b(?:anc|neutrophils?|neut\s*#)\b", text, re.I))
        unit_present = bool(re.search(r"(?:thou(?:s(?:and)?)?\.?|10\s*[\^*]?\s*[39]|k)\s*/", text, re.I))
        logger.info("ANC validation: OCR candidate count=%d label_present=%s unit_present=%s model_value_present=%s",
                    len(candidates), label_present, unit_present, data.get("anc_value") is not None)
        return None
    ocr_anc = next(iter(candidates))
    value, unit = data.get("anc_value"), data.get("anc_unit")
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0 or not isinstance(unit, str)):
        logger.info("ANC validation: extracted value or unit missing or invalid")
        return None
    parts = _anc_parts(f"ANC {value} {unit}")
    normalized_unit = unit.lower().replace("µ", "u").replace("μ", "u")
    normalized_unit = normalized_unit.translate(str.maketrans({"³": "^3", "⁶": "^6", "⁹": "^9", "²": "^2"}))
    normalized_unit = re.sub(r"\s+", "", normalized_unit)
    if (not parts or parts[1] != normalized_unit
            or not math.isclose(parts[2], ocr_anc, rel_tol=1e-9)):
        logger.info("ANC validation: extracted value or unit did not match OCR")
        return None
    # Some reports print an unscaled /µL label alongside a value in thousands.
    # Require independent corroboration for small fractional counts.
    if parts[1] in ("/ul", "cell/ul", "cells/ul", "/mm3", "/mm^3", "cell/mm3", "cells/mm3", "cell/mm^3", "cells/mm^3") and 0 < parts[2] < 100 and not parts[2].is_integer():
        return _corroborate_unscaled_anc(text, parts[2])
    return parts[2]


def detected_markers(text: str) -> list[str]:
    return [name for name, pattern in CBC_MARKERS.items()
            if re.search(pattern, text, re.IGNORECASE)]


def anc_analysis_text(text: str) -> str:
    """Build model input from known CBC labels and parsed numbers only."""
    lines = [f"CBC marker: {name}" for name in detected_markers(text)]
    source_lines = text.splitlines()
    counts = set()
    for index in range(len(source_lines)):
        for size in (1, 2, 3):
            excerpt = "\n".join(source_lines[index:index + size])
            if len(excerpt) <= 160:
                parts = _anc_parts(excerpt)
                if parts:
                    counts.add((parts[0], parts[1]))
    for value, unit in sorted(counts):
        # Both fields come from the numeric and unit allowlists in _anc_parts.
        lines.append(f"ANC {value} {unit}")

    wbc_values, percentages = _wbc_and_neutrophil_percent(text)
    separate_bands = re.search(
        r"\b(?:bands?|band\s+neutrophils?)\s*[:=|]?\s*\d+(?:\.\d+)?\s*%", text, re.I
    )
    if not separate_bands:
        for value in sorted(wbc_values):
            lines.append(f"WBC {value} cells/ul")
        for value in sorted(percentages):
            lines.append(f"Neutrophils {value}%")
    return "\n".join(lines)
