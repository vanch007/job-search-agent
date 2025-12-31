"""
Vertex AI Gemini 3 实现
使用与 gemini-cli 相同的凭据配置 (Application Default Credentials)
"""

import asyncio
from typing import Optional

from .base import BaseLLM


class VertexAIGemini(BaseLLM):
    """Vertex AI Gemini 3 LLM 实现"""
    
    def __init__(self, model_name: str = None, location: str = None):
        """
        初始化 Vertex AI Gemini
        
        使用 Application Default Credentials (ADC)，与 gemini-cli 共享相同凭据。
        确保已运行: gcloud auth application-default login
        
        Args:
            model_name: 模型名称，默认从配置读取
            location: 区域，默认从配置读取
        """
        from src.config import VERTEX_AI_MODEL, VERTEX_AI_LOCATION, GOOGLE_CLOUD_PROJECT
        
        self.model_name = model_name or VERTEX_AI_MODEL
        self.location = location or VERTEX_AI_LOCATION
        self.project = GOOGLE_CLOUD_PROJECT
        
        self._model = None
        self._initialized = False
    
    def _initialize(self):
        """延迟初始化 Vertex AI"""
        if self._initialized:
            return
        
        try:
            import google.auth
            import vertexai
            from vertexai.generative_models import GenerativeModel
            
            # 使用 ADC (Application Default Credentials)
            # 这与 gemini-cli 使用相同的凭据
            credentials, project = google.auth.default()
            
            # 如果未在环境变量中设置项目，使用 ADC 中的项目
            project_id = self.project or project
            
            # 初始化 Vertex AI
            vertexai.init(
                project=project_id,
                location=self.location,
                credentials=credentials
            )
            
            # 创建模型实例
            self._model = GenerativeModel(self.model_name)
            self._initialized = True
            
            print(f"✓ Vertex AI Gemini 初始化成功")
            print(f"  - 项目: {project_id}")
            print(f"  - 区域: {self.location}")
            print(f"  - 模型: {self.model_name}")
            
        except Exception as e:
            raise RuntimeError(f"Vertex AI 初始化失败: {e}\n"
                             f"请确保已运行: gcloud auth application-default login")
    
    async def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        生成文本响应（带重试机制）
        
        Args:
            prompt: 用户提示词
            system_prompt: 系统提示词（可选）
        
        Returns:
            生成的文本
        """
        self._initialize()
        
        from vertexai.generative_models import GenerationConfig
        from .retry import call_with_retry, LLM_RETRY_EXCEPTIONS
        
        # 构建完整提示
        full_prompt = prompt
        if system_prompt:
            full_prompt = f"{system_prompt}\n\n{prompt}"
        
        # 配置生成参数
        generation_config = GenerationConfig(
            temperature=0.7,
            top_p=0.95,
            max_output_tokens=8192,
        )
        
        async def _do_generate():
            response = await asyncio.to_thread(
                self._model.generate_content,
                full_prompt,
                generation_config=generation_config
            )
            return response.text
        
        try:
            # 使用重试机制调用
            return await call_with_retry(
                _do_generate,
                max_attempts=3,
                backoff=2.0,
                initial_delay=1.0,
                exceptions=LLM_RETRY_EXCEPTIONS + (Exception,)
            )
        except Exception as e:
            print(f"Vertex AI 生成失败（已重试）: {e}")
            raise
    
    async def generate_with_images(self, prompt: str, image_paths: list) -> str:
        """
        使用图片生成多模态响应
        
        Args:
            prompt: 文本提示
            image_paths: 图片路径列表
        
        Returns:
            生成的文本
        """
        self._initialize()
        
        from vertexai.generative_models import Part, Image
        
        # 构建多模态内容
        contents = []
        
        for image_path in image_paths:
            image = Image.load_from_file(image_path)
            contents.append(Part.from_image(image))
        
        contents.append(prompt)
        
        try:
            response = await asyncio.to_thread(
                self._model.generate_content,
                contents
            )
            return response.text
            
        except Exception as e:
            print(f"Vertex AI 多模态生成失败: {e}")
            raise
