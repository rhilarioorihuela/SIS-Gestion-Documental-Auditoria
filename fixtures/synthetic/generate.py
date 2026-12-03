"""Produce archivos ficticios reproducibles para los dos formatos y el OCR."""

import argparse
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from openpyxl import Workbook
import pymupdf

from sigeda.imports import HEADERS


def index_book(destination):
    values = {
        "PAQUETES": [{"ID_PAQUETE": "PKG-DEMO-001", "ID_PROCESAMIENTO": "PRC-DEMO-001"}],
        "DOCUMENTOS": [{"ID_DOCUMENTO": "D-DEMO-001", "ID_PAQUETE": "PKG-DEMO-001",
                        "NOMBRE_ORIGINAL": "Acta ficticia", "RUTA_ORIGINAL": "03_RESPUESTAS_ENTIDAD/acta.pdf",
                        "HASH_SHA256": "a" * 64, "GRUPO_DOCUMENTAL": "03_RESPUESTAS_ENTIDAD"}],
        "REQUERIMIENTOS": [{"ID_REQUERIMIENTO": "REQ-DEMO-001", "ID_DOCUMENTO_REQUERIMIENTO": "D-DEMO-001",
                           "PUNTO": number, "TEXTO_SOLICITADO": f"Texto del numeral {number}"} for number in ("1", "1.1")],
        "RELACIONES": [{"ID_RELACION": "REL-DEMO-001", "ID_DOCUMENTO": "D-DEMO-001", "ID_REQUERIMIENTO": "REQ-DEMO-001"},
                       {"ID_RELACION": "REL-DEMO-002", "ID_DOCUMENTO": "D-INEXISTENTE", "ID_REQUERIMIENTO": "REQ-DEMO-001", "PUNTO": "1"}],
        "PROCESAMIENTOS": [{"ID_PROCESAMIENTO": "PRC-DEMO-001", "TIPO": "Sintético"}],
    }
    book = Workbook()
    book.remove(book.active)
    for title, field_names in HEADERS.items():
        sheet = book.create_sheet(title)
        fields = field_names.split()
        sheet.append(fields)
        for record in values[title]:
            sheet.append([record.get(field) for field in fields])
    book.save(destination)


def correspondence_book(destination):
    book = Workbook()
    sheet = book.active
    sheet.title = "EP-MC"
    sheet.merge_cells("B2:H2")
    sheet.merge_cells("I2:N2")
    sheet["B2"], sheet["I2"] = "Emitidos", "Recibidos"
    sheet.append([None, "Oficio", "Código", "Emisión", "Entidad", "Asunto", "Comentario", "Notificación",
                  "Código", "Documento", "Emisión", "Asunto", "Comentario", "Medio"])
    sheet.append([None, "015-DEMO", "C1-SINT-15", "2026-10-09", "Entidad ficticia", "Solicitud de datos",
                  "Comentario original", "2026-10-09", "C2-SINT-01", "DOC-012", "2026-10-13", "Entrega parcial",
                  "Recibido el 14/10/2026 SGD-DEMO-2026", "SGD virtual"])
    sheet.append([None, None, None, None, None, None, None, None, "C2-SINT-02", None,
                  "2026-10-14", "Entrega complementaria", None, "Correo electrónico"])
    sheet.merge_cells("B4:B5")
    sheet.merge_cells("C4:C5")
    book.save(destination)


def document_package(destination):
    with pymupdf.open() as pdf, pymupdf.open() as scanned:
        page = pdf.new_page()
        page.insert_text((70, 90), "Acta sintetica de inversiones. Fuente digital. CUI 2745678.", fontsize=16)
        pdf.save(destination / "acta-digital.pdf")
        scan = scanned.new_page(width=page.rect.width, height=page.rect.height)
        scan.insert_image(scan.rect, pixmap=page.get_pixmap(dpi=180))
        scanned.save(destination / "acta-escaneada.pdf")
    word = Document()
    word.add_paragraph("Anexo de supervisión sintético. Identificador SUPERVISIONFICTICIA.")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "Periodo de demostración."
    word.save(destination / "anexo.docx")
    book = Workbook()
    book.active.title = "Inversiones"
    book.active.append(["Proyecto", "CUI", "Marcador"])
    book.active.append(["Proyecto ficticio", "2745678", "PLANILLASINTETICA"])
    book.save(destination / "cuadro.xlsx")
    with ZipFile(destination / "respuesta.zip", "w") as archive:
        for name in ("acta-digital.pdf", "acta-escaneada.pdf", "anexo.docx", "cuadro.xlsx"):
            archive.write(destination / name, f"1/{name}")


def generate(destination):
    destination.mkdir(parents=True, exist_ok=True)
    index_book(destination / "indice-sintetico.xlsx")
    correspondence_book(destination / "correspondencia-sintetica.xlsx")
    document_package(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    generate(parser.parse_args().destination)
