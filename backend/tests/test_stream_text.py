"""CitationHold：任何切分方式下，引用行都不会出现在增量里。纯函数，不需要数据库。"""

import itertools

import pytest

from app.prompts import CITATION_LINE
from app.stream_text import CitationHold


def run(pieces):
    hold = CitationHold()
    return [hold.feed(piece) for piece in pieces], hold


def cuts(text, parts):
    """把 text 在所有可能的位置切成 parts 段。"""
    for points in itertools.combinations(range(1, len(text)), parts - 1):
        bounds = (0, *points, len(text))
        yield [text[a:b] for a, b in zip(bounds, bounds[1:], strict=False)]


def has_citation_line(text):
    return any(CITATION_LINE.fullmatch(line.strip()) for line in text.split("\n") if line.strip())


ANSWERS = [
    "社团例会每周三举行。\n引用:[1]",
    "第一行\n第二行\n引用：[1][2]",
    "答案。\n\n引用:[1]\n",
    "答案。\n  引用 : 【1】",
    "答案。\n引用:无",
    "答案。\n引用:[1]\n后面还有一句话",  # 引用行之后的内容也不再发出
]


@pytest.mark.parametrize("text", ANSWERS)
@pytest.mark.parametrize("parts", [1, 2, 3])
def test_citation_line_never_appears_in_any_delta(text, parts):
    for pieces in cuts(text, parts):
        deltas, _ = run(pieces)
        assert not has_citation_line("".join(deltas))
        assert "引用" not in "".join(deltas).replace("引用资料", "")


@pytest.mark.parametrize("text", ANSWERS)
def test_character_by_character(text):
    deltas, _ = run(list(text))
    joined = "".join(deltas)
    assert "引用" not in joined and text.startswith(joined)


def test_deltas_join_to_a_prefix_of_the_full_text_without_trailing_whitespace():
    text = "社团例会每周三举行。\n引用:[1]"
    for pieces in cuts(text, 3):
        joined = "".join(run(pieces)[0])
        assert joined == "社团例会每周三举行。"


def test_plain_answer_is_delivered_apart_from_trailing_whitespace():
    text = "第一行\n第二行 \n"
    deltas, _ = run(list(text))
    assert "".join(deltas) == "第一行\n第二行"


def test_a_line_starting_with_the_word_is_held_then_released_when_it_is_body():
    deltas, hold = run(["说明。\n引", "用了去年的数据，", "仍然有效。\n结论"])
    assert "".join(deltas) == "说明。\n引用了去年的数据，仍然有效。\n结论"
    assert not hold.blocked


def test_text_after_the_citation_line_is_blocked_for_good():
    deltas, hold = run(["答案。\n引用:[1]\n", "补充说明很长", "还有"])
    assert "".join(deltas) == "答案。" and hold.blocked


def test_citation_wording_inside_a_sentence_is_ordinary_text():
    text = "详见引用:[1]这一节。"
    assert "".join(run([text])[0]) == text


def test_no_hit_sentence_streams_like_any_text():
    sentence = "抱歉，在你有权查看的资料里没有找到相关内容。"
    assert "".join(run(list(sentence))[0]) == sentence
