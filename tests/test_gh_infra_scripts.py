"""gh-infra/ のスクリプトが、失敗を成功と取り違えず、今あるファイルを壊さないことを確かめる。

gh は偽物に差し替え、gh-infra/ の写しを相手に動かす。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

FAKE_GH = r"""#!/usr/bin/env bash
case "$*" in
  "repo list"*) cat "$STUB_DIR/repos"; exit "$(<"$STUB_DIR/list_code")" ;;
  "infra import o/bad") echo "partial"; echo "HTTP 401" >&2; exit 1 ;;
  "infra import o/empty") ;;
  "infra import"*) echo "imported: $3" ;;
  "infra validate"*) ;;
esac
"""

REPOS_YAML = """defaults:
  spec:
    labels:
      - name: bug
repositories:
  - name: a
  - name: b
"""


def _run(
    tmp_path: Path, script: str, *args: str, repos: str = "", list_code: int = 0
) -> subprocess.CompletedProcess[str]:
    gh = tmp_path / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    (tmp_path / "repos").write_text(repos)
    (tmp_path / "list_code").write_text(str(list_code))
    shutil.copy(ROOT / "gh-infra" / script, tmp_path / "gh-infra" / script)
    return subprocess.run(  # noqa: S603
        [str(tmp_path / "gh-infra" / script), *args],
        cwd=tmp_path,
        env={"PATH": f"{tmp_path}:{os.environ['PATH']}", "STUB_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.fixture
def infra(tmp_path: Path) -> Path:
    path = tmp_path / "gh-infra"
    (path / "y-maeda1116").mkdir(parents=True)
    (path / "y-maeda1116" / "repos.yaml").write_text(REPOS_YAML)
    (path / "targets.txt").write_text("y-maeda1116/a\ny-maeda1116/b\n")
    return path


@pytest.mark.parametrize(
    ("repos", "list_code", "code", "message"),
    [
        ("a\nb\nsecurity-base\n", 0, 0, "All public repositories are registered."),
        ("a\nb\nnew\nsecurity-base\n", 0, 1, "new"),
        ("a\nb\nbug\nsecurity-base\n", 0, 1, "bug"),  # ラベルと同じ名前でも見落とさない
        ("a\nsecurity-base\n", 0, 1, "Registered but not listed"),
        ("", 0, 1, "Registered but not listed"),
        ("a\nb\nsecurity-base\n", 1, 1, ""),  # 一覧の取得に失敗
    ],
)
def test_check_compares_both_ways_without_writing(
    tmp_path: Path, infra: Path, repos: str, list_code: int, code: int, message: str
) -> None:
    proc = _run(tmp_path, "sync-repos.sh", "--check", repos=repos, list_code=list_code)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert message in proc.stdout
    assert (infra / "y-maeda1116" / "repos.yaml").read_text() == REPOS_YAML
    assert (infra / "targets.txt").read_text() == "y-maeda1116/a\ny-maeda1116/b\n"


def test_unknown_option_does_not_write(tmp_path: Path, infra: Path) -> None:
    proc = _run(tmp_path, "sync-repos.sh", "--chekc", repos="new\n")
    assert proc.returncode == 2
    assert (infra / "y-maeda1116" / "repos.yaml").read_text() == REPOS_YAML


def test_sync_registers_new_repositories(tmp_path: Path, infra: Path) -> None:
    proc = _run(tmp_path, "sync-repos.sh", repos="a\nb\nnew\nsecurity-base\n")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (infra / "y-maeda1116" / "repos.yaml").read_text().endswith("\n  - name: new\n")
    assert "y-maeda1116/new\n" in (infra / "targets.txt").read_text()


@pytest.mark.parametrize(("repos", "list_code"), [("", 1), ("o/partial\n", 1), ("", 0)])
def test_repo_list_is_kept_when_it_cannot_be_read(tmp_path: Path, infra: Path, repos: str, list_code: int) -> None:
    proc = _run(tmp_path, "get-repo-list.sh", repos=repos, list_code=list_code)
    assert proc.returncode != 0
    assert (infra / "targets.txt").read_text() == "y-maeda1116/a\ny-maeda1116/b\n"


def test_repo_list_is_replaced(tmp_path: Path, infra: Path) -> None:
    assert _run(tmp_path, "get-repo-list.sh", repos="o/b\no/a\n").returncode == 0
    assert (infra / "targets.txt").read_text() == "o/a\no/b\n"


def test_import_keeps_existing_files_on_failure_and_continues(tmp_path: Path, infra: Path) -> None:
    (infra / "o").mkdir()
    (infra / "o" / "bad.yaml").write_text("keep\n")
    (infra / "targets.txt").write_text("o/bad\r\no/empty\n\no/good")  # CRLF・空行・末尾の改行なし
    proc = _run(tmp_path, "gh-infra-import.sh")
    assert proc.returncode == 1
    assert "failed to import: o/bad o/empty" in proc.stderr
    assert (infra / "o" / "bad.yaml").read_text() == "keep\n"
    assert not (infra / "o" / "empty.yaml").exists()
    assert (infra / "o" / "good.yaml").read_text() == "imported: o/good\n"


@pytest.mark.parametrize(("targets", "code"), [("o/good\n", 0), ("", 1), ("\n", 1)])
def test_import_exit_code(tmp_path: Path, infra: Path, targets: str, code: int) -> None:
    (infra / "targets.txt").write_text(targets)
    assert _run(tmp_path, "gh-infra-import.sh").returncode == code
