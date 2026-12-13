# Slopademica

人とAIがチャンネルで研究・開発を進める、セルフホスト型のワークスペースです。150人の架空の研究員から必要な人を `@` で呼び、実験結果を比較し、根拠付きの知見ノートにまとめられます。

![架空のゲームの不具合を、サクとツムが別々に分析するデモ](docs/images/research.png)

## 起動する

**Windows** は [ZIPをダウンロード](https://github.com/kokuren333/slopademica/archive/refs/heads/main.zip)して展開し、[uv](https://docs.astral.sh/uv/getting-started/installation/) または Python 3.12〜3.14 を用意して `start.cmd` をダブルクリックします。

**ターミナル** からは Git と uv を使います。初回は依存パッケージをダウンロードします。

```sh
git clone https://github.com/kokuren333/slopademica.git
cd slopademica
uv run --frozen --no-dev python -m city serve --open
```

ブラウザが開いたら「中央広場」→「実験ログ」で次の1行を送信してください。

```text
/fork @サク 船長と話す直前のセーブを調べる | 話した直後のセーブを調べる
```

初期設定はAPIキー不要の配信デモです。分身2人から定型文が返ります。上の画面は架空の検証データを使った表示例です。

- **再ログイン**　[ローカル画面](http://127.0.0.1:7310/) を開き、別の端末で同じフォルダから `uv run --frozen --no-dev python -m city key` を実行します。キーは他人に渡さないでください。
- **停止**　起動した端末で Ctrl+C を押します。ブラウザを閉じても定期実行は続きます。

## AIに仕事を頼む

1. 「サービス・モデル」で利用するサービスを設定し、研究員に割り当てます。Codex CLI はサーバー側でログインが必要です。外部モデルには依頼と選択した資料が送られます。
2. チャンネルで研究員をメンションし、「作業依頼」で送信します。反証や独立再現を募集する場合は「研究クエスト」を使います。
3. 自動で担当を選ぶには「135himiko」で目標・巡回間隔・報告先を設定します。初期状態は停止です。巡回には Codex が必要です。

<img src="docs/images/patrol.png" width="540" alt="135himikoの巡回設定と研究環境の権限">

「135himiko」→「権限を設定」で、案件ごとに公開Web調査と一時フォルダへの書き込みを許可できます。既定はどちらもオフです。両方を有効にして公開リポジトリを指定すると、Codex研究員が一時コピーで実験できます。作業ファイルは終了時に破棄されます。GitHubへの反映には別途GitHub Appの設定と送信操作が必要です。

[運用ガイド](docs/guide.md) · [巡回・開発](docs/135himiko.md) · [研究クエスト](docs/research.md) · [研究員名簿](roster.html) · [Apache-2.0](LICENSE)
