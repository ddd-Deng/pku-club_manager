"""标题匹配规则（纯函数，不需要数据库）。标题与问题均为虚构。"""

import pytest

from app.retrieval import GENERIC_WORDS, LEVEL_WORDS, title_match, title_terms


@pytest.mark.parametrize(
    ("title", "terms"),
    [
        ("02_公开_例会通知.txt", ["例会通知"]),
        ("04_骨干_招新说明.md", ["招新说明"]),
        ("器材借用办法_管理者.docx", ["器材借用办法"]),
        ("5 会员 摄影采风须知.pdf", ["摄影采风须知"]),
        ("1.招新说明v2.txt", ["招新说明", "v2"]),  # 版本号后缀不影响前面的词段
        ("2026年度预算.pdf", ["2026", "年度预算"]),  # 开头的数字没有分隔符，不是编号前缀
        ("公开课.txt", []),  # 去掉“公开”后只剩一个字
        ("Q3_预算表.xlsx", ["Q3", "预算表"]),
    ],
)
def test_title_terms_strip_extension_number_prefix_and_level_words(title, terms):
    assert title_terms(title) == terms


@pytest.mark.parametrize(
    ("title", "question"),
    [
        ("04_骨干_招新说明.md", "招新说明里写了什么"),  # 规则 A：核心标题完整出现
        ("02_公开_例会通知.txt", "例会通知是什么"),
        ("摄影采风须知.txt", "摄影采风日在哪里集合"),  # 规则 B：公共子串 ≥3 个字符
        ("1.招新说明v2.txt", "招新说明里写了什么"),
        ("2026年度预算.pdf", "年度预算是多少"),
    ],
)
def test_title_hits(title, question):
    assert title_match(title, question)


@pytest.mark.parametrize(
    ("title", "question"),
    [
        ("社团资料.txt", "社团资料有哪些"),  # 完整出现，但整个标题都是泛词
        ("通知.txt", "有什么通知"),
        ("社团说明.md", "社团说明在哪"),
        ("04_骨干_招新说明.md", "说明"),  # 公共部分只有泛词
        ("04_骨干_招新说明.md", "社团有哪些资料和说明"),
        ("02_公开_例会通知.txt", "例会什么时候举行"),  # 公共子串只有 2 个字符
        ("02_公开_例会通知.txt", "公开课什么时候"),  # 可见级别词不参与匹配
        ("03_骨干_招新.txt", "骨干什么时候开会"),
        ("2026年度预算.pdf", "2026年的例会"),  # 纯数字不算
    ],
)
def test_generic_words_and_short_overlaps_do_not_hit(title, question):
    assert title_match(title, question) is None


def test_whole_title_ranks_before_partial_overlap():
    whole = title_match("招新说明.md", "招新说明里写了什么")
    partial = title_match("摄影采风须知.txt", "摄影采风日在哪里集合")
    assert whole and partial and whole > partial


def test_word_lists_are_the_documented_ones():
    assert {"社团", "资料", "说明", "通知"} <= set(GENERIC_WORDS)
    assert {"公开", "会员", "骨干", "管理者"} <= set(LEVEL_WORDS)
