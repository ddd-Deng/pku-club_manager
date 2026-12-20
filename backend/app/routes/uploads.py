"""图片上传与访问：社团头像、主页背景图等。文件名由服务端生成，按内容校验真实格式。"""

import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import FileResponse

from app.common import fail, ok
from app.security import CurrentUser

router = APIRouter(prefix="/api/uploads", tags=["图片上传"])

CONTENT_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MEDIA_TYPES = {suffix: content_type for content_type, suffix in CONTENT_TYPES.items()}
MAX_BYTES = 2 * 1024 * 1024
FILENAME = re.compile(r"^[0-9a-f]{32}\.(jpg|png|webp|gif)$")


def looks_like_image(data: bytes, content_type: str) -> bool:
    """按文件头 magic bytes 校验内容与声明的图片格式一致。"""
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/gif":
        return data.startswith(b"GIF8")
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


@router.post("/image")
async def upload_image(
    request: Request,
    user: CurrentUser,
    file: Annotated[UploadFile | None, File()] = None,
):
    if file is None:
        fail(1003, "请选择图片")
    content_type = (file.content_type or "").lower()
    if content_type not in CONTENT_TYPES:
        fail(1003, "仅支持 jpg、png、webp、gif 图片")
    data = await file.read()
    if not data:
        fail(1003, "文件不能为空")
    if len(data) > MAX_BYTES:
        fail(1003, "图片不能超过 2MB")
    if not looks_like_image(data, content_type):
        fail(1003, "文件内容与图片格式不符")
    directory = request.app.state.settings.resolved_upload_dir()
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{uuid4().hex}{CONTENT_TYPES[content_type]}"
    (directory / name).write_bytes(data)
    return ok({"url": f"/api/uploads/{name}"})


@router.get("/{filename}")
def read_upload(filename: str, request: Request):
    # 文件名固定为服务端生成的「32 位十六进制 + 扩展名」，校验后不可能越出上传目录
    if not FILENAME.fullmatch(filename):
        fail(1404, "文件不存在")
    path = request.app.state.settings.resolved_upload_dir() / filename
    if not path.is_file():
        fail(1404, "文件不存在")
    return FileResponse(path, media_type=MEDIA_TYPES[path.suffix])
