"""Local document text extraction and ANC verification for OpenRouter."""

import io
import logging
import math
import re
import subprocess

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
def _ocr_png(image: Image.Image) -> str:
    if image.width * image.height > 40_000_000:
        raise LocalInputError("The image is too large to read. Please upload a smaller clear image.")
    buf = io.BytesIO()
    ImageOps.exif_transpose(image).convert("RGB").save(buf, format="PNG")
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
            r"|(?:thou(?:s(?:and)?)?\.?|k|cells?))?\s*/\s*(?:ul|ml|mm\^?3|l))")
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
        volume_scale = {"l": 0.000001, "ml": 0.001, "ul": 1, "mm3": 1, "mm^3": 1}[denominator]
        normalized = value * count_scale * volume_scale
        if math.isfinite(normalized) and 0 <= normalized <= 1_000_000:
            return value, reported_unit, normalized
    return None


def _anc_from_line(line: str) -> float | None:
    parts = _anc_parts(line)
    return parts[2] if parts else None


def _corroborate_unscaled_anc(text: str, anc: float) -> float | None:
    """Resolve a fractional, unscaled ANC only when WBC and neutrophil % agree."""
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
