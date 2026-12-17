from io import BytesIO

from fastapi.testclient import TestClient
from httpx import Response
from PIL import Image

from tests.ticket_helpers import csrf_headers


def image_bytes(fmt: str = "PNG", size: tuple[int, int] = (2, 2)) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", size, (200, 40, 40)).save(buffer, format=fmt)
    return buffer.getvalue()


def upload_attachment(
    client: TestClient,
    ticket_id: object,
    content: bytes,
    *,
    filename: str = "capture.png",
    content_type: str = "image/png",
    headers: dict[str, str] | None = None,
) -> Response:
    request_headers = csrf_headers(client) if headers is None else headers
    return client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": (filename, content, content_type)},
        headers=request_headers,
    )
