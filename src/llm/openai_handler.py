"""
OpenAI API 实现
支持 OpenAI 和兼容 API（如 Azure OpenAI、本地部署等）
"""

import asyncio
from typing import Optional

from .base import BaseLLM


class OpenAIHandler(BaseLLM):
    """OpenAI API LLM 实现"""
    
    def __init__(self, api_key: str = None, base_url: str = None, model: str = None):
        """
        初始化 OpenAI 客户端
        
        Args:
            api_key: API 密钥，默认从配置读取
            base_url: API 基础 URL，可用于兼容 API
            model: 模型名称
        """
        from src.config import OPENAI_API_KEY, OPENAI_BASE_URL
        
        self.api_key = api_key or OPENAI_API_KEY
        self.base_url = base_url or OPENAI_BASE_URL
        self.model = model or "gpt-4o"
        
        self._client = None
        self._async_client = None
    
    def _get_client(self):
        """获取同步客户端"""
        if self._client is None:
            from openai import OpenAI
            
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url if self.base_url else None
            )
        return self._client
    
    def _get_async_client(self):
        """获取异步客户端"""
        if self._async_client is None:
            from openai import AsyncOpenAI
            
            self._async_client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url if self.base_url else None
            )
        return self._async_client
    
    async def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        生成文本响应（带重试机制）
        
        Args:
            prompt: 用户提示词
            system_prompt: 系统提示词（可选）
        
        Returns:
            生成的文本
        """
        from .retry import call_with_retry, LLM_RETRY_EXCEPTIONS
        
        client = self._get_async_client()
        
        messages = []
        
        if system_prompt:
            messages.append({
                "role": "system",
                "content": system_prompt
            })
        
        messages.append({
            "role": "user",
            "content": prompt
        })
        
        async def _do_generate():
            response = await client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.7,
                max_tokens=8192,
            )
            return response.choices[0].message.content
        
        try:
            return await call_with_retry(
                _do_generate,
                max_attempts=3,
                backoff=2.0,
                initial_delay=1.0,
                exceptions=LLM_RETRY_EXCEPTIONS + (Exception,)
            )
        except Exception as e:
            print(f"OpenAI API 调用失败（已重试）: {e}")
            raise
    
    async def generate_with_images(self, prompt: str, image_urls: list) -> str:
        """
        使用图片生成多模态响应（需要 GPT-4V 或更高版本）
        
        Args:
            prompt: 文本提示
            image_urls: 图片 URL 列表
        
        Returns:
            生成的文本
        """
        client = self._get_async_client()
        
        # 构建多模态消息内容
        content = [{"type": "text", "text": prompt}]
        
        for url in image_urls:
            content.append({
                "type": "image_url",
                "image_url": {"url": url}
            })
        
        try:
            response = await client.chat.completions.create(
                model=self.model,
                messages=[{
                    "role": "user",
                    "content": content
                }],
                max_tokens=8192,
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            print(f"OpenAI 多模态 API 调用失败: {e}")
            raise
