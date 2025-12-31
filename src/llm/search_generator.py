"""
智能搜索词生成器
根据简历信息自动生成多维度的搜索关键词
"""

from typing import List, Dict, Optional, TYPE_CHECKING
from src.utils import log_time

if TYPE_CHECKING:
    from src.resume.models import ResumeProfile


class SearchQueryGenerator:
    """智能搜索词生成器
    
    功能：
    1. 根据简历期望职位生成职位关键词
    2. 根据技能生成技能组合搜索词
    3. 根据行业生成行业关键词
    4. 支持 LLM 增强生成
    """
    
    # 职位变体映射
    POSITION_VARIATIONS = {
        "运营总监": ["运营总监", "运营负责人", "运营VP", "Operation Director"],
        "产品总监": ["产品总监", "产品负责人", "产品VP", "Product Director"],
        "市场总监": ["市场总监", "品牌总监", "Marketing Director"],
        "电商总监": ["电商总监", "电商负责人", "电商运营总监"],
        "跨境电商": ["跨境电商", "跨境运营", "海外电商", "出海电商"],
        "海外运营": ["海外运营", "出海运营", "国际运营", "Overseas Operation"],
    }
    
    # 行业关键词
    INDUSTRY_KEYWORDS = {
        "电商": ["电商", "电子商务", "ecommerce"],
        "跨境": ["跨境", "出海", "海外", "国际化", "Global"],
        "互联网": ["互联网", "科技", "Tech"],
        "游戏": ["游戏", "Game", "手游"],
        "金融": ["金融", "Fintech", "支付"],
    }
    
    def __init__(self, llm=None):
        """
        初始化生成器
        
        Args:
            llm: LLM实例（可选，用于增强生成）
        """
        self.llm = llm
    
    def _get_llm(self):
        """延迟加载LLM"""
        if self.llm is None:
            try:
                from src.llm import get_llm
                self.llm = get_llm()
            except Exception as e:
                log_time(f"[搜索词生成] 加载LLM失败: {e}")
        return self.llm
    
    def generate_queries_from_resume(
        self, 
        resume: "ResumeProfile",
        max_queries: int = 5
    ) -> List[Dict[str, any]]:
        """
        根据简历生成搜索词组
        
        Args:
            resume: 简历信息
            max_queries: 最大生成数量
            
        Returns:
            搜索词组列表，每个元素包含:
            {
                "query": "搜索词",
                "type": "position/skill/industry",
                "priority": 1-5,
                "description": "说明"
            }
        """
        queries = []
        
        # 1. 基于期望职位生成
        if resume.expected_position:
            position_queries = self._generate_position_queries(resume.expected_position)
            queries.extend(position_queries)
        
        # 2. 基于技能生成
        if resume.skills:
            skill_queries = self._generate_skill_queries(resume.skills.all_skills())
            queries.extend(skill_queries)
        
        # 3. 基于行业生成
        if resume.industries:
            industry_queries = self._generate_industry_queries(
                resume.industries,
                resume.expected_position
            )
            queries.extend(industry_queries)
        
        # 4. 基于工作经验生成
        if resume.experience:
            exp_queries = self._generate_experience_queries(resume.experience)
            queries.extend(exp_queries)
        
        # 按优先级排序，取前 max_queries 个
        queries.sort(key=lambda x: x.get("priority", 5))
        
        return queries[:max_queries]
    
    def _generate_position_queries(self, expected_position: str) -> List[Dict]:
        """生成职位相关搜索词"""
        queries = []
        
        # 原始期望职位
        queries.append({
            "query": expected_position,
            "type": "position",
            "priority": 1,
            "description": "期望职位原始词"
        })
        
        # 查找变体
        for base_pos, variations in self.POSITION_VARIATIONS.items():
            if base_pos in expected_position or expected_position in base_pos:
                for var in variations:
                    if var != expected_position:
                        queries.append({
                            "query": var,
                            "type": "position",
                            "priority": 2,
                            "description": f"职位变体: {base_pos}"
                        })
        
        return queries
    
    def _generate_skill_queries(self, skills: List[str]) -> List[Dict]:
        """生成技能相关搜索词"""
        queries = []
        
        if not skills:
            return queries
        
        # 取前3个核心技能
        core_skills = skills[:3]
        
        for skill in core_skills:
            if len(skill) >= 2:  # 忽略太短的技能词
                queries.append({
                    "query": skill,
                    "type": "skill",
                    "priority": 3,
                    "description": f"核心技能: {skill}"
                })
        
        return queries
    
    def _generate_industry_queries(
        self, 
        industries: List[str],
        position: str = None
    ) -> List[Dict]:
        """生成行业+职位组合搜索词"""
        queries = []
        
        if not industries:
            return queries
        
        for industry in industries[:2]:
            # 行业+职位组合
            if position:
                # 提取职位核心词（去掉"总监""经理"等后缀）
                import re
                core_pos = re.split(r'总监|经理|负责人|主管', position)[0]
                if core_pos:
                    queries.append({
                        "query": f"{industry}{core_pos}",
                        "type": "industry",
                        "priority": 2,
                        "description": f"行业+职位: {industry}+{core_pos}"
                    })
            
            # 纯行业词
            queries.append({
                "query": industry,
                "type": "industry",
                "priority": 4,
                "description": f"目标行业: {industry}"
            })
        
        return queries
    
    def _generate_experience_queries(self, experiences: List) -> List[Dict]:
        """基于工作经验生成搜索词"""
        queries = []
        
        if not experiences:
            return queries
        
        # 取最近的工作经历
        for exp in experiences[:2]:
            position = getattr(exp, 'position', None) or exp.get('position', '')
            if position and len(position) >= 2:
                queries.append({
                    "query": position,
                    "type": "experience",
                    "priority": 3,
                    "description": f"历史职位: {position}"
                })
        
        return queries
    
    async def generate_queries_with_llm(
        self,
        resume: "ResumeProfile",
        max_queries: int = 5
    ) -> List[Dict]:
        """
        使用LLM增强生成搜索词
        
        Args:
            resume: 简历信息
            max_queries: 最大生成数量
            
        Returns:
            搜索词组列表
        """
        llm = self._get_llm()
        
        if not llm:
            # 降级到规则生成
            return self.generate_queries_from_resume(resume, max_queries)
        
        try:
            # 构建简历摘要
            resume_summary = {
                "expected_position": resume.expected_position,
                "expected_location": resume.expected_location,
                "industries": resume.industries,
                "years_of_experience": resume.years_of_experience,
                "skills": resume.skills.all_skills()[:10] if resume.skills else [],
                "recent_positions": [
                    exp.position for exp in (resume.experience or [])[:3]
                    if hasattr(exp, 'position')
                ]
            }
            
            # 调用 LLM 生成搜索词
            result = await llm.generate_search_keywords(resume_summary)
            
            if isinstance(result, list):
                queries = []
                for i, keyword in enumerate(result[:max_queries]):
                    queries.append({
                        "query": keyword,
                        "type": "llm",
                        "priority": i + 1,
                        "description": "LLM智能生成"
                    })
                return queries
            
        except Exception as e:
            log_time(f"[搜索词生成] LLM生成失败: {e}，降级到规则生成")
        
        # 降级到规则生成
        return self.generate_queries_from_resume(resume, max_queries)
    
    def get_all_queries_as_list(
        self,
        resume: "ResumeProfile",
        max_queries: int = 5
    ) -> List[str]:
        """
        获取纯搜索词列表（用于直接传给采集器）
        
        Args:
            resume: 简历信息
            max_queries: 最大数量
            
        Returns:
            搜索词字符串列表
        """
        queries = self.generate_queries_from_resume(resume, max_queries)
        return [q["query"] for q in queries]


# 便捷函数
def generate_search_queries(
    resume: "ResumeProfile",
    max_queries: int = 5,
    use_llm: bool = False
) -> List[str]:
    """
    便捷函数：根据简历生成搜索词列表
    
    Args:
        resume: 简历信息
        max_queries: 最大数量
        use_llm: 是否使用LLM增强
        
    Returns:
        搜索词字符串列表
    """
    generator = SearchQueryGenerator()
    
    if use_llm:
        import asyncio
        queries = asyncio.run(generator.generate_queries_with_llm(resume, max_queries))
    else:
        queries = generator.generate_queries_from_resume(resume, max_queries)
    
    return [q["query"] for q in queries]
