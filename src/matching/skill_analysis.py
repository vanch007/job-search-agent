"""
技能差距分析模块
分析候选人技能与目标岗位的匹配程度
"""

import json
from typing import Dict, Any, List, Optional
from collections import Counter


class SkillAnalyzer:
    """技能差距分析器"""
    
    def __init__(self, llm=None):
        """
        初始化分析器
        
        Args:
            llm: LLM 实例
        """
        self.llm = llm
    
    def _get_llm(self):
        """获取 LLM 实例"""
        if not self.llm:
            from src.llm import get_llm
            self.llm = get_llm()
        return self.llm
    
    def extract_job_skills(self, job_data: Dict[str, Any]) -> Dict[str, List[str]]:
        """
        从岗位数据中提取技能要求
        
        Args:
            job_data: 岗位数据字典
        
        Returns:
            技能分类字典，如 {"required": [...], "preferred": [...]}
        """
        description = job_data.get("description", "") or ""
        requirements = job_data.get("requirements", [])
        
        if isinstance(requirements, list):
            requirements_text = "\n".join(requirements)
        else:
            requirements_text = str(requirements)
        
        full_text = f"{description}\n{requirements_text}".lower()
        
        # 常见技术技能关键词
        tech_skills = {
            "python", "java", "javascript", "typescript", "go", "golang", "rust",
            "c++", "c#", "php", "ruby", "scala", "kotlin", "swift",
            "react", "vue", "angular", "node.js", "django", "flask", "spring",
            "docker", "kubernetes", "k8s", "aws", "gcp", "azure",
            "mysql", "postgresql", "mongodb", "redis", "elasticsearch",
            "linux", "git", "ci/cd", "jenkins", "terraform",
            "机器学习", "深度学习", "nlp", "cv", "pytorch", "tensorflow",
            "数据分析", "sql", "spark", "hadoop", "flink",
        }
        
        # 软技能关键词
        soft_skills = {
            "沟通", "团队协作", "领导力", "问题解决", "抗压",
            "主动性", "责任心", "学习能力", "创新", "分析能力",
        }
        
        found_tech = []
        found_soft = []
        
        for skill in tech_skills:
            if skill in full_text:
                found_tech.append(skill)
        
        for skill in soft_skills:
            if skill in full_text:
                found_soft.append(skill)
        
        return {
            "technical": found_tech,
            "soft": found_soft,
            "all": found_tech + found_soft
        }
    
    def extract_resume_skills(self, resume) -> Dict[str, List[str]]:
        """
        从简历中提取技能
        
        Args:
            resume: Resume 对象
        
        Returns:
            技能分类字典
        """
        if not resume.profile or not resume.profile.skills:
            return {"technical": [], "soft": [], "all": []}
        
        skills = resume.profile.skills
        
        technical = []
        soft = []
        
        if skills.programming_languages:
            technical.extend(skills.programming_languages)
        if skills.frameworks:
            technical.extend(skills.frameworks)
        if skills.tools:
            technical.extend(skills.tools)
        if skills.soft_skills:
            soft.extend(skills.soft_skills)
        
        return {
            "technical": technical,
            "soft": soft,
            "all": technical + soft
        }
    
    def analyze_skill_gap(
        self,
        resume,
        jobs: List[Dict[str, Any]],
        top_n: int = 10
    ) -> Dict[str, Any]:
        """
        分析简历与多个岗位的技能差距
        
        Args:
            resume: Resume 对象
            jobs: 岗位数据列表
            top_n: 返回的 Top 技能数量
        
        Returns:
            技能差距分析报告
        """
        # 提取简历技能
        resume_skills = self.extract_resume_skills(resume)
        resume_skills_set = set(s.lower() for s in resume_skills["all"])
        
        # 统计岗位技能需求
        job_skill_counter = Counter()
        missing_skill_counter = Counter()
        
        for job in jobs:
            job_skills = self.extract_job_skills(job)
            for skill in job_skills["all"]:
                job_skill_counter[skill] += 1
                if skill.lower() not in resume_skills_set:
                    missing_skill_counter[skill] += 1
        
        # 计算匹配度
        matched_skills = []
        missing_skills = []
        
        for skill, count in job_skill_counter.most_common():
            if skill.lower() in resume_skills_set:
                matched_skills.append({
                    "skill": skill,
                    "demand_count": count,
                    "status": "matched"
                })
            else:
                missing_skills.append({
                    "skill": skill,
                    "demand_count": count,
                    "status": "missing"
                })
        
        # 计算综合匹配率
        total_demanded = len(job_skill_counter)
        total_matched = len([s for s in job_skill_counter if s.lower() in resume_skills_set])
        match_rate = (total_matched / total_demanded * 100) if total_demanded > 0 else 0
        
        return {
            "resume_skills": resume_skills,
            "total_jobs_analyzed": len(jobs),
            "skill_match_rate": round(match_rate, 1),
            "matched_skills": matched_skills[:top_n],
            "missing_skills": missing_skills[:top_n],
            "top_demanded_skills": job_skill_counter.most_common(top_n),
            "summary": {
                "total_resume_skills": len(resume_skills["all"]),
                "total_job_demanded": total_demanded,
                "matched_count": total_matched,
                "missing_count": total_demanded - total_matched
            }
        }
    
    async def generate_skill_recommendations(
        self,
        resume,
        jobs: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        使用 LLM 生成技能提升建议
        
        Args:
            resume: Resume 对象
            jobs: 高分匹配岗位列表
        
        Returns:
            技能提升建议
        """
        # 先做基础分析
        gap_analysis = self.analyze_skill_gap(resume, jobs)
        
        # 如果没有明显差距，直接返回
        if not gap_analysis["missing_skills"]:
            return {
                **gap_analysis,
                "recommendations": "您的技能与目标岗位高度匹配，继续保持！"
            }
        
        # 使用 LLM 生成建议
        llm = self._get_llm()
        
        missing = [s["skill"] for s in gap_analysis["missing_skills"][:8]]
        matched = [s["skill"] for s in gap_analysis["matched_skills"][:8]]
        
        prompt = f"""作为职业规划专家，请根据以下技能差距分析，给出具体的提升建议。

## 候选人已有技能
{', '.join(matched) if matched else '未提供'}

## 目标岗位缺失的技能（按需求频率排序）
{', '.join(missing)}

## 请提供：
1. **优先学习路径**：哪些技能应该优先学习，为什么
2. **快速补充方案**：2周内可以快速上手的技能
3. **中期提升计划**：1-3个月可以深入掌握的技能
4. **学习资源推荐**：每个优先技能的学习资源（在线课程、书籍、项目实践）

返回 JSON 格式：
{{
    "priority_skills": ["技能1", "技能2"],
    "quick_wins": [
        {{"skill": "技能", "action": "具体行动", "time": "预计时间"}}
    ],
    "medium_term": [
        {{"skill": "技能", "action": "学习计划", "time": "预计时间"}}
    ],
    "resources": [
        {{"skill": "技能", "resources": ["资源1", "资源2"]}}
    ]
}}

只返回 JSON。"""

        try:
            response = await llm.generate(prompt)
            
            # 解析 JSON
            json_str = response.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0]
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0]
            
            recommendations = json.loads(json_str)
        except:
            recommendations = {"raw_response": response}
        
        return {
            **gap_analysis,
            "recommendations": recommendations
        }
