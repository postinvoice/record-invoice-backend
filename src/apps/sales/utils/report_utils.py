import io
from datetime import datetime

# Excel generator using openpyxl
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

# PDF generator using reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    HRFlowable,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle


def generate_client_report_excel(report_data):
    """
    Generates an Excel binary stream for the Client Sales Report.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Client Sales Report"

    # Ensure grid lines are visible
    ws.views.sheetView[0].showGridLines = True

    # Color Palette & Styles
    NAVY_HEADER = "1E3A8A"
    LIGHT_BLUE = "EFF6FF"
    SECTION_HEADER = "3B82F6"
    GRAY_BORDER = "CBD5E1"
    PURPLE_HEADER = "6B21A8"

    font_title = Font(name="Calibri", size=16, bold=True, color="1E3A8A")
    font_subtitle = Font(name="Calibri", size=11, italic=True, color="475569")
    font_regular = Font(name="Calibri", size=11)
    font_header = Font(name="Calibri", size=11, bold=True, color="FFFFFF")

    fill_header = PatternFill(start_color=NAVY_HEADER, end_color=NAVY_HEADER, fill_type="solid")
    fill_kpi = PatternFill(start_color=LIGHT_BLUE, end_color=LIGHT_BLUE, fill_type="solid")

    thin_border_side = Side(border_style="thin", color=GRAY_BORDER)
    thin_border = Border(left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side)

    align_left = Alignment(horizontal="left", vertical="center")
    align_center = Alignment(horizontal="center", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    current_row = 1

    # --- Title & Metadata ---
    ws.cell(row=current_row, column=1, value="CLIENT SALES & PAYMENT REPORT").font = font_title
    current_row += 1

    client_name = report_data.get("client_info", {}).get("client_name", "All Clients")
    date_str = f"Period: {report_data.get('start_date', 'N/A')} to {report_data.get('end_date', 'N/A')}"
    ws.cell(row=current_row, column=1, value=f"Client: {client_name}  |  {date_str}").font = font_subtitle
    current_row += 2

    # --- KPI Summary Cards ---
    summary = report_data.get("summary", {})
    kpi_items = [
        ("Total Invoices", summary.get("total_invoices_count", 0)),
        ("Gross Sales (NPR)", f"{summary.get('total_sales', 0.0):,.2f}"),
        ("Sales Returns (NPR)", f"{summary.get('total_credit_notes', 0.0):,.2f}"),
        ("Net Sales (NPR)", f"{summary.get('net_sales', 0.0):,.2f}"),
        ("Total Paid (NPR)", f"{summary.get('total_paid', 0.0):,.2f}"),
        ("Outstanding Dues (NPR)", f"{summary.get('total_dues', 0.0):,.2f}"),
        ("Overdue Amount (NPR)", f"{summary.get('overdue_dues', 0.0):,.2f}"),
    ]

    ws.cell(row=current_row, column=1, value="EXECUTIVE SUMMARY").font = Font(name="Calibri", size=12, bold=True, color="1E3A8A")
    current_row += 1

    kpi_col = 1
    for label, val in kpi_items:
        cell_lbl = ws.cell(row=current_row, column=kpi_col, value=label)
        cell_lbl.font = Font(name="Calibri", size=9, bold=True, color="475569")
        cell_lbl.alignment = align_center
        cell_lbl.fill = fill_kpi
        cell_lbl.border = thin_border

        cell_val = ws.cell(row=current_row + 1, column=kpi_col, value=val)
        cell_val.font = Font(name="Calibri", size=11, bold=True, color="1E3A8A")
        cell_val.alignment = align_center
        cell_val.fill = fill_kpi
        cell_val.border = thin_border

        kpi_col += 1

    current_row += 3

    # --- Invoices Table ---
    ws.cell(row=current_row, column=1, value="INVOICES BREAKDOWN").font = Font(name="Calibri", size=12, bold=True, color="1E3A8A")
    current_row += 1

    headers_inv = ["Bill #", "Date (AD)", "Date (BS)", "Client Name", "Total Amount (NPR)", "Paid Amount (NPR)", "Due Amount (NPR)", "Payment Terms", "Status"]
    for col_idx, h in enumerate(headers_inv, start=1):
        cell = ws.cell(row=current_row, column=col_idx, value=h)
        cell.font = font_header
        cell.fill = fill_header
        cell.alignment = align_center
        cell.border = thin_border

    current_row += 1

    invoices = report_data.get("invoices", [])
    if not invoices:
        ws.cell(row=current_row, column=1, value="No invoices found for the selected criteria.").font = font_subtitle
        current_row += 1
    else:
        for inv in invoices:
            ws.cell(row=current_row, column=1, value=inv.get("bill_number", "-")).alignment = align_center
            ws.cell(row=current_row, column=2, value=inv.get("date", "-")).alignment = align_center
            ws.cell(row=current_row, column=3, value=str(inv.get("bs_date") or "-")).alignment = align_center
            ws.cell(row=current_row, column=4, value=inv.get("client_name", "-")).alignment = align_left

            cell_tot = ws.cell(row=current_row, column=5, value=float(inv.get("total_amount", 0)))
            cell_tot.number_format = "#,##0.00"
            cell_tot.alignment = align_right

            cell_paid = ws.cell(row=current_row, column=6, value=float(inv.get("total_paid_amount", 0)))
            cell_paid.number_format = "#,##0.00"
            cell_paid.alignment = align_right

            cell_due = ws.cell(row=current_row, column=7, value=float(inv.get("due_amount", 0)))
            cell_due.number_format = "#,##0.00"
            cell_due.alignment = align_right

            ws.cell(row=current_row, column=8, value=inv.get("payment_terms", "-")).alignment = align_center
            ws.cell(row=current_row, column=9, value=inv.get("invoice_status", "-")).alignment = align_center

            for c in range(1, 10):
                cell_item = ws.cell(row=current_row, column=c)
                cell_item.font = font_regular
                cell_item.border = thin_border

            current_row += 1

    current_row += 2

    # --- Credit Notes (Sales Returns) Table ---
    ws.cell(row=current_row, column=1, value="SALES RETURNS (CREDIT NOTES)").font = Font(name="Calibri", size=12, bold=True, color="6B21A8")
    current_row += 1

    headers_cn = ["Credit Note #", "Date Issued", "Invoice Bill #", "Client Name", "Total Amount (NPR)", "Reason", "Status"]
    for col_idx, h in enumerate(headers_cn, start=1):
        cell = ws.cell(row=current_row, column=col_idx, value=h)
        cell.font = font_header
        cell.fill = PatternFill(start_color=PURPLE_HEADER, end_color=PURPLE_HEADER, fill_type="solid")
        cell.alignment = align_center
        cell.border = thin_border

    current_row += 1

    credit_notes = report_data.get("credit_notes", [])
    if not credit_notes:
        ws.cell(row=current_row, column=1, value="No sales returns / credit notes found.").font = font_subtitle
        current_row += 1
    else:
        for cn in credit_notes:
            ws.cell(row=current_row, column=1, value=cn.get("credit_note_no", "-")).alignment = align_center
            ws.cell(row=current_row, column=2, value=cn.get("date_issued", "-")).alignment = align_center
            ws.cell(row=current_row, column=3, value=cn.get("invoice_bill_number", "-")).alignment = align_center
            ws.cell(row=current_row, column=4, value=cn.get("client_name", "-")).alignment = align_left

            cell_cn_amt = ws.cell(row=current_row, column=5, value=float(cn.get("total_amount", 0)))
            cell_cn_amt.number_format = "#,##0.00"
            cell_cn_amt.alignment = align_right

            ws.cell(row=current_row, column=6, value=cn.get("reason", "-")).alignment = align_left
            ws.cell(row=current_row, column=7, value=cn.get("status", "-")).alignment = align_center

            for c in range(1, 8):
                cell_item = ws.cell(row=current_row, column=c)
                cell_item.font = font_regular
                cell_item.border = thin_border

            current_row += 1

    current_row += 2

    # --- Payments Table ---
    ws.cell(row=current_row, column=1, value="PAYMENTS RECEIVED").font = Font(name="Calibri", size=12, bold=True, color="1E3A8A")
    current_row += 1

    headers_pay = ["Invoice Bill #", "Payment Date", "Amount Paid (NPR)", "Payment Method", "Status", "Remarks"]
    for col_idx, h in enumerate(headers_pay, start=1):
        cell = ws.cell(row=current_row, column=col_idx, value=h)
        cell.font = font_header
        cell.fill = PatternFill(start_color="3B82F6", end_color="3B82F6", fill_type="solid")
        cell.alignment = align_center
        cell.border = thin_border

    current_row += 1

    payments = report_data.get("payments", [])
    if not payments:
        ws.cell(row=current_row, column=1, value="No payment records found for the selected criteria.").font = font_subtitle
        current_row += 1
    else:
        for pay in payments:
            ws.cell(row=current_row, column=1, value=pay.get("invoice_bill_number", "-")).alignment = align_center
            ws.cell(row=current_row, column=2, value=pay.get("payment_date", "-")).alignment = align_center

            cell_p_amt = ws.cell(row=current_row, column=3, value=float(pay.get("amount_paid", 0)))
            cell_p_amt.number_format = "#,##0.00"
            cell_p_amt.alignment = align_right

            ws.cell(row=current_row, column=4, value=pay.get("payment_method", "-")).alignment = align_center
            ws.cell(row=current_row, column=5, value=pay.get("payment_status", "-")).alignment = align_center
            ws.cell(row=current_row, column=6, value=pay.get("remarks", "-")).alignment = align_left

            for c in range(1, 7):
                cell_item = ws.cell(row=current_row, column=c)
                cell_item.font = font_regular
                cell_item.border = thin_border

            current_row += 1

    # Auto-adjust column widths
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            max_len = max(max_len, len(val_str))
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


def generate_client_report_pdf(report_data):
    """
    Generates a PDF binary stream for the Client Sales Report.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36,
    )

    styles = getSampleStyleSheet()

    # Custom styles
    style_title = ParagraphStyle(
        "ReportTitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#1E3A8A"),
    )

    style_sub = ParagraphStyle(
        "ReportSub",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#475569"),
    )

    style_section = ParagraphStyle(
        "SectionHeader",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#1E3A8A"),
        spaceBefore=10,
        spaceAfter=6,
    )

    style_cell = ParagraphStyle(
        "CellNormal",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#1E293B"),
    )

    style_cell_center = ParagraphStyle(
        "CellCenter",
        parent=style_cell,
        alignment=1,  # Center
    )

    style_cell_right = ParagraphStyle(
        "CellRight",
        parent=style_cell,
        alignment=2,  # Right
    )

    style_header_cell = ParagraphStyle(
        "HeaderCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.white,
        alignment=1,
    )

    story = []

    # Title & Metadata Header
    story.append(Paragraph("CLIENT SALES & PAYMENT REPORT", style_title))
    story.append(Spacer(1, 4))

    client_info = report_data.get("client_info", {})
    client_name = client_info.get("client_name", "All Clients")
    date_str = f"From: <b>{report_data.get('start_date', 'N/A')}</b> to <b>{report_data.get('end_date', 'N/A')}</b>"
    org_name = report_data.get("organization_name", "Organization Report")

    meta_text = f"<b>Organization:</b> {org_name} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Client:</b> {client_name} &nbsp;&nbsp;|&nbsp;&nbsp; {date_str}"
    story.append(Paragraph(meta_text, style_sub))
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1E3A8A"), spaceAfter=12))

    # Executive Summary Cards Table (7 Columns)
    summary = report_data.get("summary", {})
    summary_data = [
        [
            Paragraph("<b>Invoices</b>", style_cell_center),
            Paragraph("<b>Gross Sales</b>", style_cell_center),
            Paragraph("<b>Sales Returns</b>", style_cell_center),
            Paragraph("<b>Net Sales</b>", style_cell_center),
            Paragraph("<b>Total Paid</b>", style_cell_center),
            Paragraph("<b>Dues</b>", style_cell_center),
            Paragraph("<b>Overdue</b>", style_cell_center),
        ],
        [
            Paragraph(f"<font size=10 color='#1E3A8A'><b>{summary.get('total_invoices_count', 0)}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#1E3A8A'><b>NPR {summary.get('total_sales', 0.0):,.2f}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#6B21A8'><b>NPR {summary.get('total_credit_notes', 0.0):,.2f}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#2563EB'><b>NPR {summary.get('net_sales', 0.0):,.2f}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#16A34A'><b>NPR {summary.get('total_paid', 0.0):,.2f}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#D97706'><b>NPR {summary.get('total_dues', 0.0):,.2f}</b></font>", style_cell_center),
            Paragraph(f"<font size=10 color='#DC2626'><b>NPR {summary.get('overdue_dues', 0.0):,.2f}</b></font>", style_cell_center),
        ],
    ]

    summary_table = Table(summary_data, colWidths=[55, 80, 80, 80, 80, 75, 75])
    summary_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 1, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(summary_table)
    story.append(Spacer(1, 14))

    # Invoices Breakdown Section
    story.append(Paragraph("Invoices Breakdown", style_section))

    inv_table_headers = ["Bill #", "Date", "Client", "Total (NPR)", "Paid (NPR)", "Due (NPR)", "Terms", "Status"]
    inv_table_data = [[Paragraph(h, style_header_cell) for h in inv_table_headers]]

    invoices = report_data.get("invoices", [])
    if not invoices:
        inv_table_data.append([Paragraph("No invoices found.", style_cell_center)] + [Paragraph("-", style_cell_center)] * 7)
    else:
        for inv in invoices:
            inv_table_data.append(
                [
                    Paragraph(str(inv.get("bill_number", "-")), style_cell_center),
                    Paragraph(str(inv.get("date", "-")), style_cell_center),
                    Paragraph(str(inv.get("client_name", "-")), style_cell),
                    Paragraph(f"{float(inv.get('total_amount', 0)):,.2f}", style_cell_right),
                    Paragraph(f"{float(inv.get('total_paid_amount', 0)):,.2f}", style_cell_right),
                    Paragraph(f"{float(inv.get('due_amount', 0)):,.2f}", style_cell_right),
                    Paragraph(str(inv.get("payment_terms", "-")), style_cell_center),
                    Paragraph(str(inv.get("invoice_status", "-")), style_cell_center),
                ]
            )

    inv_table = Table(inv_table_data, colWidths=[45, 65, 110, 75, 75, 75, 45, 45])
    inv_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(inv_table)
    story.append(Spacer(1, 14))

    # Sales Returns (Credit Notes) Section
    story.append(Paragraph("Sales Returns (Credit Notes)", style_section))

    cn_table_headers = ["Credit Note #", "Date Issued", "Invoice Bill #", "Total (NPR)", "Reason", "Status"]
    cn_table_data = [[Paragraph(h, style_header_cell) for h in cn_table_headers]]

    credit_notes = report_data.get("credit_notes", [])
    if not credit_notes:
        cn_table_data.append([Paragraph("No credit notes found.", style_cell_center)] + [Paragraph("-", style_cell_center)] * 5)
    else:
        for cn in credit_notes:
            cn_table_data.append(
                [
                    Paragraph(str(cn.get("credit_note_no", "-")), style_cell_center),
                    Paragraph(str(cn.get("date_issued", "-")), style_cell_center),
                    Paragraph(str(cn.get("invoice_bill_number", "-")), style_cell_center),
                    Paragraph(f"{float(cn.get('total_amount', 0)):,.2f}", style_cell_right),
                    Paragraph(str(cn.get("reason", "-")), style_cell),
                    Paragraph(str(cn.get("status", "-")), style_cell_center),
                ]
            )

    cn_table = Table(cn_table_data, colWidths=[80, 75, 75, 85, 140, 65])
    cn_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#6B21A8")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(cn_table)
    story.append(Spacer(1, 14))

    # Payments Section
    story.append(Paragraph("Payments Received", style_section))

    pay_table_headers = ["Invoice Bill #", "Payment Date", "Amount Paid (NPR)", "Method", "Status", "Remarks"]
    pay_table_data = [[Paragraph(h, style_header_cell) for h in pay_table_headers]]

    payments = report_data.get("payments", [])
    if not payments:
        pay_table_data.append([Paragraph("No payments found.", style_cell_center)] + [Paragraph("-", style_cell_center)] * 5)
    else:
        for pay in payments:
            pay_table_data.append(
                [
                    Paragraph(str(pay.get("invoice_bill_number", "-")), style_cell_center),
                    Paragraph(str(pay.get("payment_date", "-")), style_cell_center),
                    Paragraph(f"{float(pay.get('amount_paid', 0)):,.2f}", style_cell_right),
                    Paragraph(str(pay.get("payment_method", "-")), style_cell_center),
                    Paragraph(str(pay.get("payment_status", "-")), style_cell_center),
                    Paragraph(str(pay.get("remarks", "-")), style_cell),
                ]
            )

    pay_table = Table(pay_table_data, colWidths=[70, 80, 95, 75, 75, 125])
    pay_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3B82F6")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#E2E8F0")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(pay_table)

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()
