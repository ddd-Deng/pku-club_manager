"""图片上传接口：登录校验、格式与大小校验、上传后可读回、文件名不可越权访问。"""

import io

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def auth(token):
    return {"Authorization": f"Bearer {token}"}


# 合法 PNG 文件头 + 少量内容；接口按 magic bytes 校验真实格式
PNG = bytes.fromhex("89504e470d0a1a0a") + b"\x00" * 64


@pytest.fixture
def upload_client(sessions, tmp_path):
    settings = Settings(_env_file=None, token_secret="test-secret-" * 4, upload_dir=str(tmp_path))
    with TestClient(create_app(settings, sessions=sessions, run_jobs=False)) as test_client:
        yield test_client


@pytest.fixture
def token(upload_client):
    return upload_client.post(
        "/api/auth/login", json={"account": "2024001", "password": "123456"}
    ).json()["data"]["token"]


def post_image(client, content=PNG, content_type="image/png", name="photo.png", token=None):
    return client.post(
        "/api/uploads/image",
        files={"file": (name, io.BytesIO(content), content_type)},
        headers=auth(token) if token else {},
    )


def test_upload_requires_login(upload_client):
    assert post_image(upload_client).json()["code"] == 401


def test_upload_and_read_back(upload_client, token):
    response = post_image(upload_client, token=token)
    assert response.json()["code"] == 0
    url = response.json()["data"]["url"]
    assert url.startswith("/api/uploads/")
    read = upload_client.get(url)
    assert read.status_code == 200
    assert read.content == PNG
    assert read.headers["content-type"] == "image/png"


def test_reject_non_image_content(upload_client, token):
    response = post_image(upload_client, content=b"plain text, not an image", token=token)
    assert response.json()["code"] == 1003


def test_reject_non_image_type(upload_client, token):
    response = post_image(upload_client, content_type="text/html", name="page.html", token=token)
    assert response.json()["code"] == 1003


def test_reject_oversize(upload_client, token):
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (2 * 1024 * 1024)
    assert post_image(upload_client, content=big, token=token).json()["code"] == 1003


def test_read_rejects_bad_filename(upload_client):
    response = upload_client.get("/api/uploads/not-a-file.png")
    assert response.json()["code"] == 1404
