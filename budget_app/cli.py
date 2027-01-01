"""명령줄 해석과 프로그램 시작·종료."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NoReturn

from . import commands
from .decorators import close_logging, configure_logging, handle_errors
from .errors import UsageError
from .formatter import print_notice
from .service import BudgetService

PROG = "python -m budget_app"
DEFAULT_DATA_DIR = "data"

Handler = Callable[[BudgetService, argparse.Namespace], int]


class _HelpFormatter(argparse.RawDescriptionHelpFormatter):
    def add_usage(self, usage: Any, actions: Any, groups: Any, prefix: str | None = None) -> None:
        super().add_usage(usage, actions, groups, "사용법: " if prefix is None else prefix)


class _Parser(argparse.ArgumentParser):
    """오류를 바로 출력하고 끝내는 대신 UsageError로 바꿔, 다른 오류와 같은 모양으로 보여 준다."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            add_help=False, allow_abbrev=False, formatter_class=_HelpFormatter, **kwargs
        )
        self.options = self.add_argument_group("옵션")
        self.options.add_argument("-h", "--help", action="help", help="사용 방법을 보여 준다")

    def error(self, message: str) -> NoReturn:
        raise UsageError(_translate(message), f"사용 방법: {self.prog} --help")


def _translate(message: str) -> str:
    """argparse의 영어 오류를 우리말로 바꾼다. 모르는 문구는 그대로 둔다."""
    rules = (
        (r"the following arguments are required: (.+)", r"빠진 항목이 있습니다: \1"),
        (r"unrecognized arguments: (.+)", r"알 수 없는 옵션이나 값입니다: \1"),
        (r"argument (.+?): expected one argument", r"\1 옵션에 값이 없습니다."),
        (r"argument .+?: invalid choice: (.+?) \(choose from .+", r"알 수 없는 명령입니다: \1"),
    )
    for pattern, korean in rules:
        if re.fullmatch(pattern, message, re.DOTALL):
            return re.sub(pattern, korean, message, flags=re.DOTALL)
    return message


def _accept_single_dash(argv: Sequence[str]) -> list[str]:
    """-limit, -data-dir처럼 짧은 대시로 쓴 긴 옵션도 --limit으로 읽는다."""
    return [re.sub(r"^-(?=[a-z][a-z-]+(=|$))", "--", token) for token in argv]


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog=PROG,
        description="파일에 안전하게 저장하는 콘솔 용돈 기입장",
        epilog=f"명령별 사용 방법: {PROG} <명령> --help",
    )
    parser.options.add_argument(
        "--data-dir", default=DEFAULT_DATA_DIR, metavar="폴더", help="저장 폴더 (기본값: ./data)"
    )
    top = parser.add_subparsers(title="명령", dest="command", metavar="<명령>", required=True)

    def command(group: Any, name: str, help_text: str, handler: Handler, example: str) -> Any:
        """명령 하나를 등록하고, 옵션을 더할 자리(옵션 그룹)를 돌려준다."""
        sub = group.add_parser(
            name, help=help_text, description=help_text, epilog=f"예: {PROG} {example}"
        )
        sub.set_defaults(handler=handler)
        # 명령 뒤에서도 --data-dir을 쓸 수 있다. 안 쓰면 앞에서 정한 값을 덮지 않는다.
        sub.options.add_argument(
            "--data-dir", default=argparse.SUPPRESS, metavar="폴더", help="저장 폴더 (기본값: ./data)"
        )
        return sub.options

    def group(name: str, help_text: str) -> Any:
        sub = top.add_parser(name, help=help_text, description=help_text)
        return sub.add_subparsers(title="명령", dest="action", metavar="<명령>", required=True)

    command(top, "add", "거래를 대화형으로 추가한다", commands.add, "add")

    options = command(top, "list", "거래를 최신순으로 본다", commands.list_transactions, "list --limit 3")
    options.add_argument("--limit", default="10", metavar="N", help="보여 줄 건수 (기본값: 10)")

    options = command(
        top, "search", "조건에 모두 맞는 거래를 최신순으로 찾는다", commands.search,
        "search --from 2024-01-01 --to 2024-01-31 --category food -q 점심",
    )
    options.add_argument("--from", dest="date_from", metavar="YYYY-MM-DD", help="이 날짜부터")
    options.add_argument("--to", dest="date_to", metavar="YYYY-MM-DD", help="이 날짜까지")
    options.add_argument("--category", metavar="이름", help="카테고리")
    options.add_argument("--type", metavar="타입", help="income 또는 expense")
    options.add_argument("-q", "--q", metavar="키워드", help="메모에 들어 있는 말")
    options.add_argument("--tag", metavar="태그", help="태그 하나")
    options.add_argument("--limit", metavar="N", help="보여 줄 건수 (기본값: 전부)")

    options = command(
        top, "summary", "한 달 수입·지출·예산을 요약한다", commands.summary,
        "summary --month 2024-01 --top 3",
    )
    options.add_argument("--month", required=True, metavar="YYYY-MM", help="요약할 달")
    options.add_argument("--top", default="5", metavar="N", help="지출 상위 개수 (기본값: 5)")

    options = command(
        top, "update", "적은 항목만 골라 거래를 수정한다", commands.update,
        "update --id TX-000012 --amount 18000 --memo 저녁",
    )
    options.add_argument("--id", required=True, metavar="ID", help="수정할 거래 id")
    options.add_argument("--date", metavar="YYYY-MM-DD", help="날짜")
    options.add_argument("--type", metavar="타입", help="income 또는 expense")
    options.add_argument("--category", metavar="이름", help="카테고리")
    options.add_argument("--amount", metavar="금액", help="금액(양수)")
    options.add_argument("--memo", metavar="메모", help="메모 (지우기: --memo=)")
    options.add_argument("--tags", metavar="태그들", help="쉼표로 구분한 태그 (지우기: --tags=)")

    options = command(top, "delete", "거래를 삭제한다", commands.delete, "delete --id TX-000012")
    options.add_argument("--id", required=True, metavar="ID", help="삭제할 거래 id")

    budget = group("budget", "월 예산을 정하고 본다")
    options = command(
        budget, "set", "월 예산을 저장한다", commands.budget_set,
        "budget set --month 2024-01 --amount 500000",
    )
    options.add_argument("--month", required=True, metavar="YYYY-MM", help="예산을 정할 달")
    options.add_argument("--amount", required=True, metavar="금액", help="예산 금액(양수)")
    command(budget, "list", "저장된 예산을 모두 본다", commands.budget_list, "budget list")

    category = group("category", "카테고리를 관리한다")
    options = command(
        category, "add", "카테고리를 등록한다", commands.category_add, "category add --name cafe"
    )
    options.add_argument("--name", metavar="이름", help="등록할 이름 (없으면 물어본다)")
    command(category, "list", "카테고리 목록을 본다", commands.category_list, "category list")
    options = command(
        category, "remove", "카테고리를 지운다", commands.category_remove,
        "category remove --name cafe --replace-with food",
    )
    options.add_argument("--name", metavar="이름", help="지울 이름 (없으면 물어본다)")
    options.add_argument("--replace-with", metavar="이름", help="사용 중일 때 내역을 옮길 카테고리")

    options = command(
        top, "import", "CSV의 거래를 한꺼번에 등록한다", commands.import_csv, "import --from import.csv"
    )
    options.add_argument("--from", dest="source", required=True, metavar="CSV", help="읽을 CSV 파일")

    options = command(
        top, "export", "기간에 맞는 거래를 CSV로 저장한다 (기간 조건 필수)", commands.export_csv,
        "export --out export.csv --month 2024-01",
    )
    options.add_argument("--out", required=True, metavar="CSV", help="만들 CSV 파일 (있으면 바꾼다)")
    options.add_argument("--month", metavar="YYYY-MM", help="내보낼 달")
    options.add_argument("--from", dest="date_from", metavar="YYYY-MM-DD", help="이 날짜부터")
    options.add_argument("--to", dest="date_to", metavar="YYYY-MM-DD", help="이 날짜까지")

    command(top, "backup", "데이터를 타임스탬프가 붙은 zip으로 백업한다", commands.backup, "backup")

    recurring = group("recurring", "월급·월세처럼 매달 반복되는 내역을 관리한다")
    command(
        recurring, "add", "반복 내역을 대화형으로 등록한다", commands.recurring_add, "recurring add"
    )
    command(
        recurring, "list", "반복 내역을 모두 본다", commands.recurring_list, "recurring list"
    )
    options = command(
        recurring, "remove", "반복 내역을 지운다", commands.recurring_remove,
        "recurring remove --id RC-0001",
    )
    options.add_argument("--id", required=True, metavar="ID", help="지울 반복 내역 id")
    options = command(
        recurring, "apply", "그 달의 거래를 자동으로 만든다 (이미 만든 것은 건너뜀)",
        commands.recurring_apply, "recurring apply --month 2024-02",
    )
    options.add_argument("--month", required=True, metavar="YYYY-MM", help="거래를 만들 달")
    return parser


def _warn_corrupt(path: Path, line: int, reason: str) -> None:
    print_notice(f"[경고] {path.name} {line}번째 줄을 읽을 수 없어 건너뜁니다: {reason}")


def _open_service(data_dir: Path) -> BudgetService:
    service = BudgetService(data_dir, _warn_corrupt)
    result = service.initialize()
    if result.created_files:
        print_notice(f"[안내] {data_dir} 폴더에 저장 파일을 만들었습니다: {', '.join(result.created_files)}")
    if result.default_categories:
        print_notice(f"[안내] 기본 카테고리를 등록했습니다: {', '.join(service.categories())}")
    return service


@handle_errors
def main(argv: Sequence[str] | None = None) -> int:
    """명령 하나를 실행하고 종료 코드를 돌려준다(0 성공, 1 오류, 2 사용법 오류, 130 중단)."""
    for stream in (sys.stdout, sys.stderr):
        # 터미널 인코딩에 없는 글자(이모지 등) 때문에 출력이 중단되지 않게 한다.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(_accept_single_dash(sys.argv[1:] if argv is None else argv))
    data_dir = Path(args.data_dir)
    service = _open_service(data_dir)
    configure_logging(data_dir)
    try:
        code = args.handler(service, args)
        sys.stdout.flush()
        return code
    finally:
        close_logging()
