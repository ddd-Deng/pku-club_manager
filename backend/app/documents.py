"""知识库文档的校验、文本解析与切片。只在内存中处理，不按文件名访问磁盘。"""

import io
import json
import logging
import os
import subprocess
import sys
import threading
import unicodedata
import zipfile
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path, PurePosixPath

from docx import Document
from docx.table import Table

from app.common import fail
from app.pdf_worker import TOO_MANY_PAGES

EXTENSIONS = (".pdf", ".docx", ".md", ".txt")
MAX_BYTES = 10 * 1024 * 1024
MAX_CHARS = 1_000_000
# docx 是压缩包：限制解压总量，避免很小的文件展开后耗尽内存
MAX_DOCX_UNZIPPED = 50 * 1024 * 1024
MAX_NAME = 255
# 默认值与理由见 config.py
PDF_MAX_PAGES = 500
PDF_TIMEOUT_SECONDS = 30.0
PDF_WORKER = ["-m", "app.pdf_worker"]
# 同时解析的 pdf 数量上限，按服务进程计（部署使用单个 worker）
PDF_MAX_CONCURRENT = 2
# 解析子进程处理不可信文件，只传运行解释器所需的变量，不继承密钥和数据库配置。
# SYSTEMROOT 为 Windows 启动 Python 所需；LD_LIBRARY_PATH 供动态链接的解释器查找自身库
PDF_ENV_ALLOWED = ("PATH", "SYSTEMROOT", "LD_LIBRARY_PATH")
PDF_SLOTS = threading.BoundedSemaphore(PDF_MAX_CONCURRENT)
PACKAGE_ROOT = Path(__file__).resolve().parent.parent
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50

# 解析库的警告可能带有文件内容
for noisy in ("pypdf", "docx"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)


PARSE_FAILED = "文件解析失败，请确认文件完好且与扩展名一致（文本文件须为 UTF-8 或 GB18030 编码）"


def sanitize_filename(name: str | None) -> str:
    """只保留最后一段文件名，去掉控制字符；结果仅用于展示和入库。"""
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = "".join(c for c in base if not unicodedata.category(c).startswith("C")).strip()
    if cleaned.strip(". ") == "":
        fail(1003, "文件名不合法")
    if len(cleaned) > MAX_NAME:
        suffix = PurePosixPath(cleaned).suffix[:16]
        cleaned = cleaned[: MAX_NAME - len(suffix)] + suffix
    return cleaned


def extension_of(filename: str) -> str:
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in EXTENSIONS:
        fail(1003, "仅支持 pdf、docx、md、txt 文件")
    return suffix


def check_size(data: bytes) -> None:
    if not data:
        fail(1003, "文件不能为空")
    if len(data) > MAX_BYTES:
        fail(1003, "文件不能超过 10MB")


def check_docx_size(data: bytes) -> None:
    """按压缩包目录声明的大小判断，不解压。zipfile 读取时不会超过声明值，少报只会导致校验失败。"""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total = sum(item.file_size for item in archive.infolist())
    except Exception:
        return  # 不是合法压缩包，由解析步骤统一报错
    if total > MAX_DOCX_UNZIPPED:
        fail(1003, "docx 文件解压后超过 50 MB")


def pdf_parts(data: bytes, max_pages: int, timeout: float) -> list[str]:
    """在独立的 Python 解释器子进程中解析；超时后子进程被终止。名额已满时立即拒绝，不排队。

    用 subprocess（fork/exec，不设 preexec_fn）而非 multiprocessing，子进程里不会带着
    父进程其他线程持有的锁继续执行 Python 代码。
    """
    if not PDF_SLOTS.acquire(blocking=False):
        fail(1003, "服务繁忙，请稍后重试")
    try:
        return _run_pdf_worker(data, max_pages, timeout)
    finally:
        PDF_SLOTS.release()


def _run_pdf_worker(data: bytes, max_pages: int, timeout: float) -> list[str]:
    command = [sys.executable, *PDF_WORKER, str(max_pages), str(MAX_CHARS)]
    try:
        result = subprocess.run(
            command,
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # 解析库的错误信息可能带有文件内容
            timeout=timeout,
            cwd=PACKAGE_ROOT,
            env={name: os.environ[name] for name in PDF_ENV_ALLOWED if name in os.environ},
            check=False,
        )
    except subprocess.TimeoutExpired:
        fail(1003, "pdf 解析超时，请拆分或简化文件后重试")
    if result.returncode == TOO_MANY_PAGES:
        fail(1003, f"pdf 页数超过 {max_pages} 页")
    if result.returncode != 0:
        fail(1003, PARSE_FAILED)
    try:
        return json.loads(result.stdout)
    except ValueError:
        fail(1003, PARSE_FAILED)


def _docx_parts(data: bytes):
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                yield " | ".join(cell.text for cell in row.cells)
        else:
            yield block.text


def _plain_parts(data: bytes):
    # 优先 UTF-8；国内 Windows 常见的 GBK／GB2312 文件由其超集 GB18030 解码
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("gb18030")
    yield text


PARSERS = {".docx": _docx_parts, ".md": _plain_parts, ".txt": _plain_parts}


def collect(source) -> tuple[list[str], int]:
    """累计到超过字符上限即停止。"""
    parts: list[str] = []
    length = 0
    for part in source:
        length += len(part)
        if length > MAX_CHARS:
            break
        parts.append(part)
    return parts, length


def extract_text(
    extension: str,
    data: bytes,
    pdf_max_pages: int = PDF_MAX_PAGES,
    pdf_timeout: float = PDF_TIMEOUT_SECONDS,
) -> str:
    if extension == ".pdf":
        parts, length = collect(pdf_parts(data, pdf_max_pages, pdf_timeout))
    else:
        if extension == ".docx":
            check_docx_size(data)
        try:
            parts, length = collect(PARSERS[extension](data))
        except Exception:
            # 解析库的异常信息可能包含文件内容，不向外传递
            fail(1003, PARSE_FAILED)
    if length > MAX_CHARS:
        fail(1003, "文件中的文字超过 100 万字符")
    text = "\n".join(parts).replace("\r\n", "\n").replace("\r", "\n")
    if "\x00" in text:
        fail(1003, "文件解析失败，内容不是文本")
    text = text.strip()
    if not text:
        fail(1003, "未能从文件中提取到文字（扫描版 pdf 暂不支持）")
    return text


def split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """按固定窗口切片，相邻片段重叠 overlap 个字符。"""
    chunks = []
    for start in range(0, len(text), size - overlap):
        piece = text[start : start + size]
        if piece.strip():
            chunks.append(piece)
        if start + size >= len(text):
            break
    return chunks


def join_text_chunks(chunks: Sequence[str]) -> str:
    """按顺序拼接切片，只去掉与上一片结尾一致的固定重叠。"""
    parts = list(chunks[:1])
    for previous, current in pairwise(chunks):
        if len(previous) == CHUNK_SIZE and previous[-CHUNK_OVERLAP:] == current[:CHUNK_OVERLAP]:
            parts.append(current[CHUNK_OVERLAP:])
        else:
            # 入库时跳过了空白切片，缺失的空白用段落间隔表示。
            parts.extend(("\n\n", current))
    return "".join(parts)
