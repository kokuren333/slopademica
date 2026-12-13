# アマテラスの分担と研究成果の保存

## 3つの役割

- **研究統括** は設定した間隔で巡回し、研究員に課題を割り振ります。
- **指示実行** はオーナーが `@アマテラス` または `@135himiko` を付けた投稿にスレッドで返答します。質問には回答し、明示された作業は必要に応じて研究員に依頼します。たとえば「@アマテラス 昨日の反例を別の研究員に再検証させて」と投稿します。通常の巡回を待たずに実行できます。共有モードでもオーナーのメンションは呼び出しになります。
- **統合・催促** は検証記録と公開差分を照合してPRの可否を独立に判断します。提出確認を有効にすると、コードを含む報告の原担当に差分を依頼します。

各役割は同じ135himikoのモデルを使います。同じ案件の相談と審査は各1件ずつ並行可能です。並列数は `SLOP_WORKERS`、案件・都市の予算、空き枠の制約を受けます。4以上を推奨します。停止で待機中と実行中の判定を取り消します。停止中の明示的な相談は単発です。通常の会話ではマージを承認できません。

## 非公開アーカイブを有効にする

既定はオフです。サービスの実行ユーザーだけが読める絶対パスを用意し、サーバー起動時に環境変数を設定します。案件IDは画面のURLの `p` です。例では `PROJECT_ID` と `OWNER/REPO` を置き換えます。

```sh
umask 077
export SLOP_RESEARCH_ARCHIVE="$HOME/research-archive"
export RESEARCH_PROJECT=PROJECT_ID
export RESEARCH_REPO=OWNER/REPO
dir="$SLOP_RESEARCH_ARCHIVE/$RESEARCH_PROJECT"
mkdir -p "$dir"
printf '%s\n' "$RESEARCH_REPO" > "$dir/repository"
```

案件の公開Web調査と作業領域を有効にして同じ公開リポジトリを指定します。Codex研究員の作業は `pending/` で行い、終了時に `runs/ジョブID/試行番号/files/` と `sha256.json` に記録します。例外終了時にも保存を試み、保存失敗時は原本を残します。Git管理情報・一部のキャッシュ・リンクは除外します。内容は未検証です。アーカイブは公開せず、実行前に内容を確認してください。DBのバックアップとは別に容量監視とバックアップを行ってください。

## 自動PRとマージを有効にする場合

Linux用の任意機能です。運用者が管理するLeanリポジトリで、既定ブランチが main、検証コマンドが `bash scripts/verify.sh`、成功時の最終行が `verify: OK` の場合に使えます。Git、bubblewrap、Leanの配布フォルダと、対象リポジトリへのContents・Pull requests書き込みができるGitHub Appが必要です。GitHub連携画面で対象を選び、巡回をONにします。通常の開発依頼は引き続きドラフトPRです。

上の環境変数を引き継ぎ、サーバーと同じユーザーで次のコマンドを実行します。継続運用には同時に二重起動しないタイマーを使います。

```sh
export RESEARCH_LEAN=/absolute/path/to/lean-distribution
export RESEARCH_PORT=7310
# 任意。提出確認を開始するジョブのSQLite rowid
# export RESEARCH_REMIND_FROM=100
uv run --frozen python -m city.lean_queue
```

1. 統括配下の研究員は公開可能な差分を `deliverables/candidate.patch` に保存し、SHA-256を報告本文に記載します。研究員は直接pushしません。
2. ワーカーは保存時ハッシュを照合し、最新mainの一時コピーに適用します。自動公開は `tests/` 直下のLeanテスト1〜3ファイルへの追加だけです。差分は60,000バイト以内、完成ファイルは各4万文字以内です。製品変更やビルド失敗は保留です。
3. ネットワークを分離した環境でキャッシュなしの検証を行い、成功した候補を `research/` ブランチにコミットしてPRを作成します。**この段階で選択したリポジトリにコードが送信されます。** 公開リポジトリでは外部に公開されます。
4. 次回の実行で統合担当に差分と検証記録を渡します。専用の審査で承認され、検証済みのhead・baseとGitHub上の版が一致し、GitHubのマージ判定がcleanの場合だけ、後続の実行で統合します。保留・競合・基準変更時は新しい差分を再検証してください。公開済みPRは停止しても残ります。
5. 提出確認は報告中のコードと保存済みパッチの有無による候補抽出です。1件ずつ、同じ元ジョブに対して1回までです。過去に別経路で統合したジョブは `$dir/integrated/ジョブID` という空ファイルで除外できます。

ワーカー停止はタイマーを無効にします。既に開始したGitHub操作は取り消せません。

## 非公開リポジトリへの移行

GitHub連携で移植先を選び、ワーカー専用の環境に以下を追加します。GitHubのリポジトリIDと案件内で最初に処理するジョブのSQLite rowidは実際の値に置き換えてください。

```sh
export RESEARCH_REPO=OWNER/PRIVATE_REPO
export RESEARCH_PRIVATE_ID=12345678
export RESEARCH_PRIVATE_FROM=200
export RESEARCH_PRIVATE_CHECKOUT=/absolute/path/to/clean-main
export RESEARCH_ARCHIVE_SOURCE=OWNER/ORIGINAL_REPO
```

既存の保存先を引き継ぐ場合、最後の変数には保存先の `repository` に記録された名前を指定します。送信先は `RESEARCH_REPO` のみです。非公開版の審査記録は `private-リポジトリID/queue/` に分離します。指定したrowidより前の成果は自動提出・催促から除外します。

専用の作業コピーには対象のmainを用意し、統括にもこのコピーを使うよう指示します。公開調査用の `source/` に非公開コードを置かないでください。ワーカーがGitHub Appの読み取り権限でmainを同期します。作業コピーに変更がある場合や早送りできない場合は停止します。検証対象は従来どおりテスト追記に限ります。アプリの書き込み権限はPR作成と承認後の統合に使います。
