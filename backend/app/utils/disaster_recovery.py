"""容灾恢复机制

提供以下功能：
1. 多 LLM 后端切换（故障转移）
2. 降级策略（返回缓存结果或简化响应）
3. 熔断机制（防止雪崩）
4. 健康检查
5. 备用响应生成
"""
import time
import logging
from typing import Callable, Optional, Dict, Any, List, Tuple
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class LLMBackend:
    """LLM 后端配置"""
    name: str
    api_key: str
    base_url: str
    model: str
    priority: int = 0
    enabled: bool = True
    healthy: bool = True
    last_checked: float = 0.0
    error_count: int = 0


@dataclass
class CircuitBreakerState:
    """熔断器状态"""
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"
    
    state: str = CLOSED
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: float = 0.0


class CircuitBreaker:
    """熔断器实现
    
    状态转换：
    - CLOSED → OPEN：连续失败次数达到阈值
    - OPEN → HALF_OPEN：经过冷却时间后
    - HALF_OPEN → CLOSED：成功调用
    - HALF_OPEN → OPEN：再次失败
    """
    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        success_threshold: int = 3,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.success_threshold = success_threshold
        self._state = CircuitBreakerState()

    @property
    def state(self) -> str:
        """获取当前状态"""
        if self._state.state == CircuitBreakerState.OPEN:
            if time.time() - self._state.last_failure_time >= self.recovery_timeout:
                self._state.state = CircuitBreakerState.HALF_OPEN
                logger.info("Circuit breaker transitioned to HALF_OPEN")
        return self._state.state

    def record_success(self):
        """记录成功调用"""
        if self._state.state == CircuitBreakerState.HALF_OPEN:
            self._state.success_count += 1
            if self._state.success_count >= self.success_threshold:
                self._state.state = CircuitBreakerState.CLOSED
                self._state.success_count = 0
                self._state.failure_count = 0
                logger.info("Circuit breaker transitioned to CLOSED")
        elif self._state.state == CircuitBreakerState.CLOSED:
            self._state.failure_count = 0

    def record_failure(self):
        """记录失败调用"""
        self._state.failure_count += 1
        self._state.last_failure_time = time.time()
        
        if self._state.state == CircuitBreakerState.CLOSED:
            if self._state.failure_count >= self.failure_threshold:
                self._state.state = CircuitBreakerState.OPEN
                logger.warning("Circuit breaker transitioned to OPEN")
        elif self._state.state == CircuitBreakerState.HALF_OPEN:
            self._state.state = CircuitBreakerState.OPEN
            self._state.success_count = 0
            logger.warning("Circuit breaker transitioned to OPEN from HALF_OPEN")

    def is_available(self) -> bool:
        """判断是否可用"""
        return self.state != CircuitBreakerState.OPEN


class DisasterRecovery:
    """容灾恢复管理器"""
    def __init__(self):
        self.backends: Dict[str, LLMBackend] = {}
        self.circuit_breakers: Dict[str, CircuitBreaker] = {}
        self._fallback_response_cache: Dict[str, str] = {}

    def register_backend(self, backend: LLMBackend):
        """注册 LLM 后端"""
        self.backends[backend.name] = backend
        self.circuit_breakers[backend.name] = CircuitBreaker()
        logger.info(f"Registered LLM backend: {backend.name}")

    def get_available_backends(self) -> List[LLMBackend]:
        """获取可用的后端列表（按优先级排序）"""
        available = []
        for backend in self.backends.values():
            if backend.enabled and backend.healthy:
                cb = self.circuit_breakers.get(backend.name)
                if cb and cb.is_available():
                    available.append(backend)
        
        return sorted(available, key=lambda x: x.priority, reverse=True)

    async def try_backends(
        self,
        func: Callable[[LLMBackend], Any],
        fallback_response: Optional[str] = None,
    ) -> Tuple[Any, str]:
        """尝试所有可用后端，直到成功
        
        Args:
            func: 接收后端配置的函数，返回调用结果
            fallback_response: 所有后端都失败时的降级响应
            
        Returns:
            (结果, 使用的后端名称)
        """
        import asyncio
        
        available_backends = self.get_available_backends()
        
        if not available_backends:
            logger.warning("No available LLM backends, using fallback")
            if fallback_response:
                return fallback_response, "fallback"
            raise Exception("No available LLM backends")

        last_exception = None
        for backend in available_backends:
            cb = self.circuit_breakers[backend.name]
            
            try:
                result = await func(backend)
                cb.record_success()
                logger.info(f"Successfully used backend: {backend.name}")
                return result, backend.name
            except Exception as e:
                last_exception = e
                cb.record_failure()
                logger.warning(f"Failed to use backend {backend.name}: {e}")

        # 所有后端都失败，使用降级响应
        logger.error("All LLM backends failed, using fallback")
        if fallback_response:
            return fallback_response, "fallback"
        
        raise Exception(f"All LLM backends failed: {last_exception}")

    def generate_fallback_response(self, query: str) -> str:
        """生成降级响应"""
        cache_key = f"fallback_{hash(query) % 1000}"
        if cache_key in self._fallback_response_cache:
            return self._fallback_response_cache[cache_key]

        fallback = f"""抱歉，当前服务暂时不可用。
        
您的查询是："{query}"

请稍后重试，或尝试使用以下方式获取信息：
1. 查看股票官方公告
2. 查阅财经新闻网站
3. 使用证券交易软件查看实时数据

我们正在努力恢复服务，感谢您的理解！
"""
        self._fallback_response_cache[cache_key] = fallback
        return fallback

    async def health_check(self):
        """健康检查"""
        from openai import OpenAI
        
        for name, backend in self.backends.items():
            try:
                client = OpenAI(
                    api_key=backend.api_key,
                    base_url=backend.base_url
                )
                # 发送测试请求
                resp = client.chat.completions.create(
                    model=backend.model,
                    messages=[{"role": "user", "content": "ping"}],
                    max_tokens=10
                )
                backend.healthy = True
                backend.last_checked = time.time()
                logger.info(f"Health check passed for {name}")
            except Exception as e:
                backend.healthy = False
                backend.last_checked = time.time()
                backend.error_count += 1
                logger.warning(f"Health check failed for {name}: {e}")

    def get_status(self) -> Dict[str, Any]:
        """获取容灾系统状态"""
        return {
            "backends": {
                name: {
                    "enabled": backend.enabled,
                    "healthy": backend.healthy,
                    "priority": backend.priority,
                    "error_count": backend.error_count,
                    "last_checked": backend.last_checked,
                }
                for name, backend in self.backends.items()
            },
            "circuit_breakers": {
                name: {
                    "state": cb.state,
                    "failure_count": cb._state.failure_count,
                    "success_count": cb._state.success_count,
                }
                for name, cb in self.circuit_breakers.items()
            },
            "available_backends": [b.name for b in self.get_available_backends()],
        }


# 创建全局容灾管理器实例
disaster_recovery = DisasterRecovery()


def init_disaster_recovery(config):
    """初始化容灾系统"""
    failure_threshold = getattr(config, 'CIRCUIT_BREAKER_FAILURE_THRESHOLD', 3)
    recovery_timeout = getattr(config, 'CIRCUIT_BREAKER_OPEN_TIMEOUT', 60)
    
    if config.DEEPSEEK_API_KEY and config.DEEPSEEK_API_BASE:
        disaster_recovery.register_backend(LLMBackend(
            name="deepseek",
            api_key=config.DEEPSEEK_API_KEY,
            base_url=config.DEEPSEEK_API_BASE,
            model=config.DEEPSEEK_MODEL,
            priority=10,
        ))
        disaster_recovery.circuit_breakers["deepseek"] = CircuitBreaker(
            failure_threshold=failure_threshold,
            recovery_timeout=recovery_timeout,
        )
    
    if hasattr(config, 'OPENAI_API_KEY') and config.OPENAI_API_KEY:
        disaster_recovery.register_backend(LLMBackend(
            name="openai",
            api_key=config.OPENAI_API_KEY,
            base_url=getattr(config, 'OPENAI_API_BASE', "https://api.openai.com/v1"),
            model=getattr(config, 'OPENAI_MODEL', "gpt-4o-mini"),
            priority=5,
        ))
        disaster_recovery.circuit_breakers["openai"] = CircuitBreaker(
            failure_threshold=failure_threshold,
            recovery_timeout=recovery_timeout,
        )
    
    if hasattr(config, 'OLLAMA_API_BASE') and config.OLLAMA_API_BASE:
        disaster_recovery.register_backend(LLMBackend(
            name="ollama",
            api_key=getattr(config, 'OLLAMA_API_KEY', ""),
            base_url=config.OLLAMA_API_BASE,
            model=getattr(config, 'OLLAMA_MODEL', "deepseek-chat"),
            priority=1,
        ))
        disaster_recovery.circuit_breakers["ollama"] = CircuitBreaker(
            failure_threshold=failure_threshold,
            recovery_timeout=recovery_timeout,
        )
    
    logger.info(f"Disaster recovery initialized with {len(disaster_recovery.backends)} backends")
    return disaster_recovery


# 尝试自动初始化
try:
    from app.config import config
    init_disaster_recovery(config)
except Exception:
    # 如果在导入时无法初始化（比如 config 还没加载），稍后在 main.py 中会再次初始化
    pass
