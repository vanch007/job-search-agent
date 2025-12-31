"""
面试教练
使用 LLM 生成个性化面试准备建议
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List

from src.resume.models import Resume, Job


class InterviewCoach:
    """面试教练 - 生成个性化面试准备建议"""
    
    PROMPT_FILE = Path(__file__).parent.parent / "llm" / "prompts" / "interview_coach.txt"
    
    def __init__(self, llm=None):
        """
        初始化面试教练
        
        Args:
            llm: LLM 实例，如果不提供则使用默认配置
        """
        self.llm = llm
    
    def _get_llm(self):
        """获取 LLM 实例"""
        if not self.llm:
            from src.llm import get_llm
            self.llm = get_llm()
        return self.llm
    
    def _load_prompt(self) -> str:
        """加载 Prompt 模板"""
        return self.PROMPT_FILE.read_text(encoding="utf-8")
    
    def _format_resume(self, resume: Resume) -> str:
        """格式化简历信息用于 Prompt"""
        if not resume.profile:
            return resume.raw_text or "无简历信息"
        
        profile = resume.profile
        parts = []
        
        if profile.name:
            parts.append(f"姓名: {profile.name}")
        if profile.years_of_experience:
            parts.append(f"工作年限: {profile.years_of_experience} 年")
        if profile.highest_education:
            parts.append(f"最高学历: {profile.highest_education}")
        if profile.expected_position:
            parts.append(f"期望职位: {profile.expected_position}")
        
        # 技能
        if profile.skills:
            all_skills = profile.skills.all_skills()
            if all_skills:
                parts.append(f"技能: {', '.join(all_skills[:15])}")
        
        # 工作经验
        if profile.experience:
            parts.append("\n工作经历:")
            for exp in profile.experience[:3]:  # 最近3份工作
                exp_str = f"  - {exp.get('company', '未知')} | {exp.get('position', '未知')} | {exp.get('duration', '')}"
                if exp.get('description'):
                    exp_str += f"\n    {exp['description'][:200]}"
                parts.append(exp_str)
        
        # 优势
        if profile.strengths:
            parts.append(f"\n优势: {', '.join(profile.strengths[:5])}")
        
        # 核心竞争力
        if profile.summary:
            parts.append(f"\n核心竞争力: {profile.summary}")
        
        return "\n".join(parts)
    
    def _format_job(self, job: Job) -> str:
        """格式化岗位信息用于 Prompt"""
        parts = [
            f"职位: {job.title}",
            f"公司: {job.company}",
        ]
        
        if job.salary:
            parts.append(f"薪资: {job.salary}")
        if job.location:
            parts.append(f"地点: {job.location}")
        if job.experience:
            parts.append(f"经验要求: {job.experience}")
        if job.education:
            parts.append(f"学历要求: {job.education}")
        if job.description:
            parts.append(f"\n岗位描述:\n{job.description[:1500]}")
        if job.requirements:
            parts.append(f"\n岗位要求:\n{job.requirements[:1000]}")
        
        return "\n".join(parts)
    
    async def generate_interview_tips(
        self, 
        resume: Resume, 
        job: Job,
        save_result: bool = True
    ) -> Dict[str, Any]:
        """
        生成面试准备建议
        
        Args:
            resume: 简历对象
            job: 岗位对象
            save_result: 是否保存结果
        
        Returns:
            面试准备建议字典
        """
        llm = self._get_llm()
        prompt_template = self._load_prompt()
        
        # 格式化数据
        resume_text = self._format_resume(resume)
        job_text = self._format_job(job)
        
        # 填充 Prompt
        prompt = prompt_template.format(
            resume=resume_text,
            job=job_text
        )
        
        # 调用 LLM
        response = await llm.generate(prompt)
        
        # 解析 JSON
        try:
            # 提取 JSON 部分
            json_str = response.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0]
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0]
            
            tips = json.loads(json_str)
        except json.JSONDecodeError:
            # 解析失败时返回原始文本
            tips = {
                "raw_response": response,
                "parse_error": True
            }
        
        # 添加元数据
        result = {
            "resume_id": resume.id,
            "job_id": job.id,
            "job_title": job.title,
            "company": job.company,
            "generated_at": datetime.now().isoformat(),
            "tips": tips
        }
        
        # 保存结果
        if save_result:
            self._save_tips(result, resume.id, job.id)
        
        return result
    
    def _save_tips(self, result: Dict[str, Any], resume_id: str, job_id: str):
        """保存面试建议到数据库"""
        try:
            from src.database.unified_db import get_db
            db = get_db()
            
            # 保存到数据库
            db.save_interview_tips(
                resume_id=resume_id,
                job_id=job_id,
                tips=result
            )
        except Exception as e:
            print(f"[InterviewCoach] 保存面试建议失败: {e}")
    
    async def generate_quick_tips(
        self,
        resume: Resume,
        job: Job
    ) -> Dict[str, Any]:
        """
        生成快速面试提示（简化版，响应更快）
        
        Args:
            resume: 简历对象
            job: 岗位对象
        
        Returns:
            简化的面试提示
        """
        llm = self._get_llm()
        
        prompt = f"""根据简历和岗位，快速生成面试准备要点。

简历摘要: {self._format_resume(resume)[:500]}

岗位: {job.title} @ {job.company}
要求: {job.requirements[:300] if job.requirements else '未提供'}

请返回 JSON:
{{
    "key_questions": ["最可能被问到的3个问题"],
    "key_strengths": ["候选人的3个核心优势"],
    "preparation_focus": ["需要重点准备的3个方面"]
}}

只返回 JSON。"""

        response = await llm.generate(prompt)
        
        try:
            json_str = response.strip()
            if "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0]
                if json_str.startswith("json"):
                    json_str = json_str[4:]
            return json.loads(json_str)
        except:
            return {"raw_response": response}
    
    def get_saved_tips(self, resume_id: str, job_id: str) -> Optional[Dict[str, Any]]:
        """
        获取已保存的面试建议
        
        Args:
            resume_id: 简历 ID
            job_id: 岗位 ID
        
        Returns:
            面试建议或 None
        """
        try:
            from src.database.unified_db import get_db
            db = get_db()
            return db.get_interview_tips(resume_id, job_id)
        except Exception as e:
            print(f"[InterviewCoach] 获取面试建议失败: {e}")
            return None
    
    def list_tips_for_resume(self, resume_id: str) -> List[Dict[str, Any]]:
        """
        获取某份简历的所有面试建议
        
        Args:
            resume_id: 简历 ID
        
        Returns:
            面试建议列表
        """
        try:
            from src.database.unified_db import get_db
            db = get_db()
            return db.list_interview_tips(resume_id)
        except Exception as e:
            print(f"[InterviewCoach] 获取面试建议列表失败: {e}")
            return []
