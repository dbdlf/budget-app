"""공통 관심사(오류 처리, 실행 로그, 시간 측정)를 명령 코드에서 떼어 낸 데코레이터."""

from __future__ import annotations

import errno
import functools
import logging
import os
import sys
import time
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import ParamSpec, TypeVar

from .errors import AppError
from .formatter import print_error

P = ParamSpec("P")
R = TypeVar("R")

logger = logging.getLogger("budget_app")
logger.setLevel(logging.INFO)
logger.propagate = False
logger.addHandler(logging.NullHandler())  # 로그 파일을 열기 전 기록이 화면으로 새지 않게 한다


def configure_logging(data_dir: Path) -> None:
    """<data-dir>/app.log에 기록한다. 1MB가 넘으면 app.log.1로 넘기고 새로 쓴다."""
    close_logging()
    handler = RotatingFileHandler(
        data_dir / "app.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8", delay=True
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    # 로그를 못 쓰는 상황이 가계부 명령까지 망치지 않게 한다.
    handler.handleError = lambda record: None  # type: ignore[method-assign]
    logger.addHandler(handler)


def close_logging() -> None:
    for handler in list(logger.handlers):
        if isinstance(handler, RotatingFileHandler):
            logger.removeHandler(handler)
            handler.close()


def measure_time(func: Callable[P, R]) -> Callable[P, R]:
    """걸린 시간을 로그에 남긴다. 중간에 오류가 나도 남긴다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        started = time.perf_counter()
        try:
            return func(*args, **kwargs)
        finally:
            logger.info("%s 소요 %.1fms", func.__name__, (time.perf_counter() - started) * 1000)

    return wrapper


def log_execution(func: Callable[P, R]) -> Callable[P, R]:
    """시작과 결과를 로그에 남긴다. 금액·메모 같은 내용은 남기지 않는다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        logger.info("%s 시작", func.__name__)
        try:
            result = func(*args, **kwargs)
        except BaseException as error:
            logger.warning("%s 실패 (%s)", func.__name__, type(error).__name__)
            raise
        logger.info("%s 완료 (결과 %s)", func.__name__, result)
        return result

    return wrapper


def handle_errors(func: Callable[P, int]) -> Callable[P, int]:
    """예외를 '원인 + 힌트' 메시지와 종료 코드로 바꾼다. 스택트레이스는 화면에 내지 않는다."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> int:
        try:
            return func(*args, **kwargs)
        except AppError as error:
            print_error(error.message, error.hint)
            return error.exit_code
        except KeyboardInterrupt:
            print_error("사용자가 중단했습니다.", "입력 중이던 내용은 저장되지 않았습니다.")
            return 130
        except OSError as error:
            if _is_closed_pipe(error):
                # `list | head`처럼 받는 쪽이 먼저 닫힌 경우. 종료할 때 또 쓰려다 나는 오류를 막는다.
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
                return 1
            print_error(*_describe_os_error(error))
            return 1
        except Exception as error:
            logger.exception("예상하지 못한 오류")
            print_error(
                f"예상하지 못한 문제가 생겼습니다 ({type(error).__name__}).",
                "저장 폴더의 app.log에 자세한 내용이 있습니다.",
            )
            return 1

    return wrapper


def _is_closed_pipe(error: OSError) -> bool:
    # Windows는 닫힌 파이프에 쓰면 BrokenPipeError 대신 파일 이름 없는 EINVAL을 낸다.
    return isinstance(error, BrokenPipeError) or (
        error.errno == errno.EINVAL and error.filename is None
    )


def _describe_os_error(error: OSError) -> tuple[str, str]:
    target = error.filename or "파일"
    if isinstance(error, FileNotFoundError):
        return f"파일이나 폴더를 찾을 수 없습니다: {target}", "경로를 다시 확인하세요."
    if isinstance(error, PermissionError):
        return (
            f"파일에 접근할 수 없습니다: {target}",
            "엑셀 같은 다른 프로그램에서 열려 있으면 닫고, 쓰기 권한을 확인하세요.",
        )
    if isinstance(error, (FileExistsError, NotADirectoryError, IsADirectoryError)):
        return f"폴더와 파일이 뒤바뀐 경로입니다: {target}", "경로를 다시 확인하세요."
    if error.errno == errno.ENOSPC:
        return "디스크 공간이 부족합니다.", "공간을 비운 뒤 다시 실행하세요. 기존 데이터는 그대로입니다."
    return f"파일 작업에 실패했습니다: {target} ({error.strerror})", "경로와 디스크 상태를 확인하세요."
