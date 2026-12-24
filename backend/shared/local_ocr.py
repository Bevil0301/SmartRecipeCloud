import re
import threading
import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR
from backend.shared.category_classifier import normalize_vietnamese_text
from backend.shared.textract_normalizer import parse_quantity, parse_receipt_date, parse_vnd_amount

_OCR_LOCK = threading.Lock()
_OCR_INSTANCE = None


def get_ocr_engine() -> RapidOCR:
    global _OCR_INSTANCE
    with _OCR_LOCK:
        if _OCR_INSTANCE is None:
            _OCR_INSTANCE = RapidOCR()
        return _OCR_INSTANCE


def preprocess_image(image_bytes: bytes) -> np.ndarray | None:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return None
    height, width = img.shape[:2]
    if width < 900:
        scale = 900.0 / float(max(width, 1))
        new_w = int(round(width * scale))
        new_h = int(round(height * scale))
        img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if float(np.std(gray)) < 52.0:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
        l_eq = clahe.apply(l_ch)
        merged = cv2.merge((l_eq, a_ch, b_ch))
        img = cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
    return img


def group_boxes_into_lines(ocr_results: list) -> list[dict]:
    if not ocr_results:
        return []
    boxes = []
    for item in ocr_results:
        bbox, text, conf = item[0], str(item[1]).strip(), float(item[2])
        if not text:
            continue
        xs = [float(pt[0]) for pt in bbox]
        ys = [float(pt[1]) for pt in bbox]
        y_min, y_max = min(ys), max(ys)
        x_min, x_max = min(xs), max(xs)
        boxes.append(
            {
                "text": text,
                "conf": round(conf * 100.0 if conf <= 1.0 else conf, 2),
                "x_min": x_min,
                "x_max": x_max,
                "y_mid": (y_min + y_max) / 2.0,
                "height": max(1.0, y_max - y_min),
            }
        )
    if not boxes:
        return []
    boxes.sort(key=lambda b: (b["y_mid"], b["x_min"]))
    lines = []
    for box in boxes:
        placed = False
        for line in lines:
            ref_h = max(line["avg_height"], box["height"])
            if abs(box["y_mid"] - line["y_mid"]) <= 0.55 * ref_h:
                line["boxes"].append(box)
                count = len(line["boxes"])
                line["y_mid"] = sum(b["y_mid"] for b in line["boxes"]) / count
                line["avg_height"] = sum(b["height"] for b in line["boxes"]) / count
                placed = True
                break
        if not placed:
            lines.append(
                {
                    "y_mid": box["y_mid"],
                    "avg_height": box["height"],
                    "boxes": [box],
                }
            )
    lines.sort(key=lambda ln: ln["y_mid"])
    for ln in lines:
        ln["boxes"].sort(key=lambda b: b["x_min"])
        ln["text"] = " ".join(b["text"] for b in ln["boxes"])
        ln["conf"] = round(sum(b["conf"] for b in ln["boxes"]) / len(ln["boxes"]), 2)
    return lines


def _extract_amounts_from_text(text: str) -> list[int]:
    candidates = re.findall(r"\b\d{1,3}(?:[.,\s]\d{3})+\b|\b\d{4,9}\b", text)
    amounts = []
    for cand in candidates:
        val = parse_vnd_amount(cand)
        if 1000 <= val <= 500000000:
            amounts.append(val)
    return amounts


def _is_skip_vendor_line(text: str) -> bool:
    norm = normalize_vietnamese_text(text)
    if not norm or len(norm) < 3:
        return True
    if re.fullmatch(r"[\d\s\-+().:/]+", norm):
        return True
    skip_prefixes = (
        "tel",
        "sdt",
        "phone",
        "hotline",
        "date",
        "ngay",
        "time",
        "gio",
        "receipt",
        "hoa don",
        "bien lai",
        "terminal",
        "partner",
        "cust",
        "mst",
        "tax id",
    )
    if any(norm.startswith(p) for p in skip_prefixes):
        return True
    if re.search(r"\b(street|st,|dist|district|phuong|quan|tp\.hcm|hanoi|vietnam)\b", norm):
        return True
    if re.search(r"\d+\s+[a-z]+\s+(st|rd|ave|street|duong)", norm):
        return True
    return False


def _extract_vendor(lines: list[dict]) -> tuple[str, float]:
    top_limit = max(1, min(len(lines), 6))
    for ln in lines[:top_limit]:
        if not _is_skip_vendor_line(ln["text"]):
            return ln["text"], ln["conf"]
    for ln in lines[:top_limit]:
        if len(ln["text"]) >= 3 and not re.fullmatch(r"[\d\s\-+().:/]+", ln["text"]):
            return ln["text"], ln["conf"]
    return "", 0.0


def _extract_date(lines: list[dict]) -> tuple[str, float]:
    date_pattern = re.compile(r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})")
    for ln in lines:
        match = date_pattern.search(ln["text"])
        if match:
            parsed = parse_receipt_date(match.group(1))
            if re.match(r"^\d{4}-\d{2}-\d{2}$", parsed):
                return parsed, ln["conf"]
    return "", 0.0


def _extract_total(lines: list[dict]) -> tuple[int, float]:
    total_kw = (
        "total",
        "tong cong",
        "thanh toan",
        "tong tien",
        "phai tra",
        "grand total",
        "amount due",
    )
    exclude_kw = (
        "subtotal",
        "sub total",
        "tam tinh",
        "totaltax",
        "total tax",
        "tax",
        "thue",
        "vat",
        "cash",
        "tien mat",
        "tien khach",
        "change",
        "tien thua",
        "thoi",
    )
    subtotal_val = 0
    tax_val = 0
    subtotal_conf = 0.0
    fallback_candidates = []

    for ln in lines:
        norm = normalize_vietnamese_text(ln["text"])
        amounts = _extract_amounts_from_text(ln["text"])
        if not amounts:
            continue
        rightmost = amounts[-1]
        if any(ex in norm for ex in ("subtotal", "sub total", "tam tinh")):
            subtotal_val = rightmost
            subtotal_conf = ln["conf"]
            continue
        if any(ex in norm for ex in ("totaltax", "total tax", "tax", "thue", "vat")):
            tax_val = rightmost
            continue
        if any(ex in norm for ex in ("cash", "tien mat", "tien khach", "change", "tien thua", "thoi")):
            continue
        if any(kw in norm for kw in total_kw):
            return rightmost, ln["conf"]
        fallback_candidates.append((rightmost, ln["conf"]))

    if subtotal_val > 0 and tax_val > 0:
        return subtotal_val + tax_val, subtotal_conf
    if fallback_candidates:
        best_val, best_conf = max(fallback_candidates, key=lambda pair: pair[0])
        return best_val, best_conf
    return 0, 0.0


def _extract_line_items(lines: list[dict]) -> list[dict]:
    header_kw = ("item", "iten", "mon", "ten hang", "qty", "sl", "amount", "ahount", "thanh tien")
    stop_kw = ("subtotal", "sub total", "tam tinh", "totaltax", "total tax", "tax", "vat", "total", "tong", "cash", "change")

    start_idx = -1
    end_idx = len(lines)
    for idx, ln in enumerate(lines):
        norm = normalize_vietnamese_text(ln["text"])
        if start_idx == -1 and sum(1 for kw in header_kw if kw in norm) >= 2:
            start_idx = idx + 1
            continue
        if start_idx != -1 and any(kw in norm for kw in stop_kw):
            end_idx = idx
            break

    if start_idx == -1:
        return []

    parsed_items = []
    for ln in lines[start_idx:end_idx]:
        boxes = ln["boxes"]
        if len(boxes) < 2:
            continue
        line_text = ln["text"]
        amounts = _extract_amounts_from_text(line_text)
        if not amounts:
            continue
        price = amounts[-1]
        qty = 1
        name_parts = []
        for b in boxes[:-1]:
            b_text = b["text"].strip()
            if re.fullmatch(r"\d+(?:[.,]0+)?", b_text) and float(b_text.replace(",", ".")) <= 99:
                qty = parse_quantity(b_text)
            else:
                name_parts.append(b_text)
        item_name = " ".join(name_parts).strip()
        if not item_name:
            continue
        unit_price = price // max(qty, 1)
        parsed_items.append(
            {
                "LineItemExpenseFields": [
                    {
                        "Type": {"Text": "ITEM", "Confidence": ln["conf"]},
                        "ValueDetection": {"Text": item_name, "Confidence": ln["conf"]},
                    },
                    {
                        "Type": {"Text": "QUANTITY", "Confidence": ln["conf"]},
                        "ValueDetection": {"Text": str(qty), "Confidence": ln["conf"]},
                    },
                    {
                        "Type": {"Text": "UNIT_PRICE", "Confidence": ln["conf"]},
                        "ValueDetection": {"Text": str(unit_price), "Confidence": ln["conf"]},
                    },
                    {
                        "Type": {"Text": "PRICE", "Confidence": ln["conf"]},
                        "ValueDetection": {"Text": str(price), "Confidence": ln["conf"]},
                    },
                ]
            }
        )
    return parsed_items


def analyze_image_bytes(image_bytes: bytes) -> dict:
    img = preprocess_image(image_bytes)
    if img is None:
        return {
            "DocumentMetadata": {"Pages": 1},
            "ExpenseDocuments": [
                {
                    "ExpenseIndex": 1,
                    "SummaryFields": [],
                    "LineItemGroups": [],
                    "RawText": "",
                    "BlocksCount": 0,
                }
            ],
        }

    engine = get_ocr_engine()
    ocr_results, _ = engine(img)
    lines = group_boxes_into_lines(ocr_results or [])
    if not lines:
        return {
            "DocumentMetadata": {"Pages": 1},
            "ExpenseDocuments": [
                {
                    "ExpenseIndex": 1,
                    "SummaryFields": [],
                    "LineItemGroups": [],
                    "RawText": "",
                    "BlocksCount": 0,
                }
            ],
        }

    vendor_name, vendor_conf = _extract_vendor(lines)
    receipt_date, date_conf = _extract_date(lines)
    total_amount, total_conf = _extract_total(lines)
    line_items = _extract_line_items(lines)
    raw_text = "\n".join(ln["text"] for ln in lines)

    summary_fields = []
    if vendor_name:
        summary_fields.append(
            {
                "Type": {"Text": "VENDOR_NAME", "Confidence": vendor_conf},
                "ValueDetection": {"Text": vendor_name, "Confidence": vendor_conf},
            }
        )
    if receipt_date:
        summary_fields.append(
            {
                "Type": {"Text": "INVOICE_RECEIPT_DATE", "Confidence": date_conf},
                "ValueDetection": {"Text": receipt_date, "Confidence": date_conf},
            }
        )
    if total_amount > 0:
        summary_fields.append(
            {
                "Type": {"Text": "TOTAL", "Confidence": total_conf},
                "ValueDetection": {"Text": f"{total_amount:,}".replace(",", ".") + " VND", "Confidence": total_conf},
            }
        )
    summary_fields.append(
        {
            "Type": {"Text": "CURRENCY", "Confidence": 95.0},
            "ValueDetection": {"Text": "VND", "Confidence": 95.0},
        }
    )

    return {
        "DocumentMetadata": {"Pages": 1},
        "ExpenseDocuments": [
            {
                "ExpenseIndex": 1,
                "SummaryFields": summary_fields,
                "LineItemGroups": [{"LineItemGroupIndex": 1, "LineItems": line_items}] if line_items else [],
                "RawText": raw_text,
                "BlocksCount": len(ocr_results or []),
            }
        ],
    }
