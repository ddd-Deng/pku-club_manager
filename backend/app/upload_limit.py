"""上传接口的请求体大小限制。

FastAPI 在执行鉴权之前就会接收并解析完整个 multipart 请求体，因此必须在更外层、
只凭请求头做判断：超限请求不读取请求体，直接回应并关闭连接。
"""

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.documents import MAX_BYTES

# multipart 边界、字段头和其他表单字段的余量；文件本身的大小上限仍在接口内校验
MULTIPART_OVERHEAD = 64 * 1024
# 远大于任何合法值；超过即按超限处理，也避免把超长数字串交给 int()
MAX_LENGTH_DIGITS = 12
# 图片上传（社团头像 / 背景图）的独立上限，与 routes/uploads.py 保持一致
IMAGE_MAX_BYTES = 2 * 1024 * 1024

# 路径 -> (请求体上限, 超限提示)
LIMITS = {
    "/api/kb/documents": (MAX_BYTES + MULTIPART_OVERHEAD, "文件不能超过 10MB"),
    "/api/uploads/image": (IMAGE_MAX_BYTES + MULTIPART_OVERHEAD, "图片不能超过 2MB"),
}


def rejection(headers: Headers, max_bytes: int, message: str) -> str | None:
    lengths = headers.getlist("content-length")
    length = lengths[0] if len(lengths) == 1 else ""  # 缺失或重复都不可信
    # 分块传输时 Content-Length 缺失或不起作用，无法事先判断大小
    if "transfer-encoding" in headers or not (length.isascii() and length.isdigit()):
        return "上传请求必须带有 Content-Length"
    if len(length) > MAX_LENGTH_DIGITS or int(length) > max_bytes:
        return message
    return None


class UploadSizeLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST":
            limit = LIMITS.get(scope["path"].rstrip("/"))
            if limit:
                message = rejection(Headers(scope=scope), *limit)
                if message:
                    response = JSONResponse(
                        {"code": 1003, "message": message, "data": None},
                        headers={"Connection": "close"},
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)
