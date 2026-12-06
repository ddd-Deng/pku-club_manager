"""标题匹配规则（纯函数，不需要数据库）。标题与问题均为虚构。"""

import pytest

from app.retrieval import GENERIC_WORDS, LEVEL_WORDS, title_match, title_terms


@pytest.mark.parametrize(
    ("title", "terms"),
    [
        ("02_公开_例会通知.txt", ["例会"]),  # “通知”是泛词
        ("04_骨干_招新说明.md", ["招新"]),
        ("器材借用办法_管理者.docx", ["器材借用办法"]),
        ("5 会员 摄影采风须知.pdf", ["摄影采风须知"]),
        ("招新说明汇总表.xlsx", ["招新", "汇总表"]),  # 泛词把标题拆成两个核心词
        ("社团章程.pdf", ["章程"]),
        ("社团资料.txt", []),  # 全是泛词，没有核心词
        ("社团简介.docx", []),
        ("1.招新说明v2.txt", ["招新", "v2"]),  # 版本号后缀不影响；“说明”当分隔符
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
        ("04_骨干_招新说明.md", "招新说明里写了什么"),  # 规则 A：核心词完整出现
        ("02_公开_例会通知.txt", "例会通知是什么"),
        ("摄影采风须知.txt", "摄影采风日在哪里集合"),  # 规则 B：公共子串 ≥3 个字符
        ("1.招新说明v2.txt", "招新说明里写了什么"),
        ("2026年度预算.pdf", "年度预算是多少"),
        ("招新说明汇总表.xlsx", "招新什么时候截止"),  # 任一核心词完整出现即可
        ("02_公开_例会通知.txt", "例会什么时候举行"),  # “通知”是分隔符，核心词“例会”完整出现
        ("招新说明汇总表.xlsx", "汇总表在哪里"),
        ("社团章程.pdf", "章程里怎么规定"),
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
        ("社团简介.docx", "社团简介是什么"),  # “简介”也是泛词
        ("社团章程.pdf", "社团有哪些"),  # 只因“社团”二字不命中
        ("社团章程.pdf", "社团怎么样"),
        ("04_骨干_招新说明.md", "说明"),  # 公共部分只有泛词
        ("招新说明汇总表.xlsx", "说明汇总"),  # “说明”是分隔符，“汇总”只有 2 个字符
        ("04_骨干_招新说明.md", "社团有哪些资料和说明"),
        ("02_公开_例会通知.txt", "公开课什么时候"),  # 可见级别词不参与匹配
        ("03_骨干_招新.txt", "骨干什么时候开会"),
        ("2026年度预算.pdf", "2026年的例会"),  # 纯数字不算
    ],
)
def test_generic_words_and_short_overlaps_do_not_hit(title, question):
    assert title_match(title, question) is None


def test_generic_words_never_hit_by_themselves():
    for word in GENERIC_WORDS:
        for title in (f"{word}.txt", f"社团{word}.docx", f"{word}{word}.md"):
            assert title_match(title, f"请问{word}和{word}有哪些") is None, (title, word)


def test_whole_title_ranks_before_partial_overlap():
    whole = title_match("招新说明.md", "招新说明里写了什么")
    partial = title_match("摄影采风须知.txt", "摄影采风日在哪里集合")
    assert whole and partial and whole > partial


def test_word_lists_are_the_documented_ones():
    assert {"社团", "资料", "说明", "通知", "简介"} <= set(GENERIC_WORDS)
    assert {"公开", "会员", "骨干", "管理者"} <= set(LEVEL_WORDS)
