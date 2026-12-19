"""`settings.json`의 훅 등록과 `.claude/hooks/` 파일이 서로 어긋나지 않는지 검증한다.

**이 테스트의 존재 이유**: 훅 하나는 파일·settings.json 항목·테스트 세 곳이다. 손으로 넣고 빼면 한 곳이 남는다.
  - 등록만 남으면: 하네스가 없는 파일을 부른다 → python이 "can't open file"로 **exit 2**를 내고, exit 2는 훅의
    차단 신호라 **모든 셸 호출이 막힌다**(2026-12-06 이 테스트의 변이 확인 중 실측 — 등록 하나를 없는 파일로 바꾸자
    다음 PowerShell 호출이 훅 오류로 막혔다).
  - 파일만 남으면: 등록이 없어 한 번도 안 돈다 → 있는 줄 아는 훅이 죽어 있다.
둘 다 조용한 실패다 — 그래서 대조한다(CLAUDE.md 불변 규칙 "손으로 만든 데이터에는 자동 검증").

**선택형 훅(`OPT_IN`)은 등록이 없어도 된다**(2026-12-19): 호출 형태 차단 5종은 등록하지 않은 채 출고하고, 권한 모드가
acceptEdits인 프로젝트만 등록한다(CLAUDE.md 초기화 5번, `노하우_승인_대기_최소화.md` §6). auto 프로젝트는 파일을 지운다.
등록했는데 파일이 없는 쪽은 선택형이어도 그대로 잡는다 — 전면 차단은 어느 훅이든 같다. 선택형을 하나라도 등록했으면
남은 선택형 파일의 등록 누락도 잡는다(등록 블록을 붙이다 한 줄 빠뜨린 "죽은 훅").

실행: python -m pytest tests/test_hook_registration.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".claude" / "hooks"
SETTINGS = ROOT / ".claude" / "settings.json"
OPT_IN_GUIDE = ROOT / "docs" / "playbooks" / "노하우_승인_대기_최소화.md"
HOOK_FILE = re.compile(r"\.claude/hooks/([\w.-]+\.py)")
# 훅이 아니라 훅들이 import하는 공용 모듈 — 등록 대상이 아니다
LIBRARIES = {"hook_io.py"}
# 선택형 — 등록 없이 출고한다. acceptEdits 프로젝트만 등록한다(머리말)
OPT_IN = {
    "no_output_filter.py",
    "no_targeted_flutter_test.py",
    "no_inline_python.py",
    "no_scratchpad_path.py",
    "no_shell_file_write.py",
}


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


def mismatches(registered: list[str], files: set[str]) -> tuple[list[str], list[str]]:
    """(등록됐는데 파일이 없는 것, 파일은 있는데 등록이 없는 것).

    선택형은 **하나도 등록하지 않았을 때만**(auto·출고 상태) 뒤쪽에서 뺀다. 하나라도 등록했으면(acceptEdits) 남아 있는
    선택형 파일은 전부 등록돼 있어야 한다 — 안 쓰는 선택형은 파일째 지우기 때문이다."""
    missing_file = sorted(set(registered) - files)
    unregistered = files - set(registered)
    if not OPT_IN & set(registered):
        unregistered -= OPT_IN
    return missing_file, sorted(unregistered)


def test_선택형_훅은_등록이_없어도_어긋남이_아니다():
    assert mismatches(["a.py"], {"a.py", "no_output_filter.py"}) == ([], [])


def test_선택형을_하나라도_등록했으면_남은_선택형_파일의_등록_누락을_잡는다():
    """acceptEdits 프로젝트가 등록 블록을 붙이다 한 줄을 빠뜨린 경우 — 안 쓰는 선택형은 파일째 지우므로 남은 파일은 전부 등록돼야 한다."""
    registered = ["a.py", "no_output_filter.py"]
    files = {"a.py", "no_output_filter.py", "no_inline_python.py"}
    assert mismatches(registered, files) == ([], ["no_inline_python.py"])


def test_선택형이_아닌_훅은_등록이_없으면_잡는다():
    assert mismatches(["a.py"], {"a.py", "b.py"}) == ([], ["b.py"])


def test_선택형이어도_등록됐는데_파일이_없으면_잡는다():
    assert mismatches(["a.py", "no_output_filter.py"], {"a.py"}) == (["no_output_filter.py"], [])


def test_settings_json의_훅_등록과_훅_파일이_일치한다():
    registered = registered_files(json.loads(SETTINGS.read_text(encoding="utf-8")))
    assert registered, "등록된 훅을 하나도 못 읽었다 — settings.json 형식이 바뀌었는지 확인"
    files = {p.name for p in HOOKS.glob("*.py")} - LIBRARIES
    missing_file, unregistered = mismatches(registered, files)
    assert not missing_file, f"등록됐는데 파일이 없다(exit 2로 모든 셸 호출이 막힌다): {missing_file}"
    assert not unregistered, f"파일은 있는데 등록이 없다(한 번도 안 돈다): {unregistered}"


def test_노하우의_선택형_등록_블록은_선택형_훅_다섯을_정확히_가리킨다():
    """acceptEdits 프로젝트는 노하우 §6의 등록 블록을 settings.json에 붙여 넣는다 — 손으로 적은 블록이라 대조한다.
    이름이 하나라도 틀리면 등록만 있고 파일이 없는 상태가 되어 **모든 셸 호출이 막히고, 그러면 이 테스트도 못 돌린다**
    (머리말의 exit 2). 그래서 붙여 넣기 전인 여기서 잡는다."""
    in_guide = set(HOOK_FILE.findall(OPT_IN_GUIDE.read_text(encoding="utf-8")))
    assert in_guide == OPT_IN, f"노하우 §6 등록 블록과 OPT_IN이 다르다: {sorted(in_guide ^ OPT_IN)}"
