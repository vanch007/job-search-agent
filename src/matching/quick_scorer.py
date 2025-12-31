"""
快速匹配评分器
在采集阶段进行轻量级评分，减少后续处理
"""

import re
from typing import List, Dict, Optional, Tuple, TYPE_CHECKING
from src.utils import log_time

if TYPE_CHECKING:
    from src.resume.models import ResumeProfile, Job


class QuickScorer:
    """快速匹配评分器
    
    设计原则：
    1. 不调用LLM，纯规则计算
    2. 快速执行，毫秒级完成
    3. 返回粗粒度分数用于分级保存
    
    评分维度：
    - 职位匹配（40分）
    - 技能匹配（30分）
    - 薪资匹配（15分）
    - 经验匹配（15分）
    """
    
    def __init__(self, resume: "ResumeProfile"):
        """
        初始化评分器
        
        Args:
            resume: 简历信息
        """
        self.resume = resume
        
        # 提取简历关键信息
        self.expected_position = resume.expected_position or ""
        self.expected_salary_min = self._parse_salary(resume.expected_salary)
        self.years_of_experience = resume.years_of_experience or 0
        
        # 提取技能关键词（小写化）
        self.skills = set()
        if resume.skills:
            for skill in resume.skills.all_skills():
                if skill and len(skill) >= 2:
                    self.skills.add(skill.lower())
        
        # 提取期望职位关键词
        self.position_keywords = self._extract_keywords(self.expected_position)
    
    def _parse_salary(self, salary_text: str) -> Optional[int]:
        """解析薪资文本为数字（K为单位）"""
        if not salary_text:
            return None
        
        salary_lower = salary_text.lower()
        numbers = re.findall(r'(\d+(?:\.\d+)?)', salary_lower)
        
        if not numbers:
            return None
        
        min_salary = float(numbers[0])
        if 'k' in salary_lower or min_salary < 100:
            return int(min_salary)
        else:
            return int(min_salary / 1000)
    
    def _extract_keywords(self, text: str) -> set:
        """从文本提取关键词"""
        if not text:
            return set()
        
        # 移除常见后缀
        text = re.sub(r'(总监|经理|主管|负责人|专员|助理)$', '', text)
        
        # 分割并过滤短词
        keywords = set()
        for word in re.split(r'[\s\-_/|,，、]+', text):
            if word and len(word) >= 2:
                keywords.add(word.lower())
        
        return keywords
    
    def quick_score(self, job: "Job") -> Tuple[int, str]:
        """
        快速评分
        
        Args:
            job: 岗位信息
            
        Returns:
            (score, match_level)
            score: 0-100 分
            match_level: "high_match" / "medium_match" / "low_match"
        """
        score = 0
        reasons = []
        
        # 1. 职位匹配（40分）
        position_score = self._score_position(job)
        score += position_score
        if position_score >= 30:
            reasons.append("职位高度匹配")
        elif position_score >= 15:
            reasons.append("职位部分匹配")
        
        # 2. 技能匹配（30分）
        skill_score = self._score_skills(job)
        score += skill_score
        if skill_score >= 20:
            reasons.append("技能高度匹配")
        elif skill_score >= 10:
            reasons.append("技能部分匹配")
        
        # 3. 薪资匹配（15分）
        salary_score = self._score_salary(job)
        score += salary_score
        if salary_score >= 10:
            reasons.append("薪资符合")
        
        # 4. 经验匹配（15分）
        exp_score = self._score_experience(job)
        score += exp_score
        if exp_score >= 10:
            reasons.append("经验符合")
        
        # 确定匹配等级
        if score >= 60:
            match_level = "high_match"
        elif score >= 30:
            match_level = "medium_match"
        else:
            match_level = "low_match"
        
        return score, match_level
    
    def _score_position(self, job: "Job") -> int:
        """职位匹配评分（满分40）"""
        score = 0
        job_title = (job.title or "").lower()
        
        # 检查期望职位关键词匹配
        matched_keywords = 0
        for keyword in self.position_keywords:
            if keyword in job_title:
                matched_keywords += 1
        
        if len(self.position_keywords) > 0:
            match_ratio = matched_keywords / len(self.position_keywords)
            score = int(match_ratio * 40)
        
        return min(score, 40)
    
    def _score_skills(self, job: "Job") -> int:
        """技能匹配评分（满分30）"""
        if not self.skills:
            return 15  # 无技能信息时给中间分
        
        # 合并岗位标题和描述
        job_text = f"{job.title or ''} {job.description or ''}".lower()
        
        # 检查技能匹配
        matched_skills = 0
        for skill in self.skills:
            if skill in job_text:
                matched_skills += 1
        
        # 根据匹配比例计算分数
        if len(self.skills) > 0:
            match_ratio = matched_skills / min(len(self.skills), 10)  # 最多考虑10个技能
            return int(match_ratio * 30)
        
        return 0
    
    def _score_salary(self, job: "Job") -> int:
        """薪资匹配评分（满分15）"""
        if not self.expected_salary_min:
            return 8  # 无期望薪资时给中间分
        
        if not job.salary_max:
            return 8  # 岗位薪资未知时给中间分
        
        # 比较薪资
        if job.salary_max >= self.expected_salary_min:
            # 薪资达到或超过期望
            if job.salary_min and job.salary_min >= self.expected_salary_min:
                return 15  # 最低薪资都达到期望
            return 12  # 最高薪资达到期望
        elif job.salary_max >= self.expected_salary_min * 0.8:
            return 8  # 接近期望
        elif job.salary_max >= self.expected_salary_min * 0.6:
            return 4  # 低于期望但尚可
        else:
            return 0  # 远低于期望
    
    def _score_experience(self, job: "Job") -> int:
        """经验匹配评分（满分15）"""
        if not self.years_of_experience:
            return 8  # 无经验信息时给中间分
        
        if not job.experience:
            return 8  # 岗位经验要求未知时给中间分
        
        # 解析岗位经验要求
        exp_text = job.experience.lower()
        numbers = re.findall(r'(\d+)', exp_text)
        
        if not numbers:
            return 8  # 无法解析时给中间分
        
        min_required = int(numbers[0])
        
        # 比较经验
        if self.years_of_experience >= min_required:
            return 15  # 经验充足
        elif self.years_of_experience >= min_required - 2:
            return 10  # 经验接近
        elif self.years_of_experience >= min_required - 4:
            return 5  # 经验稍欠
        else:
            return 0  # 经验不足
    
    def batch_quick_score(self, jobs: List["Job"]) -> List[Dict]:
        """
        批量快速评分
        
        Args:
            jobs: 岗位列表
            
        Returns:
            评分结果列表，每个元素包含 job_id, score, match_level
        """
        results = []
        
        for job in jobs:
            score, match_level = self.quick_score(job)
            results.append({
                "job_id": job.id,
                "score": score,
                "match_level": match_level
            })
        
        return results


def quick_score_job(resume: "ResumeProfile", job: "Job") -> Tuple[int, str]:
    """
    便捷函数：快速评分单个岗位
    
    Args:
        resume: 简历信息
        job: 岗位信息
        
    Returns:
        (score, match_level)
    """
    scorer = QuickScorer(resume)
    return scorer.quick_score(job)
