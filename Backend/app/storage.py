import hashlib
import hmac
import time
import uuid
from pathlib import Path

from app.config import get_settings
from app.errors import AppError

PHOTO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
CV_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}


def sniff(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"%PDF"):
        return "application/pdf"
    if data.startswith(b"PK\x03\x04"):
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        return "application/msword"
    return None


def validate_upload(data: bytes, kind: str) -> str:
    settings = get_settings()
    limit = settings.photo_max_bytes if kind == "photo" else settings.cv_max_bytes
    if not data:
        raise AppError(400, "Choose a file to upload.")
    if len(data) > limit:
        raise AppError(400, "This file is too large.")
    content_type = sniff(data)
    allowed = PHOTO_TYPES if kind == "photo" else CV_TYPES
    if content_type not in allowed:
        expected = "a JPEG, PNG, or WebP image" if kind == "photo" else "a PDF or Word document"
        raise AppError(400, f"Upload {expected}.")
    return content_type


def new_key(kind: str, owner_id: str, content_type: str) -> str:
    folder = "photos" if kind == "photo" else "cv"
    ext = (PHOTO_TYPES if kind == "photo" else CV_TYPES)[content_type]
    return f"{folder}/{owner_id}/{uuid.uuid4()}{ext}"


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".part")
        try:
            temporary.write_bytes(data)
            temporary.replace(path)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def read(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise AppError(404, "This file is no longer available.")
        return path.read_bytes()

    def signed_url(self, file_id: str, employee_id: str) -> str:
        exp, sig = sign_download(file_id, employee_id)
        return f"/api/files/{file_id}/content?exp={exp}&eid={employee_id}&sig={sig}"

    def _path(self, key: str) -> Path:
        if ".." in key or key.startswith("/"):
            raise AppError(400, "This file could not be stored.")
        return self.root / key


class R2Storage:
    def __init__(self):
        import boto3

        settings = get_settings()
        self.bucket = settings.r2_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            region_name="auto",
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def read(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def signed_url(self, file_id: str, employee_id: str) -> str:
        raise AppError(500, "R2 downloads use a presigned URL from the file record.")

    def presign(self, key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=60,
        )


_storage = None


def r2_configured() -> bool:
    settings = get_settings()
    return bool(
        settings.r2_account_id
        and settings.r2_access_key_id
        and settings.r2_secret_access_key
        and settings.r2_bucket
    )


def stored_url(key: str) -> str | None:
    """Permanent object address. Presigned links stay out of this value because they expire."""
    if not r2_configured():
        return None
    settings = get_settings()
    return f"https://{settings.r2_account_id}.r2.cloudflarestorage.com/{settings.r2_bucket}/{key}"


def get_storage():
    global _storage
    if _storage is not None:
        return _storage
    if r2_configured():
        _storage = R2Storage()
    else:
        root = Path(get_settings().local_storage_dir)
        if not root.is_absolute():
            root = Path(__file__).resolve().parents[1] / root
        _storage = LocalStorage(root)
    return _storage


def set_storage(storage) -> None:
    global _storage
    _storage = storage


def signing_secret() -> str:
    secret = get_settings().file_signing_secret
    if not secret:
        raise AppError(500, "File downloads are not configured.")
    return secret


def sign_download(file_id: str, employee_id: str, ttl: int = 60) -> tuple[int, str]:
    exp = int(time.time()) + ttl
    message = f"{file_id}.{employee_id}.{exp}".encode()
    signature = hmac.new(signing_secret().encode(), message, hashlib.sha256).hexdigest()
    return exp, signature


def verify_download(file_id: str, employee_id: str, exp: str, signature: str) -> bool:
    try:
        expires = int(exp)
    except (TypeError, ValueError):
        return False
    if expires < int(time.time()) or not signature:
        return False
    message = f"{file_id}.{employee_id}.{expires}".encode()
    expected = hmac.new(signing_secret().encode(), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
