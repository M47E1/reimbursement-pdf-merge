from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from pypdf import PdfReader


CM = 72 / 2.54
A4_W = 595.276
A4_H = 841.89


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify A4 size and blank margins for a reimbursement PDF.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--top-cm", type=float, default=3.0)
    parser.add_argument("--other-cm", type=float, default=1.5)
    parser.add_argument("--skip-first", action="store_true", help="Skip margin checks for a cover page.")
    return parser.parse_args()


def content_margins_cm(pdf: Path, page_index: int) -> tuple[float, float, float, float]:
    doc = pdfium.PdfDocument(str(pdf))
    try:
        page = doc[page_index]
        bitmap = page.render(scale=2)
        image = bitmap.to_pil().convert("RGB")
        bitmap.close()
        page.close()
    finally:
        doc.close()

    arr = np.asarray(image)
    mask = (arr < 248).any(axis=2)
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    if len(rows) == 0 or len(cols) == 0:
        return (999.0, 999.0, 999.0, 999.0)

    px_per_pt_x = image.width / A4_W
    px_per_pt_y = image.height / A4_H
    top = rows[0] / px_per_pt_y / CM
    bottom = (image.height - 1 - rows[-1]) / px_per_pt_y / CM
    left = cols[0] / px_per_pt_x / CM
    right = (image.width - 1 - cols[-1]) / px_per_pt_x / CM
    return top, bottom, left, right


def main() -> None:
    args = parse_args()
    reader = PdfReader(str(args.pdf))
    print(f"PDF: {args.pdf}")
    print(f"Pages: {len(reader.pages)}")
    ok = True
    for idx, page in enumerate(reader.pages):
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        page_ok = abs(w - A4_W) < 2 and abs(h - A4_H) < 2
        if args.skip_first and idx == 0:
            print(f"Page {idx + 1}: size={w:.2f}x{h:.2f} pt; margin check skipped")
            ok = ok and page_ok
            continue
        margins = content_margins_cm(args.pdf, idx)
        margin_ok = margins[0] + 0.08 >= args.top_cm and all(value + 0.08 >= args.other_cm for value in margins[1:])
        print(
            f"Page {idx + 1}: size={w:.2f}x{h:.2f} pt; "
            f"margins top/bottom/left/right={margins[0]:.2f}/{margins[1]:.2f}/{margins[2]:.2f}/{margins[3]:.2f} cm"
        )
        ok = ok and page_ok and margin_ok
    if not ok:
        raise SystemExit("FAIL: mechanical A4 or margin checks failed.")
    print("PASS: mechanical A4 and margin checks passed; visual inspection is still required.")


if __name__ == "__main__":
    main()
