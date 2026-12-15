"""Expediente de DEMOSTRACIÓN para probar la evaluación por punto con ChatGPT (MCP), con datos ficticios (15/12/2026).

Crea una auditoría aparte con la misma comisión que otra existente y un pedido equivalente al C1.1.2 real:
- C1.1.1: oficio de la comisión (PDF digital) con 8 numerales; el 7 pide el POI 2024 articulado (OEI → AEI → AOI).
- C2.1.1: respuesta de la entidad (PDF digital) con anexos que SADE NO ha leído (sin trabajos de lectura ni texto):
  .1 Excel del POI 2024 (hoja «POI 2024»: códigos OEI, AEI y AOI en las columnas A, C y E; tres AOI sin presupuesto),
  .2 Mapa de procesos ESCANEADO (PDF solo de imágenes; el diagrama de nivel 0 está en la página 3),
  .3 Informe técnico (PDF digital de 3 páginas), .4 Organigrama (imagen PNG).
  Relaciones confirmadas: .1 → numeral 7 y .3 → numeral 2; .2 y .4 quedan sin vincular (para probar el inventario).

Uso (en el servidor): docker compose ... run --rm migrate python -m sigeda.cli demo-evaluacion --como ADE-2026-1
"""

from datetime import timedelta
from io import BytesIO

import openpyxl
import pymupdf
from openpyxl.styles import Font
from sqlalchemy import select, text

from . import models as m, papers
from .security import Scope, set_scope
from .storage import register_document
from .workflow import business_due, today

NAME = "DEMOSTRACIÓN · Evaluación por punto con ChatGPT (datos ficticios)"
ENTITY = "Gobierno Regional de Demostración (ficticio)"
POINTS = [
    ("Organigrama vigente y Reglamento de Organización y Funciones (ROF).", "Organigrama y ROF"),
    ("Informe de evaluación de resultados del PEI correspondiente al año 2024.", "Evaluación del PEI 2024"),
    ("Relación del personal de la Oficina de Planeamiento con su cargo y régimen laboral.", "Personal de Planeamiento"),
    ("Directivas internas vigentes sobre planeamiento y seguimiento.", "Directivas de planeamiento"),
    ("Actas del comité de planeamiento del año 2024.", "Actas del comité 2024"),
    ("Reporte de seguimiento del POI 2024 registrado en el aplicativo CEPLAN V.01.", "Seguimiento del POI 2024"),
    ("Plan Operativo Institucional (POI) 2024 en formato Excel, con la articulación de cada actividad operativa (AOI) "
     "a la acción estratégica institucional (AEI) y al objetivo estratégico institucional (OEI) del PEI, indicando la "
     "unidad orgánica responsable, la meta física y el presupuesto asignado a cada AOI.", "POI 2024 articulado OEI-AEI-AOI"),
    ("Mapa de procesos de nivel 0 aprobado y el documento (resolución) que lo aprueba.", "Mapa de procesos nivel 0"),
]


def text_pdf(pages):
    """PDF con texto digital: una página por elemento."""
    document = pymupdf.open()
    for body in pages:
        page = document.new_page(width=595, height=842)
        page.insert_textbox(pymupdf.Rect(56, 56, 540, 800), body, fontsize=10.5, fontname="helv")
    return document.tobytes()


def scanned_pdf(pages):
    """PDF solo de imágenes (como un escaneo): cada página se dibuja y se convierte en imagen, sin texto digital."""
    result = pymupdf.open()
    for draw in pages:
        source = pymupdf.open()
        page = source.new_page(width=595, height=842)
        draw(page)
        image = page.get_pixmap(dpi=110).tobytes("png")
        target = result.new_page(width=595, height=842)
        target.insert_image(target.rect, stream=image)
    return result.tobytes()


def plain_page(title, lines):
    def draw(page):
        page.insert_text((60, 80), title, fontsize=15, fontname="hebo")
        page.insert_textbox(pymupdf.Rect(60, 110, 540, 800), "\n".join(lines), fontsize=11, fontname="helv")
    return draw


def process_map(page):
    page.insert_text((60, 70), "MAPA DE PROCESOS - NIVEL 0", fontsize=16, fontname="hebo")
    page.insert_text((60, 90), "Gobierno Regional de Demostración (ficticio) - versión 02", fontsize=10, fontname="helv")
    rows = [("PROCESOS ESTRATÉGICOS", ["PE01 Planeamiento y presupuesto", "PE02 Gestión de la calidad", "PE03 Comunicaciones"]),
            ("PROCESOS MISIONALES", ["PM01 Gestión de inversiones", "PM02 Desarrollo económico", "PM03 Desarrollo social"]),
            ("PROCESOS DE APOYO", ["PA01 Logística", "PA02 Recursos humanos", "PA03 Tecnologías de la información"])]
    top = 130
    for title, boxes in rows:
        page.insert_text((60, top), title, fontsize=12, fontname="hebo")
        for index, label in enumerate(boxes):
            box = pymupdf.Rect(60 + index * 165, top + 12, 210 + index * 165, top + 62)
            page.draw_rect(box, color=(0, 0, 0), width=1.2)
            page.insert_textbox(box + (6, 12, -6, -4), label, fontsize=9.5, fontname="helv")
        top += 120
    page.insert_text((60, top + 20), "Elaborado por la Oficina de Planeamiento. Pendiente de aprobación por resolución.",
                     fontsize=10, fontname="helv")


def poi_excel():
    book = openpyxl.Workbook()
    cover = book.active
    cover.title = "Portada"
    cover["A1"] = "PLAN OPERATIVO INSTITUCIONAL 2024 (datos ficticios de demostración)"
    cover["A3"] = "Articulación AOI → AEI → OEI del PEI 2023-2027"
    sheet = book.create_sheet("POI 2024")
    sheet["A1"] = "POI 2024 - Gobierno Regional de Demostración (ficticio)"
    sheet["A2"] = "Fuente: aplicativo CEPLAN V.01 (simulado)"
    sheet["JQ4"] = "Activo AO"  # columna lejana (más allá de la 200), como en los Excel reales del aplicativo
    headers = ["Código OEI", "Objetivo estratégico institucional", "Código AEI", "Acción estratégica institucional",
               "Código AOI", "Actividad operativa", "Unidad orgánica", "Meta física", "Presupuesto (S/)"]
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(row=4, column=column, value=header)
        cell.font = Font(bold=True)
    data = [
        ("OEI.01", "Mejorar la competitividad regional", "AEI.01.01", "Asistencia técnica a productores", "AOI00012345",
         "Capacitación a productores agrarios", "Gerencia de Desarrollo Económico", 120, 85000),
        ("OEI.01", "Mejorar la competitividad regional", "AEI.01.02", "Infraestructura productiva", "AOI00012346",
         "Mantenimiento de canales de riego", "Gerencia de Infraestructura", 15, 240000),
        ("OEI.02", "Mejorar la calidad de los servicios de salud", "AEI.02.01", "Atención primaria oportuna", "AOI00012350",
         "Campañas de vacunación", "Dirección Regional de Salud", 40, None),
        ("OEI.02", "Mejorar la calidad de los servicios de salud", "AEI.02.02", "Equipamiento de establecimientos", "AOI00012351",
         "Adquisición de equipos biomédicos", "Dirección Regional de Salud", 8, 310000),
        ("OEI.03", "Fortalecer la gestión institucional", "AEI.03.01", "Gestión por procesos", "AOI00012360",
         "Elaboración del mapa de procesos", "Oficina de Planeamiento", 1, None),
        ("OEI.03", "Fortalecer la gestión institucional", "AEI.03.02", "Gestión del talento humano", "AOI00012361",
         "Programa de capacitación al personal", "Oficina de Recursos Humanos", 200, 45000),
        ("OEI.03", "Fortalecer la gestión institucional", "AEI.03.03", "Transformación digital", "AOI00012362",
         "Implementación de la mesa de partes digital", "Oficina de Tecnologías de la Información", 1, None),
    ]
    for offset, values in enumerate(data, 5):
        for column, value in enumerate(values, 1):
            sheet.cell(row=offset, column=column, value=value)
    summary = book.create_sheet("Resumen")
    summary["A1"], summary["B1"] = "Total AOI", "=COUNTA('POI 2024'!E5:E11)"
    summary["A2"], summary["B2"] = "Total presupuesto (S/)", 680000
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def organigram_png():
    document = pymupdf.open()
    page = document.new_page(width=500, height=300)
    page.insert_text((150, 40), "ORGANIGRAMA (ficticio)", fontsize=14, fontname="hebo")
    page.draw_rect(pymupdf.Rect(190, 60, 310, 100))
    page.insert_textbox(pymupdf.Rect(196, 70, 306, 98), "Gobernación", fontsize=10, fontname="helv")
    for index, label in enumerate(["Planeamiento", "Administración", "Infraestructura"]):
        box = pymupdf.Rect(40 + index * 150, 170, 170 + index * 150, 210)
        page.draw_rect(box)
        page.insert_textbox(box + (6, 10, -6, -2), label, fontsize=10, fontname="helv")
    return page.get_pixmap(dpi=96).tobytes("png")


def attach(ctx, letter, receipt, data, name, path, main=False):
    document = register_document(ctx, BytesIO(data), name, m.GROUPS[3] if letter.direction == "recibida" else m.GROUPS[2])
    occurrence = ctx.add(m.Occurrence, document_id=document.id, letter_id=letter.id,
                         receipt_id=receipt.id if receipt else None, path=path)
    papers.assign_attachment(ctx, occurrence, main=main)
    return document, occurrence


def create(db, like_code, name=NAME):
    """Crea la auditoría de demostración. Devuelve su código."""
    template = db.scalar(select(m.Audit).where(m.Audit.code == like_code))
    if template is None:
        raise SystemExit(f"No existe la auditoría {like_code}.")
    if db.scalar(select(m.Audit.id).where(m.Audit.name == name)):
        raise SystemExit("Ya existe la auditoría de demostración; no se crea otra.")
    members = list(db.execute(select(m.Member.user_id, m.Member.role).where(m.Member.audit_id == template.id)))
    chief = next((user for user, role in members if role == "jefe"), members[0][0])
    year = today().year
    number = db.execute(text("""INSERT INTO audit_counters (year, last) VALUES (:year, 1)
        ON CONFLICT (year) DO UPDATE SET last = audit_counters.last + 1 RETURNING last"""), {"year": year}).scalar_one()
    audit = m.Audit(code=f"ADE-{year}-{number}", name=name, entity=ENTITY, period="2024", stage="planeamiento",
                    os_part1="OS-DEMO-EVAL", created_by=chief)
    db.add(audit)
    db.flush()
    ctx = Scope(db, audit.id, chief, "jefe")
    set_scope(db, "audit_id", audit.id)
    ctx.add(m.Settings)
    for user_id, role in members:
        ctx.add(m.Member, user_id=user_id, role=role)
        ctx.add(m.CommissionHistory, part=1, user_id=user_id, role=role)

    issued = today() - timedelta(days=20)
    letter = ctx.add(m.Correspondence, direction="emitida", kind="Oficio", number=f"900-{year}-CG/DEMO", issued=issued,
                     entity=ENTITY, subject="Solicitud de información sobre planeamiento institucional (DEMOSTRACIÓN)",
                     letter_type="requerimiento", recipient_name="GOBERNADOR REGIONAL (FICTICIO)", created_by=chief)
    papers.assign(ctx, letter, 1)
    body = (f"OFICIO N.° 900-{year}-CG/DEMO\n\nSeñor Gobernador Regional (ficticio):\n\nEn el marco de la auditoría de "
            "desempeño, se solicita remitir en el plazo de diez (10) días hábiles la siguiente información:\n\n"
            + "\n".join(f"{index}. {point}" for index, (point, _) in enumerate(POINTS, 1))
            + "\n\nAtentamente,\nJefe de Comisión (ficticio)\n\nDocumento de demostración con datos ficticios.")
    attach(ctx, letter, None, text_pdf([body]), f"Oficio 900-{year}-CG-DEMO.pdf", f"Oficio 900-{year}-CG-DEMO.pdf", main=True)
    notified = issued + timedelta(days=1)
    request = ctx.add(m.Request, letter_id=letter.id, business_days=10, original_due=business_due(notified, 10, []),
                      calendar_version=1)
    ctx.add(m.Notification, request_id=request.id, effective=notified, channel="Casilla Electrónica - CGR",
            reference="CARGO-DEMO-EVAL")
    items = []
    for position, (point, summary) in enumerate(POINTS, 1):
        items.append(ctx.add(m.Item, request_id=request.id, numeral=str(position), position=position, text=point,
                             description=summary))

    received = issued + timedelta(days=12)
    answer = ctx.add(m.Correspondence, direction="recibida", kind="Oficio", number=f"045-{year}-GRD/GG",
                     issued=received - timedelta(days=1), entity=ENTITY, created_by=chief,
                     subject="Remite información solicitada (DEMOSTRACIÓN)")
    papers.assign(ctx, answer, papers.part_for(ctx, "recibida", [letter.id]))
    receipt = ctx.add(m.Receipt, letter_id=answer.id, received=received, channel="Casilla Electrónica - CGR",
                      sgd_codes=["SGD-DEMO-EVAL"], completeness="parcial")
    ctx.add(m.CorrespondenceLink, source_id=answer.id, target_id=letter.id, kind="responde")
    cover = (f"OFICIO N.° 045-{year}-GRD/GG\n\nAsunto: Remite información solicitada\nReferencia: Oficio N.° 900-{year}-CG/DEMO"
             "\n\nTengo el agrado de remitir la información disponible:\n- Anexo 1: POI 2024 en Excel (numeral 7).\n"
             "- Anexo 2: Mapa de procesos de nivel 0 (numeral 8).\n- Anexo 3: Informe técnico de evaluación del PEI 2024 "
             "(numeral 2).\n- Anexo 4: Organigrama (numeral 1).\nLos demás numerales se remitirán posteriormente.\n\n"
             "Documento de demostración con datos ficticios.")
    attach(ctx, answer, receipt, text_pdf([cover]), "Oficio 045-GRD-GG.pdf", "Oficio 045-GRD-GG.pdf", main=True)
    poi, _ = attach(ctx, answer, receipt, poi_excel(), "POI_2024_articulacion.xlsx", "Anexos/Planeamiento/POI_2024_articulacion.xlsx")
    scan_pages = [plain_page("RESOLUCIÓN (borrador, ficticio)", ["Proyecto de resolución que aprobaría el mapa de procesos.",
                                                                  "Sin número ni firma."]),
                  plain_page("ÍNDICE", ["1. Presentación", "2. Mapa de procesos de nivel 0", "3. Fichas de proceso"]),
                  process_map,
                  plain_page("FICHAS DE PROCESO", ["PE01 Planeamiento y presupuesto: responsable Oficina de Planeamiento.",
                                                   "PA01 Logística: responsable Oficina de Abastecimiento."])]
    attach(ctx, answer, receipt, scanned_pdf(scan_pages), "Mapa_de_procesos_escaneado.pdf",
           "Anexos/Planeamiento/Mapa_de_procesos_escaneado.pdf")
    report, _ = attach(ctx, answer, receipt, text_pdf([
        "INFORME TÉCNICO N.° 012-2025-GRD/OPP (ficticio)\n\nEvaluación de resultados del PEI 2023-2027, año 2024.\n\n"
        "1. Antecedentes\nEl PEI fue aprobado en 2023 con tres objetivos estratégicos (OEI.01 a OEI.03).",
        "2. Resultados 2024\nOEI.01: avance del 78 % de la meta. OEI.02: avance del 64 %. OEI.03: avance del 51 %.\n"
        "El indicador del OEI.03 no cuenta con línea de base.",
        "3. Conclusiones\nSe recomienda actualizar la línea de base del OEI.03.\n\nOficina de Planeamiento y Presupuesto"]),
        "Informe_evaluacion_PEI_2024.pdf", "Anexos/Planeamiento/Informe_evaluacion_PEI_2024.pdf")
    attach(ctx, answer, receipt, organigram_png(), "Organigrama.png", "Anexos/Organigrama.png")
    for document, item in ((poi, items[6]), (report, items[1])):
        ctx.add(m.Evidence, item_id=item.id, request_id=request.id, document_id=document.id, source="manual",
                state="confirmada", relation_type="DIRECTA", reviewer_id=chief,
                justification="Relación de demostración (datos ficticios).")
    return audit.code
