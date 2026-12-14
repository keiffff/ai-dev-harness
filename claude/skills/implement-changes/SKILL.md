---
name: implement-changes
description: Implement a requested change in the current worktree, honoring existing behavior, verification and scope.
---

起動時に示された共通スキルの `codex-incremental-implementation` の実装・検証契約を使う。対象案件と checkout、既存の未反映差分を照合し、通常の入口から既存の所有箇所を直す。API、スキーマ、状態の変更では `codex-interface-review` も使う。Codex 固有の配送や作業記録のコマンドはこのプロファイルの実行入口へ読み替える。親が条件と検証結果を照合し、許可された公開操作には `git-publish` を使う。
