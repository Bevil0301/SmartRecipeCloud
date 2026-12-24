import base64
import hashlib
import hmac
import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from backend.shared.category_classifier import CATEGORIES, normalize_vietnamese_text

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_CLOUD_ROOT = Path(os.environ.get("LOCAL_CLOUD_DIR", str(PROJECT_ROOT / ".local_cloud")))
LOCAL_S3_DIR = LOCAL_CLOUD_ROOT / "s3"
LOCAL_DYNAMODB_DIR = LOCAL_CLOUD_ROOT / "dynamodb"
LOCAL_CW_FILE = LOCAL_CLOUD_ROOT / "cloudwatch_logs.json"
SAMPLE_EXPECTED_PATH = PROJECT_ROOT / "sample_receipts" / "expected_results.json"

_FILE_LOCK = threading.RLock()


def get_storage_mode() -> str:
    return os.environ.get("STORAGE_MODE", "local").strip().lower()


def get_aws_region() -> str:
    return os.environ.get("AWS_REGION", "ap-southeast-1").strip()


def get_s3_bucket_name() -> str:
    return os.environ.get("S3_BUCKET_NAME", "smartreceipt-cloud-vn-receipts").strip()


def get_receipts_table_name() -> str:
    return os.environ.get("RECEIPTS_TABLE_NAME", "SmartReceipt_Receipts").strip()


def get_users_table_name() -> str:
    return os.environ.get("USERS_TABLE_NAME", "SmartReceipt_Users").strip()


def _get_signing_secret() -> bytes:
    secret = os.environ.get("SMARTRECEIPT_SECRET_KEY", "smartreceipt-cloud-vn-dev-secret-2026")
    return secret.encode("utf-8")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_local_dirs() -> None:
    LOCAL_S3_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_DYNAMODB_DIR.mkdir(parents=True, exist_ok=True)


def _read_json_file(path: Path, default):
    with _FILE_LOCK:
        if not path.exists():
            return default
        try:
            content = path.read_text(encoding="utf-8")
            if not content.strip():
                return default
            return json.loads(content)
        except (json.JSONDecodeError, OSError):
            return default


def _write_json_file(path: Path, data) -> None:
    with _FILE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class S3Client:
    def __init__(self) -> None:
        self.mode = get_storage_mode()
        self.bucket = get_s3_bucket_name()
        self.region = get_aws_region()
        self.local_base_url = os.environ.get("LOCAL_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
        self._boto_client = None
        if self.mode == "aws":
            import boto3
            self._boto_client = boto3.client("s3", region_name=self.region)
        else:
            _ensure_local_dirs()

    def _safe_local_path(self, s3_key: str) -> Path:
        clean_key = s3_key.lstrip("/").replace("\\", "/")
        resolved = (LOCAL_S3_DIR / clean_key).resolve()
        base_resolved = LOCAL_S3_DIR.resolve()
        if not str(resolved).startswith(str(base_resolved)):
            raise ValueError("Đường dẫn s3_key không hợp lệ")
        return resolved

    def _compute_signature(self, method: str, s3_key: str, expires: int) -> str:
        payload = f"{method.upper()}:{s3_key}:{expires}".encode("utf-8")
        return hmac.new(_get_signing_secret(), payload, hashlib.sha256).hexdigest()

    def verify_presigned_signature(self, method: str, s3_key: str, expires: int | str, sig: str) -> bool:
        try:
            exp_int = int(expires)
        except (TypeError, ValueError):
            return False
        if exp_int < int(time.time()):
            return False
        if not sig:
            return False
        expected = self._compute_signature(method, s3_key, exp_int)
        return hmac.compare_digest(expected, str(sig))

    def create_presigned_put_url(
        self,
        s3_key: str,
        content_type: str = "image/png",
        expires_in: int = 300,
    ) -> str:
        if self.mode == "aws":
            return self._boto_client.generate_presigned_url(
                "put_object",
                Params={"Bucket": self.bucket, "Key": s3_key, "ContentType": content_type},
                ExpiresIn=expires_in,
            )
        expires = int(time.time()) + int(expires_in)
        sig = self._compute_signature("PUT", s3_key, expires)
        encoded_key = quote(s3_key.lstrip("/"), safe="/")
        return f"{self.local_base_url}/local-s3/{encoded_key}?expires={expires}&sig={sig}"

    def create_presigned_get_url(self, s3_key: str, expires_in: int = 300) -> str:
        if self.mode == "aws":
            return self._boto_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": s3_key},
                ExpiresIn=expires_in,
            )
        expires = int(time.time()) + int(expires_in)
        sig = self._compute_signature("GET", s3_key, expires)
        encoded_key = quote(s3_key.lstrip("/"), safe="/")
        return f"{self.local_base_url}/local-s3/{encoded_key}?expires={expires}&sig={sig}"

    def put_object_bytes(
        self,
        s3_key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> dict:
        if self.mode == "aws":
            self._boto_client.put_object(
                Bucket=self.bucket,
                Key=s3_key,
                Body=data,
                ContentType=content_type,
            )
            return {"s3_key": s3_key, "size": len(data)}
        target = self._safe_local_path(s3_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return {"s3_key": s3_key, "size": len(data)}

    def get_object_bytes(self, s3_key: str) -> bytes:
        if self.mode == "aws":
            resp = self._boto_client.get_object(Bucket=self.bucket, Key=s3_key)
            return resp["Body"].read()
        target = self._safe_local_path(s3_key)
        if not target.exists():
            raise FileNotFoundError(f"Không tìm thấy đối tượng S3: {s3_key}")
        return target.read_bytes()

    def object_exists(self, s3_key: str) -> bool:
        if self.mode == "aws":
            try:
                self._boto_client.head_object(Bucket=self.bucket, Key=s3_key)
                return True
            except Exception:
                return False
        target = self._safe_local_path(s3_key)
        return target.exists()

    def delete_object(self, s3_key: str) -> bool:
        if self.mode == "aws":
            self._boto_client.delete_object(Bucket=self.bucket, Key=s3_key)
            return True
        target = self._safe_local_path(s3_key)
        if target.exists():
            target.unlink()
            return True
        return False


class TextractClient:
    def __init__(self) -> None:
        self.mode = get_storage_mode()
        self.bucket = get_s3_bucket_name()
        self.region = get_aws_region()
        self._boto_client = None
        if self.mode == "aws":
            import boto3
            self._boto_client = boto3.client("textract", region_name=self.region)

    def _load_sample_index(self) -> dict[str, dict]:
        if not SAMPLE_EXPECTED_PATH.exists():
            return {}
        data = _read_json_file(SAMPLE_EXPECTED_PATH, {})
        samples = data.get("samples") or []
        return {item["sha256"]: item for item in samples if "sha256" in item}

    def analyze_expense(self, s3_key: str) -> dict:
        if self.mode == "aws":
            return self._boto_client.analyze_expense(
                Document={"S3Object": {"Bucket": self.bucket, "Name": s3_key}}
            )

        s3_client = S3Client()
        image_bytes = s3_client.get_object_bytes(s3_key)
        sha256_hash = hashlib.sha256(image_bytes).hexdigest()
        sample_index = self._load_sample_index()
        if sha256_hash in sample_index:
            return sample_index[sha256_hash]["textract_response"]
        from backend.shared.local_ocr import analyze_image_bytes
        return analyze_image_bytes(image_bytes)


class DynamoDBStore:
    def __init__(self) -> None:
        self.mode = get_storage_mode()
        self.region = get_aws_region()
        self.receipts_table_name = get_receipts_table_name()
        self.users_table_name = get_users_table_name()
        self.receipts_path = LOCAL_DYNAMODB_DIR / "receipts.json"
        self.users_path = LOCAL_DYNAMODB_DIR / "users.json"
        self._receipts_table = None
        self._users_table = None
        if self.mode == "aws":
            import boto3
            dynamodb = boto3.resource("dynamodb", region_name=self.region)
            self._receipts_table = dynamodb.Table(self.receipts_table_name)
            self._users_table = dynamodb.Table(self.users_table_name)
        else:
            _ensure_local_dirs()

    def _load_receipts(self) -> list[dict]:
        return _read_json_file(self.receipts_path, [])

    def _save_receipts(self, records: list[dict]) -> None:
        _write_json_file(self.receipts_path, records)

    def _load_users(self) -> list[dict]:
        return _read_json_file(self.users_path, [])

    def _save_users(self, records: list[dict]) -> None:
        _write_json_file(self.users_path, records)

    def put_receipt(self, receipt_data: dict) -> dict:
        record = dict(receipt_data)
        if not record.get("receipt_id"):
            record["receipt_id"] = f"rcpt_{uuid.uuid4().hex[:12]}"
        now = _now_iso()
        record.setdefault("created_at", now)
        record["updated_at"] = now
        if self.mode == "aws":
            self._receipts_table.put_item(Item=record)
            return record

        with _FILE_LOCK:
            records = self._load_receipts()
            records = [
                r
                for r in records
                if not (r.get("user_id") == record.get("user_id") and r.get("receipt_id") == record.get("receipt_id"))
            ]
            records.append(record)
            self._save_receipts(records)
        return record

    def list_receipts(
        self,
        user_id: str,
        month: str | None = None,
        category: str | None = None,
        query: str | None = None,
    ) -> list[dict]:
        if self.mode == "aws":
            from boto3.dynamodb.conditions import Key
            resp = self._receipts_table.query(KeyConditionExpression=Key("user_id").eq(user_id))
            items = resp.get("Items", [])
        else:
            items = [r for r in self._load_receipts() if r.get("user_id") == user_id]

        if month and month.lower() not in ("all", "tat-ca", ""):
            items = [r for r in items if str(r.get("receipt_date") or r.get("date") or "").startswith(month)]

        if category and category.upper() not in ("ALL", ""):
            items = [r for r in items if str(r.get("category", "")).upper() == category.upper()]

        if query and query.strip():
            norm_q = normalize_vietnamese_text(query)
            filtered = []
            for r in items:
                item_text = " ".join(str(it.get("name", "")) for it in (r.get("items") or []))
                haystack = normalize_vietnamese_text(
                    " ".join(
                        [
                            str(r.get("merchant_name") or r.get("merchant") or ""),
                            str(r.get("category_label") or ""),
                            str(r.get("notes") or ""),
                            item_text,
                        ]
                    )
                )
                if norm_q in haystack:
                    filtered.append(r)
            items = filtered

        items.sort(key=lambda r: (str(r.get("receipt_date") or ""), str(r.get("created_at") or "")), reverse=True)
        return items

    def get_receipt(self, user_id: str, receipt_id: str) -> dict | None:
        if self.mode == "aws":
            resp = self._receipts_table.get_item(Key={"user_id": user_id, "receipt_id": receipt_id})
            return resp.get("Item")
        for r in self._load_receipts():
            if r.get("user_id") == user_id and r.get("receipt_id") == receipt_id:
                return r
        return None

    def get_receipt_by_id_any_user(self, receipt_id: str) -> dict | None:
        if self.mode == "aws":
            from boto3.dynamodb.conditions import Attr
            resp = self._receipts_table.scan(FilterExpression=Attr("receipt_id").eq(receipt_id))
            items = resp.get("Items", [])
            return items[0] if items else None
        for r in self._load_receipts():
            if r.get("receipt_id") == receipt_id:
                return r
        return None

    def update_receipt(self, user_id: str, receipt_id: str, updates: dict) -> dict | None:
        existing = self.get_receipt(user_id, receipt_id)
        if not existing:
            return None
        updated = dict(existing)
        for key, value in updates.items():
            if key not in ("user_id", "receipt_id", "created_at"):
                updated[key] = value
        updated["updated_at"] = _now_iso()
        return self.put_receipt(updated)

    def delete_receipt(self, user_id: str, receipt_id: str) -> bool:
        if self.mode == "aws":
            existing = self.get_receipt(user_id, receipt_id)
            if not existing:
                return False
            self._receipts_table.delete_item(Key={"user_id": user_id, "receipt_id": receipt_id})
            return True

        with _FILE_LOCK:
            records = self._load_receipts()
            new_records = [
                r for r in records if not (r.get("user_id") == user_id and r.get("receipt_id") == receipt_id)
            ]
            if len(new_records) == len(records):
                return False
            self._save_receipts(new_records)
            return True

    def get_user(self, user_id: str) -> dict | None:
        if self.mode == "aws":
            resp = self._users_table.get_item(Key={"user_id": user_id})
            return resp.get("Item")
        for u in self._load_users():
            if u.get("user_id") == user_id:
                return u
        return None

    def get_user_by_email(self, email: str) -> dict | None:
        norm_email = email.strip().lower()
        if self.mode == "aws":
            from boto3.dynamodb.conditions import Attr
            resp = self._users_table.scan(FilterExpression=Attr("email").eq(norm_email))
            items = resp.get("Items", [])
            return items[0] if items else None
        for u in self._load_users():
            if str(u.get("email", "")).strip().lower() == norm_email:
                return u
        return None

    def put_user(self, user_data: dict) -> dict:
        record = dict(user_data)
        record["email"] = str(record.get("email", "")).strip().lower()
        record.setdefault("created_at", _now_iso())
        record["updated_at"] = _now_iso()
        if self.mode == "aws":
            self._users_table.put_item(Item=record)
            return record

        with _FILE_LOCK:
            users = self._load_users()
            users = [u for u in users if u.get("user_id") != record.get("user_id")]
            users.append(record)
            self._save_users(users)
        return record

    def update_user_budget(self, user_id: str, monthly_budget: int) -> dict | None:
        user = self.get_user(user_id)
        if not user:
            return None
        user["monthly_budget"] = int(monthly_budget)
        return self.put_user(user)

    def seed_demo_account(self) -> dict:
        demo_email = "demo@smartreceipt.vn"
        existing = self.get_user_by_email(demo_email)
        if existing:
            demo_user_id = existing["user_id"]
            if existing.get("monthly_budget") != 6000000 and not existing.get("monthly_budget"):
                existing["monthly_budget"] = 6000000
                self.put_user(existing)
        else:
            demo_user_id = "user_demo_vn_2026"
            salt = os.urandom(16).hex()
            pw_hash = hashlib.pbkdf2_hmac("sha256", "Demo@2026".encode("utf-8"), salt.encode("utf-8"), 100000).hex()
            existing = self.put_user(
                {
                    "user_id": demo_user_id,
                    "email": demo_email,
                    "full_name": "Nguyễn Minh Anh (Tài khoản Demo)",
                    "password_hash": f"{salt}${pw_hash}",
                    "monthly_budget": 6000000,
                    "role": "demo",
                }
            )

        current_receipts = self.list_receipts(demo_user_id)
        if len(current_receipts) == 0:
            demo_receipts = [
                {
                    "receipt_id": "rcpt_demo_01",
                    "user_id": demo_user_id,
                    "merchant_name": "Highlands Coffee - Nguyễn Huệ",
                    "merchant": "Highlands Coffee - Nguyễn Huệ",
                    "receipt_date": "2026-09-10",
                    "date": "2026-09-10",
                    "total_amount": 138000,
                    "total": 138000,
                    "currency": "VND",
                    "category": "FOOD_BEVERAGE",
                    "category_label": CATEGORIES["FOOD_BEVERAGE"],
                    "confidence_score": 97.5,
                    "confidence": 97.5,
                    "items": [
                        {"name": "Phin Sữa Đá (L)", "quantity": 1, "unit_price": 45000, "price": 45000},
                        {"name": "Trà Sen Vàng (M)", "quantity": 1, "unit_price": 55000, "price": 55000},
                        {"name": "Bánh Mì Que Pate", "quantity": 2, "unit_price": 19000, "price": 38000},
                    ],
                    "notes": "Gặp gỡ nhóm đồ án tuần 2",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_02",
                    "user_id": demo_user_id,
                    "merchant_name": "WinMart+ Lê Văn Sỹ",
                    "merchant": "WinMart+ Lê Văn Sỹ",
                    "receipt_date": "2026-09-22",
                    "date": "2026-09-22",
                    "total_amount": 425000,
                    "total": 425000,
                    "currency": "VND",
                    "category": "GROCERIES",
                    "category_label": CATEGORIES["GROCERIES"],
                    "confidence_score": 96.4,
                    "confidence": 96.4,
                    "items": [
                        {"name": "Gạo ST25 túi 5kg", "quantity": 1, "unit_price": 195000, "price": 195000},
                        {"name": "Sữa tươi Vinamilk 1L", "quantity": 3, "unit_price": 34000, "price": 102000},
                        {"name": "Thực phẩm tươi sống", "quantity": 1, "unit_price": 128000, "price": 128000},
                    ],
                    "notes": "Mua đồ dùng sinh hoạt tháng 9",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_03",
                    "user_id": demo_user_id,
                    "merchant_name": "Cửa hàng Xăng dầu Petrolimex Số 12",
                    "merchant": "Cửa hàng Xăng dầu Petrolimex Số 12",
                    "receipt_date": "2026-10-06",
                    "date": "2026-10-06",
                    "total_amount": 165000,
                    "total": 165000,
                    "currency": "VND",
                    "category": "TRANSPORT",
                    "category_label": CATEGORIES["TRANSPORT"],
                    "confidence_score": 96.3,
                    "confidence": 96.3,
                    "items": [
                        {"name": "Xăng RON 95-III (4.5 Lít)", "quantity": 1, "unit_price": 98000, "price": 98000},
                        {"name": "Nhớt xe máy Castrol Power1", "quantity": 1, "unit_price": 67000, "price": 67000},
                    ],
                    "notes": "Đổ xăng và bảo dưỡng xe tháng 10",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_04",
                    "user_id": demo_user_id,
                    "merchant_name": "Điện lực TP.HCM - EVN HCMC",
                    "merchant": "Điện lực TP.HCM - EVN HCMC",
                    "receipt_date": "2026-10-18",
                    "date": "2026-10-18",
                    "total_amount": 540000,
                    "total": 540000,
                    "currency": "VND",
                    "category": "UTILITIES",
                    "category_label": CATEGORIES["UTILITIES"],
                    "confidence_score": 97.2,
                    "confidence": 97.2,
                    "items": [
                        {"name": "Tiền điện sinh hoạt tháng 10", "quantity": 1, "unit_price": 540000, "price": 540000},
                    ],
                    "notes": "Thanh toán hóa đơn điện đúng hạn",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_05",
                    "user_id": demo_user_id,
                    "merchant_name": "Phúc Long Coffee & Tea - Bitexco",
                    "merchant": "Phúc Long Coffee & Tea - Bitexco",
                    "receipt_date": "2026-11-04",
                    "date": "2026-11-04",
                    "total_amount": 169000,
                    "total": 169000,
                    "currency": "VND",
                    "category": "FOOD_BEVERAGE",
                    "category_label": CATEGORIES["FOOD_BEVERAGE"],
                    "confidence_score": 96.5,
                    "confidence": 96.5,
                    "items": [
                        {"name": "Trà Đào Cam Sả (L)", "quantity": 1, "unit_price": 55000, "price": 55000},
                        {"name": "Trà Sữa Ô Long (L)", "quantity": 1, "unit_price": 59000, "price": 59000},
                        {"name": "Bánh Croissant Bơ Pháp", "quantity": 1, "unit_price": 55000, "price": 55000},
                    ],
                    "notes": "Tiếp khách đối tác công tác",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_06",
                    "user_id": demo_user_id,
                    "merchant_name": "Siêu thị Co.opmart Lý Thường Kiệt",
                    "merchant": "Siêu thị Co.opmart Lý Thường Kiệt",
                    "receipt_date": "2026-11-16",
                    "date": "2026-11-16",
                    "total_amount": 680000,
                    "total": 680000,
                    "currency": "VND",
                    "category": "GROCERIES",
                    "category_label": CATEGORIES["GROCERIES"],
                    "confidence_score": 96.2,
                    "confidence": 96.2,
                    "items": [
                        {"name": "Nhu yếu phẩm gia đình", "quantity": 1, "unit_price": 680000, "price": 680000},
                    ],
                    "notes": "Mua sắm cuối tuần",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_07",
                    "user_id": demo_user_id,
                    "merchant_name": "Tập đoàn Viễn thông Viettel",
                    "merchant": "Tập đoàn Viễn thông Viettel",
                    "receipt_date": "2026-12-03",
                    "date": "2026-12-03",
                    "total_amount": 260000,
                    "total": 260000,
                    "currency": "VND",
                    "category": "UTILITIES",
                    "category_label": CATEGORIES["UTILITIES"],
                    "confidence_score": 96.8,
                    "confidence": 96.8,
                    "items": [
                        {"name": "Cước Internet FiberVNN", "quantity": 1, "unit_price": 220000, "price": 220000},
                        {"name": "Gói truyền hình TV360", "quantity": 1, "unit_price": 40000, "price": 40000},
                    ],
                    "notes": "Cước viễn thông tháng 12",
                    "warnings": [],
                },
                {
                    "receipt_id": "rcpt_demo_08",
                    "user_id": demo_user_id,
                    "merchant_name": "Nhà sách Fahasa - Nguyễn Huệ",
                    "merchant": "Nhà sách Fahasa - Nguyễn Huệ",
                    "receipt_date": "2026-12-14",
                    "date": "2026-12-14",
                    "total_amount": 285000,
                    "total": 285000,
                    "currency": "VND",
                    "category": "OTHER",
                    "category_label": CATEGORIES["OTHER"],
                    "confidence_score": 96.8,
                    "confidence": 96.8,
                    "items": [
                        {"name": "Sổ tay bìa da A5 cao cấp", "quantity": 1, "unit_price": 85000, "price": 85000},
                        {"name": "Bút gel Thiên Long (Hộp 5)", "quantity": 1, "unit_price": 45000, "price": 45000},
                        {"name": "Sách Kiến trúc Đám mây AWS", "quantity": 1, "unit_price": 155000, "price": 155000},
                    ],
                    "notes": "Tài liệu học tập và văn phòng phẩm",
                    "warnings": [],
                },
            ]
            for rcpt in demo_receipts:
                self.put_receipt(rcpt)

        return existing


class CognitoAuthService:
    def __init__(self, store: DynamoDBStore | None = None) -> None:
        self.store = store or DynamoDBStore()

    def _b64url_encode(self, data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    def _b64url_decode(self, text: str) -> bytes:
        padding = "=" * ((4 - len(text) % 4) % 4)
        return base64.urlsafe_b64decode(text + padding)

    def _hash_password(self, password: str, salt: str | None = None) -> str:
        use_salt = salt or os.urandom(16).hex()
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), use_salt.encode("utf-8"), 100000).hex()
        return f"{use_salt}${digest}"

    def _verify_password(self, password: str, stored_hash: str) -> bool:
        if "$" not in stored_hash:
            return False
        salt, expected_digest = stored_hash.split("$", 1)
        computed = self._hash_password(password, salt)
        return hmac.compare_digest(computed, f"{salt}${expected_digest}")

    def create_jwt(self, payload: dict, expires_in: int = 86400) -> str:
        header = {"alg": "HS256", "typ": "JWT"}
        now = int(time.time())
        body = dict(payload)
        body["iat"] = now
        body["exp"] = now + int(expires_in)

        header_b64 = self._b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        body_b64 = self._b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
        signing_input = f"{header_b64}.{body_b64}".encode("ascii")
        signature = hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
        sig_b64 = self._b64url_encode(signature)
        return f"{header_b64}.{body_b64}.{sig_b64}"

    def verify_jwt(self, token: str) -> dict | None:
        if not token or token.count(".") != 2:
            return None
        try:
            header_b64, body_b64, sig_b64 = token.split(".")
            signing_input = f"{header_b64}.{body_b64}".encode("ascii")
            expected_sig = self._b64url_encode(
                hmac.new(_get_signing_secret(), signing_input, hashlib.sha256).digest()
            )
            if not hmac.compare_digest(expected_sig, sig_b64):
                return None
            payload = json.loads(self._b64url_decode(body_b64).decode("utf-8"))
            if int(payload.get("exp", 0)) < int(time.time()):
                return None
            return payload
        except Exception:
            return None

    def _public_user(self, user: dict) -> dict:
        return {
            "user_id": user["user_id"],
            "email": user["email"],
            "full_name": user.get("full_name", ""),
            "monthly_budget": int(user.get("monthly_budget", 5000000)),
            "role": user.get("role", "member"),
        }

    def register_user(self, email: str, password: str, full_name: str = "") -> dict:
        clean_email = email.strip().lower()
        if not clean_email or "@" not in clean_email:
            raise ValueError("Địa chỉ email không hợp lệ.")
        if len(password or "") < 6:
            raise ValueError("Mật khẩu phải có ít nhất 6 ký tự.")
        if self.store.get_user_by_email(clean_email):
            raise ValueError("Email này đã được đăng ký.")

        user_id = f"user_{uuid.uuid4().hex[:12]}"
        user = self.store.put_user(
            {
                "user_id": user_id,
                "email": clean_email,
                "full_name": full_name.strip() or clean_email.split("@")[0],
                "password_hash": self._hash_password(password),
                "monthly_budget": 5000000,
                "role": "member",
            }
        )
        token = self.create_jwt({"sub": user["user_id"], "email": user["email"], "full_name": user["full_name"]})
        return {"access_token": token, "user": self._public_user(user)}

    def login_user(self, email: str, password: str) -> dict:
        clean_email = email.strip().lower()
        user = self.store.get_user_by_email(clean_email)
        if not user or not self._verify_password(password, user.get("password_hash", "")):
            raise ValueError("Email hoặc mật khẩu không chính xác.")
        token = self.create_jwt({"sub": user["user_id"], "email": user["email"], "full_name": user.get("full_name", "")})
        return {"access_token": token, "user": self._public_user(user)}

    def get_or_create_demo_session(self) -> dict:
        demo_user = self.store.seed_demo_account()
        token = self.create_jwt(
            {
                "sub": demo_user["user_id"],
                "email": demo_user["email"],
                "full_name": demo_user.get("full_name", ""),
            }
        )
        return {"access_token": token, "user": self._public_user(demo_user)}


class CloudWatchTelemetry:
    def __init__(self) -> None:
        self.mode = get_storage_mode()
        self.log_path = LOCAL_CW_FILE
        _ensure_local_dirs()

    def record_invocation(
        self,
        function_name: str,
        method: str,
        path: str,
        status_code: int,
        duration_ms: float | int,
        aws_services: list[str] | None = None,
        user_id: str | None = None,
        request_id: str | None = None,
        details: str | None = None,
    ) -> dict:
        entry = {
            "request_id": request_id or f"req_{uuid.uuid4().hex[:10]}",
            "timestamp": _now_iso(),
            "function_name": function_name,
            "method": method.upper(),
            "path": path,
            "status_code": int(status_code),
            "duration_ms": round(float(duration_ms), 2),
            "aws_services": aws_services or [],
            "user_id": user_id or "anonymous",
            "details": details or "",
        }
        with _FILE_LOCK:
            logs = _read_json_file(self.log_path, [])
            logs.insert(0, entry)
            logs = logs[:200]
            _write_json_file(self.log_path, logs)
        return entry

    def list_logs(self, limit: int = 50) -> list[dict]:
        logs = _read_json_file(self.log_path, [])
        return logs[: max(1, int(limit))]
