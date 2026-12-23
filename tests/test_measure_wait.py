"""벽시계 측정기(`scripts/measure_wait.py`) 검증.

**이 스크립트의 위험은 죽는 것이 아니라 그럴듯하게 틀리는 것이다** — 자매 스크립트
(`measure_approvals.py`)와 같은 성질이다. 짝을 잘못 맞추거나 조용히 빠뜨려도 표는 정상으로
보이고, **"승인 대기가 없다"는 거짓 결론**이 나온다. 그래서 짝짓기 규칙을 직접 잰다.

특히 지키는 것:
  ① `tool_use`↔`tool_result`를 **id로** 짝짓는다 (순서로 짝지으면 병렬 호출에서 뒤섞인다)
  ② 짝이 없는 `tool_use`는 **버린다** (세션이 중간에 끊기면 마지막 호출이 그렇다)
  ③ 재는 도구만 본다 (Read·Grep까지 세면 합계가 부풀려져 비율이 뭉개진다)
  ④ 한 응답에 묶인 호출에서 **남의 시간을 뺀다** — 앞 호출이 도는 시간, 나머지 호출을 써 내려간 시간
     (그대로 재면 승인 창이 없었는데도 '확인 대기 의심'으로 찍힌다)

실행: python -m pytest tests/test_measure_wait.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from measure_wait import measure  # noqa: E402


def _use(tool_id: str, ts: str, name: str = "PowerShell", response: str | None = None, **payload) -> dict:
    """`response`가 같은 호출은 한 응답에 묶여 나온 것이다(트랜스크립트의 `message.id`)."""
    return {
        "timestamp": ts,
        "message": {
            **({"id": response} if response else {}),
            "content": [
                {"type": "tool_use", "id": tool_id, "name": name, "input": payload}
            ],
        },
    }


def _result(tool_id: str, ts: str) -> dict:
    return {
        "timestamp": ts,
        "message": {"content": [{"type": "tool_result", "tool_use_id": tool_id}]},
    }


def _session(tmp_path: Path, events: list[dict]) -> list[Path]:
    p = tmp_path / "s.jsonl"
    p.write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8"
    )
    return [p]


def test_간격을_초로_돌려준다(tmp_path):
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", command="git status"),
                _result("a", "2026-08-20T10:00:30.500Z"),
            ],
        )
    )
    assert rows == [(30.5, "PowerShell", "git status")]


def test_짝은_순서가_아니라_id로_맞춘다(tmp_path):
    """★ 순서로 짝지으면 **긴 대기가 짧은 호출에 붙어** 원인을 엉뚱한 곳으로 보낸다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", command="느린 것"),
                _use("b", "2026-08-20T10:00:01.000Z", command="빠른 것"),
                _result("b", "2026-08-20T10:00:02.000Z"),  # b가 먼저 끝난다
                _result("a", "2026-08-20T10:00:40.000Z"),
            ],
        )
    )
    assert dict((cmd, sec) for sec, _, cmd in rows) == {"느린 것": 40.0, "빠른 것": 1.0}


def test_짝이_없는_호출은_버린다(tmp_path):
    """세션이 중간에 끊기면 마지막 `tool_use`에 결과가 없다. 0초로 세면 안 된다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", command="끝난 것"),
                _result("a", "2026-08-20T10:00:05.000Z"),
                _use("b", "2026-08-20T10:00:06.000Z", command="안 끝난 것"),
            ],
        )
    )
    assert [cmd for _, _, cmd in rows] == ["끝난 것"]


def test_재는_도구만_본다(tmp_path):
    """Read·Grep까지 세면 합계가 부풀려져 '느린 것의 비율'이 뭉개진다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", name="Read", file_path="x.md"),
                _result("a", "2026-08-20T10:00:09.000Z"),
                _use("b", "2026-08-20T10:00:10.000Z", name="Bash", command="ls"),
                _result("b", "2026-08-20T10:00:11.000Z"),
            ],
        )
    )
    assert [tool for _, tool, _ in rows] == ["Bash"]


def test_Write는_본다(tmp_path):
    """보호 디렉토리에 쓸 때 확인을 물어 **실측 137초**가 나온 적이 있다(`.git/`)."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", name="Write", file_path="a.txt"),
                _result("a", "2026-08-20T10:02:00.000Z"),
            ],
        )
    )
    assert rows == [(120.0, "Write", "a.txt")]


def test_명령의_줄바꿈을_한_줄로_눕힌다(tmp_path):
    """여러 줄 명령이 표를 깨뜨리면 느린 순 목록을 못 읽는다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-08-20T10:00:00.000Z", command="git commit \\\n  -F x"),
                _result("a", "2026-08-20T10:00:01.000Z"),
            ],
        )
    )
    assert "\n" not in rows[0][2]


def test_깨진_줄이_있어도_나머지를_센다(tmp_path):
    """트랜스크립트를 쓰는 중이면 마지막 줄이 잘려 있을 수 있다."""
    p = tmp_path / "s.jsonl"
    p.write_text(
        json.dumps(_use("a", "2026-08-20T10:00:00.000Z", command="ls"))
        + "\n"
        + json.dumps(_result("a", "2026-08-20T10:00:03.000Z"))
        + '\n{"timestamp": "2026-08-2',
        encoding="utf-8",
    )
    assert measure([p]) == [(3.0, "PowerShell", "ls")]


def test_묶음의_뒤_호출은_앞_호출이_끝난_때부터_잰다(tmp_path):
    """★ 한 응답에 묶인 호출은 차례로 돈다 — 불린 때부터 재면 **앞 명령의 시간이 '확인 대기 의심'이 된다**.

    findchem 2026-09-15: `Write` 137초는 승인 창이 아니라 같은 묶음 앞의 `flutter analyze` 131초였다.
    """
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-12-23T10:00:00.000Z", response="r1", command="pytest"),
                _use("b", "2026-12-23T10:00:00.000Z", name="Write", response="r1", file_path="a.txt"),
                _result("a", "2026-12-23T10:00:30.000Z"),
                _result("b", "2026-12-23T10:00:31.000Z"),
            ],
        )
    )
    assert {cmd: sec for sec, _, cmd in rows} == {"pytest": 30.0, "a.txt": 1.0}


def test_앞_호출이_재지_않는_도구여도_기다린_시간은_뺀다(tmp_path):
    """표에는 안 나오는 도구(조사 에이전트·웹 읽기)도 뒤 호출을 기다리게 한다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-12-23T10:00:00.000Z", name="WebFetch", response="r1", url="x"),
                _use("b", "2026-12-23T10:00:00.000Z", name="Bash", response="r1", command="ls"),
                _result("a", "2026-12-23T10:00:30.000Z"),
                _result("b", "2026-12-23T10:00:31.000Z"),
            ],
        )
    )
    assert rows == [(1.0, "Bash", "ls")]


def test_뒤_호출이_먼저_끝나도_앞_호출은_그대로_잰다(tmp_path):
    """나란히 돈 묶음이다. 순서를 안 보고 '먼저 끝난 것'을 빼면 **진짜 느린 앞 호출이 짧아져** 원인이 가려진다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-12-23T10:00:00.000Z", response="r1", command="느린 것"),
                _use("b", "2026-12-23T10:00:00.000Z", response="r1", command="빠른 것"),
                _result("b", "2026-12-23T10:00:02.000Z"),
                _result("a", "2026-12-23T10:00:40.000Z"),
            ],
        )
    )
    assert {cmd: sec for sec, _, cmd in rows} == {"느린 것": 40.0, "빠른 것": 2.0}


def test_이어받은_세션에_다시_담긴_호출은_한_번만_센다(tmp_path):
    """세션을 이어받으면 앞 세션의 호출이 **같은 id·시각으로 새 파일에도** 담긴다 — `--sessions N`이 두 번 세면 합계가 부푼다."""
    events = [
        _use("a", "2026-12-23T10:00:00.000Z", response="r1", command="첫째"),
        _use("b", "2026-12-23T10:00:00.000Z", response="r1", command="둘째"),
        _result("a", "2026-12-23T10:00:05.000Z"),
        _result("b", "2026-12-23T10:00:07.000Z"),
    ]
    for name in ("s1", "s2"):
        (tmp_path / name).mkdir()
    copies = _session(tmp_path / "s1", events) + _session(tmp_path / "s2", events)
    assert [sec for sec, _, _ in measure(copies)] == [5.0, 2.0]


def test_시각_없는_사본_줄이_있어도_호출을_잃지_않는다(tmp_path):
    """★ Claude Code 2.1.304~는 보낸 메시지의 사본을 시각 없는 줄로도 적는다. 사본이 호출을 덮으면 **표에서 말없이 빠진다**."""
    use = _use("a", "2026-12-23T10:00:00.000Z", response="r1", command="pytest")
    copy = {"type": "api-request-blob", "message": {"content": use["message"]["content"]}}
    rows = measure(_session(tmp_path, [use, copy, _result("a", "2026-12-23T10:00:30.000Z")]))
    assert rows == [(30.0, "PowerShell", "pytest")]


def test_나머지_호출을_써_내려간_시간은_첫_호출에서_뺀다(tmp_path):
    """★ 파일 수정은 **응답이 다 나온 뒤에** 돈다 — 불린 때부터 재면 0.2초짜리 첫 수정이 38초로 찍힌다(2026-12-23 실측)."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-12-23T10:00:00.000Z", name="Edit", response="r1", file_path="a.md"),
                _use("b", "2026-12-23T10:00:20.000Z", name="Edit", response="r1", file_path="b.md"),
                _result("a", "2026-12-23T10:00:21.000Z"),
                _result("b", "2026-12-23T10:00:23.000Z"),
            ],
        )
    )
    assert {path: sec for sec, _, path in rows} == {"a.md": 1.0, "b.md": 2.0}


def test_응답이_나오는_중에_끝난_호출은_불린_때부터_잰다(tmp_path):
    """읽기 명령은 응답이 나오는 중에도 돈다. 끝난 뒤의 시각을 시작으로 잡으면 음수가 되고, 느린 호출이 표에서 사라진다."""
    rows = measure(
        _session(
            tmp_path,
            [
                _use("a", "2026-12-23T10:00:00.000Z", name="Bash", response="r1", command="먼저 끝난 것"),
                _result("a", "2026-12-23T10:00:09.000Z"),
                _use("b", "2026-12-23T10:00:20.000Z", name="Bash", response="r1", command="마지막 것"),
                _result("b", "2026-12-23T10:00:21.000Z"),
            ],
        )
    )
    assert {cmd: sec for sec, _, cmd in rows} == {"먼저 끝난 것": 9.0, "마지막 것": 1.0}
