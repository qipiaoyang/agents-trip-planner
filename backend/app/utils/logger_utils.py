"""结构化日志系统

提供以下功能：
1. JSON格式日志输出（便于日志分析和检索）
2. 多级别日志（DEBUG/INFO/WARNING/ERROR/CRITICAL）
3. 日志轮转（按大小和时间）
4. 日志过滤器（按模块、级别）
5. 结构化日志记录（包含请求ID、会话ID等）
"""
import os
import json
import logging
import logging.handlers
from datetime import datetime
from typing import Optional, Dict, Any
from pathlib import Path


_log_config = {
    "log_dir": "./logs",
    "max_size": 10 * 1024 * 1024,
    "backup_count": 5,
    "level": "INFO",
}


def load_log_config():
    """从配置加载日志参数"""
    try:
        from app.config import config
        _log_config["log_dir"] = getattr(config, 'LOG_DIR', "./logs")
        _log_config["max_size"] = getattr(config, 'LOG_MAX_SIZE', 10 * 1024 * 1024)
        _log_config["backup_count"] = getattr(config, 'LOG_BACKUP_COUNT', 5)
        _log_config["level"] = getattr(config, 'LOG_LEVEL', "INFO")
    except Exception:
        pass


load_log_config()


class JsonFormatter(logging.Formatter):
    """JSON格式日志格式化器"""
    
    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            "thread_id": record.thread,
            "process_id": record.process,
        }
        
        if hasattr(record, 'extra'):
            log_entry.update(record.extra)
        
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        
        if record.stack_info:
            log_entry["stack_info"] = self.formatStack(record.stack_info)
        
        return json.dumps(log_entry, ensure_ascii=False)


class StructuredLogger:
    """结构化日志记录器"""
    
    def __init__(self, name: str, level: str = None):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(getattr(logging, level.upper() if level else _log_config["level"].upper()))
        
        if not self.logger.handlers:
            self._setup_handlers()
    
    def _setup_handlers(self):
        """设置日志处理器"""
        log_dir = Path(_log_config["log_dir"])
        log_dir.mkdir(exist_ok=True)
        
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / f"{self.logger.name}.log",
            maxBytes=_log_config["max_size"],
            backupCount=_log_config["backup_count"],
            encoding="utf-8"
        )
        file_handler.setFormatter(JsonFormatter())
        
        console_handler = logging.StreamHandler()
        console_format = "%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s"
        console_handler.setFormatter(logging.Formatter(console_format))
        
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)
    
    def debug(self, message: str, **kwargs):
        self._log(logging.DEBUG, message, **kwargs)
    
    def info(self, message: str, **kwargs):
        self._log(logging.INFO, message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        self._log(logging.WARNING, message, **kwargs)
    
    def error(self, message: str, **kwargs):
        self._log(logging.ERROR, message, **kwargs)
    
    def critical(self, message: str, **kwargs):
        self._log(logging.CRITICAL, message, **kwargs)
    
    def _log(self, level: int, message: str, **kwargs):
        """通用日志方法"""
        if kwargs:
            record = logging.LogRecord(
                name=self.logger.name,
                level=level,
                pathname="",
                lineno=0,
                msg=message,
                args=(),
                exc_info=None
            )
            record.extra = kwargs
            self.logger.handle(record)
        else:
            self.logger.log(level, message)


class RequestLogger:
    """请求级别的日志记录器"""
    
    def __init__(self, request_id: str, session_id: Optional[str] = None):
        self.request_id = request_id
        self.session_id = session_id
        self.logger = StructuredLogger("request")
    
    def log(self, level: str, message: str, **kwargs):
        """记录请求相关日志"""
        base_data = {
            "request_id": self.request_id,
            "session_id": self.session_id,
        }
        base_data.update(kwargs)
        
        method = getattr(self.logger, level.lower())
        method(message, **base_data)
    
    def info(self, message: str, **kwargs):
        self.log("INFO", message, **kwargs)
    
    def warning(self, message: str, **kwargs):
        self.log("WARNING", message, **kwargs)
    
    def error(self, message: str, **kwargs):
        self.log("ERROR", message, **kwargs)


class AgentLogger:
    """Agent专用日志记录器"""
    
    def __init__(self, agent_name: str):
        self.agent_name = agent_name
        self.logger = StructuredLogger(f"agent.{agent_name}")
    
    def log_input(self, query: str, session_id: str = "", request_id: str = ""):
        """记录输入"""
        self.logger.info("Agent input received", **{
            "type": "input",
            "query": query[:500],
            "session_id": session_id,
            "request_id": request_id,
        })
    
    def log_output(self, response: str, session_id: str = "", request_id: str = "", tokens: int = 0):
        """记录输出"""
        self.logger.info("Agent output generated", **{
            "type": "output",
            "response": response[:500],
            "session_id": session_id,
            "request_id": request_id,
            "tokens": tokens,
        })
    
    def log_context(self, context_type: str, content: str, source: str = ""):
        """记录上下文"""
        self.logger.info("Context loaded", **{
            "type": "context",
            "context_type": context_type,
            "content": content[:500],
            "source": source,
        })
    
    def log_tool_call(self, tool_name: str, tool_args: dict, result: str = ""):
        """记录工具调用"""
        self.logger.info("Tool called", **{
            "type": "tool_call",
            "tool_name": tool_name,
            "tool_args": tool_args,
            "result": result[:200],
        })
    
    def log_hallucination(self, message: str, evidence: str = "", confidence: float = 0.0):
        """记录疑似幻觉"""
        self.logger.warning("Potential hallucination detected", **{
            "type": "hallucination",
            "message": message[:500],
            "evidence": evidence[:500],
            "confidence": confidence,
        })
    
    def log_error(self, error: Exception, step: str = ""):
        """记录错误"""
        self.logger.error(f"Error in {step}", **{
            "type": "error",
            "error_type": type(error).__name__,
            "error_message": str(error),
            "step": step,
        })


def setup_global_logging(level: str = "INFO"):
    """设置全局日志配置"""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    
    # 创建目录
    Path("logs").mkdir(exist_ok=True)


# 创建全局日志记录器
setup_global_logging()

agent_logger = AgentLogger("stock_analysis")
request_logger = StructuredLogger("request")
workflow_logger = StructuredLogger("workflow")
llm_logger = StructuredLogger("llm")
rag_logger = StructuredLogger("rag")
memory_logger = StructuredLogger("memory")
