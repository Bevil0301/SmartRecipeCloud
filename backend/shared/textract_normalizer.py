import re
from datetime import datetime
from backend.shared.category_classifier import classify_receipt


def parse_vnd_amount(raw_value) -> int:
    if raw_value is None:
        return 0
    if isinstance(raw_value, (int, float)):
        return int(round(raw_value))
    text = str(raw_value).upper()
    text = text.replace("VND", "").replace("VNĐ", "").replace("Đ", "").replace("D", "")
    digits = re.sub(r"[^\d]", "", text)
    if not digits:
        return 0
    return int(digits)


def parse_quantity(raw_value) -> int:
    if raw_value is None:
        return 1
    if isinstance(raw_value, (int, float)):
        val = int(round(float(raw_value)))
        return val if val > 0 else 1
    cleaned = str(raw_value).strip().replace(",", ".")
    match = re.search(r"(\d+(?:\.\d+)?)", cleaned)
    if not match:
        return 1
    try:
        val = int(round(float(match.group(1))))
        return val if val > 0 else 1
    except ValueError:
        return 1


def parse_receipt_date(raw_value: str) -> str:
    if not raw_value:
        return ""
    cleaned = raw_value.strip()
    match_iso = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", cleaned)
    if match_iso:
        year, month, day = int(match_iso.group(1)), int(match_iso.group(2)), int(match_iso.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    match_slash = re.search(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", cleaned)
    if match_slash:
        first, second, year = int(match_slash.group(1)), int(match_slash.group(2)), int(match_slash.group(3))
        if 1 <= first <= 12 and 13 <= second <= 31:
            return f"{year:04d}-{first:02d}-{second:02d}"
        if 1 <= second <= 12 and 1 <= first <= 31:
            return f"{year:04d}-{second:02d}-{first:02d}"
        if 1 <= first <= 12 and 1 <= second <= 31:
            return f"{year:04d}-{first:02d}-{second:02d}"
    return cleaned


def _extract_field_value_and_confidence(field: dict) -> tuple[str, float]:
    val_det = field.get("ValueDetection") or {}
    text = str(val_det.get("Text", "")).strip()
    confidence = float(val_det.get("Confidence") or field.get("Type", {}).get("Confidence") or 0.0)
    return text, round(confidence, 2)


def normalize_textract_expense(
    textract_response: dict,
    s3_key: str = "",
    scan_duration_ms: int = 0,
) -> dict:
    docs = textract_response.get("ExpenseDocuments") or []
    first_doc = docs[0] if docs else {}
    summary_fields = first_doc.get("SummaryFields") or []
    line_item_groups = first_doc.get("LineItemGroups") or []

    merchant_name = ""
    merchant_conf = 0.0
    receipt_date = ""
    date_conf = 0.0
    total_amount = 0
    total_conf = 0.0
    currency = "VND"

    for field in summary_fields:
        field_type = str((field.get("Type") or {}).get("Text", "")).upper()
        value_text, conf = _extract_field_value_and_confidence(field)
        if field_type in ("VENDOR_NAME", "SUPPLIER_NAME", "NAME") and not merchant_name:
            merchant_name = value_text
            merchant_conf = conf
        elif field_type in ("INVOICE_RECEIPT_DATE", "ORDER_DATE", "DATE") and not receipt_date:
            receipt_date = parse_receipt_date(value_text)
            date_conf = conf
        elif field_type in ("TOTAL", "AMOUNT_DUE", "SUBTOTAL") and total_amount == 0:
            total_amount = parse_vnd_amount(value_text)
            total_conf = conf
        elif field_type == "CURRENCY" and value_text:
            currency = value_text.upper()

    items = []
    for group in line_item_groups:
        for line_item in group.get("LineItems") or []:
            item_name = ""
            quantity = 1
            unit_price = 0
            price = 0
            for lf in line_item.get("LineItemExpenseFields") or []:
                lf_type = str((lf.get("Type") or {}).get("Text", "")).upper()
                lf_val, _ = _extract_field_value_and_confidence(lf)
                if lf_type == "ITEM":
                    item_name = lf_val
                elif lf_type == "QUANTITY":
                    quantity = parse_quantity(lf_val)
                elif lf_type == "UNIT_PRICE":
                    unit_price = parse_vnd_amount(lf_val)
                elif lf_type == "PRICE":
                    price = parse_vnd_amount(lf_val)
            if item_name:
                if price == 0 and unit_price > 0:
                    price = unit_price * quantity
                if unit_price == 0 and price > 0:
                    unit_price = price // max(quantity, 1)
                items.append(
                    {
                        "name": item_name,
                        "quantity": quantity,
                        "unit_price": unit_price,
                        "price": price,
                    }
                )

    if total_amount == 0 and items:
        total_amount = sum(it["price"] for it in items)

    confidences = [c for c in (merchant_conf, date_conf, total_conf) if c > 0]
    confidence_score = round(sum(confidences) / len(confidences), 2) if confidences else 0.0

    raw_text = str(first_doc.get("RawText", ""))
    classification = classify_receipt(merchant_name=merchant_name, items=items, raw_text=raw_text)

    warnings = []
    if confidence_score < 85.0:
        warnings.append(
            f"Độ tin cậy nhận diện thấp ({confidence_score}%), vui lòng kiểm tra và chỉnh sửa thủ công trước khi lưu."
        )
    if not merchant_name:
        warnings.append("Không nhận diện được tên cửa hàng, vui lòng nhập thủ công.")
    if not receipt_date:
        warnings.append("Không nhận diện được ngày hóa đơn, vui lòng chọn ngày chính xác.")
    if total_amount <= 0:
        warnings.append("Không nhận diện được tổng tiền hợp lệ, vui lòng kiểm tra lại.")

    blocks_count = int(first_doc.get("BlocksCount") or (len(summary_fields) * 3 + len(items) * 6))

    return {
        "s3_key": s3_key,
        "merchant_name": merchant_name,
        "merchant": merchant_name,
        "receipt_date": receipt_date,
        "date": receipt_date,
        "total_amount": total_amount,
        "total": total_amount,
        "currency": currency,
        "items": items,
        "category": classification["category"],
        "category_label": classification["category_label"],
        "confidence_score": confidence_score,
        "confidence": confidence_score,
        "field_confidences": {
            "merchant": merchant_conf,
            "date": date_conf,
            "total": total_conf,
        },
        "warnings": warnings,
        "matched_keywords": classification["matched_keywords"],
        "scan_duration_ms": scan_duration_ms,
        "textract_blocks_count": blocks_count,
    }
