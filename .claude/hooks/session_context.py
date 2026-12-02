r"""세션이 시작될 때 plan.md의 현재 Phase·인계 건수·실테스트 대기·결정 대기·기각된 가정과 docs/의 승인 대기 가정을 컨텍스트에 주입한다 (SessionStart 훅).

**왜 훅인가**: "세션을 시작하면 plan.md를 읽는다"는 기억에 의존하는 규칙이고, 어겨도 아무 증상이
없다(구버전 이해로 그냥 구현한다). 주입은 기계적으로 할 수 있으므로 구조로 옮겼다.

**무엇을 주입하나**:
  - plan.md 'Phase 체크리스트'의 최상위 Phase 줄 전부(완료/전체 건수와 함께 — 자르지 않는다)
  - 첫 미완료 Phase = 현재 Phase
  - '인계' 절의 건수(플레이스홀더 제외) — 내용은 싣지 않고 읽으라고만 한다. Phase별 로그 파일을 가리키던
    것을 대신한다: 로그는 "그 번호의 Phase"에서만 가리켜져 다음 Phase 세션이 못 받았다(실프로젝트 실측,
    6개 중 3개가 한 번도 안 읽혔다). plan.md는 매 세션 읽히므로 인계를 거기 둔다.
  - '사용자 실테스트 대기' 절의 항목(플레이스홀더 `<...>` 제외)
  - '결정 대기'·'기각된 가정' 절의 건수(무인 모드) — 절 이름이 plan.md와 어긋나면 조용히 0건이 되므로 테스트가 대조한다
  - docs/ 아래 `(가정 A-번호)`의 번호와 건수(승인 대기) — 지금 체크아웃된 브랜치의 파일만 본다
  - 위 셋(결정 대기·기각·승인 대기 가정) 중 하나라도 있으면 스킬 `unattended`를 읽으라는 한 줄 — 무인 규칙 본문은
    2026-12-02 CLAUDE.md에서 스킬로 옮겼다
  - 원격이 있는데 어느 원격에도 안 올라간 커밋이 있으면 그 개수(PC 고장·분실 시 사라지는 몫).
    **원격이 없으면 아무 말도 하지 않는다** — 원격을 안 두는 것은 초기화 때 사용자가 고른 것이라
    매 세션 되물으면 잔소리가 된다. fetch는 하지 않는다(네트워크 없이 로컬 추적 정보만 본다).
  plan.md 전문을 싣지는 않는다 — 길어지면 매 세션 컨텍스트를 먹는다. 읽으라고 지시만 한다.

**주입하지 않는 경우에도 한 줄은 낸다** — 이 훅의 출력이 세션 첫머리에 안 보이면 훅이 죽은 것이다
(2026-08-22 훅 4종이 cp949로 조용히 죽어 있던 실사례. 죽은 훅과 "할 말이 없는 훅"을 구분한다).
  - 미초기화 템플릿(CLAUDE.md에 초기화 블록이 남아 있음): 초기화가 먼저라고만 알린다
  - plan.md 없음: 없다는 사실을 알린다

**훅이 고장 나면 세션을 막지 않는다** — 이유를 stderr에 남기고 exit 0.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from hook_io import add_context

ROOT = Path(__file__).resolve().parents[2]

INIT_MARKER = "템플릿 초기화 모드"
PHASE_LINE = re.compile(r"^- \[( |x|X)\] (Phase [^\s:]+)(.*)$")
ASSUMPTION_ID = re.compile(r"A-\d+")
ASSUMPTION_LINE = re.compile(r"\(가정 (A-\d+)\)")
HEADING = re.compile(r"^## +(.*)$")
UNATTENDED_SKILL_NOTICE = ("→ 위 결정 대기·가정을 다루기 전에 스킬 `unattended`(.claude/skills/unattended/SKILL.md)를 읽을 것 "
                           "— 기각 처리·가정 표시 절차가 거기 있다.")


def _section(lines: list[str], title_part: str) -> list[str]:
    """`## …title_part…` 절의 본문 줄들. 절이 없으면 빈 목록."""
    body: list[str] = []
    inside = False
    for line in lines:
        m = HEADING.match(line)
        if m:
            if inside:
                break
            inside = title_part in m.group(1)
            continue
        if inside:
            body.append(line)
    return body


def _items(lines: list[str], title_part: str) -> list[str]:
    """그 절의 글머리 항목. 안 채운 플레이스홀더(`- <...>`)는 뺀다."""
    return [l for l in _section(lines, title_part)
            if l.lstrip().startswith("-") and not l.lstrip().startswith("- <")]


def _pending_assumptions(root: Path, rejected: list[str]) -> list[str]:
    """docs/ 아래 `(가정 A-번호)` 줄의 번호(중복 제거). 플레이스홀더와 이미 기각된 번호는 뺀다."""
    # 기각 항목의 첫 번호가 그 항목의 번호다 — 이유 문장에 언급된 다른 번호까지 빼지 않는다.
    skip = {m.group(0) for m in (ASSUMPTION_ID.search(l) for l in rejected) if m}
    found: set[str] = set()
    # 요구사항은 도메인별로 나뉠 수 있어 폴더째 본다. 글자가 깨진 문서 하나로 주입 전체를 잃지 않게 replace.
    for path in (root / "docs").rglob("*.md"):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.lstrip().startswith("- <"):
                found.update(ASSUMPTION_LINE.findall(line))
    return sorted(found - skip)


def _git(root: Path, *args: str) -> str | None:
    """git 출력. 실패하면 이유를 stderr에 남기고 None — 알림 하나 때문에 주입 전체를 버리지 않는다."""
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=5)
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"session_context: git {args[0]} 실행 실패 ({e})", file=sys.stderr)
        return None
    if p.returncode != 0:
        print(f"session_context: git {args[0]} 실패 (exit {p.returncode}) {p.stderr.strip()}", file=sys.stderr)
        return None
    return p.stdout.strip()


def _unpushed_notice(root: Path) -> str | None:
    """원격이 있는데 어느 원격에도 없는 커밋이 있으면 알림 한 줄. 그 외에는 None."""
    if not (root / ".git").exists():
        return None
    if not _git(root, "remote"):
        return None  # 원격 없음은 사용자 결정이다 — 되묻지 않는다
    count = _git(root, "rev-list", "--count", "HEAD", "--not", "--remotes")
    if not count or count == "0":
        return None
    return f"★ 원격에 안 올라간 커밋 {count}개 — 이 PC에만 있다(고장·분실 시 사라진다). 사용자에게 알릴 것."


def build_context(root: Path) -> str:
    """주입할 문장을 만든다. 테스트가 이 함수를 직접 부른다."""
    claude_md = root / "CLAUDE.md"
    if claude_md.exists() and INIT_MARKER in claude_md.read_text(encoding="utf-8"):
        return "[session_context] 미초기화 템플릿이다 — CLAUDE.md 초기화 체크리스트가 먼저다. plan.md 주입은 생략한다."

    unpushed = _unpushed_notice(root)
    tail = [unpushed] if unpushed else []

    plan = root / "work_log" / "plan.md"
    if not plan.exists():
        return "\n".join(["[session_context] work_log/plan.md가 없다 — 현재 Phase를 알 수 없다. 사용자에게 확인할 것.", *tail])

    lines = plan.read_text(encoding="utf-8").splitlines()

    phases = [m for m in (PHASE_LINE.match(l) for l in _section(lines, "Phase 체크리스트")) if m]
    done = sum(1 for m in phases if m.group(1).lower() == "x")
    current = next((m for m in phases if m.group(1) == " "), None)

    out = ["[session_context] work_log/plan.md 요약 — 작업 전에 plan.md 전문을 Read로 읽을 것."]
    out.append(f"Phase {done}/{len(phases)} 완료:")
    out += [f"  {m.group(0)}" for m in phases]

    if current is None:
        out.append("현재 Phase: 미완료 Phase가 없다 — 다음 단계를 사용자에게 확인할 것.")
    else:
        out.append(f"현재 Phase: {current.group(2)}{current.group(3)}")

    handover = _items(lines, "인계")
    if handover:
        out.append(f"★ 인계 {len(handover)}건 — plan.md '인계' 절을 읽을 것(실패한 접근·버린 대안. 다시 밟지 않는다).")

    waiting = _items(lines, "사용자 실테스트 대기")
    if waiting:
        out.append(f"사용자 실테스트 대기 {len(waiting)}건 — 확인 전 완료 선언 금지:")
        out += [f"  {l.strip()}" for l in waiting]

    pending = _items(lines, "결정 대기")
    if pending:
        out.append(f"★ 결정 대기 {len(pending)}건 — 무인 실행이 멈춘 갈래다. plan.md '결정 대기' 절을 읽을 것. 무인이 아니면 사용자에게 묻고, 무인이면 그 갈래를 건드리지 않는다.")

    rejected = _items(lines, "기각된 가정")
    if rejected:
        out.append(f"★ 기각된 가정 {len(rejected)}건 — 무인 실행이면 첫 작업으로 되돌린다. "
                   "무인이 아니면 지금 처리할지 사용자에게 물을 것.")

    assumed = _pending_assumptions(root, rejected)
    if assumed:
        out.append(f"★ 승인 대기 가정 {len(assumed)}건({' · '.join(assumed)}) — 남아 있는 기능·Phase는 완료가 아니다. "
                   "무인이 아니면 승인·기각을 사용자에게 물을 것.")

    if pending or rejected or assumed:
        # 무인 규칙은 2026-12-02 CLAUDE.md에서 스킬로 옮겼다 — 위 알림을 처리하는 절차가 거기 있다.
        out.append(UNATTENDED_SKILL_NOTICE)

    out += tail
    return "\n".join(out)


def main() -> int:
    try:
        text = build_context(ROOT)
    except Exception as e:
        # 주입 실패로 세션을 막지 않는다. 조용히 넘기지 않고 이유를 남긴다.
        print(f"session_context: plan.md·docs 요약을 만들지 못했다 ({e})", file=sys.stderr)
        return 0
    add_context("SessionStart", text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
