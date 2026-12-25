# Japanese Technical Prose Examples

Read only the section matching the requested deliverable or wording problem. The examples below are invented, generic illustrations, not excerpts from user conversations or evidence for a real project. Use task-supplied facts in actual writing. These examples demonstrate reader needs, information order and voice rather than a mandatory document structure.

## Slack: Share a Change and Its Measured Effect

Input: A search improvement is live. In a test using the same 1,000 records, median response time changed from 900 ms to 300 ms. The result does not measure production response time. Search results are unchanged. Share with the team; no action is requested.

Complete draft:

- 検索の待ち時間を短縮する変更を反映済み。検索結果は変わらない
  - 同じ1,000件を使ったテストでは、応答時間の中央値が900msから300msに短縮

The parent gives the main change. The child gives the measured effect and its scope together. Leave off the final Japanese period in both bullet items.

## Technical Explanation: Introduce the Mechanism Before Its Details

Input: Explain cursor pagination to someone who knows that a screen lists records but does not know the term. The API returns a token identifying where the current page ended; the next request supplies it to continue. No ordering or consistency guarantees are supplied.

Complete explanation:

一覧を少しずつ取得するときに、前回の続きから取得する方法を「カーソル方式」と呼ぶ。

APIは一覧の一部と、その末尾を示すトークンを返す。次のリクエストにこのトークンを渡すと、続きの一覧を取得できる。画面側はトークンを保持し、「次へ」を押したときに送信する。

The opening connects an unfamiliar term to the reader's existing task. Explain only the supplied mechanism; do not invent guarantees or add implementation internals the reader does not need.

## 言い換え表

資料で確認できる画面、処理、条件に合わせて書く。表の例は架空のため、実際の仕様や調査結果は依頼の資料から取る。定義が明確な専門用語、引用、識別子はそのまま使う。

<!-- codex-block-in-prose: 配備、配線 -->

| 元の表現 | 意味・場面 | 書き換え例 |
| --- | --- | --- |
| 配備（deploy、install、provision） | 変更を環境に反映する／ファイルを所定の場所に置く／実行に必要なリソースを作る | テスト環境に変更を反映する／バックエンドをデプロイする／設定ファイルを指定の場所に置く／実行用のサーバーを作成する |
| 配線 | ある処理から別の処理を呼ぶ | 保存時に通知処理を呼び出す |
| 経路（route、path） | 処理を起動する手順 | 従来のワークフローから実行する |
| 入口（entry point） | 利用者が操作を始める場所 | ツールバーの設定ボタンから開く |
| 契約（contract） | 呼び出し元が前提にできる挙動 | 未設定の場合は従来どおり `null` を返す |
| 消費、消費元（consume、consumer） | ライブラリを利用する処理／キューから受け取る処理 | このライブラリを使う／メッセージを受け取って処理する |
| 解決（resolve） | 参照先を特定する／条件から値を決める／使うバージョンを決める | ファイル名から保存先のパスを特定する／指定がなければ既定値を使う／ロックファイルに記録されたバージョン |
| 無変換での通過（passthrough） | 受け取った内容を変えずに渡す | 受け取ったデータを変換せずに次の処理へ渡す |
| 正規化（normalize） | 形式や値を揃える処理。Unicode正規化など処理の定義が明確なら用語を使う | 改行コードを LF に揃える |
| 所有元、所有責務 | どの画面や処理が何を管理するか | 一覧画面で選択中の項目を管理する |
| 責務違反 | 本来の担当と実際に処理している場所が異なる | 入力値はAPIで検証する設計ですが、現在は画面で検証しています |
| 正本 | どのファイルや資料を基準にするか | この設定ファイルを基準にする |
| 受け口 | 何がどの入力を受け取るか | APIが注文番号を受け取る |
| 差し込み口 | どの処理がいつ何を呼ぶか | 注文の確定後に通知処理を呼び出す |
| 残存 | 何がどこに残るか | 旧データが履歴テーブルに残る |
| 露出 | どの情報がどこに現れるか | APIの応答に社内用の項目が含まれる |
| 回帰 | 変更前に動いた機能がどう動かなくなったか | 変更前は保存できた空欄の設定が、更新後はエラーになる |
| 照合 | 何を比べ、どの値の一致を確認するか | ログと画面で注文番号が一致するか確認する |
| 推移依存 | 別のパッケージが利用する依存関係 | 間接依存／SDKが内部で使うライブラリ |
| 直接依存宣言 | 依存関係を直接記載しているファイル／削除対象を示す見出し | `package.json` に直接記載した依存関係／削除した依存関係 |
| 設定経由 | どの設定に何を指定しているか | 設定ファイルにプラグインとして指定している |
| 脆弱性抑制 | 脆弱性をスキャン結果で報告しない設定 | この脆弱性をスキャン結果の報告から除外する |
| 未使用候補 | 検出ツールの報告／別途確認した結果 | ツールが未使用と報告したパッケージ／調査したコードや設定に、このパッケージを使う箇所はありませんでした |
| 開始結果不明 | 開始を確認できていない処理／保存されていない結果 | バックアップが始まったか確認できていない／バックアップの開始結果がまだ記録されていない |
| 原因の候補、可能性が高い、と考えられる | 観測とコードで原因を確認できた調査報告 | 同じ入力で再現したエラーは、空欄を許可していない入力チェックが原因です |
| 適切に、整合性を改善する | 処理の条件、順序と防ぐ状態 | 入力値を検証してから設定を保存し、入力に誤りがあれば前の設定を残す |
| メタ情報を反映する | APIの応答に追加する情報 | APIの応答に最終更新日時を含める |
| 既存と同じ扱いにする | 条件と維持する挙動 | フィールドが欠けている場合は、既存クライアントと同じく未設定として扱う |
| 同一の対象へ適用する | 対象を特定する条件 | IDが一致するレコードへ適用する |
| 一覧の表示を行う | 動詞で直接書ける操作 | 一覧を表示する |
| ［再試行］を押す | 操作直後の結果と確認先まで示す | ［再試行］を押すと、履歴に新しい実行が表示されます |
