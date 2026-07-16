from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


CM = 72 / 2.54
A4_W, A4_H = A4
MARGINS = (3.0 * CM, 1.5 * CM, 1.5 * CM, 1.5 * CM)
GAP = 0.30 * CM
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create an A4 reimbursement print PDF from a JSON config.")
    parser.add_argument("--config", required=True, type=Path, help="JSON config file.")
    parser.add_argument("--output", required=True, type=Path, help="Final merged PDF.")
    parser.add_argument("--work-dir", type=Path, default=None, help="Optional directory for generated page PDFs.")
    parser.add_argument("--dpi", type=int, default=300)
    return parser.parse_args()


def render_pdf_page(path: Path, dpi: int) -> Image.Image:
    doc = pdfium.PdfDocument(str(path))
    try:
        page = doc[0]
        bitmap = page.render(scale=dpi / 72)
        image = bitmap.to_pil().convert("RGB")
        bitmap.close()
        page.close()
        return image
    finally:
        doc.close()


def content_mask(image: Image.Image, threshold: int = 250) -> np.ndarray:
    arr = np.asarray(image.convert("RGB"))
    return (arr < threshold).any(axis=2)


def red_mask(image: Image.Image) -> np.ndarray:
    arr = np.asarray(image.convert("RGB"))
    return (arr[:, :, 0] > 120) & (arr[:, :, 1] < 125) & (arr[:, :, 2] < 125)


def bbox_from_mask(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    if len(rows) == 0 or len(cols) == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1


def crop_to_mask(image: Image.Image, mask: np.ndarray, pad: int) -> Image.Image:
    box = bbox_from_mask(mask)
    if box is None:
        return image
    left, top, right, bottom = box
    return image.crop(
        (
            max(0, left - pad),
            max(0, top - pad),
            min(image.width, right + pad),
            min(image.height, bottom + pad),
        )
    )


def remove_isolated_bottom_footer(mask: np.ndarray) -> np.ndarray:
    row_counts = mask.sum(axis=1)
    active = np.where(row_counts > max(12, mask.shape[1] * 0.003))[0]
    if len(active) < 2:
        return mask

    bands: list[tuple[int, int, int]] = []
    start = prev = int(active[0])
    for row_value in active[1:]:
        row = int(row_value)
        if row - prev > max(45, int(mask.shape[0] * 0.022)):
            bands.append((start, prev, int(row_counts[start : prev + 1].sum())))
            start = row
        prev = row
    bands.append((start, prev, int(row_counts[start : prev + 1].sum())))

    if len(bands) < 2:
        return mask

    last, previous = bands[-1], bands[-2]
    low = last[0] >= mask.shape[0] * 0.70
    isolated = last[0] - previous[1] >= max(50, mask.shape[0] * 0.025)
    light = (last[1] - last[0] + 1) <= max(100, mask.shape[0] * 0.045) or last[2] < mask.shape[1] * 7
    if low and isolated and light:
        mask = mask.copy()
        mask[last[0] :] = False
    return mask


def load_invoice(path: Path, dpi: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
    image = render_pdf_page(path, dpi)
    pad = max(64, round(min(image.size) * 0.04))
    cropped = crop_to_mask(image, content_mask(image), pad)
    red_box = bbox_from_mask(red_mask(cropped)) or bbox_from_mask(content_mask(cropped))
    if red_box is None:
        raise ValueError(f"No content found in invoice: {path}")
    return cropped, red_box


def load_itinerary(path: Path, dpi: int) -> Image.Image:
    image = render_pdf_page(path, dpi)
    mask = remove_isolated_bottom_footer(content_mask(image))
    pad = max(42, round(min(image.size) * 0.026))
    return crop_to_mask(image, mask, pad)


def load_screenshot(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def slots(count: int) -> list[tuple[float, float, float, float]]:
    top, bottom, left, right = MARGINS
    usable_w = A4_W - left - right
    usable_h = A4_H - top - bottom
    slot_h = (usable_h - GAP * (count - 1)) / count
    return [(left, A4_H - top - (i + 1) * slot_h - i * GAP, usable_w, slot_h) for i in range(count)]


def draw_image(
    c: canvas.Canvas,
    image: Image.Image,
    slot: tuple[float, float, float, float],
    *,
    shrink: float = 0.96,
    target_red_width: float | None = None,
    red_box: tuple[int, int, int, int] | None = None,
) -> None:
    x0, y0, sw, sh = slot
    inset = 5.5
    x0 += inset
    y0 += inset
    sw -= inset * 2
    sh -= inset * 2

    if target_red_width is not None and red_box is not None:
        red_w = red_box[2] - red_box[0]
        scale = target_red_width / red_w
        scale = min(scale, sw / image.width, sh / image.height)
    else:
        scale = min(sw / image.width, sh / image.height) * shrink

    dw, dh = image.width * scale, image.height * scale
    x = x0 + (sw - dw) / 2
    y = y0 + sh - dh
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    buffer.seek(0)
    c.drawImage(ImageReader(buffer), x, y, width=dw, height=dh, preserveAspectRatio=True, mask="auto")


def make_page(
    output: Path,
    items: list[Image.Image],
    *,
    shrink: float = 0.96,
    target_red_width: float | None = None,
    red_boxes: list[tuple[int, int, int, int]] | None = None,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output), pagesize=A4)
    for idx, (image, slot) in enumerate(zip(items, slots(len(items)))):
        red_box = red_boxes[idx] if red_boxes else None
        draw_image(c, image, slot, shrink=shrink, target_red_width=target_red_width, red_box=red_box)
    c.showPage()
    c.save()


def merge_pages(output: Path, pages: list[Path]) -> None:
    writer = PdfWriter()
    for page_path in pages:
        reader = PdfReader(str(page_path))
        for page in reader.pages:
            writer.add_page(page)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as f:
        writer.write(f)


def resolve(base: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def collect_invoice_target_width(invoice_items: list[tuple[Image.Image, tuple[int, int, int, int]]]) -> float:
    slot_w = slots(2)[0][2] - 11
    slot_h = slots(2)[0][3] - 11
    candidates = []
    for image, red_box in invoice_items:
        red_w = red_box[2] - red_box[0]
        candidates.append(slot_w * 0.90 * red_w / image.width)
        candidates.append(slot_h * 0.95 * red_w / image.height)
    return min(candidates)


def main() -> None:
    args = parse_args()
    config_path = args.config.resolve()
    base = config_path.parent
    config = json.loads(config_path.read_text(encoding="utf-8"))
    work_dir = args.work_dir or (args.output.parent / f"{args.output.stem}-pages")

    page_paths: list[Path] = []
    if cover := config.get("cover"):
        page_paths.append(resolve(base, cover))

    invoice_pages = config.get("invoice_pages", [])
    invoice_cache: dict[str, tuple[Image.Image, tuple[int, int, int, int]]] = {}
    for group in invoice_pages:
        for filename in group:
            path = resolve(base, filename)
            invoice_cache[filename] = load_invoice(path, args.dpi)
    target_red_width = collect_invoice_target_width(list(invoice_cache.values())) if invoice_cache else None

    for idx, group in enumerate(invoice_pages, 1):
        loaded = [invoice_cache[filename] for filename in group]
        out = work_dir / f"{idx:02d}-invoice.pdf"
        make_page(
            out,
            [item[0] for item in loaded],
            target_red_width=target_red_width,
            red_boxes=[item[1] for item in loaded],
        )
        page_paths.append(out)

    itinerary_offset = len(page_paths)
    for idx, group in enumerate(config.get("itinerary_pages", []), 1):
        out = work_dir / f"{itinerary_offset + idx:02d}-itinerary.pdf"
        make_page(out, [load_itinerary(resolve(base, filename), args.dpi) for filename in group], shrink=0.97)
        page_paths.append(out)

    screenshot_offset = len(page_paths)
    for idx, group in enumerate(config.get("screenshot_pages", []), 1):
        out = work_dir / f"{screenshot_offset + idx:02d}-screenshot.pdf"
        make_page(out, [load_screenshot(resolve(base, filename)) for filename in group], shrink=0.98)
        page_paths.append(out)

    merge_pages(args.output, page_paths)
    print(f"Created: {args.output}")
    print(f"Pages: {len(page_paths)}")


if __name__ == "__main__":
    main()
