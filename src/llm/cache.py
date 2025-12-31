"""
LLM 缓存机制

为 LLM 调用提供缓存支持，减少重复调用。
"""

import hashlib
import json
import logging
from functools import lru_cache
from typing import Dict, Optional, Any
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class LLMCache:
    """
    LLM 调用缓存
    
    支持：
    1. 内存缓存（默认）
    2. 相同输入返回缓存结果
    3. TTL 过期
    """
    
    def __init__(self, max_size: int = 1000, ttl_hours: int = 24):
        """
        初始化缓存
        
        Args:
            max_size: 最大缓存条目数
            ttl_hours: 缓存过期时间（小时）
        """
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._max_size = max_size
        self._ttl = timedelta(hours=ttl_hours)
        self._hits = 0
        self._misses = 0
    
    def _make_key(self, *args, **kwargs) -> str:
        """生成缓存键"""
        key_data = {
            "args": args,
            "kwargs": kwargs
        }
        key_str = json.dumps(key_data, sort_keys=True, ensure_ascii=False)
        return hashlib.md5(key_str.encode()).hexdigest()
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        if key not in self._cache:
            self._misses += 1
            return None
        
        entry = self._cache[key]
        
        # 检查是否过期
        if datetime.now() - entry["created_at"] > self._ttl:
            del self._cache[key]
            self._misses += 1
            return None
        
        self._hits += 1
        return entry["value"]
    
    def set(self, key: str, value: Any):
        """设置缓存"""
        # 如果缓存满了，删除最旧的条目
        if len(self._cache) >= self._max_size:
            oldest_key = min(self._cache, key=lambda k: self._cache[k]["created_at"])
            del self._cache[oldest_key]
        
        self._cache[key] = {
            "value": value,
            "created_at": datetime.now()
        }
    
    def clear(self):
        """清空缓存"""
        self._cache.clear()
        self._hits = 0
        self._misses = 0
    
    def stats(self) -> Dict[str, Any]:
        """获取缓存统计"""
        total = self._hits + self._misses
        hit_rate = self._hits / total if total > 0 else 0
        
        return {
            "size": len(self._cache),
            "max_size": self._max_size,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": f"{hit_rate:.1%}"
        }


# 全局缓存实例
_quick_filter_cache = LLMCache(max_size=2000, ttl_hours=48)
_verify_cache = LLMCache(max_size=1000, ttl_hours=24)


def get_quick_filter_cache() -> LLMCache:
    """获取快速过滤缓存"""
    return _quick_filter_cache


def get_verify_cache() -> LLMCache:
    """获取深度验证缓存"""
    return _verify_cache


def cache_key_for_quick_filter(target_job: str, job_title: str, company: str) -> str:
    """生成快速过滤的缓存键"""
    return hashlib.md5(
        f"qf:{target_job}:{job_title}:{company}".encode()
    ).hexdigest()


def cache_key_for_verify(target_job: str, job_id: str) -> str:
    """生成深度验证的缓存键"""
    return hashlib.md5(
        f"v:{target_job}:{job_id}".encode()
    ).hexdigest()
