"""화면 출력 모양. 한글은 두 칸을 차지하므로 글자 수가 아니라 화면 너비로 줄을 맞춘다."""

from __future__ import annotations

import sys
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal

from .models import MonthlySummary, RecurringRule, Transaction, TransactionDraft

SEPARATOR = " | "


@dataclass(frozen=True)
class Column:
    title: str
    width: int
    align: Literal["left", "right"] = "left"


def display_width(text: str) -> int:
    """터미널에서 차지하는 칸 수. 한글·한자 등은 2칸, 결합 문자는 0칸이다."""
    width = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pad(text: str, width: int, align: Literal["left", "right"] = "left") -> str:
    """화면 너비를 width에 맞춘다. 이미 더 길면 자르지 않는다(내용을 숨기지 않는다)."""
    space = " " * max(0, width - display_width(text))
    return space + text if align == "right" else text + space


def table_lines(columns: Sequence[Column], rows: Iterable[Sequence[str]]) -> Iterator[str]:
    """표를 한 줄씩 만든다. 열 너비가 미리 정해져 있어 행을 모아 두지 않아도 된다."""

    def line(cells: Sequence[str]) -> str:
        padded = (pad(cell, col.width, col.align) for cell, col in zip(cells, columns))
        return SEPARATOR.join(padded).rstrip()

    yield line([column.title for column in columns])
    yield "-+-".join("-" * column.width for column in columns)
    for row in rows:
        yield line(row)


def _category_column(categories: Iterable[str]) -> Column:
    return Column("카테고리", max(map(display_width, [*categories, "카테고리"])))


def _note(memo: str, tags: Iterable[str]) -> str:
    return " ".join([memo, *(f"#{tag}" for tag in tags)]).strip()


def transaction_lines(
    transactions: Iterable[Transaction], categories: Iterable[str]
) -> Iterator[str]:
    """거래 표. 너비가 들쭉날쭉한 메모와 태그는 맨 끝에 둔다."""
    columns = (
        Column("ID", 9),
        Column("날짜", 10),
        Column("타입", 7),
        _category_column(categories),
        Column("금액", 15, "right"),
        Column("메모 #태그", 10),
    )
    rows = (
        (tx.id, tx.date, tx.type, tx.category, f"{tx.amount:,}", _note(tx.memo, tx.tags))
        for tx in transactions
    )
    return table_lines(columns, rows)


def draft_lines(drafts: Iterable[TransactionDraft], categories: Iterable[str]) -> Iterator[str]:
    columns = (
        Column("날짜", 10),
        Column("타입", 7),
        _category_column(categories),
        Column("금액", 15, "right"),
        Column("메모 #태그", 10),
    )
    rows = ((d.date, d.type, d.category, f"{d.amount:,}", _note(d.memo, d.tags)) for d in drafts)
    return table_lines(columns, rows)


def rule_lines(rules: Iterable[RecurringRule], categories: Iterable[str]) -> Iterator[str]:
    columns = (
        Column("ID", 7),
        Column("반복일", 9),
        Column("타입", 7),
        _category_column(categories),
        Column("금액", 15, "right"),
        Column("메모 #태그", 10),
    )
    rows = (
        (r.id, f"매달 {r.day}일", r.type, r.category, f"{r.amount:,}", _note(r.memo, r.tags))
        for r in rules
    )
    return table_lines(columns, rows)


def summary_lines(summary: MonthlySummary, top: int) -> Iterator[str]:
    """월별 요약. 거래가 없으면 '데이터 없음'을 분명히 알린다."""
    usage = summary.budget_usage
    budget = "" if usage is None else f"예산: {summary.budget:,}원 (사용률 {usage:.1f}%)"
    if summary.count == 0:
        yield f"{summary.month}: 데이터 없음"
        if budget:
            yield budget
        return

    yield f"[{summary.month} 요약]"
    yield f"총 수입: {summary.income:,}원"
    yield f"총 지출: {summary.expense:,}원"
    yield f"잔액: {summary.balance:,}원"
    if budget:
        yield budget
    if summary.over_budget:
        yield f"[경고] 예산을 {summary.over_budget:,}원 초과했습니다."

    yield ""
    yield f"지출 TOP {top}"
    ranked = summary.top_expenses(top)
    if not ranked:
        yield "지출 없음"
        return
    name_width = max(display_width(name) for name, _ in ranked)
    amount_width = max(len(f"{amount:,}") for _, amount in ranked)
    for rank, (name, amount) in enumerate(ranked, start=1):
        number = f"{rank})".ljust(len(str(len(ranked))) + 1)
        yield f"{number} {pad(name, name_width)}  {amount:>{amount_width},}원"


def print_notice(message: str) -> None:
    """결과가 아닌 안내는 stderr로 보낸다. 결과만 파일로 받을 때 섞이지 않는다."""
    sys.stdout.flush()
    print(message, file=sys.stderr, flush=True)


def print_error(message: str, hint: str = "") -> None:
    print_notice(f"[오류] {message}")
    if hint:
        print_notice(f"[힌트] {hint}")
