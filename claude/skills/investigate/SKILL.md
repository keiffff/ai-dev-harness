---
name: investigate
description: Investigate existing behavior, evidence, prior decisions, production UI or a failing check without expanding the requested operation.
---

現在の checkout を起点に、起動時に示された共通スキルの `codex-context-engineering` を適用する。障害、テスト、CI、実画面の調査では `codex-debugging-loop` の再現条件と証拠の扱いも使う。過去の判断や再検証資産を照合する必要があれば `recall-work` を使う。通常の探索は Claude の Read・Glob・Grep を使い、分担する読み取りは `harness-reader` を選ぶ。調査の結論に観測と未確認の条件を添える。
