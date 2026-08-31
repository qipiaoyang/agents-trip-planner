"""预置工作流 - A股分析场景的六大范式实例"""
from app.agents.workflow.patterns import PatternBuilder


# ── 1. Chain: A股分析链 ──────────────────────────────

stock_chain = PatternBuilder.chain(
    workflow_id="chain",
    name="A股分析链",
    steps=[
        {
            "id": "retrieve",
            "name": "数据检索",
            "prompt": "根据用户问题，梳理需要检索的股票数据维度（龙虎榜、涨停、情绪、题材等）"
        },
        {
            "id": "analyze",
            "name": "趋势分析",
            "prompt": "基于检索到的数据，分析市场趋势和个股特征"
        },
        {
            "id": "summarize",
            "name": "结论总结",
            "prompt": "综合分析结果，给出简洁的投资建议和风险提示"
        }
    ]
)


# ── 2. Router: 问题分类路由 ──────────────────────────

stock_router = PatternBuilder.router(
    workflow_id="router",
    name="问题分类路由",
    classify_prompt="请分析用户问题，判断属于以下哪个类别：龙虎榜、涨停分析、市场情绪、热点题材",
    routes={
        "龙虎榜": {
            "id": "dragon_tiger",
            "name": "龙虎榜分析",
            "prompt": "基于检索数据，分析龙虎榜的机构买卖情况、游资动向"
        },
        "涨停分析": {
            "id": "limit_up",
            "name": "涨停分析",
            "prompt": "基于检索数据，分析涨停股票的连板情况、涨停原因"
        },
        "市场情绪": {
            "id": "sentiment",
            "name": "情绪分析",
            "prompt": "基于检索数据，分析市场涨跌家数、封板率、情绪指数"
        },
        "热点题材": {
            "id": "themes",
            "name": "题材分析",
            "prompt": "基于检索数据，分析当前热点题材及关联个股"
        }
    }
)


# ── 3. Map-Reduce: 多股并行分析 ─────────────────────

def _split_stocks(state):
    """拆分多只股票"""
    input_text = state.input
    # 简单按逗号或空格拆分股票代码
    codes = [c.strip() for c in input_text.replace("，", ",").split(",") if c.strip()]
    if not codes:
        codes = [input_text]
    return f"需要分析以下股票: {', '.join(codes)}"


stock_map_reduce = PatternBuilder.map_reduce(
    workflow_id="map_reduce",
    name="多股并行分析",
    split_fn=_split_stocks,
    map_prompt="分析以下股票的资金流向、技术面和基本面",
    reduce_prompt="综合所有股票的分析结果，对比各股强弱，给出排序和投资建议"
)


# ── 4. Reflexion: 高质量分析 ────────────────────────

stock_reflexion = PatternBuilder.reflexion(
    workflow_id="reflexion",
    name="反思式分析",
    generate_prompt="基于检索数据，生成详细的A股投资分析报告",
    evaluate_prompt="评估以上分析报告的质量，从数据准确性、逻辑性、完整性三个维度打分",
    condition_desc="分析报告数据准确、逻辑清晰、结论完整",
    max_iterations=3
)


# ── 5. Debate: 多空辩论 ─────────────────────────────

stock_debate = PatternBuilder.debate(
    workflow_id="debate",
    name="多空辩论",
    debaters=[
        {
            "id": "bull",
            "name": "看多方",
            "prompt": "从看多角度分析该股票/市场，找出利好因素、上涨逻辑"
        },
        {
            "id": "bear",
            "name": "看空方",
            "prompt": "从看空角度分析该股票/市场，找出利空因素、下跌风险"
        },
        {
            "id": "neutral",
            "name": "中性方",
            "prompt": "从中性角度客观分析该股票/市场，权衡多空因素"
        }
    ],
    judge_prompt="综合看多、看空、中性三方的分析，给出客观平衡的最终结论和投资建议"
)


# ── 6. Supervisor: 监督者协调 ────────────────────────

stock_supervisor = PatternBuilder.supervisor(
    workflow_id="supervisor",
    name="监督者协调",
    supervisor_prompt="分析用户的问题，规划需要执行的分析步骤（检索、技术分析、基本面分析、风险评估）",
    workers=[
        {
            "id": "researcher",
            "name": "数据检索员",
            "prompt": "检索与用户问题相关的股票数据（龙虎榜、涨停、题材等）"
        },
        {
            "id": "technician",
            "name": "技术分析师",
            "prompt": "基于检索数据，进行技术面分析（K线形态、量价关系、趋势判断）"
        },
        {
            "id": "fundamentalist",
            "name": "基本面分析师",
            "prompt": "基于检索数据，进行基本面分析（财务、行业、政策）"
        },
        {
            "id": "risk_manager",
            "name": "风险评估师",
            "prompt": "评估投资风险，给出仓位建议和止损位"
        }
    ],
    aggregator_prompt="综合检索、技术分析、基本面分析、风险评估的结果，给出完整的投资建议报告"
)