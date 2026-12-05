"""在独立进程中提取 pdf 文字，使解析超时时可以直接终止进程。

用法：python -m app.pdf_worker <页数上限> <字符上限>，pdf 内容从标准输入读取，
结果以 JSON 字符串数组写到标准输出。错误只通过退出码表达，不输出文件内容。
"""

import io
import json
import logging
import sys

from pypdf import PdfReader

TOO_MANY_PAGES = 3


def main(max_pages: int, max_chars: int) -> int:
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)
    pages = PdfReader(io.BytesIO(sys.stdin.buffer.read())).pages
    if len(pages) > max_pages:
        return TOO_MANY_PAGES
    parts, length = [], 0
    for page in pages:
        # 个别 pdf 会产生无法编码的代理字符
        text = (page.extract_text() or "").encode("utf-8", "replace").decode("utf-8")
        parts.append(text)
        length += len(text)
        if length > max_chars:
            break
    json.dump(parts, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
