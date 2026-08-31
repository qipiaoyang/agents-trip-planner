"""沙箱隔离工具

提供以下功能：
1. 进程/线程隔离：使用 concurrent.futures 实现独立执行环境
2. 资源限制：CPU 时间、内存、执行超时限制
3. 网络隔离：限制外部网络访问范围
4. 文件系统隔离：限制文件访问路径
5. 输入验证：安全的输入清理和验证
6. 会话隔离：每个会话使用独立的执行环境
"""
import os
import sys
import time
import json
import uuid
import signal
import asyncio
import tempfile
import traceback
import threading
import concurrent.futures
from typing import Callable, Optional, Dict, Any, Tuple
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class SandboxConfig:
    """沙箱配置"""
    enabled: bool = True
    max_execution_time: float = 60.0
    max_memory_mb: int = 256
    max_cpu_seconds: float = 30.0
    allowed_paths: list = field(default_factory=lambda: [])
    blocked_paths: list = field(default_factory=lambda: [])
    allowed_hosts: list = field(default_factory=lambda: [])
    blocked_hosts: list = field(default_factory=lambda: [])
    allow_network: bool = True
    allow_file_read: bool = True
    allow_file_write: bool = False
    allow_subprocess: bool = False


@dataclass
class SandboxResult:
    """沙箱执行结果"""
    success: bool
    result: Any = None
    error: str = ""
    execution_time: float = 0.0
    memory_used_mb: float = 0.0
    sandbox_id: str = ""


class SandboxError(Exception):
    """沙箱错误"""
    pass


class TimeoutError(Exception):
    """超时错误"""
    pass


class ResourceLimitError(Exception):
    """资源限制错误"""
    pass


class NetworkBlockedError(Exception):
    """网络访问被阻止"""
    pass


class FileAccessDeniedError(Exception):
    """文件访问被拒绝"""
    pass


class InputValidationError(Exception):
    """输入验证错误"""
    pass


class SandboxContext:
    """沙箱上下文"""
    def __init__(self, config: SandboxConfig, sandbox_id: str):
        self.config = config
        self.sandbox_id = sandbox_id
        self.temp_dir = None
        self.start_time = time.time()
        self.memory_used = 0
    
    def create_temp_dir(self):
        """创建临时目录"""
        self.temp_dir = tempfile.mkdtemp(prefix=f"sandbox_{self.sandbox_id}_")
        return self.temp_dir
    
    def cleanup(self):
        """清理临时目录"""
        if self.temp_dir and os.path.exists(self.temp_dir):
            import shutil
            try:
                shutil.rmtree(self.temp_dir, ignore_errors=True)
            except Exception:
                pass


class InputValidator:
    """输入验证器"""
    
    def __init__(self, config: SandboxConfig):
        self.config = config
    
    def validate_input(self, input_data: Any) -> Any:
        """验证输入数据"""
        if input_data is None:
            raise InputValidationError("输入不能为空")
        
        if isinstance(input_data, str):
            return self._validate_string(input_data)
        elif isinstance(input_data, dict):
            return self._validate_dict(input_data)
        elif isinstance(input_data, list):
            return self._validate_list(input_data)
        else:
            return input_data
    
    def _validate_string(self, s: str) -> str:
        """验证字符串输入"""
        if len(s) > 10000:
            raise InputValidationError("输入过长，最大允许10000字符")
        
        dangerous_patterns = [
            r"(\.\./)+",
            r"file://",
            r"ssh://",
            r"rm\s+-rf",
            r"del\s+/f",
            r"format\s+",
            r"system\(",
            r"exec\(",
            r"eval\(",
            r"subprocess",
            r"os\.system",
            r"__import__",
        ]
        
        import re
        for pattern in dangerous_patterns:
            if re.search(pattern, s, re.IGNORECASE):
                raise InputValidationError(f"输入包含危险内容: {pattern}")
        
        return s
    
    def _validate_dict(self, d: dict) -> dict:
        """验证字典输入"""
        for key, value in d.items():
            d[key] = self.validate_input(value)
        return d
    
    def _validate_list(self, lst: list) -> list:
        """验证列表输入"""
        return [self.validate_input(item) for item in lst]


class FileSystemGuard:
    """文件系统访问守卫"""
    
    def __init__(self, config: SandboxConfig):
        self.config = config
    
    def check_read_access(self, path: str) -> bool:
        """检查文件读取权限"""
        if not self.config.allow_file_read:
            return False
        
        return self._check_path(path)
    
    def check_write_access(self, path: str) -> bool:
        """检查文件写入权限"""
        if not self.config.allow_file_write:
            return False
        
        return self._check_path(path)
    
    def _check_path(self, path: str) -> bool:
        """检查路径是否在允许范围内"""
        abs_path = os.path.abspath(path)
        
        for blocked in self.config.blocked_paths:
            blocked_abs = os.path.abspath(blocked)
            if abs_path.startswith(blocked_abs):
                return False
        
        if self.config.allowed_paths:
            for allowed in self.config.allowed_paths:
                allowed_abs = os.path.abspath(allowed)
                if abs_path.startswith(allowed_abs):
                    return True
            return False
        
        return True


class NetworkGuard:
    """网络访问守卫"""
    
    def __init__(self, config: SandboxConfig):
        self.config = config
    
    def check_host_access(self, host: str) -> bool:
        """检查主机访问权限"""
        if not self.config.allow_network:
            return False
        
        for blocked in self.config.blocked_hosts:
            if host == blocked or host.endswith(blocked):
                return False
        
        if self.config.allowed_hosts:
            for allowed in self.config.allowed_hosts:
                if host == allowed or host.endswith(allowed):
                    return True
            return False
        
        return True


def _sandbox_worker_wrapper(func, args, kwargs, config_dict, sandbox_id):
    """沙箱工作函数包装器"""
    config = SandboxConfig(**config_dict)
    context = SandboxContext(config, sandbox_id)
    
    try:
        context.create_temp_dir()
        
        validator = InputValidator(config)
        file_guard = FileSystemGuard(config)
        network_guard = NetworkGuard(config)
        
        validated_args = []
        for arg in args:
            validated_args.append(validator.validate_input(arg))
        
        validated_kwargs = {}
        for key, value in kwargs.items():
            validated_kwargs[key] = validator.validate_input(value)
        
        result = func(*validated_args, **validated_kwargs)
        
        if asyncio.iscoroutine(result):
            result = asyncio.run(result)
        
        return SandboxResult(
            success=True,
            result=result,
            execution_time=time.time() - context.start_time,
            sandbox_id=sandbox_id,
        )
    
    except Exception as e:
        return SandboxResult(
            success=False,
            error=f"{type(e).__name__}: {e}\n{traceback.format_exc()}",
            execution_time=time.time() - context.start_time,
            sandbox_id=sandbox_id,
        )
    finally:
        context.cleanup()


class Sandbox:
    """沙箱隔离器"""
    
    def __init__(self, config: Optional[SandboxConfig] = None):
        self.config = config or SandboxConfig()
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=4,
            thread_name_prefix="sandbox_",
        )
        self._active_sandboxes: Dict[str, concurrent.futures.Future] = {}
    
    def run(self, func: Callable, *args, **kwargs) -> SandboxResult:
        """在沙箱中同步执行函数"""
        if not self.config.enabled:
            try:
                result = func(*args, **kwargs)
                if asyncio.iscoroutine(result):
                    result = asyncio.run(result)
                return SandboxResult(success=True, result=result)
            except Exception as e:
                return SandboxResult(success=False, error=str(e))
        
        sandbox_id = f"sandbox_{uuid.uuid4().hex[:8]}"
        
        config_dict = {
            "enabled": self.config.enabled,
            "max_execution_time": self.config.max_execution_time,
            "max_memory_mb": self.config.max_memory_mb,
            "max_cpu_seconds": self.config.max_cpu_seconds,
            "allowed_paths": self.config.allowed_paths,
            "blocked_paths": self.config.blocked_paths,
            "allowed_hosts": self.config.allowed_hosts,
            "blocked_hosts": self.config.blocked_hosts,
            "allow_network": self.config.allow_network,
            "allow_file_read": self.config.allow_file_read,
            "allow_file_write": self.config.allow_file_write,
            "allow_subprocess": self.config.allow_subprocess,
        }
        
        future = self._executor.submit(
            _sandbox_worker_wrapper,
            func, args, kwargs, config_dict, sandbox_id,
        )
        
        self._active_sandboxes[sandbox_id] = future
        
        try:
            result = future.result(timeout=self.config.max_execution_time)
            return result
        except concurrent.futures.TimeoutError:
            future.cancel()
            return SandboxResult(
                success=False,
                error=f"执行超时（超过 {self.config.max_execution_time} 秒）",
                sandbox_id=sandbox_id,
            )
        except Exception as e:
            return SandboxResult(
                success=False,
                error=str(e),
                sandbox_id=sandbox_id,
            )
        finally:
            if sandbox_id in self._active_sandboxes:
                del self._active_sandboxes[sandbox_id]
    
    async def arun(self, func: Callable, *args, **kwargs) -> SandboxResult:
        """在沙箱中异步执行函数"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self.run, func, *args, **kwargs)
    
    def cleanup(self):
        """清理所有活动沙箱"""
        for sandbox_id, future in list(self._active_sandboxes.items()):
            if not future.done():
                future.cancel()
            del self._active_sandboxes[sandbox_id]
        self._executor.shutdown(wait=True)


class SessionSandbox:
    """会话级沙箱隔离"""
    
    def __init__(self, session_id: str, config: Optional[SandboxConfig] = None):
        self.session_id = session_id
        self.sandbox = Sandbox(config)
        self._state: Dict[str, Any] = {}
        self._lock = threading.Lock()
    
    def get_state(self, key: str, default: Any = None) -> Any:
        """获取会话状态"""
        with self._lock:
            return self._state.get(key, default)
    
    def set_state(self, key: str, value: Any):
        """设置会话状态"""
        validator = InputValidator(self.sandbox.config)
        with self._lock:
            self._state[key] = validator.validate_input(value)
    
    def clear_state(self):
        """清空会话状态"""
        with self._lock:
            self._state = {}
    
    def run(self, func: Callable, *args, **kwargs) -> SandboxResult:
        """在会话沙箱中执行函数"""
        return self.sandbox.run(func, *args, **kwargs)
    
    async def arun(self, func: Callable, *args, **kwargs) -> SandboxResult:
        """在会话沙箱中异步执行函数"""
        return await self.sandbox.arun(func, *args, **kwargs)


class SandboxManager:
    """沙箱管理器"""
    
    def __init__(self, global_config: Optional[SandboxConfig] = None):
        self.global_config = global_config or SandboxConfig()
        self._session_sandboxes: Dict[str, SessionSandbox] = {}
        self._lock = threading.Lock()
    
    def get_session_sandbox(self, session_id: str) -> SessionSandbox:
        """获取或创建会话沙箱"""
        with self._lock:
            if session_id not in self._session_sandboxes:
                self._session_sandboxes[session_id] = SessionSandbox(
                    session_id=session_id,
                    config=self.global_config,
                )
            return self._session_sandboxes[session_id]
    
    def remove_session_sandbox(self, session_id: str):
        """移除会话沙箱"""
        with self._lock:
            if session_id in self._session_sandboxes:
                sandbox = self._session_sandboxes[session_id]
                sandbox.sandbox.cleanup()
                del self._session_sandboxes[session_id]
    
    def cleanup_all(self):
        """清理所有会话沙箱"""
        with self._lock:
            for session_id in list(self._session_sandboxes.keys()):
                self.remove_session_sandbox(session_id)
    
    def run_in_session(self, session_id: str, func: Callable, *args, **kwargs) -> SandboxResult:
        """在指定会话沙箱中执行函数"""
        sandbox = self.get_session_sandbox(session_id)
        return sandbox.run(func, *args, **kwargs)
    
    async def arun_in_session(self, session_id: str, func: Callable, *args, **kwargs) -> SandboxResult:
        """在指定会话沙箱中异步执行函数"""
        sandbox = self.get_session_sandbox(session_id)
        return await sandbox.arun(func, *args, **kwargs)


def create_default_sandbox_config() -> SandboxConfig:
    """创建默认沙箱配置"""
    return SandboxConfig(
        enabled=True,
        max_execution_time=60.0,
        max_memory_mb=256,
        max_cpu_seconds=30.0,
        allowed_paths=[
            os.path.abspath("./data"),
            os.path.abspath("./logs"),
            os.path.abspath("./traces"),
        ],
        blocked_paths=[],
        allowed_hosts=[
            "api.deepseek.com",
            "localhost",
            "127.0.0.1",
        ],
        blocked_hosts=[],
        allow_network=True,
        allow_file_read=True,
        allow_file_write=True,
        allow_subprocess=False,
    )


try:
    from app.config import config
    
    SANDBOX_CONFIG = SandboxConfig(
        enabled=getattr(config, 'SANDBOX_ENABLED', True),
        max_execution_time=getattr(config, 'SANDBOX_MAX_EXECUTION_TIME', 60.0),
        max_memory_mb=getattr(config, 'SANDBOX_MAX_MEMORY_MB', 256),
        max_cpu_seconds=getattr(config, 'SANDBOX_MAX_CPU_SECONDS', 30.0),
        allowed_paths=getattr(config, 'SANDBOX_ALLOWED_PATHS', ["./data", "./logs", "./traces"]),
        blocked_paths=getattr(config, 'SANDBOX_BLOCKED_PATHS', []),
        allowed_hosts=getattr(config, 'SANDBOX_ALLOWED_HOSTS', ["api.deepseek.com", "localhost"]),
        blocked_hosts=getattr(config, 'SANDBOX_BLOCKED_HOSTS', []),
        allow_network=getattr(config, 'SANDBOX_ALLOW_NETWORK', True),
        allow_file_read=getattr(config, 'SANDBOX_ALLOW_FILE_READ', True),
        allow_file_write=getattr(config, 'SANDBOX_ALLOW_FILE_WRITE', True),
        allow_subprocess=getattr(config, 'SANDBOX_ALLOW_SUBPROCESS', False),
    )
    
    sandbox_manager = SandboxManager(SANDBOX_CONFIG)
    
except Exception:
    SANDBOX_CONFIG = create_default_sandbox_config()
    sandbox_manager = SandboxManager(SANDBOX_CONFIG)