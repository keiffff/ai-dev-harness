---
name: code-review
description: Review code and diffs against accepted behavior, regression risk, and the verification that supports publication.
---

起動時に示された共通スキルの `codex-code-review` から、受入条件・現行実装・差分・検証の照合と指摘の品質基準を使う。再現条件、影響、位置、根拠を区別して記載する。独立した視点が必要な場合は `harness-reader` に論点と原資料を限定して委譲し、親が採否を決める。Codex のスレッド操作や、親がすでに Claude の場合の同一執筆処理の再実行は不要。GitHub への投稿は対象と操作が依頼された場合に `git-publish` から行う。

共有手順で実質的な全体レビューに当たる場合は `strategic-review` を使う。失敗時の復旧、権限やデータ境界などの限定した論点は `doubt-review` で扱う。CDK や CloudFormation の設計は `cdk-design-review` の観点も使う。

ユーザーが Codex 本体のレビューを指定した場合は、先に `codex-review` の worker を起動し、その結果と実コードを照合する。
