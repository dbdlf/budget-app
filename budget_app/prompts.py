"""대화형 입력. 잘못 입력하면 이유를 알려 주고 같은 항목을 다시 묻는다."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import TypeVar

from .errors import AppError, InputClosedError
from .formatter import print_error
from .models import TransactionDraft
from .service import BudgetService
from .validators import (
    TxType,
    clean_text,
    parse_amount,
    parse_date,
    parse_day,
    parse_tags,
    parse_type,
)

T = TypeVar("T")


def _read(label: str) -> str:
    try:
        value = input(f"{label}: ")
    except EOFError as error:
        print()
        raise InputClosedError(
            "입력이 끝나기 전에 닫혔습니다. 저장하지 않았습니다.", "모든 항목을 입력해 주세요."
        ) from error
    if not sys.stdin.isatty():
        print(value)  # 파이프로 넣은 값은 화면에 안 보이므로 실행 기록에 남게 찍어 준다
    return value.removeprefix("\ufeff")


def ask(label: str, parse: Callable[[str], T]) -> T:
    """parse가 받아들일 때까지 묻는다."""
    while True:
        try:
            return parse(_read(label))
        except InputClosedError:
            raise
        except UnicodeError:
            print_error("읽을 수 없는 글자입니다.", "터미널 인코딩을 확인하고 다시 입력하세요.")
        except AppError as error:
            print_error(error.message, error.hint)


def ask_category(service: BudgetService) -> str:
    """등록된 카테고리를 받는다. 없는 이름이면 바로 등록할지 묻고, 아니면 다시 묻는다."""
    while True:
        name = ask("카테고리", clean_text)
        try:
            return service.require_category(name)
        except AppError as error:
            print_error(error.message, error.hint)
        if name and ask(f"'{name}'을(를) 새로 등록할까요? (y/N)", clean_text).lower() == "y":
            try:
                return service.add_category(name)
            except AppError as error:
                print_error(error.message, error.hint)


def ask_transaction(service: BudgetService) -> TransactionDraft:
    tx_date = ask("날짜(YYYY-MM-DD)", parse_date)
    tx_type = ask("타입(income/expense)", parse_type)
    category = ask_category(service)
    amount = ask("금액(양수)", parse_amount)
    memo = ask("메모(선택)", clean_text)
    tags = ask("태그(쉼표로 구분, 없으면 엔터)", parse_tags)
    return TransactionDraft(tx_type, tx_date, amount, category, memo, tags)


def ask_recurring(
    service: BudgetService,
) -> tuple[TxType, int, int, str, str, tuple[str, ...]]:
    """반복 내역 항목을 add_recurring의 인자 순서대로 돌려준다."""
    tx_type = ask("타입(income/expense)", parse_type)
    day = ask("매달 며칠(1~31)", parse_day)
    category = ask_category(service)
    amount = ask("금액(양수)", parse_amount)
    memo = ask("메모(선택)", clean_text)
    tags = ask("태그(쉼표로 구분, 없으면 엔터)", parse_tags)
    return tx_type, day, amount, category, memo, tags
