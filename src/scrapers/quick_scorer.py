"""
快速评分模块
用于在采集过程中实时计算岗位的初步匹配分
"""

from typing import Dict, List, Tuple
from src.resume.models import Job, ResumeProfile

class QuickScorer:
    """快速评分器 (基于关键词匹配)"""
    
    def __init__(self, resume: ResumeProfile = None):
        self.resume = resume
        self.keywords = self._extract_keywords() if resume else []
        self.preferred_locations = [resume.expected_location] if resume and resume.expected_location else []
        
    def _extract_keywords(self) -> List[str]:
        """从简历提取关键技能词"""
        if not self.resume:
            return []
            
        keywords = set()
        
        # 提取技能中定义的词
        if self.resume.skills:
            for skill in self.resume.skills.all_skills():
                if skill and len(skill) > 1:
                    keywords.add(skill.lower())
                    
        # 提取期望职位中的词
        if self.resume.expected_position:
            keywords.add(self.resume.expected_position.lower())
            
        return list(keywords)
        
    def score(self, job: Job) -> Tuple[int, str]:
        """
        计算分数
        Returns: (score, status)
        """
        if not self.resume:
            return 0, "no_resume"
            
        base_score = 0
        matches = 0
        total_keywords = len(self.keywords)
        
        # 1. 标题匹配 (30分)
        if self.resume.expected_position:
            ex_pos = self.resume.expected_position.lower()
            job_title = job.title.lower()
            if ex_pos in job_title or job_title in ex_pos:
                base_score += 30
            else:
                # 部分匹配
                common_chars = set(ex_pos) & set(job_title)
                if len(common_chars) / len(ex_pos) > 0.5:
                    base_score += 15
                    
        # 2. 地点匹配 (20分)
        if self.preferred_locations:
            for loc in self.preferred_locations:
                if loc and loc in job.location:
                    base_score += 20
                    break
        else:
            base_score += 20  # 未指定地点默认满分
            
        # 3. 技能关键词匹配 (50分)
        if total_keywords > 0:
            text = (job.title + " " + (job.description or "") + " " + " ".join(job.requirements)).lower()
            matched_count = 0
            for kw in self.keywords:
                if kw in text:
                    matched_count += 1
            
            # 计算匹配率
            match_ratio = matched_count / min(total_keywords, 10)  # 最多考查10个核心词
            base_score += min(50, int(match_ratio * 50))
            
        # 确定状态
        final_score = min(100, base_score)
        if final_score >= 80:
            status = "high_match"
        elif final_score >= 60:
            status = "medium_match"
        else:
            status = "low_match"
            
        return final_score, status
