# 나만의 용돈 기입장 (budget-app)

수입과 지출을 파일에 안전하게 저장하는 Python 콘솔 가계부입니다.

## 1. 개요

- 터미널 명령으로 거래를 추가·조회·검색·수정·삭제하고, 월별 요약과 예산 초과 경고를 봅니다.
- 저장하는 도중에 프로그램이 꺼져도 기존 데이터가 깨지지 않게 만드는 데 중점을 두었습니다.
- Python 3.10 이상, **표준 라이브러리만** 씁니다. 설치할 패키지가 없습니다.
- 보너스 과제 4개(백업, 반복 내역, 표 정렬, 저장 원자성)를 모두 구현했습니다.

## 2. 실행 방법

Windows (PowerShell)

```powershell
git clone https://github.com/dbdlf/budget-app.git
cd budget-app
py -3 -m budget_app --help
py -3 -m budget_app import --from samples/import_sample.csv
py -3 -m budget_app list
```

macOS / Linux

```bash
git clone https://github.com/dbdlf/budget-app.git
cd budget-app
python3 -m budget_app --help
python3 -m budget_app import --from samples/import_sample.csv
python3 -m budget_app list
```

`samples/import_sample.csv`에는 일부러 틀린 행이 두 개 있어서 `imported=5, skipped=2`가 나옵니다.

시험

```powershell
py -3 -m unittest discover -s tests -t . -v
```

## 3. 명령

아래 예시는 `python -m budget_app` 뒤에 붙는 부분입니다. 모든 명령은 `--help`로 사용 방법을 볼 수 있습니다.

| 명령 | 하는 일 | 예시 |
|---|---|---|
| `add` | 거래 추가 (대화형) | `add` |
| `list` | 최신순 목록, 기본 10건 | `list --limit 3` |
| `search` | 조건 검색, 최신순. 여러 조건은 모두 만족해야 함 | `search --from 2024-01-01 --to 2024-01-31 --category food --type expense -q 점심 --tag meal` |
| `summary` | 월별 수입·지출·잔액·예산, 지출 TOP N(기본 5) | `summary --month 2024-01 --top 3` |
| `update` | 거래 수정 (**옵션 방식으로 고정**) | `update --id TX-000012 --amount 18000 --memo 저녁` |
| `delete` | 거래 삭제 | `delete --id TX-000012` |
| `budget set` / `list` | 월 예산 저장 / 조회 | `budget set --month 2024-01 --amount 500000` |
| `category add` / `list` / `remove` | 카테고리 관리 (`--name`이 없으면 물어봄) | `category remove --name cafe --replace-with food` |
| `import` | CSV 일괄 등록 | `import --from import.csv` |
| `export` | 기간에 맞는 거래를 CSV로 저장 (기간 필수) | `export --out export.csv --month 2024-01` |
| `backup` | 데이터 전체를 zip으로 백업 (보너스) | `backup` |
| `recurring add` / `list` / `remove` / `apply` | 반복 내역 등록·조회·삭제·적용 (보너스) | `recurring apply --month 2024-02` |

- **update**: 적은 항목만 바뀝니다. 메모나 태그를 지우려면 `--memo=`, `--tags=`처럼 씁니다.
- **옵션 표기**: `--limit`이 기본이고, 과제 문서처럼 `-limit`이라고 써도 같습니다.
- **저장 폴더**: `--data-dir 폴더`로 바꿉니다. 명령 앞뒤 어디에 써도 됩니다.
- **export 기간**: `--month`나 `--from`/`--to` 중 하나 이상이 필요합니다. `--from`만 쓰면 그날부터 끝까지입니다.
- **종료 코드**: `0` 성공, `1` 오류, `2` 명령·옵션 사용법 오류, `130` Ctrl+C.

## 4. 폴더 구조

```
budget_app/
├── __main__.py      # python -m budget_app 시작점
├── cli.py           # 명령·옵션 정의, main()
├── commands.py      # 명령마다 함수 하나: 옵션 검사 → 서비스 호출 → 출력
├── prompts.py       # 대화형 입력과 재입력
├── formatter.py     # 표와 요약의 출력 모양
├── service.py       # 업무 규칙 (BudgetService)
├── repositories.py  # 거래·카테고리·예산·반복 내역 저장소
├── storage.py       # JSONL 스트리밍 읽기, 원자적 쓰기
├── csv_io.py        # import/export CSV
├── backup.py        # zip 백업
├── models.py        # Transaction 등 dataclass
├── validators.py    # 날짜·금액·타입 검사
├── decorators.py    # 오류 처리·로그·시간 측정
└── errors.py        # 원인 + 힌트를 가진 오류
tests/               # unittest
samples/             # import 예시 CSV
docs/run_*.txt       # 실제 실행 기록
```

## 5. 설계: 왜 이렇게 했나

### 5-1. 계층 분리

```
CLI (cli, commands, prompts, formatter)   화면과 입력만 안다
        ↓
서비스 (service)                            업무 규칙만 안다. input()/print()가 없다
        ↓
저장소 (repositories → storage)             파일에 넣고 찾는 법만 안다
        ↓
모델 (models, validators)                   값의 모양과 규칙만 안다
```

위에서 아래로만 부릅니다. 예를 들어 "사용 중인 카테고리는 못 지운다"는 서비스에만 있고, 저장 형식을 CSV로 바꾸더라도 저장소 계층만 고치면 됩니다. 날짜·금액 검사는 `validators.py` 한 곳에 있어서 대화형 입력, 옵션, CSV가 같은 규칙과 같은 오류 문구를 씁니다.

### 5-2. 제너레이터 스트리밍

`JsonlFile.scan()`은 `yield`로 한 줄씩 내보냅니다. 호출한 쪽이 다음 값을 달라고 할 때만 다음 줄을 읽으므로, `summary`는 파일이 아무리 커도 한 번에 거래 한 건만 메모리에 둡니다.

문제는 **최신순 정렬**입니다. 정렬은 끝까지 읽어야 할 수 있습니다. 그래서 `iter_sorted()`는 두 번 나눠 읽습니다.

1. 한 줄씩 읽으면서 거래 전체가 아니라 `(날짜, id 번호, 파일 위치)`만 모읍니다. `--limit`이 있으면 `heapq.nlargest`로 상위 N개만 들고 있습니다.
2. 정렬한 순서대로 그 위치로 이동해(`seek`) 한 건씩 읽어 내보냅니다.

거래 20만 건(40MB) 파일에서 `tracemalloc`으로 잰 최대 메모리입니다.

| 작업 | 최대 메모리 |
|---|---|
| 비교용: 전부 리스트로 읽기 | 127.8 MB |
| `list --limit 10` | 0.02 MB |
| `summary` | 0.01 MB |
| `search` 조건 없이 20만 건 전부 | 37.4 MB (정렬 키) |

### 5-3. 데코레이터

`commands.py`의 모든 명령에 `@log_execution`과 `@measure_time`을, `main()`에 `@handle_errors`를 붙였습니다. 명령 함수에는 자기 할 일만 남고, 오류를 보여 주는 방식은 한 곳만 고치면 전체에 적용됩니다.

| 데코레이터 | 하는 일 |
|---|---|
| `handle_errors` | 예외를 `[오류] 원인` + `[힌트] 해결 방법`과 종료 코드로 바꿈. 예상 못 한 오류의 상세 내용은 로그에만 남김 |
| `log_execution` | 시작·완료·실패를 `app.log`에 기록. 금액이나 메모는 기록하지 않음 |
| `measure_time` | 걸린 시간을 `app.log`에 기록 |

### 5-4. 타입 힌트

- `parse_type(value: str) -> TxType`에서 `TxType`은 `Literal["income", "expense"]`입니다. 이 함수를 지난 값은 둘 중 하나임이 시그니처에 드러납니다.
- `find(tx_id) -> Transaction | None`은 "없을 수 있다"를 알려 줘서, 부르는 쪽이 `None` 처리를 빠뜨리지 않게 합니다.
- `JsonlFile[Transaction]`, `JsonlFile[Budget]`처럼 제네릭을 써서 같은 파일 코드가 어떤 기록을 돌려주는지 분명합니다.
- id가 없는 `TransactionDraft`와 저장된 `Transaction`을 나눠서, 저장하지 않은 거래를 저장된 것처럼 다루는 실수를 막습니다.

### 5-5. 데이터를 지키는 방법

| 위험 | 대책 |
|---|---|
| 수정·삭제 중 꺼짐 | 같은 폴더의 임시 파일에 다 쓴 뒤 `os.replace`로 한 번에 교체. 그전까지 원본은 그대로 |
| 추가 중 실패 | 쓰기 전 길이로 되돌림 |
| import 중 실패 | 올바른 행을 모두 한꺼번에 반영하거나, 하나도 반영하지 않음 |
| 파일 일부가 깨짐 | 그 줄만 건너뛰고 경고. 다시 쓸 때도 깨진 줄을 지우지 않고 보존 |
| 삭제한 id 재사용 | 마지막 번호를 `sequences.jsonl`에 따로 기록 |

40MB 파일을 삭제 명령으로 다시 쓰는 도중에 프로세스를 5번 강제 종료해 보았고, 5번 모두 원본의 해시가 그대로였습니다.

## 6. 데이터 형식

저장 형식은 JSONL(한 줄에 JSON 하나, UTF-8)입니다. 추가할 때 한 줄만 덧붙이면 되고, 태그 목록을 그대로 담을 수 있으며, 한 줄이 깨져도 나머지를 읽을 수 있어서 골랐습니다.

기본 위치는 실행한 폴더의 `./data`이고, 처음 실행할 때 자동으로 만들어집니다.

| 파일 | 내용 | 한 줄 예시 |
|---|---|---|
| `transactions.jsonl` | 거래 | `{"id": "TX-000001", "type": "expense", "date": "2024-01-15", "amount": 15000, "category": "food", "memo": "점심", "tags": ["meal"]}` |
| `categories.jsonl` | 카테고리 | `{"name": "food"}` |
| `budgets.jsonl` | 월 예산 | `{"month": "2024-01", "amount": 500000}` |
| `recurring.jsonl` | 반복 내역 | `{"id": "RC-0001", "type": "income", "day": 25, "amount": 3000000, "category": "salary", "memo": "월급", "tags": []}` |
| `sequences.jsonl` | 마지막 id 번호 | `{"name": "transaction", "last": 12}` |
| `app.log` | 실행 로그 (1MB마다 교체) | |
| `backups/` | `backup` 명령이 만든 zip | |

- 카테고리 파일이 비어 있으면 기본 카테고리(food, transport, rent, shopping, salary, etc)를 자동으로 등록합니다.
- 반복 내역이 만든 거래에는 `"recurring_key": "RC-0001@2024-02"`가 붙습니다. 같은 달에 두 번 적용해도 중복되지 않습니다.

### import/export CSV

UTF-8, 첫 줄은 헤더입니다.

| 열 | 필수 | 설명 |
|---|---|---|
| `date` | Y | YYYY-MM-DD |
| `type` | Y | income / expense |
| `category` | Y | 등록된 카테고리 |
| `amount` | Y | 양의 정수 |
| `memo` | N | 문자열 |
| `tags` | N | 쉼표로 구분한 문자열. 두 개 이상이면 `"meal,회사"`처럼 큰따옴표로 감쌈 |

`=`, `+`, `-`, `@`(전각 기호 포함)로 시작하는 글은 엑셀이 수식으로 실행하지 않도록 내보낼 때 앞에 작은따옴표(`'`)를 붙이고, 가져올 때 다시 뗍니다.

틀린 행은 줄 번호와 이유를 알리고 건너뜁니다(`skipped`). 같은 내용의 거래가 이미 있는지는 검사하지 않으므로, 같은 파일을 두 번 가져오면 두 번 등록됩니다.

## 7. 보너스 과제

| 과제 | 구현 |
|---|---|
| 백업 | `backup` → `data/backups/backup_20240115_103000.zip`. 같은 초에 또 만들어도 덮어쓰지 않음 |
| 반복 내역 | `recurring add`로 규칙 등록, `recurring apply --month`로 거래 생성. 31일 규칙은 2월이면 말일로 당김 |
| 표 정렬 | `formatter.py`로 분리. 한글을 두 칸으로 계산(`unicodedata.east_asian_width`)해 열을 맞춤 |
| 저장 원자성 | `storage.py`의 `atomic_writer()`. 수정·삭제·import·export·백업에 모두 적용 |

백업을 되돌리려면 저장 폴더에 압축을 풉니다. 현재 데이터를 덮어쓰므로 먼저 `backup`을 한 번 실행해 두세요.

```powershell
Expand-Archive -Force -Path data\backups\backup_20240115_103000.zip -DestinationPath data
```

```bash
unzip -o data/backups/backup_20240115_103000.zip -d data
```

## 8. 실행 결과

요약 화면입니다.

```
$ python -m budget_app summary --month 2024-01
[2024-01 요약]
총 수입: 3,000,000원
총 지출: 210,000원
잔액: 2,790,000원
예산: 200,000원 (사용률 105.0%)
[경고] 예산을 10,000원 초과했습니다.

지출 TOP 5
1) rent  150,000원
2) cafe   60,000원
```

전체 기록

- [docs/run_basic.txt](docs/run_basic.txt): import, add, list, search, update, delete, category, export
- [docs/run_summary_budget.txt](docs/run_summary_budget.txt): 예산과 월별 요약
- [docs/run_bonus.txt](docs/run_bonus.txt): 반복 내역, 백업, 실행 로그

## 9. 오류 처리와 알려진 제약

| 상황 | 동작 |
|---|---|
| 대화형 입력이 틀림 | 이유와 예시를 보여 주고 같은 항목을 다시 물음 |
| 옵션 값이 틀림 | 원인과 힌트를 보여 주고 종료 코드 1 |
| 없는 명령·옵션, 필수 옵션 빠짐 | 원인과 힌트를 보여 주고 종료 코드 2 |
| 없는 id | "없는 데이터입니다" 안내, 파일은 건드리지 않음 |
| 등록 안 된 카테고리 | 등록된 목록을 보여 줌. `add`에서는 바로 등록할 수 있음 |
| 사용 중인 카테고리 삭제 | 막음. `--replace-with`로 옮긴 뒤 삭제 가능 |
| 입력 도중 Ctrl+C | 저장하지 않고 종료 코드 130 |

- 터미널 두 개에서 동시에 저장하는 경우는 지원하지 않습니다(파일 잠금 없음).
- 금액은 원 단위 정수이고 최대 999,999,999,999원입니다.
- CSV로 내보내면 `recurring_key`는 빠집니다. 데이터를 통째로 옮길 때는 `backup`을 쓰세요.

## 10. 트러블슈팅

- **한글이 깨질 때**: PowerShell에서 `chcp 65001`을 실행한 뒤 다시 시도합니다.
- **엑셀에서 만든 CSV가 안 읽힐 때**: 다른 이름으로 저장에서 `CSV UTF-8(쉼표로 분리)`을 고릅니다.
- **PowerShell에서 `--memo ""`가 오류일 때**: 빈 값이 전달되지 않는 PowerShell의 특성 때문입니다. `--memo=`을 씁니다.
- **"파일에 접근할 수 없습니다"**: 엑셀 등에서 그 파일을 열어 두었다면 닫습니다.

## 11. 요구사항 대응

| 요구사항 | 구현 위치 | 시험 |
|---|---|---|
| 대화형 add, 재입력, id 출력 | `prompts.py`, `commands.add` | `test_transactions.AddTest` |
| list 최신순, `--limit`, 스트리밍 | `repositories.iter_sorted` | `ListAndSearchTest`, `StreamingTest` |
| search 기간·카테고리·타입·키워드·태그 | `models.TransactionFilter` | `test_each_search_condition` |
| summary, TOP N, 데이터 없음 | `service.summarize`, `models.MonthlySummary` | `SummaryAndBudgetTest` |
| budget 저장, 사용률, 초과 경고 | `BudgetStore`, `formatter.summary_lines` | `SummaryAndBudgetTest` |
| category 추가·목록·삭제, 사용 중 처리 | `service.remove_category` | `CategoryTest` |
| update(옵션 방식)·delete, 없는 id | `service.update_transaction`, `delete_transaction` | `UpdateAndDeleteTest` |
| import/export, CSV 스키마, 기간 필수 | `csv_io.py` | `CsvTest` |
| 저장 파일 3개 이상, `--data-dir` | `repositories.py`, `cli.py` | `UsageTest` |
| 데코레이터 | `decorators.py` | `DecoratorTest` |
| 스택트레이스 없음, 종료 코드 | `decorators.handle_errors` | 모든 CLI 시험에서 확인 |
| 모든 명령 `--help` | `cli.py` | `UsageTest` |
| 보너스: 백업 / 반복 내역 | `backup.py` / `service.apply_recurring` | `BackupTest` / `RecurringTest` |
| 보너스: 표 정렬 / 원자성 | `formatter.py` / `storage.atomic_writer` | `FormatTest` / `AtomicityTest` |
