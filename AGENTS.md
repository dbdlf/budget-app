# AGENTS.md: budget-app

파일에 안전하게 저장하는 콘솔 용돈 기입장(가계부)

Python 3.10 이상 콘솔 프로그램이다. 과제 제약 때문에 표준 라이브러리만 쓴다. 외부 패키지를 추가하지 않는다.

## 명령

| 할 일 | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| 실행 | `py -3 -m budget_app --help` | `python3 -m budget_app --help` |
| 시험 전체 | `py -3 -m unittest discover -s tests -t . -v` | `python3 -m unittest discover -s tests -t . -v` |
| 시험 하나 | `py -3 -m unittest tests.test_<이름> -v` | `python3 -m unittest tests.test_<이름> -v` |
| 문법 확인 | `py -3 -m compileall -q .` | `python3 -m compileall -q .` |

커밋 전 검사는 `.claude/checks.json`에 같은 명령으로 적혀 있다. 명령을 바꾸면 두 곳을 같이 고친다.

## 코드 규칙

- 입력 처리와 계산을 나눈다. `input()`/`print()`는 화면 쪽 함수에만 두고, 계산 함수는 값을 받아 값을 돌려줘서 시험할 수 있게 한다.
- 잘못된 입력(빈 값, 숫자가 아닌 값, 범위 밖)은 프로그램을 끝내지 말고 이유를 말한 뒤 다시 묻는다.
- 저장 파일은 JSONL이다. 읽기·쓰기는 `budget_app/storage.py`만 거친다. 고치기는 반드시 임시 파일 → `os.replace`로 한다.
- 과제 요구사항은 README의 "요구사항 대응" 표와 하나씩 대응시킨다.
- 실행 결과 예시는 `docs/run_*.txt`로 남겨 README에서 가리킨다.

## 작업 규칙

- 변경할 때마다 무엇을 왜 바꿨는지 한국어로 쉽게 설명한다.
- 요청받은 범위만 작게 고친다. 관계없는 파일을 고쳐야 하면 먼저 말한다.
- 고친 뒤 위 "명령"의 검증을 돌린다. "확인했다"는 실제로 돌려 본 것만 쓰고, 못 돌린 것은 못 돌렸다고 쓴다.
- 비밀값(API 키, 토큰, 비밀번호)은 `.env`에만 둔다. 코드에는 환경변수 이름만, `.env.example`에는 이름과 형식만 적는다.
- 파일은 UTF-8로 읽고 쓴다(파이썬은 `open(..., encoding="utf-8")`). 줄 끝은 LF(`.gitattributes`가 맞춘다).
- 실행·설치 방법이나 환경변수를 바꾸면 README도 같은 변경에서 고친다.

## Git

- 커밋·푸시·PR은 사람이 "커밋해 줘", "PR 열어 줘"처럼 말했을 때만 한다. "커밋해 줘"는 푸시까지 하라는 뜻이 아니다.
- 새 작업은 기본 브랜치 최신에서 `타입/영어-kebab` 브랜치를 따서 한다(예: `feat/quiz-timer`). 한글 브랜치 이름은 쓰지 않는다.
- 커밋 제목은 `타입(범위): 한국어 설명`, 끝에 마침표 없음. 타입은 `feat` `fix` `docs` `refactor` `test` `chore` 중 하나.
- `git add`는 파일을 골라서 한다(`git add -A`, `git add .` 쓰지 않기). 담은 뒤 `git status`로 확인한다.
- 강제 푸시, `git reset --hard`, `git clean -f`는 하지 않는다. 이미 병합된 PR의 브랜치에는 푸시하지 않고, 새 브랜치로 커밋을 옮긴다.
- PR 본문은 무엇을 왜 / 건드린 곳 / 확인한 것 순서로 쓴다.
