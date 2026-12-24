import time
from backend.shared.cloud_clients import S3Client, TextractClient
from backend.shared.http_utils import error_response, extract_user_id, json_response, parse_json_body
from backend.shared.textract_normalizer import normalize_textract_expense


def lambda_handler(event: dict, context=None) -> dict:
    user_id = extract_user_id(event)
    if not user_id:
        return error_response(401, "Chưa xác thực người dùng.")

    body = parse_json_body(event)
    s3_key = str(body.get("s3_key") or "").strip()
    if not s3_key:
        return error_response(400, "Thiếu tham số s3_key.")

    expected_prefix = f"receipts/{user_id}/"
    if not s3_key.startswith(expected_prefix):
        return error_response(403, "Không có quyền quét hóa đơn thuộc về người dùng khác.")

    s3_client = S3Client()
    if not s3_client.object_exists(s3_key):
        return error_response(404, "Không tìm thấy tệp ảnh hóa đơn trên S3.")

    start_time = time.perf_counter()
    textract_client = TextractClient()
    raw_response = textract_client.analyze_expense(s3_key)
    elapsed_ms = max(1, int(round((time.perf_counter() - start_time) * 1000)))

    normalized = normalize_textract_expense(
        textract_response=raw_response,
        s3_key=s3_key,
        scan_duration_ms=elapsed_ms,
    )
    return json_response(200, normalized)
