"""CLAUDE.md의 규칙 개수와 줄 수를 세어 상한과 비교한다 (Phase 종료 점검용).

## 왜 바이트가 아니라 개수인가 (2026-09-05 교체)

개수는 **맞지 않는 규칙**이 쌓이는 것을 막는다 — 모델은 지시를 문자 그대로 따르므로 낡았거나 어긋난 규칙
하나가 맞지 않는 자리에까지 적용된다. 그래서 규칙을 개수로 세고, 상한 100을 브레이크로 둔다.
Claude Code 세션 1,650건을 분석한 요인 연구(arXiv 2605.10039)에서는 설정 파일 크기가 준수율에 효과가 없었다.
개수와 준수율의 관계(IFScale, arXiv 2507.11538: 150~200개 부근 급락)는 2025년 모델의 실측이고 이후 모델에서는
재지 않았다.
종전 "약 15KB" 상한은 한글 3바이트 문자에서 개수를 반영하지 못하는 대리 지표였다.

## 세는 규칙

- 글머리(`- `)·번호(`1. `)·표의 데이터 행 하나 = 규칙 하나. 표 머리행·구분행은 제외.
- `<...>` 플레이스홀더가 든 줄은 제외 — 아직 규칙이 아니라 빈칸이다.
- 초기화 블록(`초기화 블록 끝` 표시 앞)은 제외 — 초기화가 끝나면 삭제되는 부분이다.
- 한 줄에 규칙이 둘 있어도 하나로 센다. 정확한 값이 아니라 **재현 가능한 값**이 목적이다.

## 줄 수에도 상한을 둔다 — 200줄 미만 (2026-12-23 사용자 결정)

개수는 두 가지를 못 잰다 — 글머리 하나에 지시를 여러 개 붙여 넣는 것(개수 그대로)과 글머리 밖 문단.
2026-11-25부터 줄 수를 참고값으로만 냈더니 막지 못했다: 그 뒤 템플릿 CLAUDE.md를 고친 커밋 23개 중 200줄 미만은
하나도 없었고, 개수가 55~58개에 머무는 동안 줄은 228줄에서 245줄로 늘었다. 그래서 exit 코드에 넣는다.
200은 공식 문서의 권고다. 효과의 근거는 갈린다 — 공식 문서는 길면 컨텍스트를 더 먹고 준수율이 떨어진다고 적고,
위 요인 연구는 크기의 효과를 못 찾았다. 어느 쪽이 맞든 매 세션 실리는 양은 준다.

글자 수·가장 긴 규칙 3개·절별 줄 수는 참고값이다 — 무엇을 옮길지 고르는 데 쓴다. 줄바꿈만 없애면 줄 수는 줄어도
글자 수는 그대로다.

개수와 함께 **만료 표시(`EXPIRY_MARKER`)가 붙은 줄을 출력한다** — 한 번 통과하면 끝나는 게이트는
조건이 채워졌을 때 지워야 하는데, 지울 시점을 기억하는 사람이 없다. Phase 종료 점검에 묻어간다.

## 넣고 빼는 원칙은 `--guide`가 출력한다 (2026-12-02)

종전에는 CLAUDE.md '비대화 방지' 절에 규칙 5개로 실려 매 세션 컨텍스트를 먹었다. 규칙을 넣거나 이관할 때만
필요한 내용이라 여기로 옮기고, CLAUDE.md에는 "넣거나 이관할 때 `--guide`대로"라는 한 줄만 남겼다.
상한을 넘으면 `--guide` 없이도 출력한다.

사용법:
  python scripts/count_claude_rules.py            # 저장소의 CLAUDE.md, 상한 100개·200줄 미만
  python scripts/count_claude_rules.py --cap 80   # 다른 개수 상한
  python scripts/count_claude_rules.py --guide    # 규칙을 넣고 빼는 원칙까지
  python scripts/count_claude_rules.py <경로>      # 다른 파일

둘 중 하나라도 넘으면 exit 1. `tests/test_count_claude_rules.py`가 실제 CLAUDE.md로 이 검사를 돌린다 —
pytest가 빨간불이면 그것이 이관 신호다.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CAP = 100
# 공식 문서(code.claude.com/docs/en/memory, 2026-12-23 다시 확인): "target under 200 lines per CLAUDE.md file" — 200줄이면 넘은 것이다
LINE_CAP = 200
INIT_END_MARKER = "초기화 블록 끝"
# 한 번 통과하면 끝나는 게이트에 붙는 표시 — 조건이 채워지면 그 문장을 지운다(CLAUDE.md '비대화 방지')
EXPIRY_MARKER = "⏳만료:"

GUIDE = """\
규칙을 넣고 빼는 원칙 (CLAUDE.md '비대화 방지'에서 옮김):
- 왜 상한이 둘인가: CLAUDE.md는 매 세션 통째로 실리고 모델은 문자 그대로 따른다. 개수(100개)는 낡았거나 어긋난
  규칙이 쌓이는 것을 막고, 줄 수(200줄 미만)는 개수가 못 재는 것 — 글머리 하나에 문장을 붙여 넣는 것 — 을 막는다.
- 남기는 것은 "매 작업마다 적용되는 규칙 + 다음 세션이 첫 10분에 알아야 할 것"뿐이다.
  모델이 지시 없이도 하는 것(일반 원칙)은 넣지 않는다 — 작성자만 아는 결정·환경 사실·실측·세션 간 기록만.
- 넘으면 이관(⑤는 넘지 않아도 설계 끝·Phase 종료 정리 때 한다): ① 구조(훅·테스트)로 강제된 항목은 한 줄+링크로 ② 정정의 역사·실험 전말은 별도 플레이북으로
  (본문엔 현재 결론만) ③ 기능 상세는 REQUIREMENTS로, 진행 서사는 plan.md의 진행 중인 Phase 아래로(완료하면 접는다) ④ 특정 말·상황에서만 필요한
  절은 스킬로(예: 무인 모드 → 스킬 unattended, 읽게 하는 것은 훅) ⑤ 특정 시점에만 찾아 읽는 절(배포 절차·
  디렉토리 그림·테스트 대응표·점검 세부)은 프로젝트 플레이북(`노하우_*.md`)으로 — 본문에 남기는 한 줄에는
  "자세한 것은 X"가 아니라 **"언제 X를 여는가"**를 적고, 어기면 되돌릴 수 없는 문장(데이터 소실 등)은 옮겨도
  본문에 남긴다 ⑥ 특정 파일을 고칠 때만 필요한 규칙은 `.claude/rules/<이름>.md`에 `paths:`를 붙여 — 그 파일을
  `Read`·`Edit`·`Write`나 셸의 `cat`·`head` 하나로 열 때 실린다(2026-12-23 `Read`·`head` 각 1번 확인). 파이프로 묶어
  읽거나(1번 확인) `sed -i`로 고치면(공식 문서) 안 실리니 빠지면 안 되는 문장은 본문에 남긴다. 옮긴 절 이름을 가리키던
  문서(에이전트·스킬·플레이북)는 grep으로 고친다.
- 정리하는 때는 설계 끝(표준은 Phase 001 완료, 경량은 수용 기준 뒤)에 한 번, 그 뒤엔 Phase 종료 때 센 김에. 확정된
  전제에 해당 없는 문장(UI·외부 API·비밀정보·공개 표면·쌓이는 데이터가 없으면 그 문장)을 지우고, 특정 시점에만
  읽는 절은 이관 ⑤대로 옮긴다. 지운 것과 되살릴 조건(어떤 전제가 바뀌면 템플릿 원본에서 되살리나)은 plan.md
  '확정'에 한 줄로 남긴다.
- 개수가 부담을 작게 보이게 한다 — 글머리 하나에 지시가 여럿이면 개수는 그대로다. 개수와 함께 아래 '가장 긴
  규칙'과 줄 수를 보고, 규칙을 줄였는데 줄 수가 그대로면 이관 ⑤를 본다(success_habit: 75→60개에 줄 수는 12%만 줄었다).
  줄바꿈만 없애 줄 수를 맞추지 않는다 — 글자 수가 그대로면 실리는 양도 그대로다.
- 절 순서: ① 어기면 되돌리기 비싸고 구조로 강제되지 않는 것 ② 매 작업마다 적용되는 것 ③ 참조용 ④ 특정 시점에
  찾아 읽는 것은 끝. 훅이 이미 막는 규칙에 앞자리를 주지 않는다.
- 규칙은 처음에 전부 싣고 빼기만 한다 — 한 번 통과하면 끝나는 게이트에는 ⏳만료 표시를 붙여 조건이 채워지면
  지운다("이 단계가 되면 넣는다"는 기억에 의존해 조용히 빠진다). 예외는 넣는 때가 절차에 묶인 둘뿐이다 — 초기화 때
  붙이는 경량 경로 글머리, 훅 등록 블록과 함께 넣는 acceptEdits 구절.
- 덧붙일 때 나갈 것을 함께 정한다 — 넣기만 하는 커밋이 반복되면 그것이 신호다.
- 적어 둔 교훈은 저절로 다음 코드에 옮겨지지 않는다 — 가능하면 컴파일러·테스트·훅으로 강제하고,
  문서는 구조로 강제할 수 없는 것에 쓴다. 수동 등록부에는 대조 테스트를 같은 커밋에."""

BULLET = re.compile(r"^\s*(- |\d+\. )")
TABLE_ROW = re.compile(r"^\s*\|")
TABLE_SEPARATOR = re.compile(r"^\s*\|[\s:\-|]+\|?\s*$")
PLACEHOLDER = re.compile(r"<[^<>\n]+>")


def _body(text: str) -> list[str]:
    """초기화 블록 뒤의 줄들. 표시가 없으면 전체."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if INIT_END_MARKER in line:
            return lines[i + 1:]
    return lines


def _is_rule(lines: list[str], i: int) -> bool:
    line = lines[i]
    if PLACEHOLDER.search(line):
        return False
    if BULLET.match(line):
        return True
    if TABLE_ROW.match(line) and not TABLE_SEPARATOR.match(line):
        # 머리행 = 바로 다음 줄이 구분행인 표 행
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        return not TABLE_SEPARATOR.match(nxt)
    return False


def rule_lines(text: str) -> list[str]:
    """규칙으로 세는 줄만 돌려준다. 테스트가 이 함수를 직접 부른다."""
    lines = _body(text)
    return [line for i, line in enumerate(lines) if _is_rule(lines, i)]


def expiry_lines(text: str) -> list[str]:
    """만료 표시가 붙은 줄(초기화 블록 뒤). 글머리가 아닌 이어지는 줄에도 붙으므로 전 줄을 훑는다."""
    return [line.strip() for line in _body(text) if EXPIRY_MARKER in line]


def size(text: str) -> tuple[int, int]:
    """(줄 수, 글자 수) — 초기화 블록 뒤. 개수가 못 재는 것을 본다: 글머리 밖 문단과 글머리에 붙여 넣은 문장."""
    lines = _body(text)
    return len(lines), sum(len(line) for line in lines)


def section_sizes(text: str) -> list[tuple[str, int]]:
    """(절 제목, 줄 수) — `## ` 제목마다, 제목 줄 포함. 첫 `## ` 앞은 "(머리말)"(있을 때만). `###`는 위 절에 든다.

    이관 ⑤("특정 시점에만 읽는 절")의 후보를 고르는 근거다. 합은 `size()`의 줄 수와 같아야 한다.
    """
    out: list[tuple[str, int]] = []
    title, count = "(머리말)", 0
    for line in _body(text):
        if line.startswith("## "):
            if count:
                out.append((title, count))
            title, count = line[3:].strip(), 0
        count += 1
    if count:
        out.append((title, count))
    return out


def longest_rules(text: str, top: int = 3) -> list[tuple[int, str]]:
    """(글자 수, 첫 줄) 긴 순서로 top개. 규칙 하나 = 그 줄 + 들여 쓴 이어지는 줄.

    글머리 하나에 지시를 여러 개 붙이면 개수는 그대로다 — 그것이 여기서 드러난다.
    """
    lines = _body(text)
    items: list[tuple[int, str]] = []
    current: list[str] | None = None
    for i, line in enumerate(lines):
        if _is_rule(lines, i):
            if current:
                items.append((sum(len(part.strip()) for part in current), current[0].strip()))
            current = [line]
        elif current is not None and line.strip() and line[:1].isspace() and not BULLET.match(line):
            current.append(line)
        else:
            # 빈 줄·제목·들여 쓰지 않은 본문·플레이스홀더 글머리 — 앞 규칙이 여기서 끝난다
            if current:
                items.append((sum(len(part.strip()) for part in current), current[0].strip()))
            current = None
    if current:
        items.append((sum(len(part.strip()) for part in current), current[0].strip()))
    return sorted(items, key=lambda it: -it[0])[:top]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path", nargs="?", default=str(ROOT / "CLAUDE.md"))
    ap.add_argument("--cap", type=int, default=DEFAULT_CAP)
    ap.add_argument("--guide", action="store_true", help="규칙을 넣고 빼는 원칙까지 출력")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # parse_args 앞 — --help도 cp949에서 죽지 않게
    args = ap.parse_args()

    path = Path(args.path)
    if not path.exists():
        raise SystemExit(f"파일이 없다: {path}")
    text = path.read_text(encoding="utf-8")
    n = len(rule_lines(text))
    if n == 0:
        # 0건은 '깨끗함'이 아니라 실패다 — 형식이 바뀌었거나 엉뚱한 파일을 본 것이다.
        raise SystemExit(f"★ 규칙을 한 건도 세지 못했다: {path}")

    n_lines, n_chars = size(text)
    over_rules, over_lines = n > args.cap, n_lines >= LINE_CAP
    verdict = {True: "초과 — 이관할 것", False: "이내"}
    print(f"[{path.name}] 규칙 {n}개 / 상한 {args.cap}개 → {verdict[over_rules]}")
    print(f"  {n_lines}줄 / 상한 {LINE_CAP}줄 미만 → {verdict[over_lines]} · {n_chars:,}자(참고값)")
    print("  절별 줄 수(특정 시점에만 읽는 절이 길면 --guide 이관 ⑤ 후보):")
    for title, count in section_sizes(text):
        print(f"    {count:4d}줄  {title[:50]}")
    print("  가장 긴 규칙(글머리에 붙여 넣으면 개수는 그대로다):")
    for chars, first in longest_rules(text):
        print(f"    {chars:5d}자  {first[:50]}")
    expiring = expiry_lines(text)
    if expiring:
        print(f"  만료 표시 {len(expiring)}개 — 조건이 채워졌으면 그 문장을 지운다:")
        for line in expiring:
            print(f"    {line}")
    over = over_rules or over_lines
    if args.guide or over:
        print(GUIDE)
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main())
