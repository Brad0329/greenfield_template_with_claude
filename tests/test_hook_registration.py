"""`settings.json`의 훅 등록과 `.claude/hooks/` 파일이 서로 어긋나지 않는지 검증한다.

**이 테스트의 존재 이유**: 초기화 때 권한 모드에 따라 차단 훅을 지운다(CLAUDE.md 초기화 5번) — 훅 하나에
파일·settings.json 항목·테스트 세 곳이다. 손으로 지우면 한 곳이 남는다.
  - 등록만 남으면: 하네스가 없는 파일을 부른다 → python이 "can't open file"로 **exit 2**를 내고, exit 2는 훅의
    차단 신호라 **모든 셸 호출이 막힌다**(2026-12-06 이 테스트의 변이 확인 중 실측 — 등록 하나를 없는 파일로 바꾸자
    다음 PowerShell 호출이 훅 오류로 막혔다).
  - 파일만 남으면: 등록이 없어 한 번도 안 돈다 → 있는 줄 아는 훅이 죽어 있다.
둘 다 조용한 실패다 — 그래서 대조한다(CLAUDE.md 불변 규칙 "손으로 만든 데이터에는 자동 검증").

실행: python -m pytest tests/test_hook_registration.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
SETTINGS = ROOT / ".claude" / "settings.json"
HOOK_FILE = re.compile(r"\.claude/hooks/([\w.-]+\.py)")
# 훅이 아니라 훅들이 import하는 공용 모듈 — 등록 대상이 아니다
LIBRARIES = {"hook_io.py"}


def registered_files(settings: dict) -> list[str]:
    """settings.json hooks의 command에서 `.claude/hooks/<파일>.py`를 뽑는다."""
    found = []
    for groups in settings.get("hooks", {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                m = HOOK_FILE.search(hook.get("command", ""))
                if m:
                    found.append(m.group(1))
    return found


def test_등록_추출은_명령_속_경로를_읽는다():
    settings = {"hooks": {"PreToolUse": [{"hooks": [
        {"command": 'python "$CLAUDE_PROJECT_DIR/.claude/hooks/a_b.py"'},
        {"command": "echo 무관"}]}]}}
    assert registered_files(settings) == ["a_b.py"]


def test_settings_json의_훅_등록과_훅_파일이_일치한다():
    registered = registered_files(json.loads(SETTINGS.read_text(encoding="utf-8")))
    assert registered, "등록된 훅을 하나도 못 읽었다 — settings.json 형식이 바뀌었는지 확인"
    files = {p.name for p in HOOKS.glob("*.py")} - LIBRARIES
    missing_file = sorted(set(registered) - files)
    unregistered = sorted(files - set(registered))
    assert not missing_file, f"등록됐는데 파일이 없다(exit 2로 모든 셸 호출이 막힌다): {missing_file}"
    assert not unregistered, f"파일은 있는데 등록이 없다(한 번도 안 돈다): {unregistered}"
