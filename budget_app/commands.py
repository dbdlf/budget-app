"""명령 하나에 함수 하나. 옵션을 검사해 서비스에 넘기고 결과를 화면에 낸다."""

from __future__ import annotations

from argparse import Namespace
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from .decorators import log_execution, measure_time
from .errors import UsageError
from .formatter import (
    draft_lines,
    print_notice,
    rule_lines,
    summary_lines,
    transaction_lines,
)
from .models import Budget, Transaction, TransactionFilter
from .prompts import ask, ask_recurring, ask_transaction
from .service import BudgetService, TransactionChanges
from .validators import (
    clean_text,
    parse_amount,
    parse_category_name,
    parse_count,
    parse_date,
    parse_month,
    parse_tags,
    parse_type,
)

T = TypeVar("T")

MAX_SKIP_MESSAGES = 20


def _optional(value: str | None, parse: Callable[[str], T]) -> T | None:
    """옵션을 안 썼으면 None, 썼으면 검사한 값."""
    return None if value is None else parse(value)


def _print_transactions(service: BudgetService, transactions: Iterator[Transaction]) -> int:
    """받는 대로 한 줄씩 출력하고 건수를 돌려준다. 한 건도 없으면 표를 그리지 않는다."""
    first = next(transactions, None)
    if first is None:
        return 0
    count = 1

    def counted() -> Iterator[Transaction]:
        nonlocal count
        yield first
        for tx in transactions:
            count += 1
            yield tx

    for line in transaction_lines(counted(), service.categories()):
        print(line)
    return count


@log_execution
@measure_time
def add(service: BudgetService, args: Namespace) -> int:
    tx = service.add_transaction(ask_transaction(service))
    print(f"[저장 완료] id={tx.id}")
    return 0


@log_execution
@measure_time
def list_transactions(service: BudgetService, args: Namespace) -> int:
    count = _print_transactions(service, service.latest(parse_count(args.limit, "--limit")))
    print(f"(최신순 {count}건)" if count else "저장된 거래가 없습니다. add로 추가하세요.")
    return 0


@log_execution
@measure_time
def search(service: BudgetService, args: Namespace) -> int:
    condition = TransactionFilter(
        date_from=_optional(args.date_from, parse_date),
        date_to=_optional(args.date_to, parse_date),
        category=args.category,
        type=_optional(args.type, parse_type),
        keyword=_optional(args.q, clean_text),
        tag=_optional(args.tag, lambda value: clean_text(value).lstrip("#")),
    )
    limit = _optional(args.limit, lambda value: parse_count(value, "--limit"))
    count = _print_transactions(service, service.search(condition, limit))
    print(f"(최신순 {count}건)" if count else "조건에 맞는 거래가 없습니다.")
    return 0


@log_execution
@measure_time
def summary(service: BudgetService, args: Namespace) -> int:
    top = parse_count(args.top, "--top")
    for line in summary_lines(service.summarize(parse_month(args.month)), top):
        print(line)
    return 0


@log_execution
@measure_time
def update(service: BudgetService, args: Namespace) -> int:
    changes = TransactionChanges(
        date=_optional(args.date, parse_date),
        type=_optional(args.type, parse_type),
        category=args.category,
        amount=_optional(args.amount, parse_amount),
        memo=_optional(args.memo, clean_text),
        tags=_optional(args.tags, parse_tags),
    )
    if changes == TransactionChanges():
        raise UsageError("수정할 항목이 없습니다.", "예: update --id TX-000012 --amount 18000")
    tx = service.update_transaction(args.id, changes)
    print(f"[수정 완료] id={tx.id}")
    for line in transaction_lines([tx], service.categories()):
        print(line)
    return 0


@log_execution
@measure_time
def delete(service: BudgetService, args: Namespace) -> int:
    tx = service.delete_transaction(args.id)
    print(f"[삭제 완료] id={tx.id} ({tx.date} {tx.type} {tx.category} {tx.amount:,}원)")
    return 0


@log_execution
@measure_time
def budget_set(service: BudgetService, args: Namespace) -> int:
    budget = Budget(parse_month(args.month), parse_amount(args.amount))
    service.set_budget(budget)
    print(f"[저장 완료] {budget.month} 예산 {budget.amount:,}원")
    return 0


@log_execution
@measure_time
def budget_list(service: BudgetService, args: Namespace) -> int:
    budgets = service.budgets()
    for budget in budgets:
        print(f"{budget.month}  {budget.amount:>15,}원")
    if not budgets:
        print("설정된 예산이 없습니다.")
    return 0


@log_execution
@measure_time
def category_add(service: BudgetService, args: Namespace) -> int:
    name = ask("카테고리명", parse_category_name) if args.name is None else args.name
    print(f"[저장 완료] category={service.add_category(name)}")
    return 0


@log_execution
@measure_time
def category_list(service: BudgetService, args: Namespace) -> int:
    for name in service.categories():
        print(f"- {name}")
    return 0


@log_execution
@measure_time
def category_remove(service: BudgetService, args: Namespace) -> int:
    name = ask("삭제할 카테고리명", parse_category_name) if args.name is None else args.name
    target = service.require_category(name)
    moved = service.remove_category(target, args.replace_with)
    print(f"[삭제 완료] category={target}" + (f" ({moved}건 옮김)" if moved else ""))
    return 0


@log_execution
@measure_time
def import_csv(service: BudgetService, args: Namespace) -> int:
    shown = 0

    def on_skip(line: int, reason: str) -> None:
        nonlocal shown
        shown += 1
        if shown <= MAX_SKIP_MESSAGES:
            print_notice(f"[건너뜀] {line}번째 줄: {reason}")

    result = service.import_csv(Path(args.source), on_skip)
    if result.skipped > MAX_SKIP_MESSAGES:
        print_notice(f"[건너뜀] 그 밖에 {result.skipped - MAX_SKIP_MESSAGES}줄 더 있습니다.")
    print(f"[완료] imported={result.imported}, skipped={result.skipped}")
    return 0


@log_execution
@measure_time
def export_csv(service: BudgetService, args: Namespace) -> int:
    condition = TransactionFilter(
        date_from=_optional(args.date_from, parse_date),
        date_to=_optional(args.date_to, parse_date),
        month=_optional(args.month, parse_month),
    )
    if condition == TransactionFilter():
        raise UsageError(
            "내보낼 기간이 없습니다.",
            "--month 2024-01 또는 --from 2024-01-01 --to 2024-01-31을 붙이세요.",
        )
    count = service.export_csv(Path(args.out), condition)
    print(f"[완료] {args.out} ({count} records)")
    return 0


@log_execution
@measure_time
def backup(service: BudgetService, args: Namespace) -> int:
    print(f"[백업 완료] {service.backup(datetime.now())}")
    return 0


@log_execution
@measure_time
def recurring_add(service: BudgetService, args: Namespace) -> int:
    rule = service.add_recurring(*ask_recurring(service))
    print(f"[저장 완료] id={rule.id} (적용하기: recurring apply --month YYYY-MM)")
    return 0


@log_execution
@measure_time
def recurring_list(service: BudgetService, args: Namespace) -> int:
    rules = service.recurring_rules()
    if not rules:
        print("등록된 반복 내역이 없습니다.")
        return 0
    for line in rule_lines(rules, service.categories()):
        print(line)
    return 0


@log_execution
@measure_time
def recurring_remove(service: BudgetService, args: Namespace) -> int:
    service.remove_recurring(args.id)
    print(f"[삭제 완료] id={args.id.strip().upper()} (이미 만든 거래는 그대로 둡니다)")
    return 0


@log_execution
@measure_time
def recurring_apply(service: BudgetService, args: Namespace) -> int:
    month = parse_month(args.month)
    result = service.apply_recurring(month)
    for rule in result.already_applied:
        print_notice(f"[건너뜀] {rule.id}: {month}에 이미 만들었습니다.")
    for rule in result.missing_category:
        print_notice(f"[건너뜀] {rule.id}: 카테고리 '{rule.category}'이(가) 목록에 없습니다.")
    if result.created:
        for line in draft_lines(result.created, service.categories()):
            print(line)
    skipped = len(result.already_applied) + len(result.missing_category)
    print(f"[완료] {month} 반복 내역 created={len(result.created)}, skipped={skipped}")
    return 0
