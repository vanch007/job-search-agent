"""
LLM 调用重试机制

提供装饰器和工具函数，为 LLM API 调用添加重试逻辑。
支持指数退避、可配置重试次数、特定异常类型重试。
"""

import asyncio
import functools
import logging
from typing import Callable, Type, Tuple, Optional

logger = logging.getLogger(__name__)


class RetryExhausted(Exception):
    """重试次数耗尽后抛出的异常"""
    
    def __init__(self, message: str, last_exception: Exception = None):
        super().__init__(message)
        self.last_exception = last_exception


def retry(
    max_attempts: int = 3,
    backoff: float = 2.0,
    initial_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    on_retry: Optional[Callable[[Exception, int], None]] = None,
):
    """
    异步重试装饰器
    
    Args:
        max_attempts: 最大尝试次数
        backoff: 退避倍数（每次失败后延迟 = 上次延迟 * backoff）
        initial_delay: 初始延迟（秒）
        max_delay: 最大延迟（秒）
        exceptions: 需要重试的异常类型
        on_retry: 重试时的回调函数，接收 (exception, attempt) 参数
        
    Returns:
        装饰器函数
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            delay = initial_delay
            last_exception = None
            
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    if attempt == max_attempts:
                        logger.error(
                            f"[重试] {func.__name__} 失败，已重试 {max_attempts} 次，放弃: {e}"
                        )
                        raise RetryExhausted(
                            f"重试 {max_attempts} 次后仍失败",
                            last_exception=e
                        ) from e
                    
                    logger.warning(
                        f"[重试] {func.__name__} 第 {attempt} 次失败: {e}，"
                        f"{delay:.1f}秒后重试..."
                    )
                    
                    if on_retry:
                        on_retry(e, attempt)
                    
                    await asyncio.sleep(delay)
                    delay = min(delay * backoff, max_delay)
            
            # 不应该到达这里
            raise last_exception
        
        return wrapper
    return decorator


def retry_sync(
    max_attempts: int = 3,
    backoff: float = 2.0,
    initial_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
):
    """
    同步重试装饰器
    """
    import time
    
    def decorator(func: Callable):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            delay = initial_delay
            last_exception = None
            
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    
                    if attempt == max_attempts:
                        logger.error(
                            f"[重试] {func.__name__} 失败，已重试 {max_attempts} 次: {e}"
                        )
                        raise RetryExhausted(
                            f"重试 {max_attempts} 次后仍失败",
                            last_exception=e
                        ) from e
                    
                    logger.warning(
                        f"[重试] {func.__name__} 第 {attempt} 次失败: {e}，"
                        f"{delay:.1f}秒后重试..."
                    )
                    
                    time.sleep(delay)
                    delay = min(delay * backoff, max_delay)
            
            raise last_exception
        
        return wrapper
    return decorator


async def call_with_retry(
    func: Callable,
    *args,
    max_attempts: int = 3,
    backoff: float = 2.0,
    initial_delay: float = 1.0,
    exceptions: Tuple[Type[Exception], ...] = (Exception,),
    **kwargs
):
    """
    使用重试逻辑调用异步函数
    
    Args:
        func: 要调用的异步函数
        *args: 位置参数
        max_attempts: 最大尝试次数
        backoff: 退避倍数
        initial_delay: 初始延迟
        exceptions: 需要重试的异常类型
        **kwargs: 关键字参数
        
    Returns:
        函数返回值
    """
    @retry(
        max_attempts=max_attempts,
        backoff=backoff,
        initial_delay=initial_delay,
        exceptions=exceptions
    )
    async def wrapped():
        return await func(*args, **kwargs)
    
    return await wrapped()


# 常见的需要重试的 LLM 异常类型
LLM_RETRY_EXCEPTIONS = (
    ConnectionError,
    TimeoutError,
    OSError,  # 网络相关错误
)
