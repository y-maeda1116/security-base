"""reusable-dependabot-automerge.yml の判定ロジックに対するプロパティベーステスト。

判定はワークフロー内のシェルにあるため、実装は変えず、YAML から各ステップの run を
取り出して bash で実行する。gh / sleep / date は偽物に差し替える（時計は sleep で進む）。
別途の検証で確かめた性質を、実装そのものに当てる。

守りたい性質:
- 許可した種別 (patch / minor) の更新だけがマージの対象になる。major・不明は対象外
- ほかのチェックに失敗・取り消しが無く、成功が 1 つ以上あり、実行中が無い状態を、
  取得の失敗だけを挟んで続けて 2 回、同じチェックの集まりで見たときだけマージに進む
- 1 回見ただけではマージしない。チェックが無い・スキップだけでもマージしない
- マージは head の SHA を固定して行う
- ほかのマージと重なって断られたときだけ、同じ SHA のまま回数を限ってやり直す
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "reusable-dependabot-automerge.yml"
SELF = "Auto"
START_CLOCK = 1_000_000


def _step_script(name: str) -> str:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for step in data["jobs"]["automerge"]["steps"]:
        if step.get("name") == name:
            return str(step["run"])
    raise AssertionError(f"step not found: {name}")


# gh / sleep / date は bash の関数で差し替える（プロセスを増やさず速くするため）。
# 関数は $(...) の中でも使われるので、状態はファイルに持つ。
PRELUDE = r"""
gh() {
  echo "$*" >> "$STUB_DIR/gh_calls"
  # 1 回の確認で check-runs と status を順に読む。待ち行列の 1 行は「check-runs<TAB>statuses」
  if [ "$1" = "api" ] && [[ "$*" == *"/status?"* ]]; then
    local cur=""
    read -r cur < "$STUB_DIR/current"
    if [ "$cur" = "ERR" ]; then echo "boom" >&2; return 1; fi
    echo "$cur"
    return 0
  fi
  if [ "$1" = "api" ] && [[ "$*" == *"/check-runs?"* ]]; then
    local n=0 line=""
    [ -f "$STUB_DIR/idx" ] && read -r n < "$STUB_DIR/idx"
    mapfile -t -s "$n" -n 1 lines < "$STUB_DIR/queue"
    line="${lines[0]:-}"
    echo $((n + 1)) > "$STUB_DIR/idx"
    if [ -z "$line" ] || [ "$line" = "ERR" ]; then echo "boom" >&2; return 1; fi
    echo "${line#*$'\t'}" > "$STUB_DIR/current"
    echo "${line%%$'\t'*}"
    return 0
  fi
  # マージの結果。待ち行列の 1 行が 1 回分のエラー文で、空行か行が尽きたら成功
  if [ "$1 $2" = "pr merge" ]; then
    local m=0
    [ -f "$STUB_DIR/idx" ] && read -r m < "$STUB_DIR/idx"
    mapfile -t -s "$m" -n 1 lines < "$STUB_DIR/queue"
    echo $((m + 1)) > "$STUB_DIR/idx"
    if [ -n "${lines[0]:-}" ]; then echo "${lines[0]}" >&2; return 1; fi
  fi
  return 0
}
sleep() {
  local c
  read -r c < "$STUB_DIR/clock"
  echo $((c + $1)) > "$STUB_DIR/clock"
}
date() {
  if [ "$1" = "+%s" ]; then
    local c
    read -r c < "$STUB_DIR/clock"
    echo "$c"
  else
    command date "$@"
  fi
}
"""


class Result:
    def __init__(self, code: int, out: str, err: str, polls_used: int, gh_calls: list[str]) -> None:
        self.code = code
        self.out = out
        self.err = err
        self.polls_used = polls_used
        self.gh_calls = gh_calls


def _run(script: str, env: dict[str, str], queue: list[str] | None = None) -> Result:
    with tempfile.TemporaryDirectory() as td:
        stub = Path(td) / "stub"
        stub.mkdir()
        (stub / "clock").write_text(str(START_CLOCK))
        (stub / "queue").write_text("".join(line + "\n" for line in (queue or [])))
        out_file = Path(td) / "github_output"
        out_file.write_text("")
        full_env = {
            "PATH": os.environ["PATH"],
            "STUB_DIR": str(stub),
            "RUNNER_TEMP": td,
            "GITHUB_OUTPUT": str(out_file),
            **env,
        }
        proc = subprocess.run(  # noqa: S603
            [shutil.which("bash") or "bash", "-c", PRELUDE + script],
            env=full_env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        idx = stub / "idx"
        calls = stub / "gh_calls"
        return Result(
            proc.returncode,
            proc.stdout + out_file.read_text(),
            proc.stderr,
            int(idx.read_text()) if idx.exists() else 0,
            calls.read_text().splitlines() if calls.exists() else [],
        )


# ---------------------------------------------------------------- 1. 更新の種別

DECIDE = _step_script("Decide eligibility")
ELIGIBLE_TABLE = {
    ("patch", "version-update:semver-patch"): True,
    ("minor", "version-update:semver-patch"): True,
    ("minor", "version-update:semver-minor"): True,
}
UPDATE_TYPES = st.one_of(
    st.sampled_from(
        [
            "version-update:semver-patch",
            "version-update:semver-minor",
            "version-update:semver-major",
            "",
            "version-update:semver-patch version-update:semver-minor",
            "version-update:semver-minorX",
            "patch",
        ]
    ),
    st.text(alphabet="abc:-", max_size=8),
)


def _decide(max_type: str, update_type: str) -> Result:
    return _run(DECIDE, {"MAX_UPDATE_TYPE": max_type, "UPDATE_TYPE": update_type})


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(max_type=st.sampled_from(["patch", "minor"]), update_type=UPDATE_TYPES)
def test_eligible_matches_spec(max_type: str, update_type: str) -> None:
    r = _decide(max_type, update_type)
    assert r.code == 0
    expected = ELIGIBLE_TABLE.get((max_type, update_type), False)
    assert f"eligible={str(expected).lower()}" in r.out.splitlines()


@settings(max_examples=20, deadline=None)
@given(max_type=st.sampled_from(["patch", "minor"]), update_type=st.sampled_from(["version-update:semver-major", ""]))
def test_major_and_unknown_never_eligible(max_type: str, update_type: str) -> None:
    r = _decide(max_type, update_type)
    assert "eligible=true" not in r.out


@settings(max_examples=15, deadline=None)
@given(max_type=st.text(alphabet="pmajor ", max_size=8).filter(lambda s: s not in ("patch", "minor")))
def test_invalid_max_update_type_stops(max_type: str) -> None:
    r = _decide(max_type, "version-update:semver-patch")
    assert r.code != 0
    assert "eligible=true" not in r.out


# ---------------------------------------------------------------- 2. チェックを待つループ

WAIT = _step_script("Wait for other checks")
BUCKETS = ["pass", "fail", "cancel", "pending", "skipping"]
NAMES = ["ci", "lint", "mac", "win"]
STATUS = "Status"  # check-run ではなくコミットステータスで届くもの
WORKFLOWS = ["CI", "Lint", STATUS, SELF]
RUN_ID = "777"
SELF_NAME = "automerge / Dependabot Auto-merge"
CHECK_RUN = {
    "pass": ("completed", "success"),
    "fail": ("completed", "failure"),
    "cancel": ("completed", "cancelled"),
    "pending": ("in_progress", None),
    "skipping": ("completed", "skipped"),
}
COMMIT_STATUS = {"pass": "success", "fail": "failure", "cancel": "error", "pending": "pending"}

Check = dict[str, str]
Poll = list[Check] | None  # None は gh の取得失敗


def _model(polls: list[Poll]) -> str:
    """別途の検証で使ったモデル (loop) をそのまま書き写したもの。"""
    stable = 0
    prev: list[str] | None = None
    for p in polls:
        if p is None:
            continue
        o = [c for c in p if c["workflow"] != SELF]
        if any(c["bucket"] in ("fail", "cancel") for c in o):
            return "fail"
        if any(c["bucket"] == "pending" for c in o):
            stable, prev = 0, None
            continue
        if not any(c["bucket"] == "pass" for c in o):
            return "fail"
        key = sorted(c["name"] for c in o)
        stable = stable + 1 if prev == key else 1
        if stable >= 2:
            return "merge"
        prev = key
    return "timeout"


def _clean(o: list[Check]) -> bool:
    bs = [c["bucket"] for c in o]
    return not any(b in ("fail", "cancel", "pending") for b in bs) and "pass" in bs


def _check_run(name: str, bucket: str, run_id: str) -> dict[str, str | None]:
    status, conclusion = CHECK_RUN[bucket]
    url = f"https://github.com/o/r/actions/runs/{run_id}/job/1"
    return {"name": name, "status": status, "conclusion": conclusion, "details_url": url}


def _to_line(index: int, poll: Poll) -> str:
    """GitHub の REST API が返す形に直す。

    実行中の自分のチェックは必ず入る。SELF のチェックは、同じ名前で残った前の実行の分として入れる。
    """
    if poll is None:
        # check-runs の取得失敗と、status の取得失敗を交互に試す
        return "ERR" if index % 2 == 0 else json.dumps(_check_run(SELF_NAME, "pending", RUN_ID)) + "\tERR"
    runs = [_check_run(SELF_NAME, "pending", RUN_ID)]
    statuses = []
    for c in poll:
        if c["workflow"] == SELF:
            runs.append(_check_run(SELF_NAME, c["bucket"], "111"))
        elif c["workflow"] == STATUS and c["bucket"] in COMMIT_STATUS:
            statuses.append({"context": c["name"], "state": COMMIT_STATUS[c["bucket"]]})
        else:
            runs.append(_check_run(c["name"], c["bucket"], "222"))
    return " ".join(map(json.dumps, runs)) + "\t" + " ".join(map(json.dumps, statuses))


def _run_wait(polls: list[Poll]) -> tuple[str, Result]:
    queue = [_to_line(i, p) for i, p in enumerate(polls)]
    env = {
        "GH_TOKEN": "x",
        "REPO": "o/r",
        "HEAD_SHA": "a" * 40,
        "RUN_ID": RUN_ID,
        # 取得を使い切ったあとの待ち（取得失敗の連続）が長くならないよう、期限は短めにする
        "TIMEOUT_MINUTES": str(len(polls) // 2 + 2),
    }
    r = _run(WAIT, env, queue)
    if r.code == 0:
        return "merge", r
    if "failed check" in r.out or "成功したチェックがありません" in r.out + r.err:
        return "fail", r
    if "完了しませんでした" in r.out or "取得できないまま" in r.out:
        return "timeout", r
    raise AssertionError(f"unexpected exit {r.code}\nstdout={r.out}\nstderr={r.err}")


def _check(bucket_choices: list[str] | None = None) -> st.SearchStrategy[Check]:
    return st.fixed_dictionaries(
        {
            "name": st.sampled_from(NAMES),
            "bucket": st.sampled_from(bucket_choices or BUCKETS),
            "workflow": st.sampled_from(WORKFLOWS),
        }
    )


@pytest.mark.parametrize("minutes", ["1", "9", "30", "49", "50"])
def test_wait_accepts_minutes_within_the_job_limit(minutes: str) -> None:
    done: Poll = [{"name": "ci", "bucket": "pass", "workflow": "CI"}]
    env = {"GH_TOKEN": "x", "REPO": "o/r", "HEAD_SHA": "a" * 40, "RUN_ID": RUN_ID, "TIMEOUT_MINUTES": minutes}
    assert _run(WAIT, env, [_to_line(0, done)] * 2).code == 0


@pytest.mark.parametrize("minutes", ["51", "60", "90", "360", "0", "-5", "30.5", "", "abc", "050"])
def test_wait_rejects_minutes_beyond_the_job_limit(minutes: str) -> None:
    """ジョブの制限時間で理由なく打ち切られる前に、入力の誤りとして失敗する。"""
    done: Poll = [{"name": "ci", "bucket": "pass", "workflow": "CI"}]
    env = {"GH_TOKEN": "x", "REPO": "o/r", "HEAD_SHA": "a" * 40, "RUN_ID": RUN_ID, "TIMEOUT_MINUTES": minutes}
    r = _run(WAIT, env, [_to_line(0, done)] * 2)
    assert r.code == 1
    assert "::error::timeout-minutes は" in r.out
    assert r.gh_calls == []


def test_job_limit_leaves_room_after_the_longest_wait() -> None:
    limit = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["automerge"]["timeout-minutes"]
    assert limit >= 50 + 10


# 自分のチェックはどの状態でもよい（数えない）
random_poll = st.one_of(st.none(), st.lists(_check(), max_size=4))
clean_set = (
    st.lists(_check(["pass", "skipping"]), min_size=1, max_size=3)
    .map(lambda cs: [{**c, "workflow": "CI"} for c in cs] + [{"name": "me", "bucket": "pending", "workflow": SELF}])
    .filter(lambda cs: any(c["bucket"] == "pass" for c in cs))
)


@st.composite
def structured(draw: st.DrawFn) -> list[Poll]:
    """境界: 実行中 → 成功 → (取得失敗) → 同じ/増えた/消えた/悪い集まり、を組み合わせる。"""
    seq: list[Poll] = []
    seq += draw(st.lists(st.one_of(st.none(), st.lists(_check(["pending", "pass"]), max_size=3)), max_size=2))
    first = draw(clean_set)
    seq.append(first)
    seq += [None] * draw(st.integers(0, 2))
    second_kind = draw(st.sampled_from(["same", "extra", "fail", "cancel", "pending", "empty", "random"]))
    if second_kind == "same":
        seq.append(list(first))
    elif second_kind == "extra":
        seq.append([*first, {"name": "lint", "bucket": "pass", "workflow": "Lint"}])
    elif second_kind in ("fail", "cancel"):
        seq.append([*first, {"name": "mac", "bucket": second_kind, "workflow": "CI"}])
    elif second_kind == "pending":
        seq.append([*first, {"name": "mac", "bucket": "pending", "workflow": "CI"}])
    elif second_kind == "empty":
        seq.append([])
    else:
        seq.append(draw(random_poll))
    seq += draw(st.lists(st.one_of(random_poll, clean_set), max_size=3))
    return seq


polls_strategy = st.one_of(
    st.lists(random_poll, max_size=6),
    structured(),
    structured(),
    # 失敗・取り消し・CI なし・スキップだけ、の単発
    st.lists(st.sampled_from([[], [{"name": "ci", "bucket": "skipping", "workflow": "CI"}]]), min_size=1, max_size=2),
)
WAIT_SETTINGS = settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@WAIT_SETTINGS
@given(polls=polls_strategy)
def test_wait_loop_matches_model_and_merge_is_sound(polls: list[Poll]) -> None:
    outcome, r = _run_wait(polls)
    # 差分テスト: 別途の検証のモデルと同じ結果になる
    assert outcome == _model(polls)
    if outcome != "merge":
        return
    # 性質そのもの: 取得の失敗だけを挟んで続けた 2 回が、どちらも clean で同じ集まり。
    # 1 回見ただけではマージしない（oks が 2 つ以上）
    oks = [p for p in polls[: r.polls_used] if p is not None]
    others = [[c for c in p if c["workflow"] != SELF] for p in oks]
    assert len(oks) >= 2
    assert any(
        _clean(a) and _clean(b) and sorted(c["name"] for c in a) == sorted(c["name"] for c in b)
        for a, b in zip(others, others[1:], strict=False)
    )


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(cs=st.lists(_check(), max_size=4))
def test_single_look_never_merges(cs: list[Check]) -> None:
    outcome, _ = _run_wait([cs])
    assert outcome != "merge"


def test_known_boundaries() -> None:
    ci = {"name": "ci", "bucket": "pass", "workflow": "CI"}
    lint = {"name": "lint", "bucket": "pass", "workflow": "CI"}
    me = {"name": "me", "bucket": "pending", "workflow": SELF}
    cancelled = {"name": "mac", "bucket": "cancel", "workflow": "CI"}
    cases: list[tuple[list[Poll], str]] = [
        ([[ci, me], None, [ci, me]], "merge"),
        ([[ci, cancelled, me]], "fail"),
        ([[me]], "fail"),
        ([[{"name": "ci", "bucket": "skipping", "workflow": "CI"}, me]], "fail"),
        ([[ci], [ci, lint]], "timeout"),
        ([[ci], [ci, lint], [ci, lint]], "merge"),
        ([None, None], "timeout"),
    ]
    for polls, expected in cases:
        outcome, r = _run_wait(polls)
        assert outcome == expected, polls


def test_reads_checks_without_actions_permission() -> None:
    """gh pr checks は actions: read が要り、非公開リポジトリで失敗するため使わない。"""
    ci = {"name": "ci", "bucket": "pass", "workflow": "CI"}
    outcome, r = _run_wait([[ci], [ci]])
    assert outcome == "merge"
    assert r.gh_calls
    assert all(call.startswith(f"api --paginate repos/o/r/commits/{'a' * 40}/") for call in r.gh_calls)


# ---------------------------------------------------------------- 3. マージ

MERGE = _step_script("Merge")


@settings(max_examples=20, deadline=None)
@given(
    sha=st.text(alphabet="0123456789abcdef", min_size=40, max_size=40),
    method=st.sampled_from(["squash", "merge", "rebase"]),
)
def test_merge_pins_head_commit(sha: str, method: str) -> None:
    env = {"GH_TOKEN": "x", "PR_URL": "https://example.invalid/pr/1", "HEAD_SHA": sha, "MERGE_METHOD": method}
    r = _run(MERGE, env)
    assert r.code == 0
    assert r.gh_calls == [f"pr merge https://example.invalid/pr/1 --{method} --match-head-commit {sha}"]


@settings(max_examples=15, deadline=None)
@given(method=st.text(alphabet="squashmergbe-", max_size=10).filter(lambda s: s not in ("squash", "merge", "rebase")))
def test_invalid_merge_method_does_not_merge(method: str) -> None:
    env = {"GH_TOKEN": "x", "PR_URL": "u", "HEAD_SHA": "a" * 40, "MERGE_METHOD": method}
    r = _run(MERGE, env)
    assert r.code != 0
    assert r.gh_calls == []


BASE_MODIFIED = "GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)"
MERGE_ENV = {"GH_TOKEN": "x", "PR_URL": "u", "HEAD_SHA": "a" * 40, "MERGE_METHOD": "squash"}
MERGE_CALL = f"pr merge u --squash --match-head-commit {'a' * 40}"
MAX_MERGE_TRIES = 5


def test_merge_retries_only_when_base_was_modified() -> None:
    conflict = "GraphQL: Pull Request has merge conflicts (mergePullRequest)"
    unclean = "X Pull request o/r#1 is not mergeable: the merge commit cannot be cleanly created."
    head_moved = "GraphQL: Head branch was modified. Review and try the merge again. (mergePullRequest)"
    cases = [
        ([BASE_MODIFIED], 0, 2),
        ([BASE_MODIFIED] * (MAX_MERGE_TRIES - 1), 0, MAX_MERGE_TRIES),
        ([BASE_MODIFIED] * MAX_MERGE_TRIES, 1, MAX_MERGE_TRIES),
        ([conflict], 1, 1),
        ([unclean], 1, 1),
        ([head_moved], 1, 1),
        ([BASE_MODIFIED, conflict], 1, 2),
    ]
    for errors, code, tries in cases:
        r = _run(MERGE, MERGE_ENV, errors)
        assert r.code == code, errors
        assert r.gh_calls == [MERGE_CALL] * tries, errors
        assert all(e in r.err for e in errors)
        assert ("再実行してください" in r.out) == (len(errors) == MAX_MERGE_TRIES)
