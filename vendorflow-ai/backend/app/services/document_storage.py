import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings


class DocumentStorageError(Exception):
    pass


@dataclass
class StoredDocument:
    local_path: Path | None = None
    body: object | None = None


class LocalDocumentStorage:
    def store(self, content: bytes, request_id: int, suffix: str, content_type: str) -> str:
        del content_type
        directory = Path(settings.upload_dir).resolve() / f"request_{request_id}"
        directory.mkdir(parents=True, exist_ok=True)
        document = directory / f"{uuid.uuid4().hex}{suffix}"
        document.write_bytes(content)
        return str(document)

    def open(self, locator: str) -> StoredDocument:
        root = Path(settings.upload_dir).resolve()
        document = Path(locator).resolve()
        try:
            document.relative_to(root)
        except ValueError as exc:
            raise DocumentStorageError("The stored document path is outside the configured upload directory") from exc
        if not document.is_file():
            raise FileNotFoundError("Uploaded source document is unavailable")
        return StoredDocument(local_path=document)

    def delete(self, locator: str) -> None:
        document = Path(locator).resolve()
        root = Path(settings.upload_dir).resolve()
        try:
            document.relative_to(root)
        except ValueError as exc:
            raise DocumentStorageError("The stored document path is outside the configured upload directory") from exc
        document.unlink(missing_ok=True)


class S3DocumentStorage:
    def __init__(
        self,
        bucket: str,
        region: str | None,
        prefix: str = "",
        server_side_encryption: str = "AES256",
        kms_key_id: str = "",
        client=None,
    ):
        if not bucket.strip():
            raise RuntimeError("AWS_S3_BUCKET is required when DOCUMENT_STORAGE_BACKEND=s3")
        if server_side_encryption not in {"AES256", "aws:kms", "aws:kms:dsse"}:
            raise RuntimeError("AWS_S3_SERVER_SIDE_ENCRYPTION must be AES256, aws:kms or aws:kms:dsse")
        if server_side_encryption.startswith("aws:kms") and server_side_encryption != "AES256" and kms_key_id:
            self.kms_key_id = kms_key_id
        else:
            self.kms_key_id = ""
        self.bucket = bucket.strip()
        self.region = region or None
        self.prefix = prefix.strip("/")
        if any(part in {".", ".."} for part in self.prefix.split("/") if part):
            raise RuntimeError("AWS_S3_PREFIX must not contain '.' or '..' path segments")
        self.server_side_encryption = server_side_encryption
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import boto3

            self._client = boto3.client("s3", region_name=self.region)
        return self._client

    def store(self, content: bytes, request_id: int, suffix: str, content_type: str) -> str:
        key_parts = [part for part in (self.prefix, f"request_{request_id}", f"{uuid.uuid4().hex}{suffix}") if part]
        key = "/".join(key_parts)
        extra_args = {
            "ContentType": content_type,
            "ServerSideEncryption": self.server_side_encryption,
        }
        if self.kms_key_id:
            extra_args["SSEKMSKeyId"] = self.kms_key_id
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=content, **extra_args)
        except (BotoCoreError, ClientError) as exc:
            raise DocumentStorageError("Could not store the quotation in S3") from exc
        return f"s3://{self.bucket}/{key}"

    def open(self, locator: str) -> StoredDocument:
        parsed = urlparse(locator)
        bucket = parsed.netloc
        key = parsed.path.lstrip("/")
        if parsed.scheme != "s3" or not bucket or not key or ".." in key.split("/"):
            raise DocumentStorageError("Invalid S3 document locator")
        try:
            result = self.client.get_object(Bucket=bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404", "NotFound"}:
                raise FileNotFoundError("Uploaded source document is unavailable") from exc
            raise DocumentStorageError("Could not retrieve the quotation from S3") from exc
        except BotoCoreError as exc:
            raise DocumentStorageError("Could not retrieve the quotation from S3") from exc
        return StoredDocument(body=result["Body"])

    def delete(self, locator: str) -> None:
        parsed = urlparse(locator)
        bucket = parsed.netloc
        key = parsed.path.lstrip("/")
        if parsed.scheme != "s3" or not bucket or not key or ".." in key.split("/"):
            raise DocumentStorageError("Invalid S3 document locator")
        try:
            self.client.delete_object(Bucket=bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise DocumentStorageError("Could not remove the quotation from S3") from exc


def get_document_storage(locator: str | None = None):
    if locator:
        parsed = urlparse(locator)
        if parsed.scheme == "s3":
            return S3DocumentStorage(
                bucket=parsed.netloc,
                region=settings.aws_region,
                prefix=settings.aws_s3_prefix,
                server_side_encryption=settings.aws_s3_server_side_encryption,
                kms_key_id=settings.aws_s3_kms_key_id,
            )
        return LocalDocumentStorage()

    backend = settings.document_storage_backend.strip().lower()
    if backend == "local":
        return LocalDocumentStorage()
    if backend == "s3":
        return S3DocumentStorage(
            bucket=settings.aws_s3_bucket,
            region=settings.aws_region,
            prefix=settings.aws_s3_prefix,
            server_side_encryption=settings.aws_s3_server_side_encryption,
            kms_key_id=settings.aws_s3_kms_key_id,
        )
    raise RuntimeError("DOCUMENT_STORAGE_BACKEND must be either 'local' or 's3'")


def content_type_for_suffix(suffix: str) -> str:
    return {
        ".pdf": "application/pdf",
        ".txt": "text/plain; charset=utf-8",
        ".csv": "text/csv; charset=utf-8",
    }.get(suffix.lower(), "application/octet-stream")
