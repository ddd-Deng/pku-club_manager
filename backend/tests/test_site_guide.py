"""网站使用说明：触发规则，以及说明中的数字和规则必须与代码保持一致。"""

import pytest

from app import documents, site_guide
from app.config import Settings
from app.routes import clubs, venues
from app.schemas import AiChatPayload, ApplyPayload, RegisterPayload
from app.site_guide import GUIDE_CHARS, GUIDE_LIMIT, SECTIONS, match

BODY = {section.id: section.body for section in SECTIONS}


def limit(model, field, attribute):
    for item in model.model_fields[field].metadata:
        if hasattr(item, attribute):
            return getattr(item, attribute)
    raise AssertionError(f"{model.__name__}.{field} 没有 {attribute}")


def test_sections_are_well_formed():
    assert len({section.id for section in SECTIONS}) == len(SECTIONS)
    assert len({section.title for section in SECTIONS}) == len(SECTIONS)
    for section in SECTIONS:
        assert section.keywords and all(len(word) >= 2 for word in section.keywords)
        assert 0 < len(section.body) <= GUIDE_CHARS, section.id
        assert "\n[" not in section.body  # 正文不得伪造来源头部


@pytest.mark.parametrize(
    "question", ["怎么", "如何", "使用", "怎么使用", "如何使用这个网站", "怎么办", "你好"]
)
def test_generic_words_alone_trigger_nothing(question):
    assert match(question) == []


def test_every_keyword_reaches_its_own_section():
    for section in SECTIONS:
        for keyword in section.keywords:
            assert section.id in [hit.id for hit in match(f"请问{keyword}")], keyword


def test_at_most_two_sections_ordered_by_number_of_matching_keywords():
    hits = match("怎么报名活动，名额满了吗，还要登录吗，个人中心在哪")
    assert len(hits) == GUIDE_LIMIT == 2
    assert hits[0].id == "guide-activity"  # 报名、名额 两个关键词，多于其他节
    assert match("个人中心") and match("个人中心")[0].id == "guide-profile"
    assert match("ai") == []  # 区分大小写：小写的 ai 不触发，避免 email 之类误触发
    assert [hit.id for hit in match("AI")] == ["guide-ai"]


def test_guide_does_not_describe_features_that_do_not_exist():
    text = "".join(BODY.values())
    for missing in ("忘记密码", "找回密码", "邮件找回", "站内搜索", "标记已读", "全部已读"):
        assert missing not in text


def test_numbers_and_rules_match_the_code():
    # 注册与登录
    assert limit(RegisterPayload, "password", "min_length") == 6
    assert "至少 6 位" in BODY["guide-account"] and "至少 6 位" in BODY["guide-profile"]
    # 申请理由
    assert limit(ApplyPayload, "message", "max_length") == 200
    assert "不超过 200 字" in BODY["guide-apply"]
    # 分类
    assert all(name in BODY["guide-browse"] for name in clubs.CATEGORIES)
    assert len(clubs.CATEGORIES) == 4
    # 预约窗口
    assert venues.RESERVATION_WINDOW_DAYS == 14 and "14 天" in BODY["guide-president"]
    # 知识库上传
    assert documents.MAX_BYTES == 10 * 1024 * 1024 and "10 MB" in BODY["guide-ai"]
    assert all(ext.lstrip(".") in BODY["guide-ai"] for ext in documents.EXTENSIONS)
    assert limit(AiChatPayload, "question", "max_length") == 500
    assert "500 字" in BODY["guide-ai"]
    assert Settings.model_fields["llm_user_daily_limit"].default == 20
    assert "每天可调用模型 20 次，北京时间零点重置" in BODY["guide-ai"]


def test_visibility_labels_match_the_frontend_text():
    for label in ("所有登录用户", "本社团成员及以上", "本社团骨干及以上", "仅管理者"):
        assert label in BODY["guide-ai"]  # 与 frontend/src/utils/constants.ts 一致


def test_section_ids_are_exposed_for_history_checks():
    assert site_guide.SECTION_IDS == {section.id for section in SECTIONS}
