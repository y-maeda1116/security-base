"""scripts/new-repo.sh が、途中の失敗を隠さず、やりかけの状態も残さないことを確かめる。

gh は偽物に差し替え、security-base の写しと手元の bare リポジトリを相手に動かす。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

FAKE_GH = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_DIR/calls"
case "$*" in
  "extension list") printf '%s\n' "$(<"$STUB_DIR/extensions")" && [ "$FAIL_AT" != extensions ] || exit 1 ;;
  "repo view"*) exit 1 ;;
  "repo list"*) [ "$FAIL_AT" != register ] || exit 1; echo new-repo ;;
  "pr create"*) [ "$FAIL_AT" != pr ] || exit 1 ;;
  *"automated-security-fixes --jq .enabled") [ "$FAIL_AT" != fixes ] && echo true || echo false ;;
  "infra apply"*) [ "$FAIL_AT" != infra ] || exit 1 ;;
esac
"""


GH_INFRA = "gh infra\tbabarot/gh-infra\tv0.23.0\n"


def _git(cwd: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout  # noqa: S603


def _run(
    tmp_path: Path, *, security_ok: bool, fail_at: str = "", extensions: str = GH_INFRA
) -> tuple[subprocess.CompletedProcess[str], Path, str]:
    base = tmp_path / "base"
    for name in ("scripts", "gh-infra"):
        shutil.copytree(ROOT / name, base / name)
    apply = base / "scripts" / "apply-security.sh"
    apply.write_text(f"#!/bin/sh\nexit {0 if security_ok else 1}\n")
    _git(base, "init", "-q", "-b", "main")
    _git(base, "add", "-A")
    _git(base, "commit", "-q", "-m", "init")
    _git(tmp_path, "init", "-q", "--bare", "origin.git")
    _git(base, "remote", "add", "origin", str(tmp_path / "origin.git"))

    stub = tmp_path / "stub"
    stub.mkdir()
    (stub / "extensions").write_text(extensions)
    gh = stub / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    identity = {f"GIT_{who}_{key}": "t@example.com" for who in ("AUTHOR", "COMMITTER") for key in ("NAME", "EMAIL")}
    proc = subprocess.run(  # noqa: S603
        [str(base / "scripts" / "new-repo.sh"), "new-repo", "--template", "py"],
        cwd=base,
        env={
            "PATH": f"{stub}:{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "STUB_DIR": str(stub),
            "FAIL_AT": fail_at,
            "VERIFY_INTERVAL": "0",
            **identity,
        },
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return proc, base, (stub / "calls").read_text()


def test_success(tmp_path: Path) -> None:
    proc, base, calls = _run(tmp_path, security_ok=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Done." in proc.stdout
    assert "- [x] `apply-security.sh`" in calls
    assert _git(base, "status", "--porcelain") == ""


def test_missing_security_setting_is_reported_but_registration_completes(tmp_path: Path) -> None:
    proc, base, calls = _run(tmp_path, security_ok=False)
    assert proc.returncode == 1
    assert "Done." not in proc.stdout
    assert "not enabled on y-maeda1116/new-repo" in proc.stderr
    # 残りの手順は進み、gh-infra の登録は PR になる
    assert "automated-security-fixes" in calls
    assert "pr create" in calls
    assert _git(base, "status", "--porcelain") == ""
    # 適用できていないものを、適用済みと書かない
    assert "- [ ] **脆弱性系の設定に漏れがある**" in calls
    assert "再実行が必要" in _git(base, "log", "-1", "--format=%B")


def test_security_fixes_are_judged_by_the_actual_setting(tmp_path: Path) -> None:
    # 有効化の要求は通るが、読み直すと無効のまま
    proc, _, calls = _run(tmp_path, security_ok=True, fail_at="fixes")
    assert proc.returncode == 1
    assert "- [ ] **脆弱性系の設定に漏れがある**" in calls
    assert "pr create" in calls


def test_gh_infra_is_found_in_a_long_extension_list(tmp_path: Path) -> None:
    # 一致した行の後ろにパイプの容量 (64 KiB) を超える出力を続け、読む側が途中で閉じれば
    # 必ず SIGPIPE になるようにする (pipefail と grep -q の組み合わせで誤判定していた)
    others = "gh other\texample/gh-other\tv1.0.0\n" * 10_000
    proc, _, _ = _run(tmp_path, security_ok=True, extensions=GH_INFRA + others)
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("extensions", "fail_at"),
    [("", ""), ("gh other\texample/gh-other\tv1.0.0\n", ""), (GH_INFRA, "extensions")],
    ids=["none", "other-only", "list-failed"],
)
def test_unconfirmed_gh_infra_stops_before_creating(tmp_path: Path, extensions: str, fail_at: str) -> None:
    proc, _, calls = _run(tmp_path, security_ok=True, fail_at=fail_at, extensions=extensions)
    assert proc.returncode == 1
    assert "gh-infra extension is not installed" in proc.stderr
    assert "repo create" not in calls


@pytest.mark.parametrize("fail_at", ["register", "infra", "pr"])
def test_failure_shows_every_recovery_step(tmp_path: Path, fail_at: str) -> None:
    proc, _, _ = _run(tmp_path, security_ok=True, fail_at=fail_at)
    assert proc.returncode != 0
    assert "WARNING: script failed after creating y-maeda1116/new-repo" in proc.stderr
    for step in ("sync-repos.sh", "gh infra apply", "apply-security.sh", "automated-security-fixes", "chore/register-"):
        assert step in proc.stderr
    assert "Done." not in proc.stdout
