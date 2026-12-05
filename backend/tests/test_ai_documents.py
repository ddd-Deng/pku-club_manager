"""文档校验、解析与切片。"""

import pytest

from app.common import BusinessError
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
        (".txt", "中文".encode("gb18030")),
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
