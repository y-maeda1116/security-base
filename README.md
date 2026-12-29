# security-base

[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/y-maeda1116/security-base/badge)](https://securityscorecards.dev/viewer/?uri=github.com/y-maeda1116/security-base)

GitHubリポジトリのセキュリティ設定を共通管理するためのリポジトリです。
他のGo/TypeScript/Pythonリポジトリから呼び出される「信頼の源泉」として機能します。

脆弱性の報告は [SECURITY.md](SECURITY.md) を参照してください。
設計の考え方は [PRODUCT](docs/PRODUCT.md)・[DESIGN](docs/DESIGN.md)・[脅威モデル](docs/THREAT_MODEL.md) にあります。

## 構成

```
security-base/
├── .claude/skills/verify/      # 変更を手元で確かめる手順 (Claude Code のスキル)
├── .github/
│   ├── workflows/              # GitHub Actions ワークフロー
│   │   ├── ci.yml                        # Python CI (uv + ruff + mypy + pytest + pip-audit)
│   │   ├── reusable-go-security.yml
│   │   ├── reusable-py-security.yml
│   │   ├── reusable-ts-security.yml
│   │   ├── reusable-rust-security.yml
│   │   ├── reusable-secret-scan.yml
│   │   ├── reusable-workflow-lint.yml    # SHA ピン留め・シェルスクリプトの検査
│   │   ├── test-reusable.yml             # 共通ワークフローを見本に当てて、通る・落ちるを確かめる
│   │   ├── codeql.yml                    # CodeQL (Go / Python の静的解析)
│   │   ├── scorecard.yml                 # OpenSSF Scorecard 週次スコア化
│   │   ├── security-audit-scheduled.yml  # 週次セルフ監査
│   │   ├── gh-infra-plan.yml             # 週次ドリフト検出 (gh infra plan --detailed-exitcode)
│   │   └── sync-templates.yml            # テンプレートリポジトリへの自動同期PR
│   ├── CODEOWNERS              # コードオーナー定義
│   └── dependabot.yml          # Dependabot version updates
├── gh-infra/                   # リポジトリ設定の宣言管理 (gh-infra)
│   ├── y-maeda1116/            # repos.yaml (共通) / security-base.yaml (個別)
│   └── targets.txt             # 管理対象リポジトリ一覧
├── docs/                       # 原則 (PRODUCT / DESIGN) と脅威モデル (THREAT_MODEL)
├── configs/                    # 共通Lint設定
│   ├── .golangci.yml
│   └── eslint.config.base.mjs  # ESLint flat config (9+)
├── scripts/                    # 自動化スクリプト
│   ├── apply-security.sh
│   └── new-repo.sh
├── src/                        # Python package
├── tests/                      # Python tests
│   └── samples/                # 共通ワークフローを試すための見本
├── tools/
│   └── sync/                   # テンプレート同期ツール (Go)
├── pyproject.toml              # Python project configuration
├── SECURITY.md                 # セキュリティポリシー
└── README.md
```

## セキュリティ機能

| 機能 | 言語 | 説明 |
|------|------|------|
| Python CI | Python | uv + ruff (Sルール) + mypy (strict) + pytest + pip-audit |
| Reusable Go Security | Go | golangci-lint (gosec, errcheck等) + govulncheck |
| Reusable Python Security | Python | pip-audit + bandit (外部ファイル不要) |
| Reusable TypeScript Security | TypeScript | npm audit + eslint-plugin-security |
| Reusable Secret Scan | 共通 | Trivy または Gitleaks によるシークレット検出 |
| Dependabot | 共通 | GitHub Actions / pip / gomod の日次バージョンアップ自動更新 |
| Reusable Dependabot Auto-merge | 共通 | Dependabot の patch / minor 更新PRを他チェック成功後に自動 squash マージ |
| OpenSSF Scorecard | 共通 | セキュリティ姿勢を週次でスコア化し、公開API・バッジで確認 |
| Sync Templates | 共通 | main マージ後にテンプレートリポジトリへ自動同期PR |
| apply-security.sh | 共通 | 脆弱性アラート・脆弱性報告・シークレットスキャン+プッシュ保護の設定 |
| new-repo.sh | 共通 | テンプレートから新規リポジトリ作成 + gh-infra 登録 + セキュリティ設定を一括適用 |
| GH Infra | 共通 | リポジトリ設定をYAMLで宣言管理し、週次でドリフト検出 |

## Python プロジェクトテンプレート

このリポジトリは Python プロジェクトのセキュリティ重視テンプレートとしても機能します。

### 特徴

- **uv** による高速パッケージ管理 (`pyproject.toml` に集約)
- **Ruff** で Lint/Format + `S` (Security) ルール有効
- **mypy** strict モードで厳格な型チェック
- **bandit** 設定を `[tool.bandit]` セクションに集約 (外部ファイル不要)
- **pip-audit** で依存パッケージの脆弱性可視化
- **pytest** + カバレッジ80%必須

### CI パイプライン

```
uv sync → ruff check → ruff format → mypy → pytest → pip-audit
```

### 新規プロジェクトでの使い方

```bash
# 1. リポジトリをクローン
git clone https://github.com/y-maeda1116/security-base.git my-project
cd my-project

# 2. uv で依存関係をインストール
uv sync --group dev

# 3. 開発
uv run pytest
uv run ruff check .
uv run mypy src
```

## 他リポジトリからの呼び出し方 (Reusable Workflows)

reusable workflow は各リポジトリにコピーを置かず、security-base のものをリリースのタグ (v1.0.0 など) の
コミット SHA で固定して直接呼ぶ。行末に `# v1.0.0` のようにタグ名を書いておくと、新しい版が出たときに
Dependabot (github-actions) が SHA とコメントを書き換える PR を出す。タグの SHA は
`git rev-parse v1.0.0^{commit}` などで確かめる。テンプレートリポジトリにも reusable-*.yml は配布しない。
`y-maeda1116/security-base/...@main` のようなブランチ直接参照はピン留めされず、Scorecard の
Pinned-Dependencies チェックで減点されるため使わない。

### Goプロジェクトのセキュリティチェック

```yaml
# .github/workflows/go-security.yml
name: Go Security
on:
  pull_request:
  push:
    branches: [main]

jobs:
  go-security:
    uses: y-maeda1116/security-base/.github/workflows/reusable-go-security.yml@<タグのコミット SHA> # v1.0.0
    # Go・golangci-lint・govulncheck の版の既定値は、reusable-go-security.yml の inputs にある。
    # 必要なときだけ with: で上書きする (例: go-version: "1.28")
```

### Pythonプロジェクトのセキュリティチェック

```yaml
# .github/workflows/py-security.yml
name: Python Security
on:
  pull_request:
  push:
    branches: [main]

jobs:
  py-security:
    uses: y-maeda1116/security-base/.github/workflows/reusable-py-security.yml@<タグのコミット SHA> # v1.0.0
    with:
      python-version: "3.13"
```

`uv.lock` をコミットしておきます。無いか、`pyproject.toml` とずれていると失敗します。

pip-audit は、本体と dev の依存に加えて、`[dependency-groups]` のほかのグループ、`[project.optional-dependencies]` の
extras、uv の workspace のメンバーも 1 つずつ調べます。インストールせずに調べるので、両立しない extras が
あっても構いません (`[tool.uv]` の `conflicts` に書いておきます)。`torch==2.5.0+cpu` のように `+` の印が付いた版は、
印を除いた版 (`2.5.0`) として照合します。

監査で失敗したら、ログの表の「Fix Versions」を見て、`uv lock --upgrade-package <名前>` で直った版に上げます。
上がらないときは、`pyproject.toml` の版の指定を緩めるか、使っていない extras を外します。
調べるのは、CI の環境 (Linux と `python-version` の版) に入るものだけです。
手元のパスから入れるものと、PyPI に無いものは調べられません。

bandit の除外などは、リポジトリの `pyproject.toml` の `[tool.bandit]` に書きます (Python 3.10 以前では、
dev の依存を `bandit[toml]` にします)。`exclude_dirs` はパスの部分一致なので、
広く外しすぎないようにします。検査する Python のファイルが無いときや、構文エラーなどで検査できないファイルがあるときは失敗します。

### Rustプロジェクトのセキュリティチェック

```yaml
# .github/workflows/security.yml
name: Security
on:
  pull_request:
  push:
    branches: [main]

jobs:
  rust-security:
    uses: y-maeda1116/security-base/.github/workflows/reusable-rust-security.yml@<タグのコミット SHA> # v1.0.0
    with:
      # 既定は "advisories sources" (設定なしで動く)。
      # licenses / bans はリポの deny.toml に許可リストを書いてから足す
      checks: "advisories sources licenses bans"
```

cargo-deny で、既知の脆弱性 (RustSec)・crates.io 以外の取得元・ライセンスを検査します。
crates.io 以外から取得する依存があると失敗します。使うものは `deny.toml` の `[sources]` で
`allow-git` / `allow-registry` に書きます。`unknown-git` か `unknown-registry` の片方だけを `"allow"` に
しても失敗します (両方を `"allow"` にすると、取得元の検査そのものが外れます)。
clippy と rustfmt は、システムライブラリの有無がリポジトリごとに違うため各リポの CI で実行します。

### TypeScriptプロジェクトのセキュリティチェック

```yaml
# .github/workflows/ts-security.yml
name: TypeScript Security
on:
  pull_request:
  push:
    branches: [main]

jobs:
  ts-security:
    uses: y-maeda1116/security-base/.github/workflows/reusable-ts-security.yml@<タグのコミット SHA> # v1.0.0
    with:
      node-version: "24"
      package-manager: "npm"
      # eslint-config: 省略時はリポの eslint.config.* を自動検出 (推奨)
      # eslint-target: "src"  # 既定は "."
```

ESLint は flat config (ESLint 9+) 前提です。リポの `eslint.config.js` で
`configs/eslint.config.base.mjs` を読み込んでください (下記「共通設定ファイルの使い方」参照)。

`eslint-target` の中に、`eslint-plugin-security` のルールが有効でない JavaScript / TypeScript の
ファイルが 1 つでもあれば、失敗します。`ignores` に入れたファイルは数えません。

#### eslint-plugin-security のルールが効いていないと出たら

1. `configs/eslint.config.base.mjs` がなければ、このリポジトリから同じ場所に写します
   (テンプレートリポには同期で届きます)
2. 下記「共通設定ファイルの使い方」の「TypeScript (ESLint)」のとおりにパッケージを入れ、
   `eslint.config.js` の配列の先頭に `...securityBase` を足します
3. `npx eslint .` で、新しく出た指摘を直します

それでも残るときは、次を確かめます。

- `files` で範囲を絞っていると、その外のファイルにはルールが効きません。範囲を広げるか、
  検査しないファイルを `ignores` に入れます
- `.ts` / `.tsx` は、`typescript-eslint` の設定など、`files` で対象にする設定がないと検査されません
- 共通設定を使わず `security.configs.recommended` だけを読み込んでも、この検査は通ります。
  ただし指摘はすべて警告になり、見つかっても失敗しません

### シークレットスキャン

```yaml
# .github/workflows/secret-scan.yml
name: Secret Scan
on:
  pull_request:
  push:
    branches: [main]

jobs:
  secret-scan:
    uses: y-maeda1116/security-base/.github/workflows/reusable-secret-scan.yml@<タグのコミット SHA> # v1.0.0
    with:
      scan-tool: "trivy"
```

### TrivyとGitleaksを両方使う場合

`scan-tool: "both"` を指定すると、1 つのジョブで Trivy と Gitleaks を続けて実行する。
`trivy` / `gitleaks` / `both` 以外の値はエラーになる (誤記でスキャンされないまま
成功するのを防ぐため)。

```yaml
# .github/workflows/secret-scan.yml
name: Secret Scan
on:
  pull_request:
  push:
    branches: [main]

jobs:
  secret-scan:
    uses: y-maeda1116/security-base/.github/workflows/reusable-secret-scan.yml@<タグのコミット SHA> # v1.0.0
    with:
      scan-tool: "both"
```

### ワークフロー自体の検査

ワークフローと `action.yml` の `uses:` がコミット SHA でピン留めされているか、`scripts/` 配下の
シェルスクリプトが shellcheck を通るかを検査する。ほかのディレクトリを見るときは
`shellcheck-target` に空白区切りで書く (`.sh` が無いディレクトリを書くと、誤記とみなして失敗する)。

```yaml
# .github/workflows/ci.yml などに追加
jobs:
  workflow-lint:
    uses: y-maeda1116/security-base/.github/workflows/reusable-workflow-lint.yml@<タグのコミット SHA> # v1.0.0
```

### Dependabot 自動マージ

Dependabot の patch / minor 更新PRを、そのPRの他のチェックがすべて成功した後に
squash マージします。major 更新は手動レビュー用に残します。

```yaml
# .github/workflows/dependabot-automerge.yml
name: Dependabot Auto-merge
on:
  pull_request:

permissions: {}

jobs:
  automerge:
    # 人の PR では起動させない
    if: github.actor == 'dependabot[bot]'
    uses: y-maeda1116/security-base/.github/workflows/reusable-dependabot-automerge.yml@<タグのコミット SHA> # v1.0.0
    permissions:
      contents: write
      pull-requests: write
      checks: read
      statuses: read
```

- main に必須ステータスチェックが無いリポでも動くよう、ネイティブの auto-merge は使わず
  ジョブ内でチェック完了を待ってからマージする (`allow_auto_merge` の設定は不要)
- 他のチェックが1件も無い (CI 未設定の) リポではマージせず失敗させる
- 非公開リポでも上の権限のままで動く (`actions: read` は不要)
- ほかの PR のマージと重なって GitHub に断られたときは、少し待ってやり直す (5 回まで)。
  競合したときはやり直さない。Dependabot がリベースすると、検査からやり直す
- `GITHUB_TOKEN` によるマージのため、push トリガーのデプロイ等は起動しない
  (次回の手動 push で反映される)
- 呼び出し先はリモート参照 (SHA ピン留め) で、github-actions エコシステムの
  Dependabot が SHA を更新する。テンプレート同期の対象には含めない

## 共通設定ファイルの使い方

### Go (golangci-lint v2)

```bash
curl -o .golangci.yml https://raw.githubusercontent.com/y-maeda1116/security-base/main/configs/.golangci.yml
```

`reusable-go-security.yml` は既定でリポ直下の `.golangci.yml` を読む。sync で配布される
`configs/.golangci.yml` をそのまま使う場合は `golangci-config: configs/.golangci.yml` を指定する。

有効な linter: gosec, errcheck, govet, staticcheck, unused, ineffassign

### TypeScript (ESLint)

flat config (ESLint 9+)。テンプレートリポには sync で `configs/eslint.config.base.mjs` が配布されます。

```bash
npm install --save-dev eslint @eslint/js eslint-plugin-security globals
# TypeScript の場合
npm install --save-dev typescript-eslint
```

```js
// eslint.config.js
import securityBase from './configs/eslint.config.base.mjs';
import tseslint from 'typescript-eslint';

export default [
  ...securityBase,
  ...tseslint.configs.recommended,
];
```

旧 `.eslintrc.base.json` は廃止しました (ESLint 9+ では読み込めず、
eslint-plugin-security に存在しないルール名も含んでいたため)。

### Python (bandit)

外部設定ファイルは不要です。`pyproject.toml` の `[tool.bandit]` セクションをコピーして使用してください。

## テンプレートリポジトリへの自動同期

main ブランチにマージされた変更のうち同期対象ファイル
(`configs/` / `scripts/` / `CODEOWNERS`。reusable workflows は配布しない) に
該当するものがある場合、`Sync Templates` ワークフローが自動でテンプレートリポジトリ
(python-template-base / template-go-cross / template-rust-cross / template-web-pwa / template-scheduled-bot) へ同期PRを作成します。

- ツール本体: `tools/sync` (Go)
- 設定: `tools/sync/config.yaml` (同期対象ファイルと配布先ターゲット)
- 配布先ごとの除外: ターゲットの `exclude` に書いた dst は、その配布先には同期しない
  (例: Rust テンプレートには `configs/.golangci.yml` を配らない)
- 削除の伝播: `delete` に書いたパスは、配布先に残っていれば同期PRで削除する
  (同期対象から外した旧ファイル用)
- 空実行: `cd tools/sync && go run . -dry-run -src ../..` で、手元の内容 (未コミットの変更を含む) が
  マージされたら各配布先に届く差分を表示する。commit・push・PR 作成はせず、トークンも使わない。
  `-src` を省くと main の内容で調べる。`-src` は `-dry-run` なしでは使えない
- `SECURITY.md` は報告フォームの URL がリポジトリ固有のため同期対象外
- 認証: repository secret `SYNC_TOKEN` — fine-grained PAT
  (同期先のテンプレート 5 リポのみ、Contents / Pull requests の読み書き権限)。
  ワークフローは配らないため Workflows の権限は付けない (`tools/sync/config.yaml` の `files` に
  `reusable-*.yml` を足すと push が拒否される)
- PAT の「Regenerate token」を押すと古い値はその場で無効になる。押したら同じ流れで
  `SYNC_TOKEN` を貼り替え、Sync Templates を手動実行して成功を確かめる
  (貼り替え忘れると次の同期で `401 Bad credentials` になる)。設定を変えるだけなら Edit を使う
- 差分がない場合と、前回の同期PRがまだ開いている場合はスキップする。後者では新しい変更が
  開いているPRに足されないため、PRを片付けてから Sync Templates を手動実行する
- `dependabot.yml` は同期対象外。security-base 自身のものは gomod
  (`/tools/sync`) を含み他リポジトリでは不正な設定になるため、各リポジトリで
  言語エコシステム (pip / npm / gomod) に合わせて自己管理する

注: `SYNC_TOKEN` を登録するまで、マージ直後の初回実行は失敗します (想定動作)

## リポジトリ設定の宣言管理 (gh-infra)

y-maeda1116 配下のリポジトリ設定 (labels / features / merge strategy / rulesets /
actions 設定) を `gh-infra/y-maeda1116/` の YAML で宣言的に管理します。
ブランチ保護は classic branch protection ではなく rulesets で管理します
(security-base のみ必須CIチェック付き)。

```bash
# 新規リポジトリを管理対象に追加 (ワンショット: テンプレートから作成 + 登録 + セキュリティ設定適用)
./scripts/new-repo.sh my-new-repo --template pwa --description "説明"

# 既存リポジトリを管理対象に追加
./gh-infra/sync-repos.sh
gh infra plan gh-infra/y-maeda1116/    # 差分確認
gh infra apply gh-infra/y-maeda1116/   # 適用 (ローカル実行のみ)
```

`--template` で選べるテンプレート:

| 値 | リポジトリ | 用途 |
|---|---|---|
| `py` | python-template-base | Python のライブラリ・CLI |
| `go` | template-go-cross | Go の CLI + デスクトップ (Wails) |
| `rust` | template-rust-cross | Rust の CLI + デスクトップ (Tauri) |
| `pwa` | template-web-pwa | GitHub Pages で公開する静的サイト・PWA |
| `bot` | template-scheduled-bot | GitHub Actions で定期実行する bot |

- ドリフト検出: `GH Infra Plan` ワークフローが週次で `gh infra plan --detailed-exitcode` を実行し、
  差分か、未登録の公開リポジトリがあれば issue を起票 (解消で自動クローズ)
- 認証: repository secret `GH_INFRA_TOKEN` — 読み取り専用 fine-grained PAT
  (Administration: read)
- 適用 (`gh infra apply`) はローカル実行のみ。CI に書き込み権限のトークンは置かない
- 詳細: `gh-infra/README.md`

## リポジトリ設定の自動適用

```bash
# gh 認証済みの場合は GITHUB_TOKEN は省略可能
./scripts/apply-security.sh y-maeda1116/your-repo

# 何も変えずに、今の設定だけを見る (必須の設定に漏れがあれば 1 で終わる)
./scripts/apply-security.sh --dry-run y-maeda1116/your-repo
```

適用される設定:
- 脆弱性アラート (Dependabot alerts) の有効化
- プライベート脆弱性報告 (Private Vulnerability Reporting) の有効化
- シークレットスキャン + プッシュ保護 (public リポは無料 / private は GHAS 必須)
