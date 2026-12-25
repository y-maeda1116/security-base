---
name: verify
description: "security-base への変更を手元で動かして確かめる。ワークフロー・tools/sync・configs・scripts・Python・gh-infra を変えたあと、PR を作る前や「できました」と言う前に使う。README や docs だけの変更には使わない。"
user-invocable: true
---

# 変更を確かめる

ここでの見落としは、同期とタグの更新で配布先のリポジトリすべてに届く。
CI と同じ検査を通すだけでなく、変えたところを実際に動かし、配布先に何が届くかまで見る。

コマンドはリポジトリのルートで動かす。
独立した検査は並べて流してよい。

## やらないこと

- `tools/sync` を `-dry-run` なしで動かさない (配布先に push し、PR を作る)
- `gh infra apply`・`gh-infra/*.sh` を動かさない (GitHub の設定や管理ファイルを書き換える。`sync-repos.sh --check` は読むだけなのでよい)
- `scripts/apply-security.sh` は `--dry-run` を付けたときだけ動かす (付けないと GitHub の設定を書き換える)
- `scripts/new-repo.sh` は `--dry-run` を付けたときだけ動かす (付けないとリポジトリを作る)
- 検査を通すために、除外 (`//nolint`・`# noqa`・`ignore`) やカバレッジの下限を変えない。必要なら理由を添えて相談する

## 1. 変えた場所を見る

```bash
git fetch -q origin && git status --short && git diff --stat origin/main
```

当てはまる節をすべて流す。複数に当てはまることも多い
(例: `configs/.golangci.yml` は「tools/sync」と「配布されるもの」の両方)。

## 2. 変えたものに応じて流す

### ワークフロー (`.github/workflows/`)・シェルスクリプト

`reusable-workflow-lint.yml` の検査を取り出して、そのまま手元で流す。

```bash
uv run python -c "
import yaml
steps = yaml.safe_load(open('.github/workflows/reusable-workflow-lint.yml'))['jobs']['workflow-lint']['steps']
print(next(s['run'] for s in steps if 'pinned' in s.get('name', '')))
" | bash
find scripts gh-infra -name '*.sh' -exec shellcheck {} +
```

- `uses:` を足した・変えたときは、SHA が横に書いた版のものかを確かめる:
  `gh api repos/<owner>/<repo>/commits/<タグ> --jq .sha`
- `reusable-dependabot-automerge.yml` を変えたら pytest も流す (判定のスクリプトを取り出してテストしている)
- ワークフローが GitHub 上で動くかは手元では分からない。`reusable-*.yml` は、PR の `Test Reusable Workflows` が
  見本に当てて、通るべきものが通り、落ちるべきものが落ちることを確かめる。検査を足した・変えたときは、
  `test-reusable.yml` の `matrix` に見本を足す。CI が試さないものは「未確認」と報告する

### tools/sync

Go と検査ツールの版は、CI が使う `reusable-go-security.yml` の既定値に合わせる。
手元の Go が古いままだと、govulncheck が標準ライブラリの脆弱性を報告して失敗する。

```bash
ver() { grep -A15 "^      $1:" .github/workflows/reusable-go-security.yml | sed -n 's/.*default: "\(.*\)"/\1/p' | head -1; }
minor=$(ver go-version); minor=${minor%.x}
GOTOOLCHAIN=$(curl -fsS 'https://go.dev/dl/?mode=json' | grep -oE "go${minor//./\\.}\.[0-9]+" | sort -V | tail -1); export GOTOOLCHAIN
lint=$(ver golangci-lint-version); vuln=$(ver govulncheck-version); root=$PWD
echo "$GOTOOLCHAIN $lint $vuln"   # 3つとも空でないこと

cd tools/sync
go test ./...
go test -run '^$' -fuzz=FuzzLoadConfig -fuzztime=10s .
go run "github.com/golangci/golangci-lint/v2/cmd/golangci-lint@$lint" run --config="$root/configs/.golangci.yml" ./...
CGO_ENABLED=0 go run "golang.org/x/vuln/cmd/govulncheck@$vuln" ./...
cd "$root"
```

続けて、次の「配布されるもの」の空実行も流す。

### 配布されるもの (`configs/`・`scripts/`・`CODEOWNERS`・`tools/sync/`)

マージしたら配布先に届く差分を見る。push も PR 作成もしない。

```bash
(cd tools/sync && go run . -dry-run -src ../..)
```

- 届くはずの配布先だけに、意図した差分だけが出ているか (`exclude` に書いた配布先に出ていないか)
- 何も変えていない配布先に差分が出たら、main がまだ配布されていない。自分の変更と分けて報告する

ファイルを足したときは、同期の設定から漏れていないかを見る。

```bash
uv run python -c "
import fnmatch, subprocess, yaml
srcs = [f['src'] for f in yaml.safe_load(open('tools/sync/config.yaml'))['files']]
paths = yaml.safe_load(open('.github/workflows/sync-templates.yml'))[True]['push']['paths']
files = subprocess.check_output(['git', 'ls-files', '-co', '--exclude-standard', 'configs', 'scripts'], text=True).split()
print('変えても同期が動かない:', [s for s in srcs if not any(fnmatch.fnmatch(s, p) for p in paths)])
print('同期の対象にない:', [f for f in files if f not in srcs])
"
```

- 「変えても同期が動かない」は空になる。出たら `sync-templates.yml` の `paths` に足す
- 「同期の対象にない」は、わざと外しているもの (`scripts/new-repo.sh`) だけになる。ほかに出たら、`config.yaml` に足すか、外す理由をコメントに書く
- 同期の対象から外したファイルは、`config.yaml` の `delete` に入れたか

### Python (`pyproject.toml`・`src/`・`tests/`)

```bash
uv lock --check          # 落ちたら uv lock で更新し、uv.lock もコミットする
uv sync --group dev --locked
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest            # カバレッジ 80% 未満なら失敗する
uv run pip-audit
uv run bandit -r src -ll
```

### gh-infra (`gh-infra/y-maeda1116/`)

```bash
gh infra validate gh-infra/y-maeda1116/
gh infra plan gh-infra/y-maeda1116/ --detailed-exitcode   # 0 = 差分なし、2 = 差分あり、1 = エラー
```

plan に出た差分を、自分の変更によるものと、もとからのずれに分けて報告する。
適用はしない。

## 3. 壊しにいく

変えたところに合わせて選び、どうなるはずかを先に決めてから試す。
壊すのは作業ツリーではなく、`mktemp -d` に `git clone` か `cp -r` した写しにする。

- 境界の入力: 空の設定、空の `files`・`targets`、`../` を含むパス、`exclude` の誤記、空白や日本語を含むファイル名
- 同じ操作を2回: 空実行を2回流して結果が同じか。1回目の結果が2回目に影響しないか
- 途中で失敗したとき: 配布元のファイルがない、配布先が1つだけ clone できない。ほかの配布先の処理は続き、終了コードは 0 以外になるか
- 検査が本当に効いているか: わざと違反を入れて落ちることを見る (例: `uses:` を `@v4` にする)。バグを直したときは、直す前のコードで新しいテストが落ちることも見る

見つけた不具合は、直す前にテストにする。

## 4. 報告

- 流したコマンドと結果 (テストの数、空実行で差分が出た配布先とその中身)
- 壊しにいって試したことと、起きたこと
- 飛ばしたもの・動かせなかったものと、その理由。「たぶん通る」と書かない
- 失敗したときは、エラーをそのまま
- マージ後に起きること (同期 PR が届く配布先、`gh infra apply` が要るか、タグを打つ必要があるか)
