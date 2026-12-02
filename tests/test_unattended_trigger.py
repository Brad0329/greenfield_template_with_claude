"""무인 스킬 안내 훅(`.claude/hooks/unattended_trigger.py`) 검증.

이 훅이 조용히 죽거나 프롬프트를 못 읽으면 "무인으로 진행해"를 듣고도 무인 규칙(브랜치·멈춤·가정 표시)
없이 돈다 — 증상이 없으므로 실제 하네스 조건(cp949 콘솔, 한글이 든 UTF-8 바이트 입력)으로 돌려 본다.

실행: python -m pytest tests/test_unattended_trigger.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "unattended_trigger.py"
sys.path.insert(0, str(HOOK.parent))
from unattended_trigger import NOTICE, notice_for  # noqa: E402


def _run(payload: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "cp949"
    env.pop("PYTHONUTF8", None)
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload.encode("utf-8"), capture_output=True, env=env,
    )


def test_무인이_있으면_안내하고_없으면_말하지_않는다():
    assert notice_for("오늘은 무인으로 진행해") == NOTICE
    assert notice_for("F-003 구현하자") is None


def test_실제_훅이_한글_프롬프트를_읽어_스킬을_가리킨다():
    """(변이 대상) 프롬프트 필드를 못 읽으면 안내가 조용히 사라진다."""
    p = _run(json.dumps({"prompt": "무인으로 Phase 004 진행해"}, ensure_ascii=False))
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    assert p.stdout.decode("ascii").strip(), "안내가 나오지 않았다"
    out = json.loads(p.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "UserPromptSubmit"
    assert "unattended" in out["additionalContext"]


def test_해당_없으면_아무것도_출력하지_않는다():
    p = _run(json.dumps({"prompt": "테스트 돌려"}, ensure_ascii=False))
    assert p.returncode == 0
    assert p.stdout == b""


def test_깨진_입력에도_프롬프트를_막지_않는다():
    p = _run("{깨진 json")
    assert p.returncode == 0
    assert p.stdout == b""


def test_안내가_가리키는_스킬_파일이_실제로_있다():
    # 훅 2개(이 훅·session_context)와 CLAUDE.md가 이 경로를 가리킨다 — 옮기거나 이름을 바꾸면 안내가 허공을 가리킨다.
    skill = ROOT / ".claude" / "skills" / "unattended" / "SKILL.md"
    assert skill.exists()
    assert "name: unattended" in skill.read_text(encoding="utf-8")
