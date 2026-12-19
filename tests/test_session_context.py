"""세션 시작 주입 훅(`.claude/hooks/session_context.py`) 검증.

이 훅은 CLAUDE.md '새 세션 시작 시' 규칙 2개를 대신한다 — 틀린 Phase를 주입하면 다음 세션이
통째로 엉뚱한 Phase에서 시작하므로, 실제 plan.md 모양의 파일로 돌려 본다.

실행: python -m pytest tests/test_session_context.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "session_context.py"
sys.path.insert(0, str(HOOK.parent))
from session_context import DONE_LINE_MAX, build_context  # noqa: E402

PLAN = """# 전체 계획

## Phase 체크리스트

> 가장 위험한 것을 먼저 한다.

- [x] Phase 001: 요구사항 확정 (2026-09-01)
- [x] Phase 002: 프로젝트 세팅 (2026-09-03)
  - [ ] 하위 항목은 Phase 줄이 아니다
- [ ] Phase 003: MVP 코어
- [ ] Phase 004: 검색
- [ ] 운영 단계 전환

## 인계 — 실패한 접근·버린 대안 (다음 세션이 다시 밟지 않도록)

> 생겼을 때 바로 적는다.

- Phase 002: SQLite 잠금 → 원인은 백신 → 예외 경로로 해결
- <Phase 00N: 플레이스홀더>
- Phase 002: A와 B 중 A — B는 오프라인에서 못 쓴다

## 사용자 실테스트 대기
- 실기기에서 저장 후 재시작 —
  이어지는 줄도 싣는다
- <자동화 불가 항목: 플레이스홀더
  플레이스홀더의 둘째 줄>
- 오프라인에서 검색

## 보류 항목
- 이 줄은 실테스트 대기가 아니다
"""


def _project(tmp_path: Path, plan: str | None = PLAN, claude_md: str = "# 프로젝트\n") -> Path:
    (tmp_path / "CLAUDE.md").write_text(claude_md, encoding="utf-8")
    (tmp_path / "work_log").mkdir()
    if plan is not None:
        (tmp_path / "work_log" / "plan.md").write_text(plan, encoding="utf-8")
    return tmp_path


def test_첫_미완료_Phase가_현재_Phase다(tmp_path):
    text = build_context(_project(tmp_path))
    assert "현재 Phase: Phase 003: MVP 코어" in text
    assert "Phase 2/4 완료" in text          # 하위 항목·'운영 단계 전환'은 Phase 줄이 아니다


def test_Phase_줄은_자르지_않고_전부_싣는다(tmp_path):
    text = build_context(_project(tmp_path))
    for n in ("001", "002", "003", "004"):
        assert f"Phase {n}:" in text


def test_완료_항목에_남은_상세는_접으라고_알린다(tmp_path):
    text = build_context(_project(tmp_path))     # PLAN의 Phase 002 아래에 하위 항목 1줄이 있다
    assert "접지 않은 완료 항목 1개(Phase 002 1줄)" in text
    assert "'보류 항목'" in text                  # 남은 일을 옮길 곳까지 말한다 — 그냥 지우면 할 일이 사라진다


def test_진행_중_Phase의_상세와_접힌_완료_Phase는_알리지_않는다(tmp_path):
    plan = PLAN.replace("  - [ ] 하위 항목은 Phase 줄이 아니다\n", "") \
               .replace("- [ ] Phase 003: MVP 코어\n", "- [ ] Phase 003: MVP 코어\n  - [x] 저장\n  - [ ] 목록\n")
    assert "접지 않은" not in build_context(_project(tmp_path, plan=plan))


def test_Phase가_아닌_완료_항목과_굵은_글씨도_센다(tmp_path):
    plan = PLAN.replace("- [x] Phase 002: 프로젝트 세팅", "- [x] **F-061: 예문 지우기** — 완료") \
               .replace("- [ ] Phase 003: MVP 코어", "- [ ] **Phase 003: MVP 코어**")
    text = build_context(_project(tmp_path, plan=plan))
    assert "접지 않은 완료 항목 1개(F-061 1줄)" in text
    assert "현재 Phase: Phase 003" in text


def test_상세를_완료_줄에_몰아_써도_알린다(tmp_path):
    plan = PLAN.replace("  - [ ] 하위 항목은 Phase 줄이 아니다\n", "") \
               .replace("요구사항 확정 (2026-09-01)", "가" * DONE_LINE_MAX)
    assert "접지 않은 완료 항목 1개(Phase 001 한 줄이" in build_context(_project(tmp_path, plan=plan))


def test_인계는_건수와_함께_읽으라고_한다(tmp_path):
    text = build_context(_project(tmp_path))
    assert "인계 2건" in text                # 플레이스홀더 1줄은 세지 않는다
    assert "plan.md '인계' 절을 읽을 것" in text


def test_인계가_비었으면_아무_말_하지_않는다(tmp_path):
    plan = PLAN.replace("- Phase 002: SQLite 잠금 → 원인은 백신 → 예외 경로로 해결\n", "") \
               .replace("- Phase 002: A와 B 중 A — B는 오프라인에서 못 쓴다\n", "")
    assert "★ 인계" not in build_context(_project(tmp_path, plan=plan))


def test_실테스트_대기는_건수와_함께_플레이스홀더를_빼고_싣는다(tmp_path):
    text = build_context(_project(tmp_path))
    assert "사용자 실테스트 대기 2건" in text
    assert "저장 후 재시작 — 이어지는 줄도 싣는다" in text    # 첫 줄에서 조용히 자르지 않는다
    assert "오프라인에서 검색" in text
    assert "플레이스홀더" not in text
    assert "이 줄은 실테스트 대기가 아니다" not in text


UNATTENDED = """
## 결정 대기 — 무인 실행이 멈춘 갈래

> 설명 줄은 세지 않는다.

- F-003 내보내기 형식: CSV / JSON — 추천 CSV
- <F-00N 플레이스홀더>

## 기각된 가정

- A-002: 정렬은 이름순이 아니라 최신순
- A-005: 빈 값은 숨긴다
- <A-00N 플레이스홀더>
"""


def test_결정_대기와_기각된_가정은_건수와_함께_알린다(tmp_path):
    text = build_context(_project(tmp_path, plan=PLAN + UNATTENDED))
    assert "결정 대기 1건" in text
    assert "기각된 가정 2건" in text
    assert "사용자 실테스트 대기 2건" in text    # 이름이 비슷한 절끼리 섞이지 않는다
    assert "플레이스홀더" not in text


def test_결정_대기와_기각이_비었으면_아무_말_하지_않는다(tmp_path):
    text = build_context(_project(tmp_path))
    assert "결정 대기" not in text
    assert "기각된 가정" not in text
    assert "unattended" not in text


SPLIT_EMPTY = """
## 작업 분할 — 누가·어떤 순서로 구현하나 (세팅 Phase 끝에 사용자 승인)

> 설명 줄은 세지 않는다.

- <승인: 날짜 플레이스홀더>
- <F-NNN 플레이스홀더>
"""
SPLIT_DONE = SPLIT_EMPTY + "- 승인: 2026-12-19 이대로\n- F-001 기록 저장 — implementer · 묶음 1\n"


def test_세팅이_끝났는데_작업_분할이_비었으면_승인받으라고_알린다(tmp_path):
    # 분할안은 "Phase 002가 끝나면 보여 준다"는 기억에 기대는 단계다 — 빠져도 증상이 없어 여기서 잡는다.
    text = build_context(_project(tmp_path, plan=PLAN + SPLIT_EMPTY))    # 현재 Phase 003
    assert "작업 분할 미승인" in text
    assert "노하우_구현_위임.md" in text                                   # 절차가 있는 곳을 가리킨다
    assert "플레이스홀더" not in text


def test_작업_분할이_적혀_있으면_알리지_않는다(tmp_path):
    assert "작업 분할" not in build_context(_project(tmp_path, plan=PLAN + SPLIT_DONE))


def test_세팅_Phase가_안_끝났으면_작업_분할을_재촉하지_않는다(tmp_path):
    plan = PLAN.replace("- [x] Phase 002", "- [ ] Phase 002") + SPLIT_EMPTY    # 현재 Phase 002
    assert "작업 분할" not in build_context(_project(tmp_path, plan=plan))


def test_작업_분할_절이_없는_plan은_알리지_않는다(tmp_path):
    # 이 절이 생기기 전에 만든 프로젝트 — 없는 절을 채우라고 하지 않는다.
    assert "작업 분할" not in build_context(_project(tmp_path))


def test_무인_알림이_있으면_스킬을_읽으라고_한다(tmp_path):
    # 무인 규칙은 CLAUDE.md가 아니라 스킬에 있다 — 알림만 내고 절차를 안 가리키면 처리 규칙 없이 손댄다.
    text = build_context(_project(tmp_path, plan=PLAN + UNATTENDED))
    assert "스킬 `unattended`" in text


REQUIREMENTS = """# 요구사항

### F-001: 목록
- **가정** (무인 모드에서만):
  - (가정 A-003) 정렬은 최신순
  - (가정 A-005) 빈 값은 숨긴다
  - <(가정 A-001) 플레이스홀더>

### F-002: 검색
- 설명에서 (가정 A-003)을 다시 언급해도 한 건이다
"""


def _with_docs(tmp_path: Path, plan: str = PLAN, **docs: str) -> Path:
    root = _project(tmp_path, plan=plan)
    (root / "docs").mkdir()
    for name, text in docs.items():
        (root / "docs" / f"{name}.md").write_text(text, encoding="utf-8")
    return root


def test_승인_대기_가정은_번호로_한_번씩_센다(tmp_path):
    text = build_context(_with_docs(tmp_path, REQUIREMENTS=REQUIREMENTS))
    assert "승인 대기 가정 2건(A-003 · A-005)" in text


def test_분할한_요구사항_파일의_가정도_센다(tmp_path):
    text = build_context(_with_docs(
        tmp_path, REQUIREMENTS="# 목차\n", 주문="- **가정**: (가정 A-010) 묶음 배송 없음\n"))
    assert "승인 대기 가정 1건(A-010)" in text


def test_기각된_가정은_승인_대기로_세지_않는다(tmp_path):
    # UNATTENDED가 A-005를 기각했다 — 줄은 되돌릴 때까지 남아 있지만 답은 이미 받았다.
    text = build_context(_with_docs(tmp_path, plan=PLAN + UNATTENDED, REQUIREMENTS=REQUIREMENTS))
    assert "승인 대기 가정 1건(A-003)" in text


def test_승인_대기_가정이_없으면_아무_말_하지_않는다(tmp_path):
    assert "승인 대기 가정" not in build_context(
        _with_docs(tmp_path, REQUIREMENTS="  - <(가정 A-001) 플레이스홀더>\n"))


def test_UTF8이_아닌_문서가_있어도_주입이_죽지_않는다(tmp_path):
    root = _with_docs(tmp_path, REQUIREMENTS=REQUIREMENTS)
    (root / "docs" / "옛문서.md").write_bytes("한글".encode("cp949"))
    assert "승인 대기 가정 2건" in build_context(root)


def test_출고_plan_md에_훅이_찾는_절이_실제로_있다():
    # 절 이름이 어긋나면 훅은 빈 절로 읽고 조용히 넘어간다 — 이름을 실물과 대조한다.
    headings = [l for l in (ROOT / "work_log" / "plan.md").read_text(encoding="utf-8").splitlines()
                if l.startswith("## ")]
    # '보류 항목'은 세지 않지만 접으라는 알림이 옮길 곳으로 가리킨다.
    for title in ("Phase 체크리스트", "인계", "사용자 실테스트 대기", "결정 대기", "기각된 가정", "보류 항목", "작업 분할"):
        assert sum(title in h for h in headings) == 1, title


def test_미초기화_템플릿이면_초기화가_먼저라고만_한다(tmp_path):
    root = _project(tmp_path, claude_md="<!-- ★★★ 템플릿 초기화 모드 ★★★ -->\n")
    text = build_context(root)
    assert "미초기화" in text
    assert "현재 Phase" not in text


def test_plan이_없으면_없다고_알린다(tmp_path):
    assert "plan.md가 없다" in build_context(_project(tmp_path, plan=None))


def test_전부_완료면_현재_Phase를_지어내지_않는다(tmp_path):
    plan = PLAN.replace("- [ ] Phase", "- [x] Phase")
    assert "미완료 Phase가 없다" in build_context(_project(tmp_path, plan=plan))


# ── 원격에 안 올라간 커밋 알림 — 실제 git 저장소로 돌려 본다 ─────────────────────

def _git(root: Path, *args: str) -> None:
    # 전역 설정(서명·작성자 미설정)에 따라 커밋이 실패하지 않게 이 호출에만 값을 준다.
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=root, check=True, capture_output=True,
    )


def _repo(tmp_path: Path, remote: bool) -> Path:
    root = _project(tmp_path)
    _git(root, "init")
    _git(root, "commit", "--allow-empty", "-m", "c1")
    if remote:
        _git(root, "init", "--bare", "_remote.git")
        _git(root, "remote", "add", "origin", "_remote.git")
        _git(root, "push", "origin", "HEAD")
    return root


def test_원격에_안_올라간_커밋은_개수와_함께_알린다(tmp_path):
    root = _repo(tmp_path, remote=True)
    _git(root, "commit", "--allow-empty", "-m", "c2")
    _git(root, "commit", "--allow-empty", "-m", "c3")
    assert "원격에 안 올라간 커밋 2개" in build_context(root)


def test_전부_올라갔으면_알리지_않는다(tmp_path):
    assert "안 올라간" not in build_context(_repo(tmp_path, remote=True))


def test_원격이_없으면_커밋이_있어도_아무_말_하지_않는다(tmp_path):
    # 원격을 안 두는 것은 사용자 선택이다 — 매 세션 경고하면 잔소리가 된다.
    text = build_context(_repo(tmp_path, remote=False))
    assert "원격" not in text
    assert "현재 Phase: Phase 003" in text


def test_plan이_없어도_안_올라간_커밋은_알린다(tmp_path):
    root = _repo(tmp_path, remote=True)
    (root / "work_log" / "plan.md").unlink()
    _git(root, "commit", "--allow-empty", "-m", "c2")
    text = build_context(root)
    assert "plan.md가 없다" in text
    assert "원격에 안 올라간 커밋 1개" in text


# ── 훅을 실제로 돌려 본다 — cp949 콘솔 조건(test_hook_io.py와 같은 이유) ─────────

def test_cp949_콘솔에서도_주입이_ASCII로_나간다():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp949"
    env.pop("PYTHONUTF8", None)
    p = subprocess.run(
        [sys.executable, str(HOOK)],
        input="{}", capture_output=True, text=True, encoding="utf-8", env=env,
    )
    assert p.returncode == 0, f"훅이 죽었다 — 주입이 조용히 사라진다:\n{p.stderr}"
    assert p.stdout.isascii()
    out = json.loads(p.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "SessionStart"
    assert "[session_context]" in out["additionalContext"]   # 할 말이 없어도 한 줄은 낸다
