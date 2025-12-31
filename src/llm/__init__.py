"""
LLM 模块 - 支持双模型架构

Pro 模型 (gemini-3-pro-preview): 
  - 简历解析、搜索词生成、匹配评分、优化建议

Flash 模型 (gemini-2.5-flash-preview-09-2025):
  - 快速筛选、深度验证、智能去重
"""

from .base import BaseLLM
from .vertex_ai import VertexAIGemini
from .openai_handler import OpenAIHandler

# 双模型实例
_llm_pro: BaseLLM = None  # Pro 模型（重要任务）
_llm_flash: BaseLLM = None  # Flash 模型（快速任务）

# 兼容旧代码的默认实例
_llm_instance: BaseLLM = None


def init_llm(provider: str = None, model_type: str = "pro") -> BaseLLM:
    """
    初始化 LLM 实例
    
    Args:
        provider: LLM 提供商 (vertex_ai/openai)
        model_type: 模型类型 ("pro" 或 "flash")
    """
    global _llm_pro, _llm_flash, _llm_instance
    
    from src.config import LLM_PROVIDER, VERTEX_AI_MODEL, VERTEX_AI_MODEL_FLASH, VERTEX_AI_LOCATION
    
    provider = provider or LLM_PROVIDER
    
    if provider == "vertex_ai":
        if model_type == "flash":
            if _llm_flash is None:
                print(f"[LLM] 初始化 Flash 模型: {VERTEX_AI_MODEL_FLASH}...")
                _llm_flash = VertexAIGemini(model_name=VERTEX_AI_MODEL_FLASH, location=VERTEX_AI_LOCATION)
                _llm_flash._initialize()
            return _llm_flash
        else:
            if _llm_pro is None:
                print(f"[LLM] 初始化 Pro 模型: {VERTEX_AI_MODEL}...")
                _llm_pro = VertexAIGemini(model_name=VERTEX_AI_MODEL, location=VERTEX_AI_LOCATION)
                _llm_pro._initialize()
                _llm_instance = _llm_pro  # 兼容旧代码
            return _llm_pro
    elif provider == "openai":
        if _llm_instance is None:
            _llm_instance = OpenAIHandler()
        return _llm_instance
    else:
        raise ValueError(f"Unknown LLM provider: {provider}")


def get_llm(model_type: str = "pro") -> BaseLLM:
    """
    获取 LLM 实例
    
    Args:
        model_type: 模型类型
            - "pro": Pro 模型，用于简历解析、匹配评分、优化建议
            - "flash": Flash 模型，用于快速筛选、去重
    """
    return init_llm(model_type=model_type)


def get_llm_pro() -> BaseLLM:
    """获取 Pro 模型（简历解析、匹配评分、优化建议）"""
    return get_llm(model_type="pro")


def get_llm_flash() -> BaseLLM:
    """获取 Flash 模型（快速筛选、去重）"""
    return get_llm(model_type="flash")


__all__ = ["BaseLLM", "VertexAIGemini", "OpenAIHandler", "get_llm", "get_llm_pro", "get_llm_flash", "init_llm"]
