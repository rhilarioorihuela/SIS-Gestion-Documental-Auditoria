from pathlib import Path, PurePosixPath
import os
import re
import shutil
import stat
import subprocess
from zipfile import ZipFile

import docx
import openpyxl
import pymupdf

MAX_ARCHIVE_ENTRIES = 350
MAX_ARCHIVE_TOTAL = 128 * 1024 * 1024
MAX_ENTRY = 64 * 1024 * 1024
MAX_PAGES = 150
MAX_CHARS = 1_000_000


def archive_name(entry):
    name = entry.filename.replace("\\", "/")
    path = PurePosixPath(name)
    mode = entry.external_attr >> 16
    if not path.parts or path.is_absolute() or ".." in path.parts or ":" in name or len(path.parts) > 9:
        raise ValueError("Ruta o profundidad de archivo no permitida.")
    if stat.S_ISLNK(mode) or entry.flag_bits & 1:
        raise ValueError("El archivo contiene un enlace o está cifrado.")
    if entry.file_size > MAX_ENTRY or entry.file_size > max(1024 * 1024, entry.compress_size * 250):
        raise ValueError("El archivo excede los límites de descompresión.")
    return path.as_posix()


def inspect_office(path):
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES or sum(item.file_size for item in entries) > MAX_ARCHIVE_TOTAL:
            raise ValueError("El documento Office excede los límites de descompresión.")
        for item in entries:
            archive_name(item)


def tesseract_command():
    """Ejecutable de Tesseract: TESSERACT_CMD, el PATH o la instalación de Windows (para todos o por usuario)."""
    configured = os.environ.get("TESSERACT_CMD")
    if configured:
        return configured
    found = shutil.which("tesseract")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"):
        candidate = Path(base) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.exists():
            return str(candidate)
    return None


def ocr_page(page):
    """Texto de una página escaneada con Tesseract (en el propio servidor, sin servicios externos), o None."""
    command = tesseract_command()
    if not command or page.rect.width * page.rect.height * (180 / 72) ** 2 > 24_000_000:
        return None
    pixmap = page.get_pixmap(dpi=180)
    try:
        output = subprocess.run(
            [command, "stdin", "stdout", "-l", os.environ.get("OCR_LANGUAGE", "spa")],
            input=pixmap.tobytes("png"), capture_output=True, check=True, timeout=40,
        )
    except (subprocess.SubprocessError, OSError):
        return None
    return output.stdout.decode("utf-8", "replace")


def pdf_parts(path):
    with pymupdf.open(path, filetype="pdf") as pdf:
        if pdf.needs_pass or len(pdf) > MAX_PAGES:
            raise ValueError("PDF cifrado o con más páginas que el límite de demostración.")
        for page in pdf:
            text = page.get_text().strip()
            anchor = f"Página {page.number + 1}"
            if len(re.sub(r"\W", "", text)) >= 12:
                yield text, anchor, "PyMuPDF", "digital"
                continue
            recognized = ocr_page(page)
            if recognized is None:
                if text:
                    yield text, anchor, "PyMuPDF", "digital"
                yield "", anchor, "Tesseract", "ocr_error"
                continue
            yield recognized, anchor, "Tesseract", "ocr"


def docx_parts(path):
    inspect_office(path)
    with path.open("rb") as file:
        document = docx.Document(file)
    for index, paragraph in enumerate(document.paragraphs, 1):
        yield paragraph.text, f"Párrafo {index}", "python-docx", "digital"
    for table_index, table in enumerate(document.tables, 1):
        for index, cells in enumerate(table.rows, 1):
            yield " | ".join(cell.text for cell in cells.cells), f"Tabla {table_index}, fila {index}", "python-docx", "digital"


def xlsx_parts(path):
    inspect_office(path)
    with path.open("rb") as file:
        book = openpyxl.load_workbook(file, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                if (sheet.max_row or 0) > 20000 or (sheet.max_column or 0) > 150:
                    raise ValueError("Una hoja supera el límite de filas o columnas.")
                for index, cells in enumerate(sheet.iter_rows(max_col=min(sheet.max_column or 150, 150), values_only=True), 1):
                    if index > 20000:
                        raise ValueError("Una hoja supera el límite de filas.")
                    values = [f"{openpyxl.utils.get_column_letter(i)}={value}" for i, value in enumerate(cells, 1) if value is not None]
                    yield " | ".join(values), f"{sheet.title}, fila {index}", "openpyxl", "digital"
        finally:
            book.close()


def parts(path, filename):
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return pdf_parts(path)
    if suffix == ".docx":
        return docx_parts(path)
    if suffix == ".xlsx":
        return xlsx_parts(path)
    if suffix == ".txt":
        if path.stat().st_size > MAX_CHARS:
            raise ValueError("El archivo de texto excede el límite de extracción.")
        return [(path.read_text(encoding="utf-8"), "Texto", "UTF-8", "digital")]
    raise ValueError("Formato sin extractor. El original está disponible para revisión.")


def segments(text):
    text = text.strip()
    offset = 0
    while offset < len(text):
        stop = min(offset + 2500, len(text))
        if stop < len(text):
            space = text.rfind(" ", offset + 1800, stop)
            if space > offset:
                stop = space
        yield text[offset:stop].strip()
        if stop == len(text):
            break
        offset = stop - 180
