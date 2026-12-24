"""scripts/apply-security.sh が、設定の漏れを成功扱いしないことを確かめる。

gh は偽物に差し替える。書き込み (PUT / PATCH) が成功しても失敗しても、
終了コードは「あとで読み直した実際の設定」だけで決まる。
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "apply-security.sh"

# 本物の gh と同じく、HTTP エラーでは本文を標準出力、メッセージを標準エラーに出して 1 で終わる
FAKE_GH = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/calls"
fail() { echo '{"message":"error"}'; echo "gh: error (HTTP $1)" >&2; exit 1; }
state() { sed -n "s/^$1=//p" "$STUB_DIR/state"; }
case "$*" in
  *"--method P"*) [ "$(state write)" = ok ] || fail 403 ;;
  *"--jq .visibility"*) [ -n "$(state visibility)" ] || fail 404; state visibility ;;
  *"/vulnerability-alerts"*) c="$(state vuln)"; [ "$c" = 204 ] || fail "$c" ;;
  *"/private-vulnerability-reporting"*) v="$(state pvr)"; [ "$v" != error ] || fail 500; echo "$v" ;;
  *"secret_scanning.status"*) state scanning ;;
  *"secret_scanning_push_protection.status"*) state push ;;
  *) echo "unexpected: $*" >&2; exit 99 ;;
esac
"""

ALL_ENABLED = {
    "write": "ok",
    "visibility": "public",
    "vuln": "204",
    "pvr": "enabled",
    "scanning": "enabled",
    "push": "enabled",
}


def _run(tmp_path: Path, state: dict[str, str], *args: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    gh = tmp_path / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    (tmp_path / "state").write_text("".join(f"{k}={v}\n" for k, v in state.items()))
    proc = subprocess.run(  # noqa: S603
        [str(SCRIPT), *args, "owner/repo"],
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "STUB_DIR": str(tmp_path),
            "GITHUB_TOKEN": "dummy",
            "VERIFY_INTERVAL": "0",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return proc, (tmp_path / "calls").read_text().splitlines()


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({}, 0),
        ({"write": "ng"}, 0),  # 要求が失敗しても、すでに有効なら成功
        ({"vuln": "404"}, 1),
        ({"vuln": "500"}, 1),  # 確かめられなかったときも成功にしない
        ({"pvr": "disabled"}, 1),
        ({"pvr": "error"}, 1),
        ({"scanning": "disabled"}, 1),
        ({"push": "unavailable"}, 1),
    ],
    ids=json.dumps,
)
def test_public_repo_requires_every_setting(tmp_path: Path, change: dict[str, str], code: int) -> None:
    proc, _ = _run(tmp_path, ALL_ENABLED | change)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert ("Done." in proc.stdout) == (code == 0)
    assert ("NOT ENABLED" in proc.stdout) == (code != 0)
    assert '"message"' not in proc.stdout.split("Configuration Summary")[1]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({}, 0),
        ({"scanning": "enabled", "push": "enabled"}, 0),
        ({"vuln": "404"}, 1),
        ({"scanning": "disabled"}, 1),  # GHAS があって使えるのに無効
        ({"push": "unknown"}, 1),
    ],
    ids=json.dumps,
)
def test_private_repo_tolerates_only_unavailable_features(tmp_path: Path, change: dict[str, str], code: int) -> None:
    state = {"visibility": "private", "pvr": "error", "scanning": "unavailable", "push": "unavailable"}
    proc, calls = _run(tmp_path, ALL_ENABLED | state | change)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert not any("private-vulnerability-reporting" in c for c in calls)


def test_unknown_repo_stops_before_writing(tmp_path: Path) -> None:
    proc, calls = _run(tmp_path, ALL_ENABLED | {"visibility": ""})
    assert proc.returncode != 0
    assert not any("--method" in c for c in calls)


@pytest.mark.parametrize(("change", "code"), [({}, 0), ({"push": "disabled"}, 1), ({"vuln": "500"}, 1)], ids=json.dumps)
def test_dry_run_reports_without_writing(tmp_path: Path, change: dict[str, str], code: int) -> None:
    proc, calls = _run(tmp_path, ALL_ENABLED | change, "--dry-run")
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert ("NOT ENABLED" in proc.stdout) == (code != 0)
    assert calls
    assert not any("--method" in c for c in calls)


def test_unknown_option_stops_before_calling_github(tmp_path: Path) -> None:
    (tmp_path / "calls").touch()
    proc, calls = _run(tmp_path, ALL_ENABLED, "--dryrun")
    assert proc.returncode != 0
    assert calls == []
