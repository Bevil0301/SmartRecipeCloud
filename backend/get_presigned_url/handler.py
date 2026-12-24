import re
import uuid
from backend.shared.cloud_clients import S3Client
from backend.shared.http_utils import error_response, extract_user_id, json_response, parse_json_body

ALLOWED_CONTENT_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "application/pdf",
}


def sanitize_filename(file_name: str) -> str:
    base = file_name.strip().replace("\\", "/").split("/")[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or "receipt.png"


def lambda_handler(event: dict, context=None) -> dict:
    user_id = extract_user_id(event)
    if not user_id:
        return error_response(401, "Chưa xác thực người dùng.")

    body = parse_json_body(event)
    raw_name = str(body.get("file_name") or body.get("filename") or "receipt.png")
    content_type = str(body.get("content_type") or "image/png").strip().lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        return error_response(400, "Định dạng tệp không được hỗ trợ. Vui lòng chọn ảnh PNG, JPG hoặc PDF.")

    safe_name = sanitize_filename(raw_name)
    s3_key = f"receipts/{user_id}/{uuid.uuid4().hex}_{safe_name}"

    expires_in = 300
    s3_client = S3Client()
    upload_url = s3_client.create_presigned_put_url(
        s3_key=s3_key,
        content_type=content_type,
        expires_in=expires_in,
    )

    return json_response(
        200,
        {
            "upload_url": upload_url,
            "s3_key": s3_key,
            "expires_in": expires_in,
        },
    )
