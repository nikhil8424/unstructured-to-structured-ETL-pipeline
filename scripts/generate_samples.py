"""Generate fictional sample email, invoice PDF, and receipt image."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_documents"


def write_email() -> None:
    content = """From: Priya Nair <priya.nair@northwind-support.example>
To: billing@horizon-labs.example
Date: Mon, 03 Nov 2025 09:42:11 +0530
Subject: Refund confirmation for order HL-88421

Hello Horizon Labs billing team,

This is a customer support confirmation that we have processed a full refund
for order HL-88421.

Customer: Arjun Mehta
Reason: Duplicate software license charge
Original charge: INR 2499.00 on 2025-10-28
Refund amount: INR 2499.00
Refund date: 2025-11-03
Destination: original payment method ending 4412

Please update the account so the duplicate Invoice INV-2025-1044 is marked refunded.

Thank you,
Priya Nair
Northwind Customer Support
"""
    (SAMPLE_DIR / "sample_email.txt").write_text(content.strip() + "\n", encoding="utf-8")


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_invoice_pdf() -> None:
    lines = [
        "HORIZON LABS PRIVATE LIMITED",
        "Invoice Number: INV-2025-1044",
        "Invoice Date: 2025-10-28",
        "Due Date: 2025-11-11",
        "Bill To: BrightPixel Studio",
        "Vendor: Horizon Labs",
        "Description: NovaDesk Pro annual software subscription",
        "Quantity: 1",
        "Unit Price: 2499.00",
        "Tax (GST 18%): included",
        "Total Amount: 2499.00 INR",
        "Currency: INR",
        "Category hint: Software",
        "Payment: Paid via UPI",
        "This is a fictional invoice for academic demonstration only.",
    ]
    commands = ["BT", "/F1 12 Tf", "72 740 Td"]
    first = True
    for line in lines:
        if not first:
            commands.append("0 -22 Td")
        commands.append(f"({_pdf_escape(line)}) Tj")
        first = False
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        b"4 0 obj << /Length "
        + str(len(stream)).encode("ascii")
        + b" >> stream\n"
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    body = b""
    offsets = [0]
    position = len(header)
    for obj in objects:
        offsets.append(position)
        body += obj
        position += len(obj)

    xref_pos = len(header) + len(body)
    xref = [b"xref\n0 6\n", b"0000000000 65535 f \n"]
    for offset in offsets[1:]:
        xref.append(f"{offset:010d} 00000 n \n".encode("ascii"))
    trailer = (
        b"trailer << /Size 6 /Root 1 0 R >>\n"
        b"startxref\n"
        + str(xref_pos).encode("ascii")
        + b"\n%%EOF\n"
    )
    pdf = header + body + b"".join(xref) + trailer
    (SAMPLE_DIR / "sample_invoice.pdf").write_bytes(pdf)


def write_receipt_image() -> None:
    image = Image.new("RGB", (720, 960), color=(252, 250, 245))
    draw = ImageDraw.Draw(image)
    try:
        font_title = ImageFont.truetype("arial.ttf", 32)
        font = ImageFont.truetype("arial.ttf", 22)
        font_small = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font_title = ImageFont.load_default()
        font = font_title
        font_small = font_title

    draw.rectangle((40, 40, 680, 920), outline=(40, 40, 40), width=3)
    lines = [
        (70, "SAFFRON & SAGE CAFE"),
        (130, "MG Road, Bengaluru"),
        (170, "GSTIN: 29AAFCS9999F1Z1"),
        (220, "Receipt No: RC-77821"),
        (260, "Date: 2025-11-15"),
        (300, "Time: 13:24 IST"),
        (360, "Masala Dosa x 2          INR 280.00"),
        (400, "Filter Coffee x 2        INR 120.00"),
        (440, "Mango Lassi x 1          INR 110.00"),
        (500, "Subtotal                 INR 510.00"),
        (540, "GST 5%                    INR 25.50"),
        (590, "TOTAL                    INR 535.50"),
        (650, "Paid by: UPI"),
        (690, "Currency: INR"),
        (730, "Category: Food"),
        (790, "Fictional receipt for academic use"),
        (830, "Thank you! Visit again."),
    ]
    for y, text in lines:
        used = font_title if y == 70 else font
        draw.text((70, y), text, fill=(20, 20, 20), font=used)
    draw.text((70, 880), "www.saffronandsage.example", fill=(90, 90, 90), font=font_small)
    image.save(SAMPLE_DIR / "sample_receipt.jpg", format="JPEG", quality=92)


def main() -> None:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    write_email()
    write_invoice_pdf()
    write_receipt_image()
    print(f"Sample documents written to {SAMPLE_DIR}")


if __name__ == "__main__":
    main()
