# security-base — プロジェクトルール

GitHubリポジトリのセキュリティ設定を共通管理するリポジトリ。
他のGo/TypeScript/Pythonリポジトリから参照される「信頼の源泉」として機能する。

## 判断の基準

- [docs/PRODUCT.md](docs/PRODUCT.md): 何のためのものか、迷ったときの優先順位
- [docs/DESIGN.md](docs/DESIGN.md): 作りの決まり。変更やレビューの前に読む
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md): 何から守り、何を許容するか。条件つきで許容したことは、条件が満たされている限り指摘しない。満たされていなければ指摘する。直っていない弱点は、公開の PR・issue・コミットに書かず、オーナーに直接伝える

## Claude に任せる範囲

- 聞かずに進めてよい: 調査、手元での検証、ブランチと PR の作成、レビューの指摘の修正
- 必ず確認を取る: マージ、タグ、`gh infra apply`、リポジトリの設定と鍵の変更、削除、上の 3 つの文書に書いた方針の変更
- 変更したら verify スキルで確かめ、`/code-review` を通してから報告する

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
