from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

SAMPLE_LABEL = "SYNTHETIC DEMO DATA — NOT A REAL TRANSACTION"

DOCUMENTS = {
    "invoice": [
        SAMPLE_LABEL,
        "Invoice Number: INV-SYN-1001",
        "Invoice Date: 2026-01-15",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Supplier GSTIN: 27ABCDE1234F1Z5",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Buyer GSTIN: 29PQRSX5678T1Z1",
        "Currency: INR",
        "Subtotal: 10000.00",
        "Tax Amount: 1800.00",
        "Total Amount: 11800.00",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
    "purchase_order": [
        SAMPLE_LABEL,
        "Purchase Order: PO-SYN-1001",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Currency: INR",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
    "delivery_receipt": [
        SAMPLE_LABEL,
        "Delivery Receipt: DR-SYN-1001",
        "Supplier Name: Northstar Components Ltd. (Synthetic)",
        "Buyer Name: Harborline Manufacturing Ltd. (Synthetic)",
        "Line Item: Industrial fasteners | 100 | 100.00 | 10000.00",
    ],
}


def generate_pdf(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle("InvoiceShield synthetic demonstration document")
    pdf.setAuthor("InvoiceShield synthetic sample generator")
    pdf.setCreator("ReportLab PDF Library")
    text = pdf.beginText(48, 790)
    text.setFont("Helvetica", 10)
    for line in lines:
        text.textLine(line)
    pdf.drawText(text)
    pdf.save()
