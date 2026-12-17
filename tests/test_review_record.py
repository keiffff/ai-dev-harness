import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "codex/skills/codex-code-review/scripts/review_record.py"
spec = importlib.util.spec_from_file_location("review_record", SCRIPT)
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)


class ReviewRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        environment = patch.dict(os.environ, CODEX_PROJECT_TERMINOLOGY_SNAPSHOT='[]')
        environment.start()
        self.addCleanup(environment.stop)
        self.root = Path(self.tmp.name)
        (self.root / "source.txt").write_text("The size is measured in bytes. Native option supports bytes. Reviewer: acceptance remains unknown.")
        (self.root / "description.txt").write_text("The size display uses bytes. ORIGINAL_REQUIREMENT_SENTINEL")
        (self.root / "request.txt").write_text("Review the size display.")
        self.evidence_list = self.root / "evidence.json"
        self.save(self.evidence_list, {"request": "request.txt", "descriptions": [{"change": "upload", "file": "description.txt"}],
            "diffs": [], "sources": []})
        self.ref = [{"file": "source.txt", "quote": "The size is measured in bytes."}]
        self.plan = {"changes": [{"id": "upload", "purpose": "サイズ制限を正しく表示する",
            "mechanisms": [], "requirements": [{"text": "単位はバイト", "evidence": self.ref}],
            "unknowns": [], "lookups": [{"id": "native", "question": "標準機能で同じ要件を保てるか"}],
            "lookup_not_needed": ""}],
            "objections": [{"id": "acceptance", "change": "upload", "claim": "受理条件は未確認",
                "material": True, "evidence": [{"file": "source.txt", "quote": "acceptance remains unknown"}]}]}
        self.result = {"changes": [{"id": "upload", "lookup_results": [{"id": "native",
            "result": "標準の設定が同じ単位を扱う", "evidence": self.ref}],
            "options": [{"name": "標準の設定", "assessment": "独自の単位変換が不要", "evidence": self.ref}],
            "choice": "標準の設定", "reason": "同じ制限を表現できる", "findings": [], "verification": "設定内容のみ確認",
            "delivery": {"summary": "サイズ表示には標準の設定が適切。ただし受理条件は確認が必要。",
                "decisions": [{"text": "受理条件は未確認。実際の受理はまだ確認できないため、受理する条件を確認してください。",
                    "objections": ["acceptance"], "goal_checks": []}], "claude_summary": "受理条件の懸念を保留し確認事項とした。"}}],
            "dispositions": [{"id": "acceptance", "status": "unresolved", "reason": "実際の受理はまだ確認できない", "evidence": []}]}
        self.plan_file = self.root / "plan.json"
        self.receipt = self.root / "receipt.json"
        self.assessment = self.root / "assessment.json"
        self.save(self.plan_file, self.plan)
        review.prepare(self.plan_file, self.receipt)

    @staticmethod
    def save(path, value):
        path.write_text(json.dumps(value, ensure_ascii=False))

    def render(self):
        self.save(self.assessment, self.result)
        return review.render(self.receipt, self.assessment)

    def test_unresolved_material_claim_is_in_overall_result_and_output_is_stdout_body(self):
        output = self.render()
        self.assertIn("受理条件は未確認", output)
        self.assertIn("実際の受理はまだ確認できない", output)
        self.assertIn("修正が必要な点：0件", output)
        self.assertIn("判断・確認してほしい点：1件", output)
        self.assertTrue(output.startswith("### upload\n"))
        self.assertFalse(output.startswith("````"))
        self.assertFalse((self.root / "review.md").exists())

    def structured_report(self):
        self.plan['objections']=[]
        self.save(self.plan_file,self.plan)
        self.receipt=self.root/'structured-receipt.json'
        review.prepare(self.plan_file,self.receipt)
        self.result['dispositions']=[
            {'id':'unit','status':'accepted','reason':'単位の不一致を照合した','evidence':self.ref},
            {'id':'scope','status':'unresolved','reason':'指定対象が二つある','evidence':[]}]
        self.result['changes'][0].pop('delivery')
        return {'changes':[{'id':'upload','summary':'標準設定を使う方針は妥当です。'}],
                'objections':[
                    {'id':'unit','change':'upload','material':True,'kind':'correction',
                     'claim':'単位をバイトへ揃えてください。\n表示と保存値が一致しません。',
                     'location':'[表示処理](/synthetic/display.py:12)'},
                    {'id':'scope','change':'upload','material':True,'kind':'decision',
                     'claim':'二つの表示先のどちらを対象にするか決めてください。',
                     'location':'source.txt'}]}

    def test_structured_advice_binds_every_claim_without_extraction_and_renders_unchanged(self):
        report=self.structured_report()
        raw,bound=self.root/'report.json',self.root/'advice.json'
        self.save(raw,report)
        review.bind_advice(self.receipt,raw,None,bound)
        self.save(self.assessment,self.result)
        output=review.render(self.receipt,self.assessment,advice_file=bound)
        for item in report['objections']:
            self.assertIn(item['claim'],output)
        self.assertIn('修正が必要な点：1件',output)
        self.assertIn('判断・確認してほしい点：1件',output)
        self.assertEqual(len(review.read(bound)['objections']),2)
        unresolved_claim = report['objections'][1]['claim']
        unresolved_reason = self.result['dispositions'][1]['reason']
        self.assertIn(unresolved_claim, output)
        self.assertNotIn(unresolved_reason, output)

    def test_unresolved_reader_action_can_differ_from_advisor_materiality(self):
        report = self.structured_report()
        hidden = report['objections'][1]
        promoted = {**hidden, 'id': 'edge', 'material': False, 'claim': '別の表示先で単位を確認してください。'}
        report['objections'].append(promoted)
        hidden_disposition = self.result['dispositions'][1]
        hidden_disposition['reader_action_required'] = False
        promoted_reason = 'この表示先の単位で互換性判断が変わる'
        self.result['dispositions'].append({
            'id': 'edge', 'status': 'unresolved', 'reader_action_required': True,
            'reason': promoted_reason, 'evidence': [],
        })
        raw, bound = self.root / 'report.json', self.root / 'advice.json'
        self.save(raw, report)
        review.bind_advice(self.receipt, raw, None, bound)
        self.save(self.assessment, self.result)
        output = review.render(self.receipt, self.assessment, advice_file=bound)
        self.assertNotIn(hidden['claim'], output)
        self.assertNotIn(hidden_disposition['reason'], output)
        self.assertIn(promoted['claim'], output)
        self.assertNotIn(promoted_reason, output)
        self.assertIn(report['objections'][0]['claim'], output)
        self.assertIn('判断・確認してほしい点：1件', output)
        self.assertNotIn('未解決2件', output)
        saved = review.read(bound)['objections']
        self.assertEqual([(item['claim'], item['material']) for item in saved],
                         [(item['claim'], item['material']) for item in report['objections']])
        self.assertEqual(review.read(self.assessment)['dispositions'][1], hidden_disposition)

    def test_reader_action_override_is_only_allowed_on_unresolved_dispositions(self):
        disposition = self.result['dispositions'][0]
        for status, override in (('accepted', False), ('resolved', False), ('unresolved', 'false')):
            with self.subTest(status=status, override=override):
                disposition.update(status=status, reader_action_required=override, evidence=self.ref)
                with self.assertRaisesRegex(ValueError, 'reader_action_required'):
                    self.render()

    def test_foreign_change_context_precedes_recommendation_and_findings(self):
        self.plan["changes"][0]["opening"] = "context"
        self.save(self.plan_file, self.plan)
        self.receipt = self.root / "context-receipt.json"
        review.prepare(self.plan_file, self.receipt)
        result = self.result["changes"][0]
        result["context"] = {"text": "アップロード画面でサイズ制限を表示する変更です。", "evidence": self.ref}
        for structured in (False, True):
            with self.subTest(structured=structured):
                raw, bound = self.root / "report.json", self.root / "advice.json"
                if structured:
                    self.save(raw, self.structured_report())
                    review.bind_advice(self.receipt, raw, None, bound)
                self.save(self.assessment, self.result)
                output = review.render(self.receipt, self.assessment, advice_file=bound if structured else None)
                first = result["context"]["text"]
                recommendation = '推奨：' if structured else result["delivery"]["summary"]
                self.assertLess(output.index(first), output.index(recommendation))
                if structured:
                    self.assertLess(output.index(recommendation), output.index("#### 修正する点"))
                else:
                    self.assertLess(output.index(recommendation), output.index("#### 確認する点"))
        result.pop("context")
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "context-first review needs"):
            review.render(self.receipt, self.assessment, advice_file=bound)

    def test_feature_sections_and_approach_tree_render_before_detailed_review_once(self):
        self.plan["changes"][0]["opening"] = "context"
        self.save(self.plan_file, self.plan)
        self.receipt = self.root / "structured-context-receipt.json"
        review.prepare(self.plan_file, self.receipt)
        raw, bound = self.root/'report.json', self.root/'advice.json'
        report = self.structured_report()
        self.save(raw, report)
        review.bind_advice(self.receipt, raw, None, bound)
        result = self.result["changes"][0]
        table = "| 操作 | 結果 |\n|---|---|\n| ファイルを選ぶ | サイズ制限を表示する |"
        result["context"] = {"evidence": self.ref, "sections": {
            "feature": "アップロード画面の説明", "purpose": "制限を伝える", "cause": "画面ごとに単位が違う",
            "approach": "共通の表示設定にそろえる", "remaining": table,
            "comparison": "共通設定と画面ごとの設定を比較"}}
        tree = "全画面で共通の単位が必要か\n├─ 必要 → 共通設定\n└─ 不要 → 各画面で設定"
        result["decisions"] = [{"text": "表示対象を確認してください。", "tree": tree,
                                "before_recommendation": True, "objections": ["scope"]}]
        self.save(self.assessment, self.result)
        output = review.render(self.receipt, self.assessment, advice_file=bound)
        parts = ["#### 仕様と現状", "#### 今回の目的", "#### 取り得る案", "#### 判断ツリー", tree,
                 "暫定案：", "#### 変更の背景", "#### PRの修正方式", "#### それでも残る問題",
                 table, "#### 修正する点"]
        self.assertNotIn("修正が必要な点があります。", output)
        self.assertEqual([output.index(part) for part in parts], sorted(output.index(part) for part in parts))
        self.assertEqual(output.count("```text\n" + tree + "\n```"), 1)
        self.assertLess(output.index(tree), output.index("表示対象を確認してください。"))
        self.assertIn(report['objections'][0]['claim'], output)

    def test_known_owner_can_keep_findings_first(self):
        self.plan["changes"][0]["opening"] = "findings"
        self.save(self.plan_file, self.plan)
        self.receipt = self.root / "findings-receipt.json"
        review.prepare(self.plan_file, self.receipt)
        self.assertTrue(self.render().startswith("### upload\n\nサイズ表示には標準の設定が適切。"))

    def test_structured_reader_text_cannot_be_rewritten_after_binding(self):
        report=self.structured_report()
        raw,bound=self.root/'report.json',self.root/'advice.json'
        self.save(raw,report)
        review.bind_advice(self.receipt,raw,None,bound)
        edited=review.read(bound)
        edited['reader_changes'][0]['summary']='Different conclusion.'
        self.save(bound,edited)
        self.save(self.assessment,self.result)
        with self.assertRaisesRegex(ValueError,'reader text changed'):
            review.render(self.receipt,self.assessment,advice_file=bound)

    def test_resolved_material_claims_do_not_turn_private_dispositions_into_review_text(self):
        report=self.structured_report()
        report['objections'][0]['claim'] += '\n\n保存済みの値にもこの単位が適用されます。'
        raw,bound=self.root/'report.json',self.root/'advice.json'
        self.save(raw,report)
        review.bind_advice(self.receipt,raw,None,bound)
        for item in self.result['dispositions']:
            item.update(status='resolved',reason='既存の単位契約を照合して解消した。',evidence=self.ref)
        self.save(self.assessment,self.result)
        output=review.render(self.receipt,self.assessment,advice_file=bound)
        self.assertIn(report['changes'][0]['summary'], output)
        self.assertNotIn(report['objections'][0]['claim'], output)
        self.assertNotIn('既存の単位契約を照合して解消した。', output)
        self.assertNotIn('解消済み', output)
        self.assertIn('判断・確認してほしい点：ありません。', output)

    def test_independent_recommendations_remain_visible_after_agreement_without_objections(self):
        report = self.structured_report()
        claude_view = '標準の設定を推奨します。すべての画面で同じ上限を使うためです。'
        report['changes'][0]['summary'] = claude_view
        report['objections'] = []
        self.result['dispositions'] = []
        initial_view = '画面別の設定を推奨します。画面によって上限が違うと見ていました。'
        self.result['changes'][0]['initial_view'] = initial_view
        self.result['changes'][0]['reason'] = '表示先を照合して共通の上限だと確認したため、標準の設定を採用します。'
        raw, bound = self.root / 'report.json', self.root / 'advice.json'
        self.save(raw, report)
        review.bind_advice(self.receipt, raw, None, bound)
        self.save(self.assessment, self.result)

        output = review.render(self.receipt, self.assessment, advice_file=bound)

        self.assertIn('**Codexの見解**\n\n' + initial_view, output)
        self.assertIn('**Claudeの見解**\n\n' + claude_view, output)
        self.assertNotIn(self.result['changes'][0]['reason'], output)
        self.assertNotIn('推奨：標準の設定', output)

    def test_advisor_automatically_gets_the_frozen_project_terminology(self):
        glossary = self.root/'terms.md'
        glossary.write_text('Use the configured product term.')
        packet = self.root/'advisor-packet.txt'
        self.save(self.evidence_list, {'request': 'request.txt',
            'descriptions': [{'change': 'upload', 'file': 'description.txt'}],
            'diffs': [], 'sources': [], 'diff_unavailable': {'upload': 'No diff'}})
        with patch.dict(os.environ, CODEX_PROJECT_TERMINOLOGY_SNAPSHOT=json.dumps([str(glossary)])):
            review.advisor_input(self.receipt, self.evidence_list, None, packet)
        self.assertIn('"kind": "terminology"', packet.read_text())
        self.assertEqual(packet.read_text().count(glossary.read_text()), 1)

    def test_run_advisor_uses_one_call_and_automatically_binds_its_report(self):
        report=self.structured_report()
        self.save(self.evidence_list,{'request':'request.txt',
            'descriptions':[{'change':'upload','file':'description.txt'}],
            'diffs':[],'sources':[],'diff_unavailable':{'upload':'No implementation diff supplied.'}})
        def call(*args,**kwargs):
            json.dump(report,kwargs['stdout'],ensure_ascii=False)
            return SimpleNamespace(returncode=0)
        with patch.object(review.subprocess,'run',side_effect=call) as launch:
            bound=review.run_advisor(self.receipt,self.evidence_list,None,self.root/'advisor')
        self.assertEqual(launch.call_count,1)
        self.assertEqual(review.read(bound)['objections'][0]['claim'],report['objections'][0]['claim'])

    def test_missing_lookup_result_is_not_completion(self):
        self.result["changes"][0]["lookup_results"] = []
        with self.assertRaisesRegex(ValueError, "planned lookup"):
            self.render()

    def test_missing_objection_cannot_disappear(self):
        self.result["dispositions"] = []
        with self.assertRaisesRegex(ValueError, "objection"):
            self.render()

    def test_resolution_needs_evidence(self):
        self.result["dispositions"][0]["status"] = "resolved"
        with self.assertRaisesRegex(ValueError, "Evidence is missing"):
            self.render()

    def test_counterevidence_can_resolve_without_forcing_a_change(self):
        self.result["dispositions"][0].update(status="resolved", reason="標準仕様を確認", evidence=self.ref)
        self.result["changes"][0]["delivery"].update(summary="サイズ表示には標準の設定が適切。", decisions=[],
            claude_summary="受理条件への懸念は標準仕様を確認して解消した。")
        output = self.render()
        self.assertIn("判断・確認してほしい点：ありません", output)
        self.assertIn("標準仕様を確認して解消", output)
        self.assertNotIn("Claudeからの異論", output)

    def test_wrong_quote_does_not_count_as_research(self):
        self.result["changes"][0]["lookup_results"][0]["evidence"] = [{"file": "source.txt", "quote": "Not in source"}]
        with self.assertRaisesRegex(ValueError, "absent"):
            self.render()

    def test_plan_and_source_cannot_be_replaced_before_delivery(self):
        self.plan["objections"] = []
        self.save(self.plan_file, self.plan)
        with self.assertRaisesRegex(ValueError, "plan changed"):
            self.render()

    def test_changed_source_is_detected(self):
        (self.root / "source.txt").write_text("Edited after planning")
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.render()

    def test_priority_codes_cannot_substitute_for_reasoning(self):
        self.result["changes"][0]["delivery"]["summary"] = "P2なので直す"
        with self.assertRaisesRegex(ValueError, "priority codes"):
            self.render()

    def test_recommendation_is_one_of_the_compared_options(self):
        self.result["changes"][0]["choice"] = "別の未比較方式"
        with self.assertRaisesRegex(ValueError, "compared options"):
            self.render()

    def research(self, with_web=True, mechanism_checks=None):
        self.plan["changes"][0]["mechanisms"] = ["File API"]
        self.plan["implementation"] = "implementation and prior conclusion must not be sent"
        self.save(self.plan_file, self.plan)
        self.receipt = self.root / "research-receipt.json"
        review.prepare(self.plan_file, self.receipt)

        def native(command, **kwargs):
            answer = Path(command[command.index("-o") + 1])
            self.save(answer, {"changes": [{"id": "upload", "options": [{"name": "native size",
                "capability": "reads bytes", "source": "https://example.test/spec", "compatibility": "supported",
                "caveat": "check the consumer"}], "goal_checks": [{"id": "unit", "condition": "サイズを表示する",
                    "expected": "バイト単位の値になる", "requirement": "単位はバイト"}],
                "mechanism_checks": mechanism_checks or [], "limits": "not a runtime test"}]})
            if with_web:
                kwargs["stdout"].write(json.dumps({"type": "item.completed", "item": {
                    "type": "web_search", "action": {"type": "open_page", "url": "https://example.test/spec"}}}) + "\n")
            kwargs["stdout"].write(json.dumps({"type": "turn.completed"}) + "\n")
            return SimpleNamespace(returncode=0)

        with patch.object(review.subprocess, "run", side_effect=native):
            return review.discover(self.receipt, self.root / "research", Path("/verified/codex"), "configured-model", "medium", self.evidence_list)

    def test_research_input_excludes_implementation_and_prior_conclusions(self):
        self.research()
        packet = (self.root / "research/input.json").read_text()
        self.assertIn("File API", packet)
        self.assertNotIn("implementation", packet)
        self.assertNotIn("Reviewer", packet)
        self.assertNotIn("source.txt", packet)
        self.assertIn("ORIGINAL_REQUIREMENT_SENTINEL", packet)

    def test_memory_only_research_does_not_count_as_discovery(self):
        with self.assertRaisesRegex(ValueError, "discovery did not complete"):
            self.research(with_web=False)

    def test_independently_found_candidate_cannot_be_silently_omitted(self):
        discovery = self.research()
        self.result["changes"][0]["discovery_assessment"] = []
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "every independently discovered"):
            review.render(self.receipt, self.assessment, discovery)

    def test_discovery_result_cannot_be_rewritten_for_delivery(self):
        discovery = self.research()
        result = review.read(discovery)
        result["changes"][0]["options"] = []
        self.save(discovery, result)
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "not bound"):
            review.render(self.receipt, self.assessment, discovery)

    def test_startup_permission_fault_identifies_the_same_producer_permission_flow(self):
        self.plan["changes"][0]["mechanisms"] = ["File API"]
        self.save(self.plan_file, self.plan)
        receipt = self.root / "startup-receipt.json"
        review.prepare(self.plan_file, receipt)

        def native(command, **kwargs):
            kwargs["stderr"].write("failed to initialize in-process app-server client: Operation not permitted")
            return SimpleNamespace(returncode=1)

        with patch.object(review.subprocess, "run", side_effect=native) as invoke:
            with self.assertRaisesRegex(ValueError, "same discover producer.*normal permission flow"):
                review.discover(receipt, self.root / "startup", Path("/verified/codex"), "configured-model", "medium", self.evidence_list)
            self.assertEqual(invoke.call_count, 1)
        self.assertEqual(review.read(self.root / "startup/execution.json")["process_exit"], 1)

    def bind_late_advice(self):
        report = self.root / "advisor.txt"
        report.write_text("The native option has a compatibility limit.")
        objections = self.root / "advisor-objections.json"
        self.save(objections, [{"id": "compatibility", "change": "upload", "claim": "互換条件が残る",
            "material": True, "evidence": [{"file": "advisor.txt", "quote": "has a compatibility limit"}]}])
        bound = self.root / "advice.json"
        review.bind_advice(self.receipt, report, objections, bound)
        return bound

    def test_late_advisor_cannot_invalidate_the_prepared_goal_or_lose_an_objection(self):
        bound = self.bind_late_advice()
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "Every planned change and objection"):
            review.render(self.receipt, self.assessment, advice_file=bound)
        self.result["dispositions"].append({"id": "compatibility", "status": "unresolved",
            "reason": "対応条件をまだ確認できない", "evidence": []})
        self.result["changes"][0]["delivery"]["decisions"].append({"text": "互換条件が残るため対応条件を確認してください。",
            "objections": ["compatibility"], "goal_checks": []})
        self.save(self.assessment, self.result)
        output = review.render(self.receipt, self.assessment, advice_file=bound)
        self.assertIn("互換条件が残る", output)
        self.assertEqual(review.digest(self.plan_file), review.read(self.receipt)["plan_sha256"])

    def test_changed_advisor_report_is_not_the_bound_review(self):
        bound = self.bind_late_advice()
        (self.root / "advisor.txt").write_text("Replaced after binding")
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "Advisor objections changed"):
            review.render(self.receipt, self.assessment, advice_file=bound)

    def test_advisor_input_uses_originals_without_main_decision_or_earlier_review(self):
        self.plan["choice"] = "MAIN_DECISION_SENTINEL"
        self.save(self.plan_file, self.plan)
        receipt = self.root / "input-receipt.json"
        review.prepare(self.plan_file, receipt)
        (self.root / "request.txt").write_text("Review the size display.")
        (self.root / "change.diff").write_text("diff --git a/display.py b/display.py\n")
        bundle = self.root / "evidence.json"
        self.save(bundle, {"request": "request.txt", "descriptions": [{"change": "upload", "file": "source.txt"}],
            "diffs": [{"change": "upload", "file": "change.diff"}], "sources": []})
        output = self.root / "advisor-input.txt"
        review.advisor_input(receipt, bundle, None, output)
        prompt = output.read_text()
        self.assertIn("Review the size display.", prompt)
        self.assertIn("diff --git", prompt)
        self.assertNotIn("MAIN_DECISION_SENTINEL", prompt)
        self.assertNotIn("受理条件は未確認", prompt)

    def test_source_derived_expected_outcome_cannot_be_skipped(self):
        discovery = self.research()
        self.result["changes"][0]["discovery_assessment"] = [{"name": "native size", "reason": "標準機能で足りる"}]
        self.result["changes"][0]["goal_check_assessment"] = []
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "every source-derived expected outcome"):
            review.render(self.receipt, self.assessment, discovery)

    def test_candidate_specific_promise_does_not_gate_an_equivalent_alternative(self):
        discovery = self.research(mechanism_checks=[{"id": "custom-conversion",
            "condition": "独自変換を使う場合", "expected": "独自変換を検証する",
            "requirement": "The size display uses bytes."}])
        result = self.result["changes"][0]
        result["discovery_assessment"] = [{"name": "native size", "reason": "標準機能で同じ表示になる"}]
        result["goal_check_assessment"] = [{"id": "unit", "status": "met",
            "actual": "バイト単位で表示", "reason": "標準機能が要件を満たす", "evidence": self.ref}]
        result["mechanism_check_assessment"] = [{"id": "custom-conversion", "status": "not_applicable",
            "reason": "選択した標準機能は独自変換を使わない"}]
        self.save(self.assessment, self.result)
        output = review.render(self.receipt, self.assessment, discovery)
        self.assertIn("修正が必要な点：0件", output)
        self.assertNotIn("独自変換を検証する", output)

        result["goal_check_assessment"][0].update(status="not_met", actual="別の単位")
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "goal mismatch"):
            review.render(self.receipt, self.assessment, discovery)

    def test_mechanism_classification_cannot_silently_drop_a_recorded_promise(self):
        discovery = self.research(mechanism_checks=[{"id": "candidate-promise",
            "condition": "候補方式を使う場合", "expected": "候補固有の条件",
            "requirement": "The size display uses bytes."}])
        result = self.result["changes"][0]
        result["discovery_assessment"] = [{"name": "native size", "reason": "標準機能"}]
        result["goal_check_assessment"] = [{"id": "unit", "status": "met",
            "actual": "バイト単位", "reason": "要件と一致", "evidence": self.ref}]
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "mechanism promises separately"):
            review.render(self.receipt, self.assessment, discovery)

    def test_goal_mismatch_is_visible_even_if_the_recommendation_sounds_clean(self):
        discovery = self.research()
        self.result["changes"][0]["discovery_assessment"] = [{"name": "native size", "reason": "標準機能で足りる"}]
        self.result["changes"][0]["goal_check_assessment"] = [{"id": "unit", "status": "not_met",
            "actual": "別の単位を表示する", "reason": "要件と表示が一致しない", "evidence": self.ref}]
        self.result["changes"][0]["findings"] = [{"location": "display.py:12",
            "comment": "サイズ表示が別の単位を表示するため、バイト単位の値になるよう修正してください。",
            "evidence": self.ref, "goal_checks": ["unit"]}]
        self.save(self.assessment, self.result)
        output = review.render(self.receipt, self.assessment, discovery)
        self.assertIn("バイト単位の値になる", output)
        self.assertIn("別の単位を表示する", output)
        self.assertIn("修正が必要な点：1件", output)

    def test_clean_summary_cannot_hide_material_unresolved_claim(self):
        self.result["changes"][0]["delivery"].update(summary="問題ありません。", decisions=[])
        with self.assertRaisesRegex(ValueError, "unresolved objection requiring reader action"):
            self.render()

    def test_goal_mismatch_cannot_disappear_in_reader_view(self):
        discovery = self.research()
        self.result["changes"][0]["discovery_assessment"] = [{"name": "native size", "reason": "標準機能"}]
        self.result["changes"][0]["goal_check_assessment"] = [{"id": "unit", "status": "not_met",
            "actual": "別の単位", "reason": "不一致", "evidence": self.ref}]
        self.save(self.assessment, self.result)
        with self.assertRaisesRegex(ValueError, "goal mismatch"):
            review.render(self.receipt, self.assessment, discovery)

    def test_coverage_cannot_reference_a_nonexistent_item(self):
        self.result["changes"][0]["delivery"]["decisions"][0]["objections"].append("invented")
        with self.assertRaisesRegex(ValueError, "unknown or differently scoped"):
            self.render()

    def test_internal_comparisons_are_validated_but_not_dumped(self):
        self.plan["changes"][0]["unknowns"] = ["INTERNAL_UNKNOWN"]
        self.save(self.plan_file, self.plan)
        self.receipt = self.root / "comparison-receipt.json"
        review.prepare(self.plan_file, self.receipt)
        self.result["changes"][0]["options"].append({"name": "INTERNAL_CANDIDATE",
            "assessment": "INTERNAL_COMPARISON", "evidence": self.ref})
        output = self.render()
        self.assertNotIn("INTERNAL_", output)
        self.result["changes"][0]["options"][1]["evidence"] = []
        with self.assertRaisesRegex(ValueError, "Evidence is missing"):
            self.render()


class ResearchObservationTests(unittest.TestCase):
    def event(self, server, tool, result=None, error=None):
        return {'type':'item.completed','item':{'type':'mcp_tool_call','server':server,
            'tool':tool,'arguments':{'libraryId':'/example/library'},'result':result,'error':error}}

    def test_public_documentation_reads_are_valid_without_allowing_arbitrary_mcp(self):
        events=[self.event('context7','resolve-library-id',{'content':[{'type':'text','text':'library'}]}),
                self.event('context7','query-docs',{'content':[{'type':'text','text':'Official option reference.'}]})]
        result=review.research_observations(events)
        self.assertEqual(result['unexpected_actions'],[])
        self.assertEqual(len(result['documentation_actions']),1)
        self.assertEqual(result['documentation_actions'][0]['tool'],'query-docs')
        other=review.research_observations([self.event('workspace','read-private-document'),
                                          self.event('context7','execute-code')])
        self.assertEqual(other['unexpected_actions'],['mcp_tool_call','mcp_tool_call'])
        self.assertEqual(other['documentation_actions'],[])

    def test_resolution_and_failed_lookup_do_not_establish_documentation_research(self):
        events=[self.event('context7','resolve-library-id',{'content':[{'type':'text','text':'library'}]}),
                self.event('context7','query-docs',error={'message':'unavailable'}),
                self.event('context7','query-docs',{'isError':True,'content':[]})]
        result=review.research_observations(events)
        self.assertEqual(result['unexpected_actions'],[])
        self.assertEqual(result['documentation_actions'],[])


if __name__ == "__main__":
    unittest.main()
