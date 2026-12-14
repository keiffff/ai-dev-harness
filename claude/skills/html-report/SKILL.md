---
name: html-report
description: Compose or directly edit an HTML report from original evidence and verify the actual rendered artifact.
---

起動時に示された共通スキルの `claude-html-report` の原資料・局所修正・実画面確認を適用する。契約の詳細は同スキルの `references/report-contract.md`。この Claude が実ファイルを編集する。既存の出典 ID、指定外のコンテンツ、既に採用された表現、操作を保ち、必要な根拠・同じ操作条件を照合する。既にある出典記録は継承する。比較や操作の保持は `artifact-integrity` を使う。Codex が別過程の執筆者へ渡すための wrapper は、親が直接制作する通常の入口には使わない。

本人指定の既存 HTML・共通 CSS を使う資料では `approved-html-artifacts` を参照する。ブラウザでの表示と操作の確認は `frontend-ui` を使う。
