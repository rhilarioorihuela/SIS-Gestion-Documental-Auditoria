"""Produce archivos ficticios reproducibles para los dos formatos y el OCR."""

import argparse
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from openpyxl import Workbook
import pymupdf

from sigeda.imports import HEADERS


SHARED_HASH = "a" * 64


def index_book(destination):
    """Índice ficticio con las particularidades observadas en el formato real (sin datos reales)."""
    values = {
        "PAQUETES": [
            {"ID_PAQUETE": "PKG-DEMO-001", "ID_PROCESAMIENTO": "PRC-DEMO-001", "FECHA_HORA_INGRESO": "2026-10-13 14:49:00",
             "TIPO_PAQUETE": "ARCHIVO", "NOMBRE_ORIGINAL_PAQUETE": "respuesta.zip", "RUTA_ENTRADA": "00_ENTRADA/respuesta.zip",
             "HASH_PAQUETE": "", "NUMERO_ELEMENTOS_DETECTADOS": 3.0, "ESTADO": "PROCESADO"},
            {"ID_PAQUETE": "PKG-DEMO-002", "ID_PROCESAMIENTO": "PRC-DEMO-001", "FECHA_HORA_INGRESO": "2026-10-13 15:00:00",
             "TIPO_PAQUETE": "CARPETA", "NOMBRE_ORIGINAL_PAQUETE": "Anexos", "RUTA_ENTRADA": "00_ENTRADA/Anexos",
             "ESTADO": "PROCESADO-CON-OBSERVACION", "OBSERVACION": "Carpeta sintética"},
        ],
        "DOCUMENTOS": [
            {"ID_DOCUMENTO": "D-DEMO-001", "ID_PAQUETE": "PKG-DEMO-001", "ID_PROCESAMIENTO": "PRC-DEMO-001",
             "FECHA_HORA_INGRESO": "2026-10-13 14:49:00", "NOMBRE_ORIGINAL": "acta.pdf", "TIPO_DOCUMENTO": "Acta",
             "RUTA_ORIGINAL": "03_RESPUESTAS_ENTIDAD/acta.pdf", "RUTA_INTERNA_ORIGINAL": "1/acta.pdf",
             "HASH_SHA256": SHARED_HASH, "TAMANO": 2048.0, "EXTENSION": "pdf",
             "GRUPO_DOCUMENTAL": "03_RESPUESTAS_ENTIDAD", "ESTADO": "PROCESADO", "FECHA_DOCUMENTO": ""},
            {"ID_DOCUMENTO": "D-DEMO-002", "ID_PAQUETE": "PKG-DEMO-002", "ID_PROCESAMIENTO": "PRC-DEMO-001",
             "FECHA_HORA_INGRESO": "2026-10-13 15:00:00", "NOMBRE_ORIGINAL": "acta (copia).pdf",
             "RUTA_ORIGINAL": "00_ENTRADA/Anexos/acta (copia).pdf", "HASH_SHA256": SHARED_HASH, "TAMANO": 2048.0,
             "GRUPO_DOCUMENTAL": "03_RESPUESTAS_ENTIDAD", "ESTADO": "PROCESADO-CON-OBSERVACION", "DUPLICADO_DE": "D-DEMO-001"},
            {"ID_DOCUMENTO": "D-DEMO-003", "ID_PAQUETE": "PKG-DEMO-002", "ID_PROCESAMIENTO": "PRC-DEMO-001",
             "FECHA_HORA_INGRESO": "2026-10-13 15:00:00", "NOMBRE_ORIGINAL": "anexo-escaneado.pdf",
             "RUTA_ORIGINAL": "00_ENTRADA/Anexos/anexo-escaneado.pdf", "HASH_SHA256": "", "TAMANO": "",
             "GRUPO_DOCUMENTAL": "03_RESPUESTAS_ENTIDAD", "ID_DOCUMENTO_PADRE": "D-DEMO-001", "ESTADO": "REVISAR"},
            {"ID_DOCUMENTO": "D-DEMO-004", "ID_PAQUETE": "PKG-DEMO-001", "ID_PROCESAMIENTO": "PRC-DEMO-001",
             "FECHA_HORA_INGRESO": "2026-10-09 10:00:00", "NOMBRE_ORIGINAL": "oficio-015.pdf", "TIPO_DOCUMENTO": "Oficio",
             "RUTA_ORIGINAL": "02_REQUERIMIENTOS_INFORMACION/oficio-015.pdf", "HASH_SHA256": "b" * 64, "TAMANO": 1024.0,
             "GRUPO_DOCUMENTAL": "02_REQUERIMIENTOS_INFORMACION", "ESTADO": "PROCESADO", "FECHA_DOCUMENTO": "2026-10-09"},
        ],
        "REQUERIMIENTOS": [
            {"ID_REQUERIMIENTO": "REQ-DEMO-001", "ID_DOCUMENTO_REQUERIMIENTO": "D-DEMO-004",
             "NUMERO_OFICIO": "Oficio N° 015-2026-DEMO", "FECHA_OFICIO": "2026-10-09", "PUNTO": point,
             "TEXTO_SOLICITADO": f"Texto literal del numeral {point}", "DESCRIPCION_BREVE": f"Resumen {point}",
             "ESTADO_ATENCION": status, "OBSERVACION": ""}
            for point, status in (("P01", "RESPUESTA-IDENTIFICADA"), ("P02", "SIN-RESPUESTA"))
        ],
        "RELACIONES": [
            {"ID_RELACION": "REL-DEMO-001", "ID_DOCUMENTO": "D-DEMO-001", "ID_REQUERIMIENTO": "REQ-DEMO-001",
             "TIPO_RELACION": "DIRECTA", "CONFIANZA": "ALTA", "ESTADO_VALIDACION": "VALIDADA",
             "JUSTIFICACION_BREVE": "Relación sintética a nivel de oficio"},
            {"ID_RELACION": "REL-DEMO-002", "ID_DOCUMENTO": "D-INEXISTENTE", "ID_REQUERIMIENTO": "REQ-DEMO-001", "PUNTO": "P01",
             "TIPO_RELACION": "DIRECTA", "CONFIANZA": "ALTA", "ESTADO_VALIDACION": "PROPUESTA-AGENTE"},
            {"ID_RELACION": "REL-DEMO-003", "ID_DOCUMENTO": "D-DEMO-002", "ID_REQUERIMIENTO": "REQ-DEMO-001", "PUNTO": "P01",
             "TIPO_RELACION": "NO-DETERMINADA", "CONFIANZA": "MEDIA", "ESTADO_VALIDACION": "PROPUESTA-AGENTE",
             "JUSTIFICACION_BREVE": "Variante histórica del tipo de relación"},
            {"ID_RELACION": "REL-DEMO-004", "ID_DOCUMENTO": "D-DEMO-003", "ID_REQUERIMIENTO": "REQSIN",
             "TIPO_RELACION": "NO_DETERMINADA", "CONFIANZA": "BAJA", "ESTADO_VALIDACION": "REVISAR"},
        ],
        "PROCESAMIENTOS": [{"ID_PROCESAMIENTO": "PRC-DEMO-001", "TIPO": "PROCESAMIENTO-INICIAL",
                            "FECHA_HORA_INICIO": "2026-10-13 14:49:00", "FECHA_HORA_FIN": "2026-10-13 17:40:00",
                            "VERSION_REGLAS": "Reglas sintéticas 1", "NUMERO_PAQUETES": 2.0, "NUMERO_DOCUMENTOS": 4.0,
                            "ESTADO": "PROCESADO", "RESUMEN": "Procesamiento ficticio"}],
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
    # Formato observado en la matriz real: fechas dd.mm.aaaa como texto, filas combinadas por oficio,
    # medio de recepción en texto libre y años mal digitados que deben reportarse sin corregirse.
    sheet.append([None, "015-2026-DEMO", "C1-SINT-15", "09.10.2026", "Entidad ficticia", "Requerimiento de información sintética",
                  "Comentario original", "09.10.2026", "C2-SINT-01", "DOC-012", "13.10.2026", "Remite respuesta parcial",
                  "Recibido el 14/10/2026 SGD-DEMO-2026", "SGD virtual"])
    sheet.append([None, None, None, None, None, None, None, None, "C2-SINT-02", "Oficio N° 020-2026-DEMO",
                  "14.10.2026", "Remite información complementaria", None, "correo del 15.10.2026"])
    sheet.append([None, "016-2026-DEMO", "C1-SINT-16", "05.10.2027", "Entidad ficticia", "Reiterativo de atención",
                  "Año de emisión mal digitado en la fuente", "05.10.2026", None, None, None, None, None, None])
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
