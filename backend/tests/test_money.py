"""Amounts as the bank writes them: figures, and the Chinese capitals a bank slip prints beside them."""

import pytest

from app.money import capitals, to_fen, yuan


@pytest.mark.parametrize("fen, words", [
    (20_000, "贰佰元整"), (100_530, "壹仟零伍元叁角整"), (10_005, "壹佰元零伍分"), (1, "壹分"), (30, "叁角整"),
    (0, "零元整"), (1_000_000, "壹万元整"), (1_020_000, "壹万零贰佰元整"), (1_234_567, "壹万贰仟叁佰肆拾伍元陆角柒分"),
    (10_000_000_000, "壹亿元整"), (10_001_000_000, "壹亿零壹万元整"), (1_000_000_000, "壹仟万元整"), (100_100, "壹仟零壹元整"),
    (105_000, "壹仟零伍拾元整"), (-5_000, "负伍拾元整"),
])
def test_chinese_capitals(fen, words):
    assert capitals(fen) == words


def test_figures_and_parsing():
    assert yuan(123_450) == "¥1,234.50" and yuan(-5) == "-¥0.05"
    assert to_fen("200.555") == 20_056 and to_fen(0.1) == 10
    for bad in ("abc", "inf", "1e12"):
        with pytest.raises(ValueError):
            to_fen(bad)


def test_the_confirm_card_writes_the_amount_in_capitals(bank):
    card = bank.chat("给妈妈转200")["plan"]["steps"][0]["details"]
    assert {"label": "大写", "value": "贰佰元整"} in card
    english = bank.chat("send 200 to mom", lang="en")["plan"]["steps"][0]["details"]
    assert all(row["label"] != "In words" for row in english)
