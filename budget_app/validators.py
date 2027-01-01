"""문자열 입력을 검사해 올바른 값으로 바꾸는 함수들.

대화형 입력, 명령 옵션, CSV가 모두 이 함수들을 거치므로 규칙과 오류 문구가 한 곳에 모인다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from typing import Literal, cast

from .errors import ValidationError

TxType = Literal["income", "expense"]

TX_TYPES: tuple[str, ...] = ("income", "expense")
MAX_AMOUNT = 999_999_999_999
MAX_CATEGORY_LENGTH = 20

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_MONTH_RE = re.compile(r"\d{4}-\d{2}", re.ASCII)
_AMOUNT_RE = re.compile(r"\d+|\d{1,3}(,\d{3})+", re.ASCII)


def clean_text(value: str) -> str:
    """한글 표기를 NFC로 통일하고, 표를 깨뜨리는 제어 문자·줄바꿈을 공백 하나로 바꾼다."""
    normalized = unicodedata.normalize("NFC", value)
    visible = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch for ch in normalized
    )
    if any(unicodedata.category(ch) == "Cs" for ch in visible):
        raise ValidationError(
            "저장할 수 없는 글자가 들어 있습니다.", "터미널 인코딩을 UTF-8로 맞춘 뒤 다시 입력하세요."
        )
    return " ".join(visible.split())


def parse_date(value: str) -> str:
    """YYYY-MM-DD이고 달력에 실제로 있는 날짜인지 확인한다."""
    text = value.strip()
    if _DATE_RE.fullmatch(text):
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            pass
    raise ValidationError("날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).", "예: 2024-01-15")


def parse_month(value: str) -> str:
    """YYYY-MM이고 1~12월인지 확인한다."""
    text = value.strip()
    if _MONTH_RE.fullmatch(text):
        try:
            return date.fromisoformat(f"{text}-01").isoformat()[:7]
        except ValueError:
            pass
    raise ValidationError("월 형식이 올바르지 않습니다 (YYYY-MM).", "예: 2024-01")


def parse_type(value: str) -> TxType:
    text = value.strip().lower()
    if text not in TX_TYPES:
        raise ValidationError(
            f"허용되지 않은 타입입니다: '{clean_text(value)}'", "income(수입) 또는 expense(지출)를 입력하세요."
        )
    return cast(TxType, text)


def parse_amount(value: str) -> int:
    """양의 정수만 받는다. 천 단위 쉼표(15,000)는 자리가 맞을 때만 허용한다."""
    text = value.strip()
    hint = "0보다 큰 정수로 입력하세요. 예: 15000"
    if not _AMOUNT_RE.fullmatch(text):
        raise ValidationError(f"금액이 올바르지 않습니다: '{clean_text(value)}'", hint)
    digits = text.replace(",", "").lstrip("0")
    if not digits:
        raise ValidationError("금액은 0보다 커야 합니다.", hint)
    if len(digits) > len(str(MAX_AMOUNT)):
        raise ValidationError("금액이 너무 큽니다.", f"{MAX_AMOUNT:,}원까지 입력할 수 있습니다.")
    return int(digits)


def parse_count(value: str, option: str) -> int:
    """--limit, --top처럼 1 이상이어야 하는 개수."""
    text = value.strip()
    if not re.fullmatch(r"\d{1,9}", text, re.ASCII) or int(text) < 1:
        raise ValidationError(f"{option} 값은 1 이상의 정수여야 합니다: '{clean_text(value)}'", f"예: {option} 10")
    return int(text)


def parse_day(value: str) -> int:
    """반복 내역이 생기는 날짜(1~31)."""
    text = value.strip()
    if not re.fullmatch(r"\d{1,2}", text, re.ASCII) or not 1 <= int(text) <= 31:
        raise ValidationError("반복 날짜는 1~31 사이의 숫자여야 합니다.", "예: 매달 25일이면 25")
    return int(text)


def parse_category_name(value: str) -> str:
    """새 카테고리 이름으로 쓸 수 있는지 확인한다(등록 여부는 저장소가 판단)."""
    text = clean_text(value)
    if not text:
        raise ValidationError("카테고리명이 비어 있습니다.", "예: food")
    if len(text) > MAX_CATEGORY_LENGTH:
        raise ValidationError(
            f"카테고리명이 너무 깁니다({len(text)}자).", f"{MAX_CATEGORY_LENGTH}자 이내로 입력하세요."
        )
    return text


def normalize_tags(values: Iterable[str]) -> tuple[str, ...]:
    """공백과 앞의 #을 떼고, 빈 태그와 중복을 없앤다. 순서는 입력한 그대로다."""
    tags: dict[str, str] = {}
    for value in values:
        tag = clean_text(value).lstrip("#").strip()
        if tag:
            tags.setdefault(tag.casefold(), tag)
    return tuple(tags.values())


def parse_tags(value: str) -> tuple[str, ...]:
    return normalize_tags(value.split(","))
