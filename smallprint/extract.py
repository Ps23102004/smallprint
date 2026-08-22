"""Provides functions to extract text content from various file formats like PDF, DOCX, and TXT."""
import os
import sys
import zipfile
import xml.etree.ElementTree as ET


class ExtractionError(Exception):
    """Custom exception raised when text extraction fails for any reason."""
    pass


def extract_pdf(path: str) -> str:
    """
    Extracts text content from a PDF file.

    Args:
        path: The file path to the PDF document.

    Returns:
        The extracted text content as a string.

    Raises:
        ExtractionError: If pypdf is not installed or if no text can be extracted.
    """
    try:
        import pypdf
    except ImportError:
        raise ExtractionError(
            "pypdf is not installed. Run: pip install pypdf\nOr re-save the document as .txt and try again."
        )
    try:
        reader = pypdf.PdfReader(path)
        parts = []
        for page in reader.pages:
            text = page.extract_text() or ""
            parts.append(text)
        result = "\n".join(parts)
        if not result.strip():
            raise ExtractionError("No extractable text found. The file may be a scanned image.")
        return result
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError(f"Could not read PDF: {e}")


def extract_docx(path: str) -> str:
    """
    Extracts text content from a DOCX file by parsing its internal XML structure.

    Args:
        path: The file path to the DOCX document.

    Returns:
        The extracted text content as a string.

    Raises:
        ExtractionError: If the file cannot be parsed or is corrupted.
    """
    try:
        with zipfile.ZipFile(path) as z:
            if "word/document.xml" not in z.namelist():
                raise ExtractionError("Could not parse this .docx file. It may be corrupted or not a real Word document.")
            with z.open("word/document.xml") as f:
                tree = ET.parse(f)
                root = tree.getroot()
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ExtractionError):
        raise ExtractionError("Could not parse this .docx file. It may be corrupted or not a real Word document.")
    except Exception:
        raise ExtractionError("Could not parse this .docx file. It may be corrupted or not a real Word document.")

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs = []
    for p in root.findall(".//w:p", ns):
        texts = []
        for t in p.findall(".//w:t", ns):
            if t.text:
                texts.append(t.text)
        para_text = "".join(texts)
        if para_text:
            paragraphs.append(para_text)
    result = "\n".join(paragraphs)
    return result


def extract_txt(path: str) -> str:
    """
    Reads and returns the entire content of a plain text file.

    Args:
        path: The file path to the TXT document.

    Returns:
        The content of the text file as a string.

    Raises:
        ExtractionError: If the file cannot be read due to OS errors.
    """
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as e:
        raise ExtractionError(f"Could not read text file: {e}")


def extract_stdin() -> str:
    """
    Reads all input provided via standard input (stdin).

    Returns:
        The content read from standard input as a string.
    """
    return sys.stdin.read()


def extract(path: str | None) -> str:
    """
    Determines the file type based on the path and extracts the text content.

    Args:
        path: The path to the file, or None/'-' to read from stdin.

    Returns:
        The extracted text content as a string.

    Raises:
        ExtractionError: If the file does not exist or extraction fails.
    """
    if path is None or path == "-":
        return extract_stdin()
    if not os.path.exists(path):
        raise ExtractionError(f"File not found: {path}")
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix == ".docx":
        return extract_docx(path)
    return extract_txt(path)