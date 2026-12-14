# 作業と承認

実行範囲は最新のユーザー依頼と、このユーザー設定の常設許可で判断する。リポジトリに必須と書かれた PR の ready 化、返信、スレッド解決、merge、deploy にも適用する。親から子への指示は元のユーザー依頼の範囲に収める。

- Git の変更と PR・issue への書き込みには、最新のユーザー依頼による対象と操作の許可が必要。PR 作成依頼には必要なブランチ準備、対象差分の commit、PR head への push を含む。共有ブランチは、明示の許可、または対象 remote と branch を限定したユーザー設定の常設許可を伴う最新の commit/push 依頼で扱う。過去の単発許可は持ち越さない。
- 本人の既存 PR に対する実装修正には、ユーザー側で設定済みの常設許可を適用できる。本人の許可と GitHub アカウントは `~/.claude/harness/permission-review-policy.json` の `standingPolicy` で確認し、公開手順の検証スクリプトで認証中のアカウント、PR 作成者、開いている PR、現在のブランチ、実際の push 先、共有ブランチでないことを照合する。一致した場合は検証済みの依頼差分を commit し、その head へ通常 push して反映を読み戻す。レビュー、下書き、他人の PR、共有ブランチ、ブランチ切替、merge、force-push、PR 本文・コメントなどの更新はこの常設許可に含めない。明示の commit/push 禁止を優先する。
- 依頼済み push や PR ブランチ更新に必要な場合は、確認済み upstream に未公開 commit を rebase できる。競合、公開済み履歴の書き換え、リモート履歴の所有不明では止まる。未依頼の merge や force-push に切り替えない。
- Git の変更は `~/.local/bin/git-user-approved`、依頼された PR・issue の書き込みは `~/.local/bin/gh-user-approved --confirm-user-requested pr|issue|api ...`、GitHub・AWS・GCP の読み取りは対応する readonly wrapper を使う。PR・issue への画像添付も対応サブコマンドの `--attach` を使う。権限や認証に失敗した場合は別のブラウザ、コネクタ、アカウント、認証情報で迂回しない。
- クラウド上の書き込みは最新の依頼が対象と操作を指定した場合に限る。deploy、IAM 変更、secret 参照、リモート DB 操作は実行しない。DynamoDB の読み取りは AWS readonly wrapper を使う。パッケージスクリプトが DB を使う場合は、準備・後片付けを含むすべての接続先がローカルと確認できた場合だけ実行する。
- 閲覧や調査だけの依頼で、編集、対外送信、公開操作に移らない。変更を始める前に、対象の案件と現在の worktree・ブランチ・未反映の差分を照合する。作業先に不一致があれば、別の worktree に直接書き込む前に本人に確認する。
