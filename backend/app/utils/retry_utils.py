"""重试和容错工具

提供以下功能：
1. 重试装饰器（支持指数退避）
2. 超时控制
3. 重试上下文管理器
4. 错误分类和过滤
"""
import time
import asyncio
import functools
import logging
from typing import Callable, Optional, Tuple, Any, List, Type

logger = logging.getLogger(__name__)


class RetryConfig:
    """重试配置"""
    def __init__(
        self,
        max_retries: int = 3,
        initial_delay: float = 1.0,
        multiplier: float = 2.0,
        max_delay: float = 30.0,
        timeout: float = 60.0,
        retry_on_exceptions: Optional[List[Type[Exception]]] = None,
        retry_on_status_codes: Optional[List[int]] = None,
    ):
        self.max_retries = max_retries
        self.initial_delay = initial_delay
        self.multiplier = multiplier
        self.max_delay = max_delay
        self.timeout = timeout
        self.retry_on_exceptions = retry_on_exceptions or []
        self.retry_on_status_codes = retry_on_status_codes or []


class RetryError(Exception):
    """重试耗尽后的错误"""
    def __init__(self, message: str, last_exception: Optional[Exception] = None):
        super().__init__(message)
        self.last_exception = last_exception


class TimeoutError(Exception):
    """超时错误"""
    pass


def calculate_delay(attempt: int, config: RetryConfig) -> float:
    """计算重试延迟（指数退避）"""
    delay = config.initial_delay * (config.multiplier ** attempt)
    return min(delay, config.max_delay)


def should_retry(exception: Exception, config: RetryConfig) -> bool:
    """判断是否应该重试"""
    if config.retry_on_exceptions:
        for exc_type in config.retry_on_exceptions:
            if isinstance(exception, exc_type):
                return True
    
    return False


def retry(
    max_retries: int = 3,
    initial_delay: float = 1.0,
    multiplier: float = 2.0,
    max_delay: float = 30.0,
    timeout: float = 60.0,
    retry_on_exceptions: Optional[List[Type[Exception]]] = None,
    retry_on_status_codes: Optional[List[int]] = None,
    on_retry: Optional[Callable[[int, Exception], None]] = None,
):
    """重试装饰器
    
    Args:
        max_retries: 最大重试次数
        initial_delay: 初始延迟（秒）
        multiplier: 延迟倍增因子
        max_delay: 最大延迟（秒）
        timeout: 总超时时间（秒）
        retry_on_exceptions: 需要重试的异常类型列表
        retry_on_status_codes: 需要重试的HTTP状态码列表
        on_retry: 重试回调函数（接收重试次数和异常）
    """
    config = RetryConfig(
        max_retries=max_retries,
        initial_delay=initial_delay,
        multiplier=multiplier,
        max_delay=max_delay,
        timeout=timeout,
        retry_on_exceptions=retry_on_exceptions,
        retry_on_status_codes=retry_on_status_codes,
    )

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            start_time = time.time()
            last_exception = None

            for attempt in range(config.max_retries):
                try:
                    result = func(*args, **kwargs)
                    
                    if retry_on_status_codes:
                        if hasattr(result, 'status_code') and result.status_code in retry_on_status_codes:
                            raise Exception(f"HTTP {result.status_code}")
                    
                    return result
                except Exception as e:
                    last_exception = e
                    elapsed = time.time() - start_time

                    if elapsed >= config.timeout:
                        raise TimeoutError(f"Operation timed out after {config.timeout}s") from e

                    if not should_retry(e, config):
                        raise

                    if on_retry:
                        on_retry(attempt + 1, e)

                    if attempt < config.max_retries - 1:
                        delay = calculate_delay(attempt, config)
                        logger.warning(f"Retry {attempt + 1}/{config.max_retries} for {func.__name__}: {e}")
                        time.sleep(delay)

            raise RetryError(
                f"Failed after {config.max_retries} retries for {func.__name__}",
                last_exception
            )

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            start_time = time.time()
            last_exception = None

            for attempt in range(config.max_retries):
                try:
                    result = await func(*args, **kwargs)
                    
                    if retry_on_status_codes:
                        if hasattr(result, 'status_code') and result.status_code in retry_on_status_codes:
                            raise Exception(f"HTTP {result.status_code}")
                    
                    return result
                except Exception as e:
                    last_exception = e
                    elapsed = time.time() - start_time

                    if elapsed >= config.timeout:
                        raise TimeoutError(f"Operation timed out after {config.timeout}s") from e

                    if not should_retry(e, config):
                        raise

                    if on_retry:
                        on_retry(attempt + 1, e)

                    if attempt < config.max_retries - 1:
                        delay = calculate_delay(attempt, config)
                        logger.warning(f"Retry {attempt + 1}/{config.max_retries} for {func.__name__}: {e}")
                        await asyncio.sleep(delay)

            raise RetryError(
                f"Failed after {config.max_retries} retries for {func.__name__}",
                last_exception
            )

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


class RetryContext:
    """重试上下文管理器"""
    def __init__(self, config: RetryConfig):
        self.config = config
        self.attempt = 0
        self.start_time = 0.0

    async def __aenter__(self):
        self.start_time = time.time()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_val is not None:
            if not should_retry(exc_val, self.config):
                return False

            elapsed = time.time() - self.start_time
            if elapsed >= self.config.timeout:
                raise TimeoutError(f"Operation timed out after {self.config.timeout}s") from exc_val

            if self.attempt < self.config.max_retries - 1:
                delay = calculate_delay(self.attempt, self.config)
                logger.warning(f"Retry {self.attempt + 1}/{self.config.max_retries}: {exc_val}")
                await asyncio.sleep(delay)
                self.attempt += 1
                return True

        return False


def with_retry(
    func: Callable,
    config: Optional[RetryConfig] = None,
    *args,
    **kwargs
) -> Any:
    """带重试的函数调用"""
    if config is None:
        config = RetryConfig()

    start_time = time.time()
    last_exception = None

    for attempt in range(config.max_retries):
        try:
            if asyncio.iscoroutinefunction(func):
                return asyncio.run(func(*args, **kwargs))
            return func(*args, **kwargs)
        except Exception as e:
            last_exception = e
            elapsed = time.time() - start_time

            if elapsed >= config.timeout:
                raise TimeoutError(f"Operation timed out after {config.timeout}s") from e

            if not should_retry(e, config):
                raise

            if attempt < config.max_retries - 1:
                delay = calculate_delay(attempt, config)
                logger.warning(f"Retry {attempt + 1}/{config.max_retries} for {func.__name__}: {e}")
                time.sleep(delay)

    raise RetryError(
        f"Failed after {config.max_retries} retries for {func.__name__}",
        last_exception
    )


try:
    from app.config import config
    
    DEFAULT_RETRY_CONFIG = RetryConfig(
        max_retries=config.RETRY_MAX_RETRIES,
        initial_delay=config.RETRY_INITIAL_DELAY,
        multiplier=config.RETRY_MULTIPLIER,
        max_delay=config.RETRY_MAX_DELAY,
        timeout=config.RETRY_TIMEOUT,
    )
    
    LLM_RETRY_CONFIG = RetryConfig(
        max_retries=config.RETRY_MAX_RETRIES,
        initial_delay=config.RETRY_INITIAL_DELAY,
        multiplier=config.RETRY_MULTIPLIER,
        max_delay=config.RETRY_MAX_DELAY,
        timeout=config.RETRY_TIMEOUT * 2,
    )
    
    VECTOR_RETRY_CONFIG = RetryConfig(
        max_retries=config.RETRY_MAX_RETRIES + 2,
        initial_delay=config.RETRY_INITIAL_DELAY,
        multiplier=config.RETRY_MULTIPLIER,
        max_delay=min(config.RETRY_MAX_DELAY, 15.0),
        timeout=config.RETRY_TIMEOUT,
    )
    
    MCP_RETRY_CONFIG = RetryConfig(
        max_retries=config.RETRY_MAX_RETRIES,
        initial_delay=config.RETRY_INITIAL_DELAY,
        multiplier=config.RETRY_MULTIPLIER,
        max_delay=min(config.RETRY_MAX_DELAY, 10.0),
        timeout=config.RETRY_TIMEOUT,
    )
except Exception:
    DEFAULT_RETRY_CONFIG = RetryConfig()
    
    LLM_RETRY_CONFIG = RetryConfig(
        max_retries=3,
        initial_delay=2.0,
        multiplier=2.0,
        max_delay=30.0,
        timeout=120.0,
    )
    
    VECTOR_RETRY_CONFIG = RetryConfig(
        max_retries=5,
        initial_delay=1.0,
        multiplier=2.0,
        max_delay=15.0,
        timeout=60.0,
    )
    
    MCP_RETRY_CONFIG = RetryConfig(
        max_retries=3,
        initial_delay=1.0,
        multiplier=2.0,
        max_delay=10.0,
        timeout=60.0,
    )
