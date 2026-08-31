"""六大范式构造器 - Chain/Router/MapReduce/Reflexion/Debate/Supervisor"""
from typing import List, Optional, Callable
from app.agents.workflow.base import Workflow
from app.agents.workflow.nodes import LLMNode, RouterNode, AggregatorNode, ConditionNode, ToolNode


class PatternBuilder:
    """工作流范式构造器"""

    # ── 1. Chain（链式）──────────────────────────────

    @staticmethod
    def chain(
        workflow_id: str,
        steps: List[dict],
        name: str = ""
    ) -> Workflow:
        """
        构造链式工作流
        steps: [{"id": "step1", "prompt": "...", "name": "检索"}, ...]
        """
        wf = Workflow(workflow_id, name or "链式工作流")
        prev_id = None
        for i, step in enumerate(steps):
            node = LLMNode(
                node_id=step["id"],
                prompt=step.get("prompt", ""),
                name=step.get("name", step["id"]),
                system_prompt=step.get("system_prompt", "你是一个专业的A股市场分析助手。")
            )
            wf.add_node(node)
            if prev_id:
                wf.add_edge(prev_id, step["id"])
            prev_id = step["id"]
        if steps:
            wf.set_entry(steps[0]["id"]).set_exit(steps[-1]["id"])
        return wf

    # ── 2. Router（路由）──────────────────────────────

    @staticmethod
    def router(
        workflow_id: str,
        classify_prompt: str,
        routes: dict,
        name: str = ""
    ) -> Workflow:
        """
        构造路由工作流
        routes: {"龙虎榜": {"id": "dragon_node", "prompt": "..."}, "涨停": {...}}
        """
        wf = Workflow(workflow_id, name or "路由工作流")

        # 路由分类节点
        route_targets = {label: cfg["id"] for label, cfg in routes.items()}
        router_node = RouterNode(
            node_id="classifier",
            routes=route_targets,
            prompt=classify_prompt,
            name="问题分类"
        )
        wf.add_node(router_node)

        for label, cfg in routes.items():
            node = LLMNode(
                node_id=cfg["id"],
                prompt=cfg.get("prompt", ""),
                name=cfg.get("name", cfg["id"])
            )
            wf.add_node(node)
            wf.add_edge("classifier", cfg["id"])

        wf.set_entry("classifier").set_exit(list(routes.values())[-1]["id"])
        return wf

    # ── 3. Map-Reduce（映射归约）──────────────────────

    @staticmethod
    def map_reduce(
        workflow_id: str,
        split_fn: Callable,
        map_prompt: str,
        reduce_prompt: str,
        name: str = "",
        max_parallel: int = 5
    ) -> Workflow:
        """
        构造Map-Reduce工作流
        split_fn: 拆分函数 (state) -> ["item1", "item2", ...]
        """
        wf = Workflow(workflow_id, name or "映射归约工作流")

        # 拆分节点
        split_node = ToolNode(
            node_id="splitter",
            tool_fn=split_fn,
            name="任务拆分"
        )
        wf.add_node(split_node)

        # Map节点（动态处理）
        map_node = LLMNode(
            node_id="mapper",
            prompt=map_prompt,
            name="并行处理"
        )
        wf.add_node(map_node)
        wf.add_edge("splitter", "mapper")

        # Reduce节点
        reduce_node = AggregatorNode(
            node_id="reducer",
            prompt=reduce_prompt,
            name="归约汇总",
            dependencies=["mapper"]
        )
        wf.add_node(reduce_node)
        wf.add_edge("mapper", "reducer")

        wf.set_entry("splitter").set_exit("reducer")
        return wf

    # ── 4. Reflexion（反思）──────────────────────────────

    @staticmethod
    def reflexion(
        workflow_id: str,
        generate_prompt: str,
        evaluate_prompt: str,
        condition_desc: str,
        max_iterations: int = 3,
        name: str = ""
    ) -> Workflow:
        """
        构造反思工作流：生成 → 评估 → 条件判断 → (不通过则重新生成)
        """
        wf = Workflow(workflow_id, name or "反思工作流")

        gen_node = LLMNode(
            node_id="generator",
            prompt=generate_prompt,
            name="生成回答"
        )
        wf.add_node(gen_node)

        eval_node = LLMNode(
            node_id="evaluator",
            prompt=evaluate_prompt,
            name="评估质量"
        )
        wf.add_node(eval_node)
        wf.add_edge("generator", "evaluator")

        cond_node = ConditionNode(
            node_id="checker",
            condition_desc=condition_desc,
            name="质量检查"
        )
        wf.add_node(cond_node)
        wf.add_edge("evaluator", "checker")

        # 通过 → 输出节点
        output_node = LLMNode(
            node_id="finalizer",
            prompt="请整理并输出最终答案。",
            name="最终输出"
        )
        wf.add_node(output_node)
        wf.add_edge("checker", "finalizer", condition="pass")

        # 不通过 → 回到生成节点
        wf.add_edge("checker", "generator", condition="fail")

        wf.set_entry("generator").set_exit("finalizer").set_max_iterations(max_iterations)
        return wf

    # ── 5. Debate（辩论）──────────────────────────────

    @staticmethod
    def debate(
        workflow_id: str,
        debaters: List[dict],
        judge_prompt: str,
        name: str = ""
    ) -> Workflow:
        """
        构造辩论工作流
        debaters: [{"id": "bull", "prompt": "从看多角度...", "name": "看多"},
                   {"id": "bear", "prompt": "从看空角度...", "name": "看空"}]
        """
        wf = Workflow(workflow_id, name or "辩论工作流")

        # 辩论者节点
        debater_ids = []
        for debater in debaters:
            node = LLMNode(
                node_id=debater["id"],
                prompt=debater["prompt"],
                name=debater.get("name", debater["id"])
            )
            wf.add_node(node)
            debater_ids.append(debater["id"])

        # 裁判节点
        judge_node = AggregatorNode(
            node_id="judge",
            prompt=judge_prompt,
            name="裁判综合",
            dependencies=debater_ids
        )
        wf.add_node(judge_node)

        # 辩论者 → 裁判
        for did in debater_ids:
            wf.add_edge(did, "judge")

        wf.set_entry(debater_ids[0]).set_exit("judge")
        return wf

    # ── 6. Supervisor（监督者）──────────────────────────────

    @staticmethod
    def supervisor(
        workflow_id: str,
        supervisor_prompt: str,
        workers: List[dict],
        aggregator_prompt: str,
        name: str = ""
    ) -> Workflow:
        """
        构造监督者工作流
        workers: [{"id": "researcher", "prompt": "检索...", "name": "检索员"}, ...]
        """
        wf = Workflow(workflow_id, name or "监督者工作流")

        # 监督者节点
        supervisor_node = LLMNode(
            node_id="supervisor",
            prompt=supervisor_prompt,
            name="任务分配",
            system_prompt="你是任务协调者，请分析任务并规划执行步骤。"
        )
        wf.add_node(supervisor_node)

        # 工作节点
        worker_ids = []
        for worker in workers:
            node = LLMNode(
                node_id=worker["id"],
                prompt=worker["prompt"],
                name=worker.get("name", worker["id"])
            )
            wf.add_node(node)
            wf.add_edge("supervisor", worker["id"])
            worker_ids.append(worker["id"])

        # 汇总节点
        agg_node = AggregatorNode(
            node_id="aggregator",
            prompt=aggregator_prompt,
            name="结果汇总",
            dependencies=worker_ids
        )
        wf.add_node(agg_node)

        for wid in worker_ids:
            wf.add_edge(wid, "aggregator")

        wf.set_entry("supervisor").set_exit("aggregator")
        return wf


# 范式元数据（供前端展示）
PATTERN_METADATA = {
    "chain": {
        "name": "链式 (Chain)",
        "description": "串行执行：A→B→C，上一步输出作为下一步输入",
        "icon": "→",
        "color": "#1890ff"
    },
    "router": {
        "name": "路由 (Router)",
        "description": "条件路由：根据输入动态选择处理路径",
        "icon": "⇉",
        "color": "#52c41a"
    },
    "map_reduce": {
        "name": "映射归约 (Map-Reduce)",
        "description": "并行处理+归约：拆分子任务并行执行，结果汇总",
        "icon": "⇶",
        "color": "#722ed1"
    },
    "reflexion": {
        "name": "反思 (Reflexion)",
        "description": "生成-评估-修正循环，达到质量阈值后输出",
        "icon": "↻",
        "color": "#fa8c16"
    },
    "debate": {
        "name": "辩论 (Debate)",
        "description": "多视角辩论：多Agent从不同角度分析，裁判综合判定",
        "icon": "⇄",
        "color": "#eb2f96"
    },
    "supervisor": {
        "name": "监督者 (Supervisor)",
        "description": "中央调度：监督者分配任务给工作Agent，收集结果",
        "icon": "⬆",
        "color": "#13c2c2"
    }
}