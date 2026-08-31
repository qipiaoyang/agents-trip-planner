"""预置工作流"""
from app.agents.workflow.presets.stock_analysis import (
    stock_chain, stock_router, stock_map_reduce, stock_reflexion,
    stock_debate, stock_supervisor
)
from app.agents.workflow.patterns import PATTERN_METADATA

PRESET_WORKFLOWS = {
    "chain": stock_chain,
    "router": stock_router,
    "map_reduce": stock_map_reduce,
    "reflexion": stock_reflexion,
    "debate": stock_debate,
    "supervisor": stock_supervisor,
}

__all__ = [
    "PRESET_WORKFLOWS", "PATTERN_METADATA",
    "stock_chain", "stock_router", "stock_map_reduce",
    "stock_reflexion", "stock_debate", "stock_supervisor"
]