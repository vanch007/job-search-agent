"""
简历分析器
使用 LLM 分析简历内容
"""

import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import Resume, ResumeProfile
from .parser import ResumeParser


class ResumeAnalyzer:
    """简历分析器"""
    
    def __init__(self, llm=None):
        """
        初始化分析器
        
        Args:
            llm: LLM 实例，如果不提供则使用默认配置
        """
        self.llm = llm
    
    def _get_llm(self):
        """获取 LLM 实例"""
        if self.llm is None:
            from src.llm import get_llm
            self.llm = get_llm()
        return self.llm
    
    async def analyze_file(self, file_path: str) -> Resume:
        """
        分析简历文件
        
        Args:
            file_path: 文件路径
        
        Returns:
            Resume 对象
        """
        # 解析文件
        file_path = Path(file_path)
        raw_text = await ResumeParser.parse(file_path)
        
        # 分析内容
        profile = await self.analyze_text(raw_text)
        
        # 创建 Resume 对象
        resume = Resume(
            id=str(uuid.uuid4()),
            filename=file_path.name,
            raw_text=raw_text,
            profile=profile,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        return resume
    
    async def analyze_bytes(self, content: bytes, filename: str) -> Resume:
        """
        分析简历字节内容
        
        Args:
            content: 文件字节内容
            filename: 文件名
        
        Returns:
            Resume 对象
        """
        # 解析文件
        raw_text = await ResumeParser.parse_bytes(content, filename)
        
        # 分析内容
        profile = await self.analyze_text(raw_text)
        
        # 创建 Resume 对象
        resume = Resume(
            id=str(uuid.uuid4()),
            filename=filename,
            raw_text=raw_text,
            profile=profile,
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        return resume
    
    async def analyze_text(self, text: str) -> ResumeProfile:
        """
        分析简历文本
        
        Args:
            text: 简历文本
        
        Returns:
            ResumeProfile 对象
        """
        llm = self._get_llm()
        
        # 调用 LLM 分析
        print(f"[简历分析] 开始分析文本（长度: {len(text)} 字符）")
        result = await llm.analyze_resume(text)
        print(f"[简历分析] LLM 返回结果: {result}")
        
        # 转换为 ResumeProfile
        if result and isinstance(result, dict) and len(result) > 0:
            try:
                profile = ResumeProfile.from_dict(result)
                print(f"[简历分析] 解析成功: name={profile.name}, exp={profile.years_of_experience}")
                return profile
            except Exception as e:
                print(f"[简历分析] 解析 LLM 响应失败: {e}")
                print(f"[简历分析] 原始响应: {result}")
                # 返回空 profile
                return ResumeProfile()
        else:
            print(f"[简历分析] LLM 返回空结果或格式错误")
        
        return ResumeProfile()
    
    async def generate_search_keywords(self, resume: Resume, use_llm: bool = False) -> list:
        """
        根据简历生成搜索关键词（使用第二阶段 SearchQueryGenerator）
        
        Args:
            resume: Resume 对象
            use_llm: 是否使用LLM增强生成
        
        Returns:
            关键词列表
        """
        from src.llm.search_generator import SearchQueryGenerator
        
        if not resume.profile:
            # 先分析简历
            resume.profile = await self.analyze_text(resume.raw_text)
        
        generator = SearchQueryGenerator()
        
        if use_llm:
            queries = await generator.generate_queries_with_llm(resume.profile)
        else:
            queries = generator.generate_queries_from_resume(resume.profile)
        
        return [q["query"] for q in queries]
    
    async def analyze_and_generate_task(self, resume: Resume) -> dict:
        """
        分析简历并生成完整的任务配置（闭环优化）
        
        Args:
            resume: Resume 对象
            
        Returns:
            任务配置字典，包含：
            {
                "task_name": "任务名称",
                "keywords": ["搜索词"],
                "locations": ["目标城市"],
                "platforms": ["boss", "liepin", "zhaopin"],
                "resume_id": "简历ID",
                "description": "任务描述"
            }
        """
        if not resume.profile:
            resume.profile = await self.analyze_text(resume.raw_text)
        
        profile = resume.profile
        
        # 生成搜索关键词
        keywords = await self.generate_search_keywords(resume)
        
        # 提取目标地点
        locations = []
        if profile.expected_location:
            locations.append(profile.expected_location)
        if profile.contact and profile.contact.location:
            if profile.contact.location not in locations:
                locations.append(profile.contact.location)
        
        # 根据职位级别选择平台
        platforms = ["boss", "liepin", "zhaopin"]
        if profile.expected_position:
            pos_lower = profile.expected_position.lower()
            # 高管倾向猎聘
            if any(kw in pos_lower for kw in ["总监", "总裁", "ceo", "coo", "vp", "director"]):
                platforms = ["liepin", "boss", "zhaopin"]
        
        # 生成任务名称
        task_name = f"{profile.name or '未知'} - {profile.expected_position or '求职任务'}"
        
        # 生成描述
        desc_parts = []
        if profile.expected_position:
            desc_parts.append(f"目标职位: {profile.expected_position}")
        if profile.expected_salary:
            desc_parts.append(f"期望薪资: {profile.expected_salary}")
        if profile.years_of_experience:
            desc_parts.append(f"工作经验: {profile.years_of_experience}年")
        
        return {
            "task_name": task_name,
            "keywords": keywords,
            "locations": locations or ["全国"],
            "platforms": platforms,
            "resume_id": resume.id,
            "max_pages": 3,
            "enable_filter": True,
            "filter_threshold": 0.5,
            "fetch_details": True,
            "description": "; ".join(desc_parts) if desc_parts else "根据简历自动生成的采集任务"
        }

    
    async def save_resume(self, resume: Resume, save_dir: Optional[Path] = None) -> Path:
        """
        保存简历信息到 JSON 文件和数据库
        
        Args:
            resume: Resume 对象
            save_dir: 保存目录
        
        Returns:
            保存的文件路径
        """
        import json
        from src.config import RESUMES_DIR
        from src.database import get_unified_db
        
        save_dir = save_dir or RESUMES_DIR
        save_dir = Path(save_dir)
        save_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成文件名
        filename = f"{resume.id}.json"
        file_path = save_dir / filename
        
        # 转换为字典
        resume_dict = resume.to_dict()
        
        # 保存到文件（备份）
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(resume_dict, f, ensure_ascii=False, indent=2)
        
        # 保存到数据库
        db = get_unified_db()
        db.save_resume(resume_dict)
        
        return file_path
    
    async def load_resume(self, resume_id: str, load_dir: Optional[Path] = None) -> Optional[Resume]:
        """
        加载简历信息，支持按 ID 或名称查找
        
        Args:
            resume_id: 简历 ID 或名称
            load_dir: 加载目录（回退到文件时使用）
        
        Returns:
            Resume 对象或 None
        """
        import json
        from src.config import RESUMES_DIR
        from src.database import get_unified_db
        
        # 首先尝试从数据库加载
        db = get_unified_db()
        resume_data = db.get_resume(resume_id)
        
        # 如果没找到，可能是按名称查找
        if not resume_data:
            # 查找所有简历，按名称匹配
            all_resumes = db.list_resumes()
            for r in all_resumes:
                profile = r.get("profile", {})
                if profile and profile.get("name") == resume_id:
                    resume_data = r
                    break
        
        # 从数据库数据重建对象
        if resume_data:
            profile = None
            if resume_data.get("profile"):
                profile = ResumeProfile.from_dict(resume_data["profile"])
            
            return Resume(
                id=resume_data["id"],
                filename=resume_data.get("filename"),
                raw_text=resume_data.get("raw_text", ""),
                profile=profile,
                created_at=datetime.fromisoformat(resume_data["created_at"]) if isinstance(resume_data["created_at"], str) else resume_data["created_at"],
                updated_at=datetime.fromisoformat(resume_data["updated_at"]) if isinstance(resume_data["updated_at"], str) else resume_data["updated_at"]
            )
        
        # 回退到文件加载
        load_dir = load_dir or RESUMES_DIR
        file_path = Path(load_dir) / f"{resume_id}.json"
        
        if not file_path.exists():
            return None
        
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        # 重建对象
        profile = None
        if data.get("profile"):
            profile = ResumeProfile.from_dict(data["profile"])
        
        return Resume(
            id=data["id"],
            filename=data.get("filename"),
            raw_text=data["raw_text"],
            profile=profile,
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"])
        )

