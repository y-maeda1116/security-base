"""検査するワークフローが、確かめられなかったものを成功にしないことを確かめる。

シェルの部分は YAML から取り出して、そのまま bash で動かす。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
SHA = "a" * 40


def _jobs(workflow: str) -> dict[str, Any]:
    jobs: dict[str, Any] = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))["jobs"]
    return jobs


def _step(workflow: str, job: str, name: str) -> dict[str, Any]:
    return next(s for s in _jobs(workflow)[job]["steps"] if s.get("name") == name)


def _bash(script: str, cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["bash", "-e", "-c", script],  # noqa: S607
        cwd=cwd,
        env={"PATH": os.environ["PATH"], "HOME": str(cwd), **env},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


# ---------------------------------------------------------------- SHA のピン留め

PIN = _step("reusable-workflow-lint.yml", "workflow-lint", "Check actions are pinned to a commit SHA")["run"]


def _pin(repo: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    for name, body in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)  # noqa: S607
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)  # noqa: S607
    return _bash(PIN, repo)


@pytest.mark.parametrize(
    ("line", "ok"),
    [
        (f"- uses: a/b@{SHA}", True),
        (f"- uses: a/b@{SHA} # v1.0.0", True),
        (f'- uses: "a/b@{SHA}"', True),
        (f"- {{uses: a/b@{SHA}, with: {{x: 1}}}}", True),
        ("- uses: ./.github/actions/x", True),
        (f"- uses: docker://alpine@sha256:{SHA}", True),
        ("# - uses: a/b@v4", True),
        ('- run: |\n      echo "uses: a/b@v4"', True),
        ("- run: x # note, uses: a/b@v4", True),
        ('- run: |\n      echo { "a": 1, "uses": 2 }', True),
        (f"- uses: >-\n      a/b@{SHA}", True),
        ("- uses: a/b@v4", False),
        (f"- uses: a/b@v4 # {SHA}", False),
        ("- {uses: a/b@v4}", False),
        ("- {name: x, uses: a/b@main}", False),
        (f"- [{{uses: a/b@{SHA}}}, {{uses: a/b@v4}}]", False),
        ('- "uses": a/b@v4', False),
        ("- uses : a/b@v4", False),
        ("- uses: docker://alpine:3", False),
        ("- &x uses: a/b@v4", False),
        ("- {name: x, !!str uses: a/b@v4}", False),
        ("- ? uses\n    : a/b@v4", False),
        ('- "us\\x65s": a/b@v4', False),
        (f"- uses: &x a/b@{SHA}", True),
        ("- {name: &k uses}\n  - *k : a/b@v4", False),
        ("- [", False),  # 読めない YAML
        ("- uses: >-\n    a/b@v4", False),
    ],
)
def test_pin_check(tmp_path: Path, line: str, ok: bool) -> None:
    proc = _pin(tmp_path, {".github/workflows/x.yml": f"steps:\n  {line}\n"})
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    "path", ["action.yml", "sub/action.yaml", ".github/actions/a/b/action.yml", "日本 語/action.yml"]
)
def test_pin_check_covers_every_action_file(tmp_path: Path, path: str) -> None:
    good = {".github/workflows/x.yml": f"- uses: a/b@{SHA}\n"}
    proc = _pin(tmp_path, good | {path: "- uses: a/b@v1\n"})
    assert proc.returncode == 1
    assert f"file={path},line=1" in proc.stdout


@pytest.mark.parametrize(
    ("body", "ok"),
    [
        # 名前を自由に付けられる場所の uses は、Action の指定ではない
        ("on:\n  workflow_call:\n    inputs:\n      uses: {type: string}\n", True),
        ("on:\n  workflow_call:\n    secrets:\n      uses: {required: true}\n", True),
        ("env: {uses: x}\n", True),
        ("jobs: {a: {env: {uses: x}, outputs: {uses: x}}}\n", True),
        ("jobs: {a: {with: {uses: x}, secrets: {uses: x}}}\n", True),
        ("jobs: {a: {strategy: {matrix: {uses: [x], include: [{uses: x}]}}}}\n", True),
        ("jobs: {a: {container: {env: {uses: x}}, services: {uses: {env: {uses: x}}}}}\n", True),
        ("jobs: {a: {steps: [{env: {uses: x}, with: {uses: x}}]}}\n", True),
        ("jobs: {uses: {steps: [{run: x}]}}\n", True),
        ("jobs: {uses: {steps: [{uses: a/b@v4}]}}\n", False),
        ("jobs: {a: {uses: a/b/.github/workflows/x.yml@v4}}\n", False),
        ("jobs: {env: {uses: a/b/.github/workflows/x.yml@v4}}\n", False),
        ("jobs: {with: {steps: [{uses: a/b@v4}]}}\n", False),
        ("jobs: {a: {steps: [{env: {uses: x}, uses: a/b@v4}]}}\n", False),
        ("runs: {steps: [{with: {uses: x}, uses: a/b@v4}]}\n", False),
        # アンカーを付けた値は、エイリアスで step としても使える
        ("env: &x {uses: a/b@v4}\njobs: {a: {steps: [*x]}}\n", False),
        ("jobs: {a: {strategy: {matrix: &x {include: [{uses: a/b@v4}]}}}}\n", False),
    ],
)
def test_pin_check_looks_only_where_actions_are_called(tmp_path: Path, body: str, ok: bool) -> None:
    proc = _pin(tmp_path, {".github/workflows/x.yml": body})
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


def test_pin_check_covers_files_not_added_yet(tmp_path: Path) -> None:
    _pin(tmp_path, {".github/workflows/x.yml": f"- uses: a/b@{SHA}\n"})
    (tmp_path / ".github" / "workflows" / "new.yml").write_text("- uses: a/b@v4\n")
    assert _bash(PIN, tmp_path).returncode == 1


def test_pin_check_fails_when_there_is_nothing_to_check(tmp_path: Path) -> None:
    assert _pin(tmp_path, {"README.md": "x"}).returncode != 0


def test_pin_check_fails_outside_a_repository(tmp_path: Path) -> None:
    assert _bash(PIN, tmp_path, GIT_CEILING_DIRECTORIES=str(tmp_path.parent)).returncode != 0


# ---------------------------------------------------------------- shellcheck の対象

SHELLCHECK = _step("reusable-workflow-lint.yml", "workflow-lint", "Run shellcheck")["run"]


@pytest.mark.parametrize(
    ("target", "dirs", "code", "checked"),
    [
        ("", ["scripts"], 0, "scripts/a.sh"),
        ("", [], 0, ""),  # 既定のままで scripts/ が無いリポジトリは対象外
        ("scripts other", ["scripts", "other"], 0, "scripts/a.sh other/a.sh"),
        ("scriptz", ["scripts"], 1, ""),
        ("scripts othr", ["scripts", "other"], 1, ""),
        (" ", ["scripts"], 1, ""),
    ],
)
def test_shellcheck_target(tmp_path: Path, target: str, dirs: list[str], code: int, checked: str) -> None:
    for d in dirs:
        (tmp_path / d).mkdir()
        (tmp_path / d / "a.sh").write_text("true\n")
    proc = _bash('shellcheck() { echo "checked: $*"; }\n' + SHELLCHECK, tmp_path, SHELLCHECK_TARGET=target)
    assert proc.returncode == code, proc.stdout + proc.stderr
    assert (f"checked: {checked}\n" in proc.stdout) == bool(checked)


# ---------------------------------------------------------------- uv.lock の監査

UV_LOCK = _step("reusable-py-security.yml", "py-security", "Run pip-audit on uv.lock")["run"]
ROOT = '[[package]]\nname = "demo"\nversion = "0.1.0"\nsource = { virtual = "." }\n'
SHA_B = "b" * 40


def _audit_lock(repo: Path, lock: str, exports: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """uv export と pip-audit を置き換える。偽の pip-audit は、一覧を写し、bad==1 があれば失敗する。

    exports の名前は、ルートが root、workspace のメンバーがその名前、extras が extras の名前。
    """
    (repo / "uv.lock").write_text(lock, encoding="utf-8")
    for target, lines in {"root": "", **exports}.items():
        (repo / f"{target}.export").write_text(lines, encoding="utf-8")
    (repo / "pip_audit.py").write_text(
        "import sys\n"
        "body = open(sys.argv[-1]).read()\n"
        "open('audited.txt', 'a').write(body)\n"
        "sys.exit('bad==1' in body.splitlines())\n"
    )
    uv = repo / "bin" / "uv"
    uv.parent.mkdir()
    uv.write_text(
        "#!/usr/bin/env bash\n"
        f"python='{sys.executable}'\n"
        'case "$1 $2" in\n'
        '  "run python") shift 2; exec "$python" "$@" ;;\n'
        '  "run pip-audit") shift 2; exec "$python" pip_audit.py "$@" ;;\n'
        "esac\n"
        "target=root\nwhile [ $# -gt 0 ]; do\n"
        '  case "$1" in --package | --extra | --only-group) target=$2; shift ;; esac\n  shift\ndone\n'
        'cat "$target.export"\n'
    )
    uv.chmod(0o755)
    path = f"{uv.parent}:{os.environ['PATH']}"
    return _bash(UV_LOCK, repo, PATH=path, RUNNER_TEMP=str(repo))


@pytest.mark.parametrize(
    ("extras", "exports", "failed"),
    [
        ("", {}, ""),
        ("a = []\n", {"a": "good==1\n"}, ""),
        ("a = []\nb = []\nc = []\n", {"a": "bad==1\n", "b": "good==1\n", "c": "bad==1\n"}, "demo[a], demo[c]"),
        ("a = []\n", {}, "uv export"),  # 一覧を作れないときも失敗にする
    ],
)
def test_every_extra_is_audited(tmp_path: Path, extras: str, exports: dict[str, str], failed: str) -> None:
    lock = ROOT + (f"[package.optional-dependencies]\n{extras}" if extras else "")
    proc = _audit_lock(tmp_path, lock, exports)
    assert (proc.returncode == 0) == (not failed), proc.stdout + proc.stderr
    if exports:
        assert (tmp_path / "audited.txt").read_text() == "".join(exports.values())
        assert not failed or f"::error::uv.lock の監査に失敗しました: {failed}\n" in proc.stdout


@pytest.mark.parametrize(("line", "ok"), [("bad==1+cpu ; python_version > '3'", True), ("bad==1+cpu", False)])
def test_local_version_is_audited_as_the_public_one(tmp_path: Path, line: str, ok: bool) -> None:
    proc = _audit_lock(tmp_path, ROOT, {"root": f"{line}\n"})
    assert (tmp_path / "audited.txt").read_text() == line.replace("+cpu", "") + "\n"
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


def test_workspace_members_and_their_extras_are_audited(tmp_path: Path) -> None:
    member = (
        '[[package]]\nname = "m"\nversion = "1"\nsource = { editable = "m" }\n[package.optional-dependencies]\nx = []\n'
    )
    other = member.replace('"m"', '"path-dependency"').replace("x =", "y =")
    lock = '[manifest]\nmembers = ["demo", "m"]\n' + ROOT + member + other
    proc = _audit_lock(tmp_path, lock, {"root": "r==1\n", "m": "bad==1\n", "x": "x==1\n"})
    assert (tmp_path / "audited.txt").read_text() == "r==1\nbad==1\nx==1\n", proc.stderr
    assert "::error::uv.lock の監査に失敗しました: m\n" in proc.stdout


def test_every_dependency_group_is_audited(tmp_path: Path) -> None:
    lock = '[manifest]\nmembers = ["m"]\n[manifest.dependency-groups]\ndev = []\ndocs = []\n'
    lock += '[[package]]\nname = "m"\nversion = "1"\nsource = { virtual = "m" }\n'
    lock += "[package.dev-dependencies]\ndev = []\nlint = []\n"
    exports = {"root": "r==1\n", "docs": "bad==1\n", "m": "m==1\n", "dev": "d==1\n", "lint": "bad==1\n"}
    proc = _audit_lock(tmp_path, lock, exports)
    assert (tmp_path / "audited.txt").read_text() == "".join(exports.values()), proc.stderr
    assert "::error::uv.lock の監査に失敗しました: (root):docs, m:lint\n" in proc.stdout


def test_extras_from_git_and_url_are_audited_by_locked_version(tmp_path: Path) -> None:
    git = '[[package]]\nname = "bad"\nversion = "{}"\nsource = {{ git = "https://example.com/bad?rev=x#{}" }}\n'
    url = '[[package]]\nname = "u"\nversion = "3"\nsource = { url = "https://example.com/u-3.whl" }\n'
    lock = ROOT + "[package.optional-dependencies]\na = []\n" + git.format(2, SHA) + git.format(1, SHA_B) + url
    export = (
        f"bad[x] @ git+https://example.com/bad@{SHA_B}\nu @ https://example.com/u-3.whl ; sys_platform == 'linux'\n"
    )
    proc = _audit_lock(tmp_path, lock, {"a": export})
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert (tmp_path / "audited.txt").read_text() == "bad==1\nu==3 ; sys_platform == 'linux'\n"


# ---------------------------------------------------------------- bandit

BANDIT = _step("reusable-py-security.yml", "py-security", "Run bandit")["run"]
FINDING = "eval(input())\n"


def _bandit(repo: Path, target: str) -> subprocess.CompletedProcess[str]:
    # uv run を外し、テストを動かしている環境の bandit を使う
    return _bash('uv() { shift; "$@"; }\n' + BANDIT, repo, BANDIT_TARGET=target, RUNNER_TEMP=str(repo))


@pytest.mark.parametrize(
    ("target", "files", "ok"),
    [
        ("src", {"src/a.py": "x = 1\n"}, True),
        ("src", {"src/a.py": ""}, True),
        ("my src", {"my src/a.py": "x = 1\n"}, True),
        ("srcc", {"src/a.py": "x = 1\n"}, False),
        ("src", {"src/a.txt": "x"}, False),
        ("src", {"src/a.py": "x = 1\n", "src/b.py": "def (:\n"}, False),  # 構文エラーで飛ばされる
        ("src", {"src/a.py": FINDING}, False),
    ],
)
def test_bandit_target(tmp_path: Path, target: str, files: dict[str, str], ok: bool) -> None:
    for name, body in files.items():
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(body)
    proc = _bandit(tmp_path, target)
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


def test_bandit_follows_a_symlinked_target(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "a.py").write_text("x = 1\n")
    (tmp_path / "src").symlink_to("real")
    proc = _bandit(tmp_path, "src")
    assert proc.returncode == 0, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("exclude", "ok"),
    [('exclude_dirs = ["bad.py"]', True), ("", False), ('exclude_dirs = ["src"]', False), ("exclude_dirs = [", False)],
)
def test_bandit_reads_exclusions_from_pyproject(tmp_path: Path, exclude: str, ok: bool) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "src" / "bad.py").write_text("def (:\n")
    (tmp_path / "pyproject.toml").write_text(f"[tool.bandit]\n{exclude}\n")
    proc = _bandit(tmp_path, "src")
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("config", "body", "ok"),
    [
        (None, FINDING, False),
        (None, "x = 1\n", True),
        ("", FINDING, False),
        ("", "x = 1\n", True),
        ('skips = ["B101"]\n[tool.other]\ninclude = ["*.py"]', FINDING, False),
        ('skips = ["B307"]', FINDING, True),
        ('exclude_dirs = ["b.pyw"]', FINDING, True),
        ('include = ["*.py"]', FINDING, True),  # 使う側が決めた対象には従う
    ],
)
def test_bandit_does_not_silently_drop_pyw(tmp_path: Path, config: str | None, body: str, ok: bool) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "src" / "b.pyw").write_text(body)
    if config is not None:
        (tmp_path / "pyproject.toml").write_text(f"[tool.bandit]\n{config}\n")
    proc = _bandit(tmp_path, "src")
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


def test_bandit_exclusion_with_non_ascii_name(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "src" / "日本😀.py").write_text(FINDING)
    (tmp_path / "pyproject.toml").write_text('[tool.bandit]\nexclude_dirs = ["日本😀.py"]\n', encoding="utf-8")
    proc = _bandit(tmp_path, "src")
    assert proc.returncode == 0, proc.stdout + proc.stderr


# ---------------------------------------------------------------- TypeScript


@pytest.mark.parametrize(("name", "ok"), [("npm", True), ("yarn", True), ("yran", False), ("pnpm", False), ("", False)])
def test_package_manager_typo_fails(tmp_path: Path, name: str, ok: bool) -> None:
    script = _step("reusable-ts-security.yml", "ts-security", "Validate package-manager")["run"]
    assert (_bash(script, tmp_path, PACKAGE_MANAGER=name).returncode == 0) == ok


@pytest.mark.parametrize(
    ("yarn_code", "ok"),
    [(0, True), (2, True), (4, True), (7, True), (8, False), (10, False), (16, False), (1, False), (127, False)],
)
def test_yarn_audit_fails_only_for_high_or_unknown(tmp_path: Path, yarn_code: int, ok: bool) -> None:
    script = _step("reusable-ts-security.yml", "ts-security", "Run npm audit")["run"]
    proc = _bash(f"yarn() {{ return {yarn_code}; }}\n{script}", tmp_path, PACKAGE_MANAGER="yarn")
    assert (proc.returncode == 0) == ok


ESLINT = _step("reusable-ts-security.yml", "ts-security", "Run ESLint security check")["run"]
# 本物の代わりに、結果とファイルごとの設定をテストから渡す
ESLINT_STUB = """
import { readFileSync } from "node:fs";
import path from "node:path";
const configs = JSON.parse(readFileSync("configs.json", "utf8"));
export class ESLint {
  constructor({ baseConfig = [] }) {
    // 本物は、末尾が /* の files を「当てはまった」と数えない
    this.all = baseConfig.some((c) => c.files.some((f) => !f.endsWith("/*")));
  }
  async loadFormatter() { return { format: (results) => `FORMATTED ${results.length}` }; }
  async calculateConfigForFile(file) {
    const config = configs[path.basename(file)];
    if (config === "ignored" || (config === "unmatched" && !this.all)) return undefined;
    return { rules: config === "unmatched" ? {} : config };
  }
  // 本物と同じく、どの files にも当てはまらないファイルも true になる
  async isPathIgnored(file) { return (await this.calculateConfigForFile(file)) === undefined; }
}
"""
ON = {"security/detect-eval-with-expression": [2]}


def _eslint(
    repo: Path, configs: dict[str, Any], code: int = 0, manager: str = "npm", unlinted: str = "", target: str = "."
) -> subprocess.CompletedProcess[str]:
    module = repo / "node_modules" / "eslint"
    module.mkdir(parents=True)
    (module / "package.json").write_text('{"name": "eslint", "type": "module", "exports": "./index.js"}')
    (module / "index.js").write_text(ESLINT_STUB, encoding="utf-8")
    (repo / "configs.json").write_text(json.dumps(configs), encoding="utf-8")
    (repo / "results.json").write_text(json.dumps([{"filePath": str(repo / n)} for n in configs if n != unlinted]))
    for name in configs:
        (repo / name).touch()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)  # noqa: S607
    subprocess.run(["git", "add", "--", *configs, "configs.json"], cwd=repo, check=True)  # noqa: S603, S607
    run = f'cp results.json "$RUNNER_TEMP/eslint.json"; return {code}'
    script = f"npx() {{ {run}; }}\nyarn() {{ {run}; }}\n{ESLINT}"
    temp = repo / "tmp"
    temp.mkdir()
    return _bash(script, repo, PACKAGE_MANAGER=manager, ESLINT_CONFIG="", ESLINT_TARGET=target, RUNNER_TEMP=str(temp))


@pytest.mark.parametrize(
    ("configs", "ok"),
    [
        ({"a.ts": ON, "b.mjs": ON}, True),
        ({"a.ts": {"security/detect-new-buffer": ["warn"]}}, True),
        ({"a.ts": ON, "data.json": {}}, True),
        ({"a.ts": ON, "skip.js": "ignored"}, True),
        ({"a.ts": {"no-eval": [2]}}, False),
        ({"a.ts": {"security/detect-new-buffer": [0]}}, False),
        ({"a.ts": {"security/detect-new-buffer": "off"}}, False),
        ({"a.ts": ON, "b.tsx": {}}, False),
        ({"skip.js": "ignored"}, False),
        ({"data.json": {}}, False),
        ({}, False),
    ],
)
@pytest.mark.parametrize("manager", ["npm", "yarn"])
def test_eslint_requires_security_rules_on_every_file(
    tmp_path: Path, configs: dict[str, Any], ok: bool, manager: str
) -> None:
    proc = _eslint(tmp_path, configs, manager=manager)
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr
    assert f"FORMATTED {len(configs)}" in proc.stdout


@pytest.mark.parametrize(("config", "ok"), [(ON, False), ("unmatched", False), ("ignored", True)])
def test_eslint_fails_when_a_tracked_file_was_not_linted(tmp_path: Path, config: Any, ok: bool) -> None:
    proc = _eslint(tmp_path, {"eslint.config.js": ON, "a.ts": config}, unlinted="a.ts")
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("target", "ok"),
    [
        ("eslint.config.js", True),
        ("*.js", True),
        ("eslint.config.js a.ts", False),
        ("eslint.config.js\na.ts\n", False),
        ("*.{js,ts}", False),
        ("typo/", False),
        ("", False),
    ],
)
def test_eslint_target_never_hides_an_unlinted_file(tmp_path: Path, target: str, ok: bool) -> None:
    configs = {"eslint.config.js": ON, "a.ts": "unmatched"}
    proc = _eslint(tmp_path, configs, unlinted="a.ts", target=target)
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize("code", [1, 2, 127])
def test_eslint_failure_is_kept(tmp_path: Path, code: int) -> None:
    proc = _eslint(tmp_path, {"a.ts": ON}, code=code)
    assert proc.returncode == code
    assert ("FORMATTED" in proc.stdout) == (code == 1)  # 指摘は画面に出す


# ---------------------------------------------------------------- 式で決まるもの


def test_cargo_deny_rejects_unknown_sources() -> None:
    step = _step("reusable-rust-security.yml", "rust-security", "Run cargo-deny")
    assert step["with"]["command"].startswith("check -D source-not-allowed ")


@pytest.mark.parametrize("workflow", ["gh-infra-plan.yml", "security-audit-scheduled.yml"])
def test_tracking_issue_closes_only_when_everything_succeeded(workflow: str) -> None:
    jobs = _jobs(workflow)
    notify, close = jobs["notify-on-failure"], jobs["close-on-success"]
    checks = set(jobs) - {"notify-on-failure", "close-on-success"}
    assert set(notify["needs"]) == set(close["needs"]) == checks
    assert "if" not in close  # 既定の success(): needs がすべて成功したときだけ動く
    assert "always()" in notify["if"]
    for result in ("failure", "cancelled", "skipped"):
        assert f"contains(needs.*.result, '{result}')" in notify["if"]


# ---------------------------------------------------------------- 版の既定値と、配らないもの


def test_default_versions_are_written_only_in_reusable_workflows() -> None:
    for path in WORKFLOWS.glob("*.yml"):
        if path.name.startswith("reusable-"):
            continue
        for job in _jobs(path.name).values():
            for step in job.get("steps", []):
                version = str(step.get("with", {}).get("go-version", "${{"))
                assert version.startswith("${{"), f"{path.name}: {step.get('name')}"


def test_workflows_are_never_distributed() -> None:
    config = yaml.safe_load((WORKFLOWS.parent.parent / "tools" / "sync" / "config.yaml").read_text(encoding="utf-8"))
    paths = [f["dst"] for f in config["files"]] + config["delete"]
    assert not [p for p in paths if p.startswith(".github/workflows/")]


# ---------------------------------------------------------------- 見本での確認 (test-reusable.yml)

AS_ACTION = WORKFLOWS.parent.parent / "tests" / "samples" / "as_action.rb"
SAMPLES: list[dict[str, str]] = _jobs("test-reusable.yml")["sample"]["strategy"]["matrix"]["include"]


def _as_action(source: Path, dest: Path, inputs: str = "") -> subprocess.CompletedProcess[str]:
    return _bash(f'ruby "{AS_ACTION}" "{source}" "{dest}"', dest.parent, INPUTS=inputs, LC_ALL="C.UTF-8")


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["name"])
def test_sample_runs_every_step_of_the_workflow(tmp_path: Path, sample: dict[str, str]) -> None:
    name = f"reusable-{sample['workflow']}.yml"
    proc = _as_action(WORKFLOWS / name, tmp_path / "action", sample.get("inputs", ""))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    action = yaml.safe_load((tmp_path / "action" / "action.yml").read_text(encoding="utf-8"))
    steps = [s for s in action["runs"]["steps"] if "name" in s]
    (job,) = _jobs(name).values()
    assert [s["name"] for s in steps] == [s["name"] for s in job["steps"] if s["name"] != "Checkout"]
    if "fails-at" in sample:
        (step,) = [s for s in steps if s["name"] == sample["fails-at"]]
        assert ("finds" in sample) == ("run" in step)  # 出力を読める手順では、何を見つけるかも書く
    for key, value in yaml.safe_load(sample.get("inputs", "{}")).items():
        assert action["inputs"][key]["default"] == value


@pytest.mark.parametrize(
    ("body", "inputs", "ok"),
    [
        ("steps: []", "", True),
        ("steps: []", "a: x", True),
        ("steps: []", "typo: x", False),
        ("{env: {A: b}, steps: []}", "", False),
        ("{defaults: {run: {shell: sh}}, steps: []}", "", False),
        ("steps: []\n  second:\n    steps: []", "", False),
    ],
)
def test_as_action_fails_on_what_it_cannot_copy(tmp_path: Path, body: str, inputs: str, ok: bool) -> None:
    source = tmp_path / "w.yml"
    source.write_text(
        f"name: w\non: {{workflow_call: {{inputs: {{a: {{type: string}}}}}}}}\njobs:\n  first:\n    {body}\n"
    )
    proc = _as_action(source, tmp_path / "action", inputs)
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("expected", "outcome", "reached", "ok"),
    [
        ("done", "success", "done", True),
        ("Run bandit", "failure", "Run bandit", True),
        ("Run bandit", "success", "done", False),
        ("Run bandit", "failure", "Install uv", False),
        ("Run bandit", "failure", None, False),
        ("Run bandit", "cancelled", "Run bandit", False),
        ("done", "failure", "Run bandit", False),
        ("done", "failure", "done", False),
        ("done", "skipped", None, False),
        ("done", "", None, False),
    ],
)
def test_sample_result_must_match_exactly(
    tmp_path: Path, expected: str, outcome: str, reached: str | None, ok: bool
) -> None:
    if reached is not None:
        (tmp_path / "last-step").write_text(reached)
    script = _step("test-reusable.yml", "sample", "Compare with the expected result")["run"]
    proc = _bash(script, tmp_path, EXPECTED=expected, OUTCOME=outcome, RUNNER_TEMP=str(tmp_path))
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(("output", "ok"), [("B307: eval", True), ("bandit: command not found", False), (None, False)])
def test_sample_must_fail_for_the_expected_reason(tmp_path: Path, output: str | None, ok: bool) -> None:
    (tmp_path / "last-step").write_text("Run bandit")
    if output is not None:
        (tmp_path / "last-output").write_text(output)
    script = _step("test-reusable.yml", "sample", "Compare with the expected result")["run"]
    env = {"EXPECTED": "Run bandit", "OUTCOME": "failure", "FINDS": "B307", "RUNNER_TEMP": str(tmp_path)}
    proc = _bash(script, tmp_path, **env)
    assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr


@pytest.mark.parametrize(
    ("body", "code"), [("echo out; echo err >&2", 0), ("echo out; echo err >&2; (exit 3); echo no", 3)]
)
def test_as_action_keeps_the_exit_code_and_output(tmp_path: Path, body: str, code: int) -> None:
    source = tmp_path / "w.yml"
    source.write_text(
        "name: w\non: {workflow_call: {inputs: {}}}\njobs: {a: {steps: [{name: x, run: 'true'}]}}\n", encoding="utf-8"
    )
    assert _as_action(source, tmp_path / "action").returncode == 0
    (tmp_path / "step.sh").write_text(body)
    proc = _bash("bash action/run.sh step.sh", tmp_path, RUNNER_TEMP=str(tmp_path))
    assert (proc.returncode, proc.stdout) == (code, "out\nerr\n")
    assert (tmp_path / "last-output").read_text() == "out\nerr\n"


def test_automerge_does_not_update_the_actions_it_runs() -> None:
    """自動マージのジョブが使う actions/* 以外の Action は、その更新を自動マージの対象から外してある"""
    steps = _jobs("reusable-dependabot-automerge.yml")["automerge"]["steps"]
    actions = [step["uses"].split("@")[0] for step in steps if "uses" in step]
    condition = _jobs("dependabot-automerge.yml")["automerge"]["if"]
    excluded = re.findall(r"!startsWith\(github\.head_ref, '([^']+)'\)", condition)
    assert actions
    for action in actions:
        branch = f"dependabot/github_actions/{action}-9.9.9"
        assert action.startswith("actions/") or any(branch.startswith(prefix) for prefix in excluded), action
