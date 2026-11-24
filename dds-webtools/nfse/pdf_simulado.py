from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def gerar_pdf_nfse_simulada(nota: dict) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"NFS-e simulada {nota['numero_nfse']}",
    )
    styles = getSampleStyleSheet()
    title = ParagraphStyle("title", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#0f172a"), fontSize=16)
    warning = ParagraphStyle("warning", parent=styles["Heading2"], alignment=TA_CENTER, textColor=colors.HexColor("#b91c1c"), fontSize=12, leading=15)
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, textColor=colors.HexColor("#475569"))

    story = [
        Paragraph("NOTA FISCAL DE SERVICOS ELETRONICA - NFS-e", title),
        Spacer(1, 3 * mm),
        Paragraph("DOCUMENTO SIMULADO - SEM VALIDADE JURIDICA", warning),
        Spacer(1, 6 * mm),
    ]

    rows = [
        ["Numero da simulacao", nota["numero_nfse"], "Ambiente", "Simulacao local"],
        ["Codigo de verificacao", nota["codigo_verificacao"], "Status", "SIMULADO"],
        ["Prestador", nota["emissor_razao"], "CNPJ", nota["emissor_cnpj"]],
        ["Pedido", nota["pedido_numero"], "Municipio", nota["municipio_nome"]],
        ["Valor bruto", f"R$ {nota['valor_bruto']:.2f}", "ISS", f"R$ {nota['valor_iss']:.2f}"],
        ["INSS", f"R$ {nota['valor_inss']:.2f}", "Valor liquido", f"R$ {nota['valor_liquido']:.2f}"],
    ]
    table = Table(rows, colWidths=[37 * mm, 58 * mm, 31 * mm, 50 * mm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#e2e8f0")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#e2e8f0")),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([
        table,
        Spacer(1, 7 * mm),
        Paragraph("Discriminacao dos servicos", styles["Heading3"]),
        Paragraph(nota["descricao_sintetica"], styles["BodyText"]),
        Spacer(1, 10 * mm),
        Paragraph("Esta simulacao foi produzida apenas para validar o fluxo do portal. Nenhum dado foi transmitido ao municipio ou ao ambiente nacional de NFS-e.", small),
    ])
    doc.build(story)
    return buffer.getvalue()
