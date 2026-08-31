"""RAG 评估服务 - 检索质量 + 生成质量 + 性能指标"""
import json
import time
import uuid
import os
from datetime import datetime
from openai import OpenAI
from app.config import config
from app.models.eval import (
    TestCase, EvalResult, EvalReport, EvalSummary,
    RetrievalMetrics, GenerationMetrics, PerformanceMetrics
)
from app.services.vector_service import vector_service


class EvalService:
    """RAG 评估核心服务"""

    def __init__(self):
        # DeepSeek 本地模型作为 LLM Judge
        self.judge_client = OpenAI(
            api_key=config.DEEPSEEK_API_KEY,
            base_url=config.DEEPSEEK_API_BASE
        )
        self.judge_model = config.DEEPSEEK_MODEL
        self.dataset_path = config.EVAL_DATASET_PATH
        self.report_dir = config.EVAL_REPORT_DIR
        os.makedirs(self.report_dir, exist_ok=True)

    # ── 测试集管理 ──────────────────────────────────

    def load_dataset(self) -> list[TestCase]:
        """加载测试数据集"""
        with open(self.dataset_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [TestCase(**tc) for tc in data["test_cases"]]

    def filter_cases(
        self,
        cases: list[TestCase],
        difficulty: str = None,
        tags: list[str] = None,
        case_ids: list[str] = None
    ) -> list[TestCase]:
        """按条件过滤测试用例"""
        filtered = cases
        if case_ids:
            filtered = [c for c in filtered if c.id in case_ids]
        if difficulty:
            filtered = [c for c in filtered if c.difficulty == difficulty]
        if tags:
            filtered = [c for c in filtered if any(t in c.tags for t in tags)]
        return filtered

    # ── 评估执行 ──────────────────────────────────

    def run_eval(
        self,
        difficulty: str = None,
        tags: list[str] = None,
        case_ids: list[str] = None,
        top_k: int = None
    ) -> EvalReport:
        """执行完整评估流程"""
        all_cases = self.load_dataset()
        cases = self.filter_cases(all_cases, difficulty, tags, case_ids)

        eval_id = f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        results = []

        for tc in cases:
            result = self._eval_single(tc, top_k or config.EVAL_TOP_K)
            results.append(result)

        # 汇总
        summary = self._build_summary(results, cases)
        failed_cases = [
            {
                "test_case_id": r.test_case_id,
                "question": r.question,
                "reason": r.generation.judge_reason
            }
            for r in results if not r.passed
        ]

        report = EvalReport(
            eval_id=eval_id,
            timestamp=datetime.now(),
            model_used=self.judge_model,
            summary=summary,
            results=results,
            failed_cases=failed_cases
        )

        # 持久化报告
        self._save_report(report)
        return report

    def _eval_single(self, tc: TestCase, top_k: int) -> EvalResult:
        """评估单条测试用例"""
        # 1. 检索阶段
        t0 = time.time()
        retrieved = vector_service.search_stock_data(
            query=tc.question,
            top_k=top_k
        )
        t1 = time.time()
        retrieval_latency = (t1 - t0) * 1000

        # 2. 检索指标
        retrieval_metrics = self._calc_retrieval_metrics(
            retrieved, tc.ground_truth_sources
        )

        # 3. 生成阶段 - 组装上下文并调用 RAG
        context = "\n\n".join(r["content"] for r in retrieved)
        t2 = time.time()
        answer, gen_tokens = self._generate_answer(tc.question, context)
        t3 = time.time()
        gen_latency = (t3 - t2) * 1000

        # 4. 生成指标 - LLM Judge 评估
        gen_metrics = self._judge_generation(
            question=tc.question,
            context=context,
            answer=answer,
            ground_truth=tc.ground_truth_answer
        )

        # 5. 性能指标
        perf_metrics = PerformanceMetrics(
            retrieval_latency_ms=round(retrieval_latency, 1),
            generation_latency_ms=round(gen_latency, 1),
            e2e_latency_ms=round(retrieval_latency + gen_latency, 1),
            total_tokens=gen_tokens
        )

        # 6. 综合判断
        overall = (
            retrieval_metrics.context_precision * 0.3 +
            gen_metrics.faithfulness * 0.3 +
            gen_metrics.answer_relevance * 0.2 +
            gen_metrics.answer_correctness * 0.2
        )
        passed = overall >= 0.7

        return EvalResult(
            test_case_id=tc.id,
            question=tc.question,
            answer=answer,
            retrieval=retrieval_metrics,
            generation=gen_metrics,
            performance=perf_metrics,
            passed=passed
        )

    # ── 检索指标计算 ──────────────────────────────

    def _calc_retrieval_metrics(
        self,
        retrieved: list[dict],
        ground_truth_sources: list[str]
    ) -> RetrievalMetrics:
        """计算检索质量指标"""
        retrieved_ids = [r["id"] for r in retrieved]
        gt_set = set(ground_truth_sources)

        # 命中的相关文档
        hits = [rid for rid in retrieved_ids if rid in gt_set or
                any(gt in rid for gt in gt_set)]

        # Precision = 命中数 / 检索数
        precision = len(hits) / len(retrieved_ids) if retrieved_ids else 0.0

        # Recall = 命中数 / Ground Truth 总数
        recall = len(hits) / len(gt_set) if gt_set else 0.0

        # MRR = 1 / 第一个命中的排名
        mrr = 0.0
        for i, rid in enumerate(retrieved_ids):
            if rid in gt_set or any(gt in rid for gt in gt_set):
                mrr = 1.0 / (i + 1)
                break

        # Hit Rate
        hit_rate = 1.0 if hits else 0.0

        return RetrievalMetrics(
            context_precision=round(precision, 4),
            context_recall=round(recall, 4),
            mrr=round(mrr, 4),
            hit_rate=hit_rate,
            retrieved_sources=retrieved_ids
        )

    # ── 生成阶段 ──────────────────────────────────

    def _generate_answer(self, question: str, context: str) -> tuple[str, int]:
        """调用 RAG 生成回答"""
        if not context.strip():
            return "未检索到相关数据，无法回答。", 0

        prompt = (
            f"你是一个专业的A股市场分析助手。基于以下检索数据回答问题。\n\n"
            f"## 检索数据\n{context}\n\n"
            f"## 问题\n{question}\n\n"
            f"请基于数据回答，不要编造信息。"
        )
        resp = self.judge_client.chat.completions.create(
            model=self.judge_model,
            messages=[
                {"role": "system", "content": "你是专业的A股市场分析助手。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=500
        )
        answer = resp.choices[0].message.content
        tokens = resp.usage.total_tokens if resp.usage else 0
        return answer, tokens

    # ── LLM Judge 生成质量评估 ──────────────────────

    def _judge_generation(
        self,
        question: str,
        context: str,
        answer: str,
        ground_truth: str
    ) -> GenerationMetrics:
        """使用 DeepSeek 作为 LLM Judge 评估生成质量"""
        prompt = f"""请评估以下RAG系统的回答质量，从四个维度打分(0.0-1.0)。

## 用户问题
{question}

## 检索上下文
{context}

## 系统回答
{answer}

## 标准答案
{ground_truth}

## 评分标准
1. faithfulness (忠实度): 回答是否完全基于检索上下文，无幻觉(0=严重幻觉, 1=完全忠实)
2. answer_relevance (回答相关性): 回答是否直接切中用户问题(0=完全跑题, 1=高度相关)
3. answer_correctness (正确性): 回答是否与标准答案一致(0=完全错误, 1=完全正确)
4. completeness (完整性): 是否覆盖了标准答案的所有要点(0=遗漏多, 1=完整覆盖)

请严格输出JSON格式:
{{"faithfulness": 0.0, "answer_relevance": 0.0, "answer_correctness": 0.0, "completeness": 0.0, "reason": "评分理由"}}"""

        try:
            resp = self.judge_client.chat.completions.create(
                model=self.judge_model,
                messages=[
                    {"role": "system", "content": "你是严格的RAG评估专家。只输出JSON。"},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                max_tokens=300
            )
            result = json.loads(resp.choices[0].message.content)
            return GenerationMetrics(
                faithfulness=float(result.get("faithfulness", 0.0)),
                answer_relevance=float(result.get("answer_relevance", 0.0)),
                answer_correctness=float(result.get("answer_correctness", 0.0)),
                completeness=float(result.get("completeness", 0.0)),
                judge_reason=result.get("reason", "")
            )
        except Exception as e:
            return GenerationMetrics(
                judge_reason=f"LLM Judge 评估失败: {str(e)}"
            )

    # ── 汇总报告 ──────────────────────────────────

    def _build_summary(self, results: list[EvalResult], cases: list[TestCase]) -> EvalSummary:
        """构建评估汇总"""
        n = len(results)
        if n == 0:
            return EvalSummary()

        passed = [r for r in results if r.passed]
        failed = [r for r in results if not r.passed]

        # 按难度分组
        by_difficulty = {}
        case_map = {c.id: c for c in cases}
        for diff in ["easy", "medium", "hard"]:
            diff_results = [r for r in results if case_map.get(r.test_case_id, TestCase(id="", question="", ground_truth_answer="", difficulty=diff)).difficulty == diff]
            if diff_results:
                by_difficulty[diff] = {
                    "count": len(diff_results),
                    "avg_precision": round(sum(r.retrieval.context_precision for r in diff_results) / len(diff_results), 4),
                    "avg_faithfulness": round(sum(r.generation.faithfulness for r in diff_results) / len(diff_results), 4)
                }

        # 按数据类型分组
        by_data_type = {}
        for r in results:
            dt = case_map.get(r.test_case_id, TestCase(id="", question="", ground_truth_answer="")).expected_data_type or "unknown"
            if dt not in by_data_type:
                by_data_type[dt] = {"count": 0, "avg_precision": 0.0, "avg_recall": 0.0, "values": []}
            by_data_type[dt]["count"] += 1
            by_data_type[dt]["values"].append(r)

        for dt in by_data_type:
            vals = by_data_type[dt]["values"]
            by_data_type[dt]["avg_precision"] = round(sum(r.retrieval.context_precision for r in vals) / len(vals), 4)
            by_data_type[dt]["avg_recall"] = round(sum(r.retrieval.context_recall for r in vals) / len(vals), 4)
            del by_data_type[dt]["values"]

        return EvalSummary(
            total_cases=n,
            passed_cases=len(passed),
            failed_cases=len(failed),
            avg_context_precision=round(sum(r.retrieval.context_precision for r in results) / n, 4),
            avg_context_recall=round(sum(r.retrieval.context_recall for r in results) / n, 4),
            avg_mrr=round(sum(r.retrieval.mrr for r in results) / n, 4),
            avg_hit_rate=round(sum(r.retrieval.hit_rate for r in results) / n, 4),
            avg_faithfulness=round(sum(r.generation.faithfulness for r in results) / n, 4),
            avg_answer_relevance=round(sum(r.generation.answer_relevance for r in results) / n, 4),
            avg_answer_correctness=round(sum(r.generation.answer_correctness for r in results) / n, 4),
            avg_completeness=round(sum(r.generation.completeness for r in results) / n, 4),
            avg_retrieval_latency_ms=round(sum(r.performance.retrieval_latency_ms for r in results) / n, 1),
            avg_generation_latency_ms=round(sum(r.performance.generation_latency_ms for r in results) / n, 1),
            avg_e2e_latency_ms=round(sum(r.performance.e2e_latency_ms for r in results) / n, 1),
            avg_total_tokens=sum(r.performance.total_tokens for r in results) // n,
            by_difficulty=by_difficulty,
            by_data_type=by_data_type
        )

    # ── 报告持久化 ──────────────────────────────────

    def _save_report(self, report: EvalReport) -> None:
        """保存评估报告到文件"""
        filepath = os.path.join(self.report_dir, f"{report.eval_id}.json")
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(report.model_dump_json(indent=2))

    def load_report(self, eval_id: str) -> dict:
        """加载历史评估报告"""
        filepath = os.path.join(self.report_dir, f"{eval_id}.json")
        if not os.path.exists(filepath):
            return {"error": f"报告不存在: {eval_id}"}
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)

    def list_reports(self) -> list[dict]:
        """列出所有历史评估报告"""
        reports = []
        if not os.path.exists(self.report_dir):
            return reports
        for filename in sorted(os.listdir(self.report_dir), reverse=True):
            if filename.endswith(".json"):
                filepath = os.path.join(self.report_dir, filename)
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                reports.append({
                    "eval_id": data.get("eval_id"),
                    "timestamp": data.get("timestamp"),
                    "total_cases": data.get("summary", {}).get("total_cases"),
                    "passed_cases": data.get("summary", {}).get("passed_cases")
                })
        return reports


eval_service = EvalService()