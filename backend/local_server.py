import json
import mimetypes
import time
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from backend.analytics_summary.handler import lambda_handler as analytics_summary_handler
from backend.get_presigned_url.handler import lambda_handler as get_presigned_url_handler
from backend.receipts_crud.handler import lambda_handler as receipts_crud_handler
from backend.scan_receipt.handler import lambda_handler as scan_receipt_handler
from backend.shared.cloud_clients import (
    CloudWatchTelemetry,
    CognitoAuthService,
    PROJECT_ROOT,
    S3Client,
    get_aws_region,
    get_receipts_table_name,
    get_s3_bucket_name,
    get_storage_mode,
)

app = FastAPI(title="SmartReceipt Cloud VN API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SAMPLE_DIR = PROJECT_ROOT / "sample_receipts"
if SAMPLE_DIR.exists():
    app.mount("/sample-files", StaticFiles(directory=str(SAMPLE_DIR)), name="sample-files")


class RegisterPayload(BaseModel):
    email: str
    password: str
    full_name: str = ""


class LoginPayload(BaseModel):
    email: str
    password: str


def _require_claims(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Thiếu token xác thực Bearer.")
    token = authorization.split(" ", 1)[1].strip()
    claims = CognitoAuthService().verify_jwt(token)
    if not claims or not claims.get("sub"):
        raise HTTPException(status_code=401, detail="Token không hợp lệ hoặc đã hết hạn.")
    return claims


async def _parse_optional_json(request: Request) -> dict | None:
    raw = await request.body()
    if not raw or not raw.strip():
        return None
    try:
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}


def _invoke_lambda(
    handler_fn,
    function_name: str,
    aws_services: list[str],
    request: Request,
    claims: dict,
    body_dict: dict | None = None,
    path_params: dict | None = None,
    query_params: dict | None = None,
) -> JSONResponse:
    event = {
        "httpMethod": request.method,
        "path": request.url.path,
        "headers": dict(request.headers),
        "pathParameters": path_params or {},
        "queryStringParameters": query_params if query_params is not None else dict(request.query_params),
        "body": json.dumps(body_dict, ensure_ascii=False) if body_dict is not None else None,
        "isBase64Encoded": False,
        "requestContext": {
            "authorizer": {
                "claims": claims,
            }
        },
    }
    started = time.perf_counter()
    lambda_result = handler_fn(event, None)
    duration_ms = (time.perf_counter() - started) * 1000.0
    status_code = int(lambda_result.get("statusCode", 500))

    raw_body = lambda_result.get("body", "{}")
    try:
        parsed_body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
    except json.JSONDecodeError:
        parsed_body = {"raw": raw_body}

    CloudWatchTelemetry().record_invocation(
        function_name=function_name,
        method=request.method,
        path=request.url.path,
        status_code=status_code,
        duration_ms=duration_ms,
        aws_services=aws_services,
        user_id=str(claims.get("sub") or "anonymous"),
    )
    return JSONResponse(status_code=status_code, content=parsed_body)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "storage_mode": get_storage_mode(),
        "region": get_aws_region(),
    }


@app.post("/api/auth/register")
def register(payload: RegisterPayload, request: Request):
    started = time.perf_counter()
    try:
        result = CognitoAuthService().register_user(payload.email, payload.password, payload.full_name)
        duration_ms = (time.perf_counter() - started) * 1000.0
        CloudWatchTelemetry().record_invocation(
            function_name="cognito-auth-register",
            method=request.method,
            path=request.url.path,
            status_code=201,
            duration_ms=duration_ms,
            aws_services=["Amazon Cognito", "Amazon DynamoDB"],
            user_id=result["user"]["user_id"],
        )
        return JSONResponse(status_code=201, content=result)
    except ValueError as exc:
        duration_ms = (time.perf_counter() - started) * 1000.0
        CloudWatchTelemetry().record_invocation(
            function_name="cognito-auth-register",
            method=request.method,
            path=request.url.path,
            status_code=400,
            duration_ms=duration_ms,
            aws_services=["Amazon Cognito"],
        )
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/login")
def login(payload: LoginPayload, request: Request):
    started = time.perf_counter()
    try:
        result = CognitoAuthService().login_user(payload.email, payload.password)
        duration_ms = (time.perf_counter() - started) * 1000.0
        CloudWatchTelemetry().record_invocation(
            function_name="cognito-auth-login",
            method=request.method,
            path=request.url.path,
            status_code=200,
            duration_ms=duration_ms,
            aws_services=["Amazon Cognito", "Amazon DynamoDB"],
            user_id=result["user"]["user_id"],
        )
        return result
    except ValueError as exc:
        duration_ms = (time.perf_counter() - started) * 1000.0
        CloudWatchTelemetry().record_invocation(
            function_name="cognito-auth-login",
            method=request.method,
            path=request.url.path,
            status_code=401,
            duration_ms=duration_ms,
            aws_services=["Amazon Cognito"],
        )
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/auth/demo")
def login_demo(request: Request):
    started = time.perf_counter()
    result = CognitoAuthService().get_or_create_demo_session()
    duration_ms = (time.perf_counter() - started) * 1000.0
    CloudWatchTelemetry().record_invocation(
        function_name="cognito-auth-demo",
        method=request.method,
        path=request.url.path,
        status_code=200,
        duration_ms=duration_ms,
        aws_services=["Amazon Cognito", "Amazon DynamoDB"],
        user_id=result["user"]["user_id"],
    )
    return result


@app.post("/api/receipts/presigned-url")
async def create_presigned_url(request: Request, claims: dict = Depends(_require_claims)):
    body = await _parse_optional_json(request)
    return _invoke_lambda(
        get_presigned_url_handler,
        "smartreceipt-get-presigned-url",
        ["AWS Lambda", "Amazon S3"],
        request,
        claims,
        body_dict=body,
    )


@app.get("/api/receipts/image-url")
def get_receipt_image_url(request: Request, s3_key: str = Query(...), claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon S3"],
        request,
        claims,
        query_params={"s3_key": s3_key},
    )


@app.put("/local-s3/{s3_key:path}")
async def local_s3_put(
    s3_key: str,
    request: Request,
    expires: str = Query(...),
    sig: str = Query(...),
):
    s3_client = S3Client()
    if not s3_client.verify_presigned_signature("PUT", s3_key, expires, sig):
        raise HTTPException(status_code=403, detail="Chữ ký Presigned URL không hợp lệ hoặc đã hết hạn.")
    data = await request.body()
    content_type = request.headers.get("content-type", "application/octet-stream")
    started = time.perf_counter()
    saved = s3_client.put_object_bytes(s3_key, data, content_type)
    duration_ms = (time.perf_counter() - started) * 1000.0
    CloudWatchTelemetry().record_invocation(
        function_name="s3-direct-upload",
        method="PUT",
        path=request.url.path,
        status_code=200,
        duration_ms=duration_ms,
        aws_services=["Amazon S3"],
    )
    return {"ok": True, **saved}


@app.get("/local-s3/{s3_key:path}")
def local_s3_get(
    s3_key: str,
    expires: str = Query(...),
    sig: str = Query(...),
):
    s3_client = S3Client()
    if not s3_client.verify_presigned_signature("GET", s3_key, expires, sig):
        raise HTTPException(status_code=403, detail="Chữ ký Presigned URL không hợp lệ hoặc đã hết hạn.")
    try:
        data = s3_client.get_object_bytes(s3_key)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh hóa đơn trên S3.")
    media_type, _ = mimetypes.guess_type(s3_key)
    return Response(content=data, media_type=media_type or "image/png")


@app.post("/api/receipts/scan")
async def scan_receipt(request: Request, claims: dict = Depends(_require_claims)):
    body = await _parse_optional_json(request)
    return _invoke_lambda(
        scan_receipt_handler,
        "smartreceipt-scan-receipt",
        ["AWS Lambda", "Amazon S3", "Amazon Textract"],
        request,
        claims,
        body_dict=body,
    )


@app.post("/api/receipts")
async def create_receipt(request: Request, claims: dict = Depends(_require_claims)):
    body = await _parse_optional_json(request)
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
        body_dict=body,
    )


@app.get("/api/receipts")
def list_receipts(request: Request, claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
    )


@app.get("/api/receipts/{receipt_id}")
def get_receipt(receipt_id: str, request: Request, claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
        path_params={"receipt_id": receipt_id},
    )


@app.put("/api/receipts/{receipt_id}")
async def update_receipt(receipt_id: str, request: Request, claims: dict = Depends(_require_claims)):
    body = await _parse_optional_json(request)
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
        body_dict=body,
        path_params={"receipt_id": receipt_id},
    )


@app.delete("/api/receipts/{receipt_id}")
def delete_receipt(receipt_id: str, request: Request, claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB", "Amazon S3"],
        request,
        claims,
        path_params={"receipt_id": receipt_id},
    )


@app.get("/api/analytics")
def get_analytics(request: Request, claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        analytics_summary_handler,
        "smartreceipt-analytics-summary",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
    )


@app.get("/api/profile/budget")
def get_budget(request: Request, claims: dict = Depends(_require_claims)):
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
    )


@app.put("/api/profile/budget")
async def update_budget(request: Request, claims: dict = Depends(_require_claims)):
    body = await _parse_optional_json(request)
    return _invoke_lambda(
        receipts_crud_handler,
        "smartreceipt-receipts-crud",
        ["AWS Lambda", "Amazon DynamoDB"],
        request,
        claims,
        body_dict=body,
    )


@app.get("/api/sample-receipts")
def get_sample_receipts():
    expected_path = SAMPLE_DIR / "expected_results.json"
    samples = []
    if expected_path.exists():
        data = json.loads(expected_path.read_text(encoding="utf-8"))
        for idx, item in enumerate(data.get("samples", []), start=1):
            file_name = item.get("file_name", "")
            samples.append(
                {
                    "id": item.get("id") or f"{idx:02d}",
                    "file_name": file_name,
                    "label": item.get("label") or item.get("expected_merchant") or file_name,
                    "merchant": item.get("expected_merchant") or item.get("merchant") or "",
                    "category": item.get("expected_category") or item.get("category") or "OTHER",
                    "url": f"/sample-files/{file_name}",
                }
            )
    else:
        for idx, png_path in enumerate(sorted(SAMPLE_DIR.glob("*.png")), start=1):
            samples.append(
                {
                    "id": f"{idx:02d}",
                    "file_name": png_path.name,
                    "label": png_path.stem,
                    "merchant": png_path.stem,
                    "category": "OTHER",
                    "url": f"/sample-files/{png_path.name}",
                }
            )
    return {"samples": samples}


@app.get("/api/cloud/telemetry")
def get_cloud_telemetry(claims: dict = Depends(_require_claims)):
    return {
        "storage_mode": get_storage_mode(),
        "region": get_aws_region(),
        "bucket_name": get_s3_bucket_name(),
        "table_name": get_receipts_table_name(),
        "logs": CloudWatchTelemetry().list_logs(50),
    }
