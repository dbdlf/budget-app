"""사용자에게 보여 줄 오류. 모든 오류는 원인(message)과 해결 힌트(hint)를 함께 가진다."""

from __future__ import annotations


class AppError(Exception):
    """예상할 수 있는 오류의 부모. 화면에는 스택트레이스 대신 원인과 힌트만 나온다."""

    exit_code: int = 1

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class ValidationError(AppError):
    """날짜·금액·타입 같은 입력값이 규칙에 맞지 않는다."""


class NotFoundError(AppError):
    """없는 id, 등록되지 않은 카테고리를 찾았다."""


class ConflictError(AppError):
    """이미 있거나, 사용 중이라서 할 수 없는 작업이다."""


class StorageError(AppError):
    """파일을 읽거나 쓰지 못했다."""


class InputClosedError(AppError):
    """대화형 입력이 끝나기 전에 입력이 닫혔다(EOF)."""


class UsageError(AppError):
    """명령이나 옵션을 잘못 썼다."""

    exit_code = 2
