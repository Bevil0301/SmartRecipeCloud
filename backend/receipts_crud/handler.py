import uuid
from backend.shared.category_classifier import CATEGORIES, get_category_label
from backend.shared.cloud_clients import DynamoDBStore, S3Client
from backend.shared.http_utils import error_response, extract_user_id, json_response, parse_json_body


def _normalize_items(raw_items: list | None) -> list[dict]:
    if not isinstance(raw_items, list):
        return []
    normalized = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        try:
            quantity = max(1, int(float(item.get("quantity", 1))))
        except (TypeError, ValueError):
            quantity = 1
        try:
            price = int(round(float(item.get("price", item.get("unit_price", 0)))))
        except (TypeError, ValueError):
            price = 0
        try:
            unit_price = int(round(float(item.get("unit_price", price // quantity if quantity else price))))
        except (TypeError, ValueError):
            unit_price = price
        normalized.append(
            {
                "name": name,
                "quantity": quantity,
                "unit_price": unit_price,
                "price": price,
            }
        )
    return normalized


def _handle_create_receipt(store: DynamoDBStore, user_id: str, body: dict) -> dict:
    merchant_name = str(body.get("merchant_name") or body.get("merchant") or "").strip()
    if not merchant_name:
        return error_response(400, "Tên cửa hàng không được để trống.")

    receipt_date = str(body.get("receipt_date") or body.get("date") or "").strip()
    if not receipt_date:
        return error_response(400, "Ngày hóa đơn không được để trống.")

    try:
        total_amount = int(round(float(body.get("total_amount", body.get("total", 0)))))
    except (TypeError, ValueError):
        return error_response(400, "Tổng tiền hóa đơn không hợp lệ.")

    if total_amount < 0:
        return error_response(400, "Tổng tiền hóa đơn không được âm.")

    s3_key = str(body.get("s3_key") or "").strip()
    if s3_key and not s3_key.startswith(f"receipts/{user_id}/"):
        return error_response(403, "Không có quyền lưu hóa đơn với đường dẫn S3 của người dùng khác.")

    category = str(body.get("category") or "OTHER").strip().upper()
    if category not in CATEGORIES:
        category = "OTHER"

    try:
        confidence_score = float(body.get("confidence_score", body.get("confidence", 100.0)))
    except (TypeError, ValueError):
        confidence_score = 100.0

    receipt_id = str(body.get("receipt_id") or f"rcpt_{uuid.uuid4().hex[:12]}")
    record = {
        "receipt_id": receipt_id,
        "user_id": user_id,
        "s3_key": s3_key,
        "merchant_name": merchant_name,
        "merchant": merchant_name,
        "receipt_date": receipt_date,
        "date": receipt_date,
        "total_amount": total_amount,
        "total": total_amount,
        "currency": str(body.get("currency") or "VND").strip().upper(),
        "category": category,
        "category_label": get_category_label(category),
        "confidence_score": round(confidence_score, 1),
        "confidence": round(confidence_score, 1),
        "items": _normalize_items(body.get("items")),
        "notes": str(body.get("notes") or "").strip(),
        "warnings": body.get("warnings") if isinstance(body.get("warnings"), list) else [],
        "field_confidences": body.get("field_confidences") if isinstance(body.get("field_confidences"), dict) else {},
    }
    saved = store.put_receipt(record)
    return json_response(201, saved)


def _handle_list_receipts(store: DynamoDBStore, user_id: str, query_params: dict) -> dict:
    month = query_params.get("month")
    category = query_params.get("category")
    query = query_params.get("q")
    receipts = store.list_receipts(user_id=user_id, month=month, category=category, query=query)
    return json_response(200, {"receipts": receipts, "count": len(receipts)})


def _check_receipt_ownership(store: DynamoDBStore, user_id: str, receipt_id: str) -> tuple[dict | None, dict | None]:
    receipt = store.get_receipt(user_id, receipt_id)
    if receipt:
        return receipt, None
    other = store.get_receipt_by_id_any_user(receipt_id)
    if other:
        return None, error_response(403, "Bạn không có quyền truy cập hóa đơn của người dùng khác.")
    return None, error_response(404, "Không tìm thấy hóa đơn yêu cầu.")


def _handle_get_receipt(store: DynamoDBStore, user_id: str, receipt_id: str) -> dict:
    receipt, err = _check_receipt_ownership(store, user_id, receipt_id)
    if err:
        return err
    return json_response(200, receipt)


def _handle_update_receipt(store: DynamoDBStore, user_id: str, receipt_id: str, body: dict) -> dict:
    _, err = _check_receipt_ownership(store, user_id, receipt_id)
    if err:
        return err

    updates = {}
    if "merchant_name" in body or "merchant" in body:
        merchant_name = str(body.get("merchant_name") or body.get("merchant") or "").strip()
        if not merchant_name:
            return error_response(400, "Tên cửa hàng không được để trống.")
        updates["merchant_name"] = merchant_name
        updates["merchant"] = merchant_name

    if "receipt_date" in body or "date" in body:
        receipt_date = str(body.get("receipt_date") or body.get("date") or "").strip()
        if not receipt_date:
            return error_response(400, "Ngày hóa đơn không được để trống.")
        updates["receipt_date"] = receipt_date
        updates["date"] = receipt_date

    if "total_amount" in body or "total" in body:
        try:
            total_amount = int(round(float(body.get("total_amount", body.get("total", 0)))))
        except (TypeError, ValueError):
            return error_response(400, "Tổng tiền hóa đơn không hợp lệ.")
        if total_amount < 0:
            return error_response(400, "Tổng tiền hóa đơn không được âm.")
        updates["total_amount"] = total_amount
        updates["total"] = total_amount

    if "category" in body:
        category = str(body.get("category") or "OTHER").strip().upper()
        if category not in CATEGORIES:
            category = "OTHER"
        updates["category"] = category
        updates["category_label"] = get_category_label(category)

    if "items" in body:
        updates["items"] = _normalize_items(body.get("items"))

    if "notes" in body:
        updates["notes"] = str(body.get("notes") or "").strip()

    updated = store.update_receipt(user_id, receipt_id, updates)
    return json_response(200, updated)


def _handle_delete_receipt(store: DynamoDBStore, user_id: str, receipt_id: str) -> dict:
    receipt, err = _check_receipt_ownership(store, user_id, receipt_id)
    if err:
        return err

    s3_key = str(receipt.get("s3_key") or "").strip()
    if s3_key and s3_key.startswith(f"receipts/{user_id}/"):
        S3Client().delete_object(s3_key)

    store.delete_receipt(user_id, receipt_id)
    return json_response(200, {"deleted": True, "receipt_id": receipt_id})


def _handle_image_url(user_id: str, query_params: dict) -> dict:
    s3_key = str(query_params.get("s3_key") or "").strip()
    if not s3_key:
        return error_response(400, "Thiếu tham số s3_key.")
    if not s3_key.startswith(f"receipts/{user_id}/"):
        return error_response(403, "Không có quyền truy cập ảnh hóa đơn của người dùng khác.")

    s3_client = S3Client()
    if not s3_client.object_exists(s3_key):
        return error_response(404, "Không tìm thấy tệp ảnh hóa đơn trên S3.")

    expires_in = 300
    download_url = s3_client.create_presigned_get_url(s3_key=s3_key, expires_in=expires_in)
    return json_response(
        200,
        {
            "download_url": download_url,
            "s3_key": s3_key,
            "expires_in": expires_in,
        },
    )


def _handle_get_budget(store: DynamoDBStore, user_id: str) -> dict:
    user = store.get_user(user_id)
    monthly_budget = int(user.get("monthly_budget", 5000000)) if user else 5000000
    return json_response(200, {"user_id": user_id, "monthly_budget": monthly_budget})


def _handle_update_budget(store: DynamoDBStore, user_id: str, body: dict) -> dict:
    try:
        monthly_budget = int(round(float(body.get("monthly_budget", 0))))
    except (TypeError, ValueError):
        return error_response(400, "Hạn mức chi tiêu hàng tháng không hợp lệ.")
    if monthly_budget < 0:
        return error_response(400, "Hạn mức chi tiêu không được âm.")

    updated_user = store.update_user_budget(user_id, monthly_budget)
    if not updated_user:
        store.put_user(
            {
                "user_id": user_id,
                "email": f"{user_id}@smartreceipt.vn",
                "full_name": "Người dùng SmartReceipt",
                "monthly_budget": monthly_budget,
                "role": "member",
            }
        )
    return json_response(200, {"user_id": user_id, "monthly_budget": monthly_budget})


def lambda_handler(event: dict, context=None) -> dict:
    user_id = extract_user_id(event)
    if not user_id:
        return error_response(401, "Yêu cầu xác thực người dùng hợp lệ.")

    method = str(event.get("httpMethod") or "GET").upper()
    path = str(event.get("path") or "/api/receipts").rstrip("/")
    path_params = event.get("pathParameters") or {}
    query_params = event.get("queryStringParameters") or {}
    body = parse_json_body(event)
    store = DynamoDBStore()

    if path == "/api/receipts/image-url" and method == "GET":
        return _handle_image_url(user_id, query_params)

    if path == "/api/profile/budget":
        if method == "GET":
            return _handle_get_budget(store, user_id)
        if method == "PUT":
            return _handle_update_budget(store, user_id, body)
        return error_response(405, "Phương thức không được hỗ trợ.")

    receipt_id = str(path_params.get("receipt_id") or "").strip()
    if not receipt_id and path.startswith("/api/receipts/"):
        candidate = path.split("/api/receipts/", 1)[1].strip("/")
        if candidate and candidate not in ("presigned-url", "scan", "image-url"):
            receipt_id = candidate

    if receipt_id:
        if method == "GET":
            return _handle_get_receipt(store, user_id, receipt_id)
        if method == "PUT":
            return _handle_update_receipt(store, user_id, receipt_id, body)
        if method == "DELETE":
            return _handle_delete_receipt(store, user_id, receipt_id)
        return error_response(405, "Phương thức không được hỗ trợ.")

    if method == "POST":
        return _handle_create_receipt(store, user_id, body)
    if method == "GET":
        return _handle_list_receipts(store, user_id, query_params)

    return error_response(405, "Phương thức không được hỗ trợ.")
