"""규칙 개수·줄 수 측정기(`scripts/count_claude_rules.py`) 검증 + 실제 CLAUDE.md 상한 검사.

마지막 테스트가 이 파일의 존재 이유다 — **실제 CLAUDE.md가 상한을 넘으면 pytest가 빨간불이
된다.** 문서에 적힌 상한은 지켜지지 않았다(15KB 상한을 넘긴 채 커밋된 실사례, 2026-09-05).
구조로 강제한다. 줄 수도 참고값으로만 내던 동안에는 한 번도 200줄 아래로 내려가지 않았다(2026-12-23).

실행: python -m pytest tests/test_count_claude_rules.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from count_claude_rules import (  # noqa: E402
    DEFAULT_CAP, LINE_CAP, ROOT, expiry_lines, longest_rules, rule_lines, section_sizes, size,
)


def _run(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="cp949")
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "count_claude_rules.py"), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def test_글머리와_번호를_센다():
    assert len(rule_lines("- a\n- b\n1. c\n  - d\n본문 줄\n")) == 4


def test_표는_데이터_행만_센다():
    text = "| 게이트 | 도구 |\n|---|---|\n| a | b |\n| c | d |\n"
    assert len(rule_lines(text)) == 2


def test_플레이스홀더_줄은_세지_않는다():
    assert len(rule_lines("- 규칙\n- <여기 채울 것>\n- `<명령>`으로 돌린다\n")) == 1


def test_초기화_블록은_세지_않는다():
    text = "- 초기화 1\n- 초기화 2\n<!-- 초기화 블록 끝 -->\n- 진짜 규칙\n"
    assert rule_lines(text) == ["- 진짜 규칙"]


def test_만료_표시는_이어지는_줄에서도_찾고_초기화_블록은_뺀다():
    text = ("- 초기화 ⏳만료: 이건 빼야 한다\n<!-- 초기화 블록 끝 -->\n"
            "- 규칙\n  ⏳만료: 채워지면 지운다\n본문 ⏳만료: 글머리 아님\n- 모래시계(⏳) 설명 줄\n")
    assert expiry_lines(text) == ["⏳만료: 채워지면 지운다", "본문 ⏳만료: 글머리 아님"]


def test_분량은_초기화_블록을_빼고_잰다():
    text = "- 초기화 줄은 길어도 안 센다\n<!-- 초기화 블록 끝 -->\n- 가나\n본문\n"
    assert size(text) == (2, 6)


def test_절별_줄_수는_머리말까지_빠짐없이_합이_전체와_같다():
    """특정 시점에만 읽는 절을 고르는 근거라 조용히 틀리면 엉뚱한 절을 옮긴다(success_habit은 awk로 쟀다)."""
    text = ("- 초기화\n<!-- 초기화 블록 끝 -->\n머리말\n\n"
            "## 가\n- a\n- b\n\n## 나\n### 하위 절은 위 절에 든다\n- c\n")
    got = section_sizes(text)
    assert got == [("(머리말)", 2), ("가", 4), ("나", 3)]
    assert sum(n for _, n in got) == size(text)[0]


def test_가장_긴_규칙은_이어지는_줄까지_합쳐_잰다():
    """글머리에 문장을 붙여 넣으면 개수는 그대로다 — 길이로만 드러난다."""
    text = ("- 짧다\n"
            "- 길다\n  이어지는 줄 하나\n  이어지는 줄 둘\n"
            "\n  빈 줄 뒤 문단은 앞 규칙에 안 붙는다 — 아주아주아주아주아주아주 긴 문단\n"
            "- 중간쯤 되는 규칙\n")
    got = longest_rules(text, top=2)
    assert [first for _, first in got] == ["- 길다", "- 중간쯤 되는 규칙"]
    assert got[0][0] == len("- 길다") + len("이어지는 줄 하나") + len("이어지는 줄 둘")


def test_상한을_넘으면_넣고_빼는_원칙을_출력한다():
    """CLAUDE.md에서 원칙을 옮겨 왔다 — 넘었을 때 안 보이면 이관 절차가 어디에도 없다."""
    over = _run("--cap", "1")
    assert over.returncode == 1
    assert "넘으면 이관" in over.stdout
    within = _run()
    assert within.returncode == 0
    assert "넘으면 이관" not in within.stdout   # 평소에는 개수만 — --guide를 줄 때만


def test_규칙_개수가_그대로여도_줄_수가_상한에_닿으면_실패한다(tmp_path):
    """상한은 "200줄 미만"이다 — 199줄은 통과하고 200줄은 막는다."""
    for n_lines, code in ((LINE_CAP - 1, 0), (LINE_CAP, 1)):
        path = tmp_path / f"{n_lines}.md"
        path.write_text("- 규칙 하나\n" + "  이어지는 줄\n" * (n_lines - 1), encoding="utf-8")
        got = _run(str(path))
        assert got.returncode == code, got.stdout
        assert ("넘으면 이관" in got.stdout) == bool(code)


def test_실제_CLAUDE_md가_상한_이내다():
    """★ 여기가 게이트다. 빨간불이면 규칙을 더 넣지 말고 이관한다."""
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    n, n_lines = len(rule_lines(text)), size(text)[0]
    how = "`python scripts/count_claude_rules.py --guide`대로 이관할 것"
    assert 0 < n <= DEFAULT_CAP, f"CLAUDE.md 규칙 {n}개 > 상한 {DEFAULT_CAP}개 — {how}"
    assert n_lines < LINE_CAP, f"CLAUDE.md {n_lines}줄 — 상한은 {LINE_CAP}줄 미만이다. {how}"
