"""文档校验、解析与切片。"""

import subprocess

import pytest

from app import documents
from app.common import BusinessError
from app.config import Settings
from app.documents import (
    MAX_BYTES,
    MAX_CHARS,
    MAX_DOCX_UNZIPPED,
    check_size,
    extension_of,
    extract_text,
    sanitize_filename,
    split_text,
)
from tests.kb_files import (
    blank_pages_pdf_bytes,
    blank_pdf_bytes,
    docx_bytes,
    padded_docx_bytes,
    text_pdf_bytes,
    understated_docx_bytes,
)


def rejected(call, *args) -> str:
    with pytest.raises(BusinessError) as error:
        call(*args)
    assert (error.value.code, error.value.status) == (1003, 200)
    return error.value.message


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/章程.txt", "章程.txt"),
        ("C:\\Users\\demo\\章程.md", "章程.md"),
        ("章\x00程\n.txt", "章程.txt"),
    ],
)
def test_filename_is_sanitized(raw, clean):
    assert sanitize_filename(raw) == clean


@pytest.mark.parametrize("raw", ["", None, "..", "dir/", "\x00"])
def test_unusable_filename_is_rejected(raw):
    rejected(sanitize_filename, raw)


def test_long_filename_keeps_extension():
    name = sanitize_filename("长" * 400 + ".docx")
    assert len(name) == 255 and name.endswith(".docx")


def test_extension_whitelist():
    assert extension_of("A.PDF") == ".pdf"
    for name in ("a.exe", "a.doc", "a", "a.txt.sh"):
        rejected(extension_of, name)


def test_size_limits():
    check_size(b"x" * MAX_BYTES)
    assert "空" in rejected(check_size, b"")
    assert "10MB" in rejected(check_size, b"x" * (MAX_BYTES + 1))


def test_text_markdown_pdf_and_docx_are_parsed():
    assert extract_text(".txt", "\ufeff例会\r\n周三".encode()) == "例会\n周三"
    assert extract_text(".md", "# 章程".encode()) == "# 章程"
    assert "meeting on Wednesday" in extract_text(".pdf", text_pdf_bytes("meeting on Wednesday"))
    parsed = extract_text(".docx", docx_bytes("第一条 例会", table=("器材", "相机")))
    assert parsed == "第一条 例会\n器材 | 相机"


@pytest.mark.parametrize(
    ("extension", "data"),
    [
        (".pdf", b"not a pdf"),
        (".docx", b"not a zip"),
        (".txt", b"\xff\xfe\xff"),  # UTF-8 与 GB18030 都无法解码
        (".md", "中文".encode("utf-16")),
        (".txt", b"abc\x00def"),
    ],
)
def test_unparseable_files_are_rejected(extension, data):
    assert "解析失败" in rejected(extract_text, extension, data)


@pytest.mark.parametrize(
    ("extension", "data"),
    [(".pdf", blank_pdf_bytes()), (".txt", b"  \n\n "), (".docx", docx_bytes(""))],
)
def test_files_without_text_are_rejected(extension, data):
    assert "提取到文字" in rejected(extract_text, extension, data)


def test_character_limit():
    assert len(extract_text(".txt", b"a" * MAX_CHARS)) == MAX_CHARS
    assert "100 万" in rejected(extract_text, ".txt", b"a" * (MAX_CHARS + 1))


def test_chunks_are_about_500_characters_with_50_overlap():
    text = "".join(chr(0x4E00 + index % 2000) for index in range(1200))
    chunks = split_text(text)
    assert [len(chunk) for chunk in chunks] == [500, 500, 300]
    assert chunks[0][-50:] == chunks[1][:50]
    assert chunks[0] + chunks[1][50:] + chunks[2][50:] == text
    assert split_text("短文本") == ["短文本"]
    assert len(split_text("a" * 500)) == 1


def test_docx_unzipped_size_limit():
    assert MAX_DOCX_UNZIPPED == 50 * 1024 * 1024
    at_limit = padded_docx_bytes(MAX_DOCX_UNZIPPED)
    assert extract_text(".docx", at_limit) == "演示正文"
    bomb = padded_docx_bytes(MAX_DOCX_UNZIPPED + 1)
    assert len(bomb) < 200_000  # 压缩后远小于上传上限
    assert "解压后超过 50 MB" in rejected(extract_text, ".docx", bomb)


def test_docx_with_understated_size_is_not_expanded_beyond_the_claim():
    assert "解析失败" in rejected(extract_text, ".docx", understated_docx_bytes())


def test_pdf_limits_have_documented_defaults():
    settings = Settings(_env_file=None)
    assert (settings.kb_pdf_max_pages, settings.kb_pdf_timeout_seconds) == (500, 30)


def test_pdf_page_limit():
    data = blank_pages_pdf_bytes(3)
    assert "超过 2 页" in rejected(lambda: extract_text(".pdf", data, pdf_max_pages=2))
    # 恰好在上限内：通过页数检查，只因没有文字被拒绝
    assert "提取到文字" in rejected(lambda: extract_text(".pdf", data, pdf_max_pages=3))


def test_pdf_parse_timeout_kills_the_parser(monkeypatch):
    # 让子进程卡住，模拟某一页解析不返回
    monkeypatch.setattr(
        documents, "PDF_WORKER", ["-c", "import sys, time; sys.stdin.buffer.read(); time.sleep(60)"]
    )
    started: list[subprocess.Popen] = []
    original = subprocess.Popen

    class Recording(original):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            started.append(self)

    monkeypatch.setattr(subprocess, "Popen", Recording)
    message = rejected(lambda: extract_text(".pdf", blank_pdf_bytes(), pdf_timeout=0.5))
    assert "解析超时" in message
    assert len(started) == 1 and started[0].poll() is not None  # 子进程已结束


def test_pdf_worker_crash_is_a_parse_failure(monkeypatch):
    monkeypatch.setattr(documents, "PDF_WORKER", ["-c", "raise SystemExit(9)"])
    assert "解析失败" in rejected(extract_text, ".pdf", blank_pdf_bytes())


@pytest.mark.parametrize("extension", [".txt", ".md"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "gb18030", "gbk"])
def test_text_files_fall_back_to_gb18030(extension, encoding):
    assert extract_text(extension, "社团例会：每周三".encode(encoding)) == "社团例会：每周三"


def test_utf8_is_preferred_over_gb18030():
    # 这段 UTF-8 字节按 GB18030 也能解码，但会得到乱码
    data = "中文".encode()
    assert data.decode("gb18030") != "中文"
    assert extract_text(".txt", data) == "中文"
