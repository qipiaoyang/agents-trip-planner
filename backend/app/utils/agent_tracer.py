"""Agent执行轨迹追踪

提供以下功能：
1. 完整的执行轨迹记录（输入→检索→思考→输出）
2. 上下文来源追踪（RAG检索、记忆、工具调用）
3. 幻觉检测（基于置信度、上下文匹配度）
4. 执行时间统计
5. 可追溯的日志记录
"""
import time
import uuid
import json
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from pathlib import Path


_trace_config = {
    "trace_dir": "./traces",
    "enabled": True,
}


def load_trace_config():
    """从配置加载轨迹参数"""
    try:
        from app.config import config
        _trace_config["trace_dir"] = getattr(config, 'TRACE_DIR', "./traces")
        _trace_config["enabled"] = getattr(config, 'TRACES_ENABLED', True)
    except Exception:
        pass


load_trace_config()


@dataclass
class TraceStep:
    """单个执行步骤"""
    step_id: str
    step_type: str
    timestamp: float
    duration_ms: float = 0.0
    input: str = ""
    output: str = ""
    context: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: str = ""


@dataclass
class ExecutionTrace:
    """完整的执行轨迹"""
    trace_id: str
    request_id: str
    session_id: str
    agent_name: str
    start_time: float
    end_time: float = 0.0
    total_duration_ms: float = 0.0
    steps: List[TraceStep] = field(default_factory=list)
    final_output: str = ""
    hallucination_score: float = 0.0
    confidence_score: float = 1.0
    
    def add_step(self, step: TraceStep):
        """添加执行步骤"""
        self.steps.append(step)
    
    def finish(self, final_output: str):
        """完成执行"""
        self.end_time = time.time()
        self.total_duration_ms = (self.end_time - self.start_time) * 1000
        self.final_output = final_output
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "trace_id": self.trace_id,
            "request_id": self.request_id,
            "session_id": self.session_id,
            "agent_name": self.agent_name,
            "start_time": datetime.fromtimestamp(self.start_time).isoformat(),
            "end_time": datetime.fromtimestamp(self.end_time).isoformat() if self.end_time else None,
            "total_duration_ms": round(self.total_duration_ms, 2),
            "steps": [
                {
                    "step_id": step.step_id,
                    "step_type": step.step_type,
                    "timestamp": datetime.fromtimestamp(step.timestamp).isoformat(),
                    "duration_ms": round(step.duration_ms, 2),
                    "input": step.input[:2000],
                    "output": step.output[:2000],
                    "context": step.context,
                    "metadata": step.metadata,
                    "error": step.error,
                }
                for step in self.steps
            ],
            "final_output": self.final_output[:2000],
            "hallucination_score": round(self.hallucination_score, 3),
            "confidence_score": round(self.confidence_score, 3),
        }
    
    def save(self, directory: str = None):
        """保存轨迹到文件"""
        if not _trace_config["enabled"]:
            return
        dir_path = directory or _trace_config["trace_dir"]
        Path(dir_path).mkdir(exist_ok=True)
        filename = f"{self.trace_id}.json"
        filepath = Path(dir_path) / filename
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)


class HallucinationDetector:
    """幻觉检测器"""
    
    def __init__(self):
        self.keywords = [
            "可能", "也许", "大概", "据说", "传言", "据称",
            "不确定", "无法确认", "没有数据", "未检索到",
            "凭空猜测", "推测", "估计", "假设",
        ]
    
    def detect(self, output: str, context: str = "") -> Dict[str, Any]:
        """检测疑似幻觉
        
        Args:
            output: Agent的输出
            context: 用于生成输出的上下文
        
        Returns:
            包含检测结果的字典
        """
        score = 0.0
        reasons = []
        
        # 1. 检查关键词（表示不确定性）
        for keyword in self.keywords:
            if keyword in output:
                score += 0.1
                reasons.append(f"包含不确定性关键词: {keyword}")
        
        # 2. 检查上下文匹配度
        if context:
            context_chars = set(context.lower())
            output_chars = set(output.lower())
            overlap = len(context_chars & output_chars) / max(len(context_chars), 1)
            if overlap < 0.3:
                score += 0.3
                reasons.append(f"上下文匹配度低: {overlap:.2f}")
        
        # 3. 检查数字/代码是否在上下文中出现
        import re
        numbers = re.findall(r"\d{4,}", output)
        for num in numbers:
            if num not in context:
                score += 0.1
                reasons.append(f"数字未在上下文中出现: {num}")
        
        # 4. 检查是否包含未验证的断言
        claims = [
            "经分析", "研究表明", "数据显示", "据统计",
            "专家认为", "市场普遍认为", "业内人士指出",
        ]
        for claim in claims:
            if claim in output:
                score += 0.15
                reasons.append(f"包含未验证断言: {claim}")
        
        # 5. 检查输出长度（过短可能表示敷衍）
        if len(output.strip()) < 50:
            score += 0.2
            reasons.append("输出过短，可能未充分分析")
        
        return {
            "score": min(score, 1.0),
            "is_hallucination": score > 0.5,
            "reasons": reasons,
            "confidence": max(0.0, 1.0 - score),
        }


class AgentTracer:
    """Agent执行轨迹追踪器"""
    
    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self.traces: Dict[str, ExecutionTrace] = {}
        self.hallucination_detector = HallucinationDetector()
    
    def start_trace(self, request_id: str, session_id: str, input_text: str) -> ExecutionTrace:
        """开始新的执行轨迹"""
        trace_id = f"trace_{uuid.uuid4().hex[:12]}"
        trace = ExecutionTrace(
            trace_id=trace_id,
            request_id=request_id,
            session_id=session_id,
            agent_name=self.agent_name,
            start_time=time.time(),
        )
        
        # 记录输入步骤
        trace.add_step(TraceStep(
            step_id=f"step_input",
            step_type="input",
            timestamp=time.time(),
            input=input_text,
            context={"source": "user"},
        ))
        
        self.traces[trace_id] = trace
        return trace
    
    def add_step(
        self,
        trace_id: str,
        step_type: str,
        input: str = "",
        output: str = "",
        context: Dict[str, Any] = None,
        metadata: Dict[str, Any] = None,
        error: str = "",
    ):
        """添加执行步骤"""
        if trace_id not in self.traces:
            return
        
        trace = self.traces[trace_id]
        step = TraceStep(
            step_id=f"step_{len(trace.steps) + 1}",
            step_type=step_type,
            timestamp=time.time(),
            input=input,
            output=output,
            context=context or {},
            metadata=metadata or {},
            error=error,
        )
        
        # 计算与上一步的时间差
        if trace.steps:
            step.duration_ms = (step.timestamp - trace.steps[-1].timestamp) * 1000
        
        trace.add_step(step)
    
    def finish_trace(self, trace_id: str, final_output: str, context: str = ""):
        """完成执行轨迹并检测幻觉"""
        if trace_id not in self.traces:
            return None
        
        trace = self.traces[trace_id]
        trace.finish(final_output)
        
        # 检测幻觉
        detection = self.hallucination_detector.detect(final_output, context)
        trace.hallucination_score = detection["score"]
        trace.confidence_score = detection["confidence"]
        
        # 添加幻觉检测步骤
        trace.add_step(TraceStep(
            step_id=f"step_hallucination",
            step_type="hallucination_check",
            timestamp=time.time(),
            input=final_output[:500],
            output=str(detection),
            context=detection,
        ))
        
        # 保存轨迹
        trace.save()
        
        # 清理旧轨迹（保留最近100条）
        if len(self.traces) > 100:
            old_trace_ids = sorted(self.traces.keys())[:-100]
            for tid in old_trace_ids:
                del self.traces[tid]
        
        return trace
    
    def get_trace(self, trace_id: str) -> Optional[ExecutionTrace]:
        """获取轨迹"""
        return self.traces.get(trace_id)
    
    def get_recent_traces(self, limit: int = 10) -> List[ExecutionTrace]:
        """获取最近的轨迹"""
        return sorted(
            self.traces.values(),
            key=lambda t: t.start_time,
            reverse=True
        )[:limit]


# 创建全局追踪器实例
agent_tracer = AgentTracer("stock_analysis")
