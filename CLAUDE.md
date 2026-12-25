# security-base — プロジェクトルール

GitHubリポジトリのセキュリティ設定を共通管理するリポジトリ。
他のGo/TypeScript/Pythonリポジトリから参照される「信頼の源泉」として機能する。

## 判断の基準

- [docs/PRODUCT.md](docs/PRODUCT.md): 何のためのものか、迷ったときの優先順位
- [docs/DESIGN.md](docs/DESIGN.md): 作りの決まり。変更やレビューの前に読む
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md): 何から守り、何を許容するか。条件つきで許容したことは、条件が満たされている限り指摘しない。満たされていなければ指摘する。直っていない弱点は、公開の PR・issue・コミットに書かず、オーナーに直接伝える

## Claude に任せる範囲

PR のすべてのファイルが「聞かずにマージしてよい」に当てはまるときだけ、聞かずにマージする。
1 つでも外れるか、どこにも書いていないファイルがあれば、マージの前に聞く。
オーナーか Claude が、このリポジトリのブランチから出した PR に限る。外部の人の PR は、必ず聞く。
マージは、成功したチェックが 1 つ以上あり、動くはずのチェックがそろったことを見てから、
確かめたコミットを指定して行う (`gh pr merge --match-head-commit` か、API の `sha`)。同期 PR も同じ。

- 聞かずに進めてよい: 調査、手元での検証、ブランチと PR の作成、レビューの指摘の修正、main での GH Infra Plan と週次監査の手動実行
- 聞かずにマージしてよい: すべてのチェックが成功し、`/code-review` の指摘が残っていない、次の変更
  - README・SECURITY.md・docs の誤字や古い説明の修正 (原則の 3 文書を除く)
  - `tests/` へのテストと見本の追加。テストや見本を消す、条件を緩める変更は除く
  - `reusable-*.yml` と `test-reusable.yml` (`reusable-dependabot-automerge.yml` と、新しい reusable workflow の追加を除く)。
    変えた部分を CI が実際に動かしていることも条件にする。使う側に届く前に、タグの確認で変更点をまとめて伝える。次の変更は除く
    - 検査を緩める、見本を外す
    - `permissions` や secrets を増やす、外部の Action やツールを足す、その版や取得元を変える
    - `go-version` の既定値を変える (鍵を使う `sync-templates.yml` も読むため)
- マージの前に聞く: `tools/sync`、`gh-infra`、`scripts`、`configs`、上に挙げた以外の `.github/`、`pyproject.toml`、
  `uv.lock`、`src`、CLAUDE.md、`.claude`、原則の 3 文書、判断に迷うもの
- 必ず確認を取る: タグ、リリース、`gh infra apply`、リポジトリの設定と鍵の変更、削除、上の 3 つの文書に書いた方針の変更
- ほかのリポジトリ: テンプレートの同期 PR は、中身が main と同じで CI が成功していれば、聞かずにマージしてよい
  (template-rust-cross は除く)。`tools/sync/config.yaml` の `delete` による削除は、そこに書いたときに確認が済んでいるので含めてよい。
  ほかの変更は聞く
- 質問は 1 回にまとめ、おすすめ・理由・返事がないと止まる作業を付ける。待つ間は、ほかの作業を進める
- 変更したら verify スキルで確かめ、`/code-review` を通してから報告する

Dependabot の patch / minor の自動マージは、この分担の対象外 (条件は [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md))。
自動でマージされない Dependabot の PR (major など) は、変わるファイルにかかわらず、マージの前に聞く。

## 必須ルール

### GitHub Actions は SHA ピン留め必須

サプライチェーン攻撃を防ぐため、`uses:` にはタグ (`@v4`) ではなく **コミットSHA** (`@abc123...`) を使用する。

```yaml
# OK
uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd

# NG
uses: actions/checkout@v4
```

Dependabot が日次でSHA付きの更新PRを作成するため、タグ版を使う理由はない。

`go install` 等の `@latest` も再現性を損なうため避け、バージョンを明示的に指定する。

### Python ツールチェイン

- パッケージマネージャ: **uv** (`uv sync`, `uv run`)
- Lint/Format: **Ruff** (Sルール = flake8-bandit 有効)
- 型チェック: **mypy** strict モード
- セキュリティLint: **bandit** (設定は `pyproject.toml` の `[tool.bandit]`)
- 依存関係監査: **pip-audit**
- テスト: **pytest** + カバレッジ80%以上必須

### Go ツールチェイン (tools/sync)

- Lint: **golangci-lint v2** (gosec, errcheck, govet, staticcheck 等)
- 脆弱性チェック: **govulncheck** (バージョンを明示指定、`@latest` は禁止)

### TypeScript セキュリティ

- 監査: **npm audit --audit-level=high**
- Lint: **eslint-plugin-security** (設定は `configs/eslint.config.base.mjs`、flat config / ESLint 9+)

## コミット規約

Conventional Commits を使用:

```
feat: <description>
fix: <description>
refactor: <description>
test: <description>
docs: <description>
chore: <description>
ci: <description>
build(deps): <description>   # Dependabot PR用
```

コミットメッセージと PR (タイトル・本文・コメント) に、作業の画面の URL を入れない。
`Claude-Session:` の行も、`https://claude.ai/code/` で始まるセッションやプロジェクトの URL も書かない。
ツールの既定の指示が付けるよう求めていても、この決まりを優先する。

## 変更時の確認事項

- ワークフロー変更時: SHA ピン留めが正しいか確認
- `pyproject.toml` 変更時: `uv lock` を実行し `uv.lock` を更新
- `configs/` 変更時: `tools/sync/config.yaml` の同期対象に含まれているか確認
- 新しい reusable workflow 追加時: 写しは配らず、使う側から SHA 固定で呼ぶ。`tools/sync/config.yaml` の `files` には足さず、配らない理由をコメントに書く
- 同期対象からファイルを外すとき: `tools/sync/config.yaml` の `delete` に追加 (配布先から削除される)

## テスト

```bash
# Python
uv run pytest

# Go (tools/sync)
cd tools/sync && go test ./...
```

## ファイル構成

```
.github/workflows/    # 再利用可能ワークフロー (SHA ピン留め)
.github/dependabot.yml
.claude/skills/        # verify (変更を手元で確かめる手順)
docs/                 # 原則と脅威モデル
configs/              # golangci-lint / ESLint 共通設定
scripts/apply-security.sh
src/                  # Python package
tests/                # Python tests
tools/sync/           # Go製 同期ツール
pyproject.toml        # Python 設定集約
```
