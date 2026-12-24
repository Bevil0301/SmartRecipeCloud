import base64
import json

DEFAULT_CORS_HEADERS = {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type,Authorization",
    "Access-Control-Allow-Methods": "GET,POST,PUT,DELETE,OPTIONS",
}


def json_response(status_code: int, body: dict | list, headers: dict | None = None) -> dict:
    merged_headers = dict(DEFAULT_CORS_HEADERS)
    if headers:
        merged_headers.update(headers)
    return {
        "statusCode": status_code,
        "headers": merged_headers,
        "body": json.dumps(body, ensure_ascii=False),
    }


def error_response(status_code: int, message: str, detail: str | None = None) -> dict:
    payload = {"error": message}
    if detail:
        payload["detail"] = detail
    return json_response(status_code, payload)


def parse_json_body(event: dict) -> dict:
    raw_body = event.get("body")
    if raw_body is None:
        return {}
    if isinstance(raw_body, dict):
        return raw_body
    if event.get("isBase64Encoded"):
        raw_body = base64.b64decode(raw_body).decode("utf-8")
    if not str(raw_body).strip():
        return {}
    try:
        parsed = json.loads(raw_body)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def extract_user_claims(event: dict) -> dict:
    request_context = event.get("requestContext") or {}
    authorizer = request_context.get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    if isinstance(claims, dict):
        return claims
    return {}


def extract_user_id(event: dict) -> str:
    claims = extract_user_claims(event)
    sub = claims.get("sub") or claims.get("user_id") or ""
    return str(sub).strip()
