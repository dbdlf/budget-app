"""명령을 실제 진입점(main)으로 실행해 종료 코드와 화면 출력을 돌려주는 도구."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from budget_app.cli import main


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str


class CliTestCase(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"

    def run_cli(self, *args: str, answers: str = "") -> Result:
        out, err = io.StringIO(), io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
            mock.patch("sys.stdin", io.StringIO(answers)),
        ):
            try:
                code = main(["--data-dir", str(self.data), *args])
            except SystemExit as stop:  # --help는 argparse가 직접 끝낸다
                code = int(stop.code or 0)
        self.assertNotIn("Traceback", out.getvalue() + err.getvalue())
        return Result(code, out.getvalue(), err.getvalue())

    def ok(self, *args: str, answers: str = "") -> str:
        result = self.run_cli(*args, answers=answers)
        self.assertEqual(result.code, 0, result.err)
        return result.out

    def fails(self, *args: str, answers: str = "", code: int = 1) -> str:
        result = self.run_cli(*args, answers=answers)
        self.assertEqual(result.code, code, result.out + result.err)
        self.assertIn("[오류]", result.err)
        self.assertIn("[힌트]", result.err)
        return result.err

    def add(
        self,
        date: str,
        tx_type: str,
        category: str,
        amount: int,
        memo: str = "",
        tags: str = "",
    ) -> str:
        """거래를 추가하고 id를 돌려준다."""
        answers = f"{date}\n{tx_type}\n{category}\n{amount}\n{memo}\n{tags}\n"
        return self.ok("add", answers=answers).strip().rsplit("id=", 1)[1]

    def read(self, name: str) -> str:
        return (self.data / name).read_text(encoding="utf-8")

    def ids(self, output: str) -> list[str]:
        return [line.split(" ", 1)[0] for line in output.splitlines() if line.startswith("TX-")]
