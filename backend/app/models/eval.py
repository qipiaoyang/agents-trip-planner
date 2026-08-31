"""RAG 评估数据模型"""
from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class TestCase(BaseModel):
    """测试用例"""
    id: str = Field(..., description="测试用例ID")
    question: str = Field(..., description="用户问题")
    ground_truth_answer: str = Field(..., description="标准答案")
    ground_truth_sources: List[str] = Field(default_factory=list, description="标准相关文档ID列表")
    expected_data_type: Optional[str] = Field(None, description="期望数据类型")
    difficulty: str = Field("medium", description="难度: easy/medium/hard")
    tags: List[str] = Field(default_factory=list, description="标签")


class RetrievalMetrics(BaseModel):
    """检索质量指标"""
    context_precision: float = Field(0.0, description="上下文精准率")
    context_recall: float = Field(0.0, description="上下文召回率")
    mrr: float = Field(0.0, description="平均倒数排名")
    hit_rate: float = Field(0.0, description="命中率")
    retrieved_sources: List[str] = Field(default_factory=list)


class GenerationMetrics(BaseModel):
    """生成质量指标"""
    faithfulness: float = Field(0.0, description="忠实度: 回答是否基于检索内容")
    answer_relevance: float = Field(0.0, description="回答相关性")
    answer_correctness: float = Field(0.0, description="回答正确性")
    completeness: float = Field(0.0, description="回答完整性")
    judge_reason: str = Field("", description="LLM Judge 评分理由")


class PerformanceMetrics(BaseModel):
    """性能指标"""
    retrieval_latency_ms: float = Field(0.0, description="检索延迟(ms)")
    generation_latency_ms: float = Field(0.0, description="生成延迟(ms)")
    e2e_latency_ms: float = Field(0.0, description="端到端延迟(ms)")
    total_tokens: int = Field(0, description="总Token消耗")


class EvalResult(BaseModel):
    """单条评估结果"""
    test_case_id: str
    question: str
    answer: str
    retrieval: RetrievalMetrics
    generation: GenerationMetrics
    performance: PerformanceMetrics
    passed: bool = Field(True, description="是否通过(综合分>=0.7)")


class EvalSummary(BaseModel):
    """评估汇总"""
    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0

    # 检索指标均值
    avg_context_precision: float = 0.0
    avg_context_recall: float = 0.0
    avg_mrr: float = 0.0
    avg_hit_rate: float = 0.0

    # 生成指标均值
    avg_faithfulness: float = 0.0
    avg_answer_relevance: float = 0.0
    avg_answer_correctness: float = 0.0
    avg_completeness: float = 0.0

    # 性能指标均值
    avg_retrieval_latency_ms: float = 0.0
    avg_generation_latency_ms: float = 0.0
    avg_e2e_latency_ms: float = 0.0
    avg_total_tokens: int = 0

    # 分组统计
    by_difficulty: dict = Field(default_factory=dict)
    by_data_type: dict = Field(default_factory=dict)


class EvalReport(BaseModel):
    """完整评估报告"""
    eval_id: str
    timestamp: datetime = Field(default_factory=datetime.now)
    model_used: str = ""
    summary: EvalSummary
    results: List[EvalResult]
    failed_cases: List[dict] = Field(default_factory=list)


class EvalRunRequest(BaseModel):
    """评估执行请求"""
    difficulty: Optional[str] = Field(None, description="按难度过滤: easy/medium/hard")
    tags: Optional[List[str]] = Field(None, description="按标签过滤")
    case_ids: Optional[List[str]] = Field(None, description="指定测试用例ID")
    top_k: int = Field(5, description="检索top-k")