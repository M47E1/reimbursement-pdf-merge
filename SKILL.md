---
name: reimbursement-pdf-merge
description: Prepare print-ready reimbursement PDF bundles from folders containing cover pages, invoices, itineraries, payment screenshots, hotel statements, toll screenshots, and Excel files. Use when the user asks to merge or reorganize reimbursement files into A4 PDFs, keep cover first, exclude Excel, put all invoices before itinerary pages, make invoice red-frame widths equal, crop useless itinerary bottom blanks, and preserve full screenshot content.
---

# Reimbursement PDF Merge

Use this skill for reimbursement print PDFs where visual layout matters.

## Workflow

1. Inspect the source folder and classify files:
   - `cover.pdf` first.
   - Invoices: invoice PDFs only.
   - Itineraries: ride-hailing, toll, train, flight, or trip-detail sheets.
   - Water/payment proof: hotel statements, toll screenshots, payment screenshots.
   - Exclude `.xlsx`, `.xls`, and other spreadsheet files from the merged PDF.
2. Read `references/printing-workflow.md` before creating or revising a bundle.
3. Prefer `scripts/merge_reimbursement_pdf.py` with a JSON config for repeatability.
4. Run `scripts/verify_receipt_pdf.py` on generated page PDFs or final PDFs.
5. Render/inspect final pages visually before claiming the result is ready.

## Current Layout Rules

- Use portrait A4.
- Keep `cover.pdf` as page 1.
- Place all invoice pages before all itinerary pages.
- Make all invoice red-frame widths visually equal across the whole bundle.
- Put up to two invoices per A4 page, arranged vertically.
- Start itinerary-only pages after invoice pages; put up to two itinerary sheets per A4 page, arranged vertically.
- Crop only useless lower blank/footer areas from itineraries. Preserve headers, QR codes, dates, tables, route rows, totals, and amounts.
- Preserve full hotel statements, highway/toll screenshots, and payment screenshots. Do not crop, split, or truncate screenshots.
- Add no title, filename, footer, page number, label, border, or explanatory text.

## Script Example

Create a config like:

```json
{
  "cover": "cover.pdf",
  "invoice_pages": [
    ["toll-invoice.pdf", "hotel-invoice.pdf"],
    ["didi-a-invoice.pdf", "didi-b-invoice.pdf"]
  ],
  "itinerary_pages": [
    ["didi-a-itinerary.pdf", "didi-b-itinerary.pdf"],
    ["toll-itinerary.pdf"]
  ],
  "screenshot_pages": [
    ["highway-payment.jpg"],
    ["hotel-statement.jpg"]
  ]
}
```

Then run:

```powershell
python scripts/merge_reimbursement_pdf.py --config config.json --output print.pdf
python scripts/verify_receipt_pdf.py print.pdf
```

Use the bundled Codex Python runtime when available because it usually includes `pypdf`, `pypdfium2`, `reportlab`, `Pillow`, and `numpy`.
