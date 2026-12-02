r"""사용자 프롬프트에 "무인"이 있으면 스킬 `unattended`를 먼저 읽으라고 주입한다 (UserPromptSubmit 훅).

**왜 훅인가**: 무인 모드 규칙은 2026-12-02 CLAUDE.md에서 스킬로 옮겼다(무인을 안 쓰는 세션의 컨텍스트를
매번 먹지 않게). 스킬은 모델이 불러야 로드되는데, "무인으로 진행해"를 듣고도 안 부르면 브랜치·멈춤·가정 표시
규칙 없이 무인이 돈다 — 증상 없이 어긋나는 종류라 기억에 맡기지 않고 주입한다.
결정 대기·기각·승인 대기 가정이 남은 세션은 `session_context.py`가 같은 안내를 낸다.

"무인도"처럼 엉뚱한 낱말에도 걸리지만 안내 한 줄일 뿐이라 막지 않는다 — 놓치는 쪽이 비싸다.
**훅이 고장 나면 프롬프트를 막지 않는다** — 이유를 stderr에 남기고 exit 0.
"""

from __future__ import annotations

import sys

from hook_io import add_context, read_input

KEYWORD = "무인"
NOTICE = ("[unattended_trigger] 프롬프트에 '무인'이 있다 — 무인 작업이면 작업 전에 스킬 `unattended`"
          "(.claude/skills/unattended/SKILL.md)를 읽을 것. 무인이 아닌 말이면 무시한다.")


def notice_for(prompt: str) -> str | None:
    """주입할 문장. 해당 없으면 None. 테스트가 이 함수를 직접 부른다."""
    return NOTICE if KEYWORD in prompt else None


def main() -> int:
    data = read_input("unattended_trigger")
    if data is None:
        return 0
    text = notice_for(str(data.get("prompt") or ""))
    if text:
        add_context("UserPromptSubmit", text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
