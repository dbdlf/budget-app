"""데이터 구조. 파일이나 화면을 모르며, 값의 모양과 규칙만 안다."""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from typing import Any

from .errors import ValidationError
from .validators import (
    TxType,
    clean_text,
    normalize_tags,
    parse_amount,
    parse_category_name,
    parse_date,
    parse_day,
    parse_month,
    parse_type,
)


def _text(data: dict[str, Any], key: str) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValidationError(f"'{key}' 값이 문자열이 아닙니다.")
    return value


def _required_text(data: dict[str, Any], key: str) -> str:
    value = _text(data, key)
    if not value:
        raise ValidationError(f"'{key}' 값이 없습니다.")
    return value


def _integer(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValidationError(f"'{key}' 값이 정수가 아닙니다.")
    return str(value)


def _tags(data: dict[str, Any]) -> tuple[str, ...]:
    value = data.get("tags", [])
    if not isinstance(value, list) or not all(isinstance(tag, str) for tag in value):
        raise ValidationError("'tags' 값이 문자열 목록이 아닙니다.")
    return normalize_tags(value)


@dataclass(frozen=True)
class TransactionDraft:
    """아직 저장하지 않아 id가 없는 거래. 입력·CSV·반복 규칙이 모두 이 모양으로 모인다."""

    type: TxType
    date: str
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()
    recurring_key: str = ""


@dataclass(frozen=True)
class Transaction:
    """저장된 거래 한 건."""

    id: str
    type: TxType
    date: str
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()
    recurring_key: str = ""
    """반복 내역이 만든 거래면 'RC-0001@2024-01'. 같은 달에 두 번 만들지 않는 데 쓴다."""

    @classmethod
    def from_draft(cls, tx_id: str, draft: TransactionDraft) -> Transaction:
        return cls(
            id=tx_id,
            type=draft.type,
            date=draft.date,
            amount=draft.amount,
            category=draft.category,
            memo=draft.memo,
            tags=draft.tags,
            recurring_key=draft.recurring_key,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Transaction:
        """저장 파일의 한 줄을 검사해서 만든다. 규칙에 어긋나면 ValidationError."""
        return cls(
            id=_required_text(data, "id"),
            type=parse_type(_text(data, "type")),
            date=parse_date(_text(data, "date")),
            amount=parse_amount(_integer(data, "amount")),
            category=parse_category_name(_text(data, "category")),
            memo=clean_text(_text(data, "memo")),
            tags=_tags(data),
            recurring_key=_text(data, "recurring_key"),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "type": self.type,
            "date": self.date,
            "amount": self.amount,
            "category": self.category,
            "memo": self.memo,
            "tags": list(self.tags),
        }
        if self.recurring_key:
            data["recurring_key"] = self.recurring_key
        return data

    @property
    def month(self) -> str:
        return self.date[:7]


@dataclass(frozen=True)
class TransactionFilter:
    """검색·내보내기 조건. None인 조건은 보지 않고, 나머지는 모두 만족해야 한다(AND)."""

    date_from: str | None = None
    date_to: str | None = None
    month: str | None = None
    category: str | None = None
    type: TxType | None = None
    keyword: str | None = None
    tag: str | None = None

    def matches(self, tx: Transaction) -> bool:
        # 날짜는 YYYY-MM-DD로 자릿수가 고정돼 있어 문자열 비교가 곧 날짜 비교다.
        return (
            (self.date_from is None or tx.date >= self.date_from)
            and (self.date_to is None or tx.date <= self.date_to)
            and (self.month is None or tx.month == self.month)
            and (self.category is None or tx.category == self.category)
            and (self.type is None or tx.type == self.type)
            and (self.keyword is None or self.keyword.casefold() in tx.memo.casefold())
            and (self.tag is None or self.tag.casefold() in (t.casefold() for t in tx.tags))
        )


@dataclass(frozen=True)
class Category:
    name: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Category:
        return cls(parse_category_name(_text(data, "name")))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name}


@dataclass(frozen=True)
class Budget:
    month: str
    amount: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Budget:
        return cls(parse_month(_text(data, "month")), parse_amount(_integer(data, "amount")))

    def to_dict(self) -> dict[str, Any]:
        return {"month": self.month, "amount": self.amount}


@dataclass(frozen=True)
class RecurringRule:
    """매달 정해진 날에 생기는 내역(월급, 월세 등)."""

    id: str
    type: TxType
    day: int
    amount: int
    category: str
    memo: str = ""
    tags: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RecurringRule:
        return cls(
            id=_required_text(data, "id"),
            type=parse_type(_text(data, "type")),
            day=parse_day(_integer(data, "day")),
            amount=parse_amount(_integer(data, "amount")),
            category=parse_category_name(_text(data, "category")),
            memo=clean_text(_text(data, "memo")),
            tags=_tags(data),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "day": self.day,
            "amount": self.amount,
            "category": self.category,
            "memo": self.memo,
            "tags": list(self.tags),
        }

    def key_for(self, month: str) -> str:
        return f"{self.id}@{month}"

    def draft_for(self, month: str) -> TransactionDraft:
        """그 달의 거래를 만든다. 31일 규칙인데 그 달이 30일까지면 말일로 당긴다."""
        year, month_number = int(month[:4]), int(month[5:])
        last_day = calendar.monthrange(year, month_number)[1]
        return TransactionDraft(
            type=self.type,
            date=f"{month}-{min(self.day, last_day):02d}",
            amount=self.amount,
            category=self.category,
            memo=self.memo,
            tags=self.tags,
            recurring_key=self.key_for(month),
        )


@dataclass(frozen=True)
class Sequence:
    """마지막으로 쓴 id 번호. 맨 끝 거래를 지워도 그 번호를 다시 쓰지 않게 한다."""

    name: str
    last: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Sequence:
        return cls(_required_text(data, "name"), int(_integer(data, "last")))

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "last": self.last}


@dataclass
class MonthlySummary:
    """한 달 요약. 거래를 하나씩 더해 가므로 거래 목록을 들고 있지 않는다."""

    month: str
    budget: int | None = None
    count: int = 0
    income: int = 0
    expense: int = 0
    expense_by_category: dict[str, int] = field(default_factory=dict)

    def add(self, tx: Transaction) -> None:
        self.count += 1
        if tx.type == "income":
            self.income += tx.amount
        else:
            self.expense += tx.amount
            total = self.expense_by_category.get(tx.category, 0)
            self.expense_by_category[tx.category] = total + tx.amount

    @property
    def balance(self) -> int:
        return self.income - self.expense

    @property
    def budget_usage(self) -> float | None:
        """예산 사용률(%). 예산이 없으면 None."""
        return None if self.budget is None else self.expense / self.budget * 100

    @property
    def over_budget(self) -> int:
        """예산을 넘긴 금액. 넘지 않았거나 예산이 없으면 0."""
        return 0 if self.budget is None else max(0, self.expense - self.budget)

    def top_expenses(self, count: int) -> list[tuple[str, int]]:
        """지출이 큰 순서. 금액이 같으면 이름순이라 결과가 항상 같다."""
        ranked = sorted(self.expense_by_category.items(), key=lambda item: (-item[1], item[0]))
        return ranked[:count]
