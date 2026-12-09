"""
Cloudinary raw-document upload and cleanup client following def-cloudinary-structure.md.
"""

import hashlib
import os
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from src.config import Config

_VERSION_SEGMENT_RE = re.compile(r"(/raw/upload)/v\d+/")
_PUBLIC_ID_AFTER_UPLOAD_RE = re.compile(r"/raw/upload/(?:v\d+/)?(.+)$")


@dataclass(frozen=True)
class CloudinaryCredentials:
    """Resolved Cloudinary API credentials."""

    cloud_name: str
    api_key: str
    api_secret: str


@dataclass(frozen=True)
class CloudinaryUploadResult:
    """Structured result returned after uploading a PDF to Cloudinary."""

    public_id: str
    secure_url: str
    bytes_uploaded: int | None = None


def parse_cloudinary_url(cloudinary_url: str) -> CloudinaryCredentials | None:
    """Parse `cloudinary://<api_key>:<api_secret>@<cloud_name>` into credentials."""
    raw = cloudinary_url.strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    if parsed.scheme != "cloudinary":
        return None
    if not parsed.username or not parsed.password or not parsed.hostname:
        return None
    return CloudinaryCredentials(
        cloud_name=unquote(parsed.hostname),
        api_key=unquote(parsed.username),
        api_secret=unquote(parsed.password),
    )


def build_cloudinary_public_id(
    pdf_path: str,
    document_type: str,
    language: str,
    root_folder: str = "portfolio",
) -> str:
    """
    Build the Cloudinary raw `public_id` matching def-cloudinary-structure.md:
    `portfolio/{resumes|cover-letters}/{language}/{filename.pdf}`.
    """
    folder_type = "resumes" if document_type == "resume" else "cover-letters"
    filename = os.path.basename(pdf_path)
    normalized_lang = language.strip().lower().replace("_", "-")
    root = root_folder.strip("/")
    return f"{root}/{folder_type}/{normalized_lang}/{filename}"


def strip_cloudinary_version(url: str) -> str:
    """Remove `/v<digits>/` version segments from Cloudinary raw asset URLs."""
    return _VERSION_SEGMENT_RE.sub(r"\1/", url, count=1)


def extract_public_id_from_url(url: str) -> str | None:
    """Extract the raw Cloudinary `public_id` (including `.pdf`) from a delivery URL."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or "cloudinary.com" not in parsed.netloc:
        return None
    match = _PUBLIC_ID_AFTER_UPLOAD_RE.search(parsed.path)
    if not match:
        return None
    return unquote(match.group(1)).lstrip("/")


def sign_cloudinary_params(params: dict[str, str], api_secret: str) -> str:
    """Compute Cloudinary's SHA-1 API signature over sorted request parameters."""
    filtered = {
        key: str(val)
        for key, val in params.items()
        if val is not None and str(val) != ""
    }
    serialized = "&".join(f"{key}={filtered[key]}" for key in sorted(filtered))
    digest_input = f"{serialized}{api_secret}".encode()
    return hashlib.sha1(digest_input).hexdigest()


class CloudinaryClient:
    """
    Minimal, strongly-typed Cloudinary HTTP client for `resource_type="raw"` PDFs.
    """

    def __init__(
        self,
        credentials: CloudinaryCredentials | None = None,
        root_folder: str = Config.CLOUDINARY_ROOT_FOLDER,
        timeout: float = Config.CLOUDINARY_TIMEOUT,
        http_client: httpx.Client | None = None,
    ):
        self.credentials = (
            credentials if credentials is not None else self._resolve_credentials()
        )
        self.root_folder = root_folder
        self.timeout = timeout
        self._http_client = http_client

    @staticmethod
    def _resolve_credentials() -> CloudinaryCredentials | None:
        if Config.CLOUDINARY_URL:
            parsed = parse_cloudinary_url(Config.CLOUDINARY_URL)
            if parsed is not None:
                return parsed
        if all(
            (
                Config.CLOUDINARY_CLOUD_NAME,
                Config.CLOUDINARY_API_KEY,
                Config.CLOUDINARY_API_SECRET,
            )
        ):
            return CloudinaryCredentials(
                cloud_name=Config.CLOUDINARY_CLOUD_NAME,
                api_key=Config.CLOUDINARY_API_KEY,
                api_secret=Config.CLOUDINARY_API_SECRET,
            )
        return None

    def is_configured(self) -> bool:
        """Return True when valid Cloudinary credentials are available."""
        return self.credentials is not None

    def _require_credentials(self) -> CloudinaryCredentials:
        if self.credentials is None:
            raise RuntimeError(
                "Cloudinary is not configured. Set CLOUDINARY_URL or "
                "CLOUDINARY_CLOUD_NAME/CLOUDINARY_API_KEY/CLOUDINARY_API_SECRET."
            )
        return self.credentials

    def _post(
        self,
        url: str,
        *,
        data: dict[str, str],
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._http_client is not None:
            response = self._http_client.post(url, data=data, files=files)
        else:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, data=data, files=files)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise TypeError("Unexpected non-object response from Cloudinary API.")
        return payload

    def upload_document(
        self,
        pdf_path: str,
        *,
        document_type: str,
        language: str,
        overwrite: bool = True,
    ) -> CloudinaryUploadResult:
        """
        Upload a compiled PDF to Cloudinary with `resource_type="raw"` and return
        a versionless delivery URL matching def-cloudinary-structure.md.
        """
        creds = self._require_credentials()
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found for upload: {pdf_path}")

        public_id = build_cloudinary_public_id(
            pdf_path=pdf_path,
            document_type=document_type,
            language=language,
            root_folder=self.root_folder,
        )
        timestamp = str(int(time.time()))
        signed_params = {
            "overwrite": "true" if overwrite else "false",
            "public_id": public_id,
            "timestamp": timestamp,
        }
        signature = sign_cloudinary_params(signed_params, creds.api_secret)

        endpoint = (
            f"https://api.cloudinary.com/v1_1/{creds.cloud_name}/raw/upload"
        )
        form_data = {
            **signed_params,
            "api_key": creds.api_key,
            "signature": signature,
        }

        with open(pdf_path, "rb") as pdf_handle:
            payload = self._post(
                endpoint,
                data=form_data,
                files={
                    "file": (
                        os.path.basename(pdf_path),
                        pdf_handle,
                        "application/pdf",
                    )
                },
            )

        raw_url = str(payload.get("secure_url") or payload.get("url") or "")
        if not raw_url:
            raise RuntimeError("Cloudinary upload response omitted secure_url.")

        clean_url = strip_cloudinary_version(raw_url)
        raw_bytes = payload.get("bytes")
        return CloudinaryUploadResult(
            public_id=str(payload.get("public_id") or public_id),
            secure_url=clean_url,
            bytes_uploaded=int(raw_bytes) if isinstance(raw_bytes, int) else None,
        )

    def delete_document_by_url(self, asset_url: str) -> bool:
        """
        Delete a superseded raw PDF asset from Cloudinary given its delivery URL.
        Returns True if deleted, or False if the URL is not a Cloudinary raw asset.
        """
        public_id = extract_public_id_from_url(asset_url)
        if not public_id:
            return False

        creds = self._require_credentials()
        timestamp = str(int(time.time()))
        signed_params = {
            "public_id": public_id,
            "timestamp": timestamp,
        }
        signature = sign_cloudinary_params(signed_params, creds.api_secret)

        endpoint = (
            f"https://api.cloudinary.com/v1_1/{creds.cloud_name}/raw/destroy"
        )
        form_data = {
            **signed_params,
            "api_key": creds.api_key,
            "signature": signature,
        }
        payload = self._post(endpoint, data=form_data)
        return payload.get("result") == "ok"
