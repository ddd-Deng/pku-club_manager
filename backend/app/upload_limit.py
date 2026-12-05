"""知识库上传的请求体大小限制。

FastAPI 在执行鉴权之前就会接收并解析完整个 multipart 请求体，因此必须在更外层、
只凭请求头做判断：超限请求不读取请求体，直接回应并关闭连接。
"""

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.documents import MAX_BYTES

UPLOAD_PATH = "/api/kb/documents"
# multipart 边界、字段头和其他表单字段的余量；文件本身的 10MB 上限仍在接口内校验
MULTIPART_OVERHEAD = 64 * 1024
MAX_REQUEST_BYTES = MAX_BYTES + MULTIPART_OVERHEAD


def rejection(headers: Headers) -> str | None:
    length = headers.get("content-length", "")
    # 分块传输时 Content-Length 缺失或不起作用，无法事先判断大小
    if "transfer-encoding" in headers or not (length.isascii() and length.isdigit()):
        return "上传请求必须带有 Content-Length"
    if int(length) > MAX_REQUEST_BYTES:
        return "文件不能超过 10MB"
    return None


class UploadSizeLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].rstrip("/") == UPLOAD_PATH
        ):
            message = rejection(Headers(scope=scope))
            if message:
                response = JSONResponse(
                    {"code": 1003, "message": message, "data": None},
                    headers={"Connection": "close"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
