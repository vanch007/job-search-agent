"""
岗位相关性过滤器 v3
实现简历感知的智能过滤：
1. 薪资预过滤（低于期望薪资80%直接排除）
2. 经验年限校验
3. 技能关键词强化匹配
4. 职能词 + 职级词 匹配
"""

import re
from typing import Optional, Tuple, List, Set, TYPE_CHECKING
from src.resume.models import Job
from src.utils import log_time

if TYPE_CHECKING:
    from src.resume.models import ResumeProfile


class JobRelevanceFilter:
    """岗位相关性过滤器 v3 - 简历感知版
    
    核心改进：
    1. 简历感知：薪资预过滤、经验校验、技能强化匹配
    2. 职位拆分为"职能词"+"职级词"两部分
    3. 必须同时匹配职能和职级才算相关
    4. 更严格的黑名单机制
    """
    
    # 职级词（职位后缀）
    LEVEL_WORDS = [
        "总监", "经理", "主管", "负责人", "总裁", "副总", "总经理",
        "CEO", "COO", "CFO", "CTO", "CMO", "VP",
        "Director", "Manager", "Lead", "Head",
    ]
    
    # 职能词分类（用于匹配目标职位）
    FUNCTION_CATEGORIES = {
        "运营": ["运营", "营运", "operation", "ops"],
        "市场": ["市场", "marketing", "品牌", "brand", "推广"],
        "电商": ["电商", "跨境", "tiktok", "shopee", "lazada", "amazon", "ebay", "wish"],
        "区域": ["区域", "国家", "海外", "东南亚", "印尼", "印度", "越南", "泰国", "马来", "新加坡"],
        "产品": ["产品", "product", "pm"],
        "技术": ["技术", "研发", "开发", "tech", "engineering"],
        "销售": ["销售", "商务", "bd", "sales", "business"],
    }
    
    # 完全不相关的职能词（黑名单）
    FUNCTION_BLACKLIST = [
        # 物流/供应链
        "物流", "供应链", "仓储", "配送", "船运", "货运", "运输", "采购",
        # 财务/行政
        "财务", "会计", "出纳", "审计", "行政", "人事", "hr",
        # 技术类（如果目标不是技术岗）
        "程序", "开发", "前端", "后端", "测试", "运维", "dba",
        # 其他不相关
        "法务", "法律", "客服", "售后", "设计", "ui", "ux",
    ]
    
    # 明显不相关的职业（通用黑名单）
    OCCUPATION_BLACKLIST = [
        "大夫", "医生", "护士", "护理", "药剂", "医师",
        "老师", "教师", "讲师", "辅导", "家教",
        "保安", "保洁", "清洁", "门卫", "安保",
        "前台", "收银", "服务员", "接待",
        "司机", "快递", "外卖", "配送", "骑手",
        "厨师", "厨工", "洗碗", "餐饮",
        "工人", "操作工", "普工", "车间", "流水线",
        "美容", "美发", "美甲", "美体", "按摩",
    ]
    
    # 薪资过滤阈值（低于期望薪资的80%直接排除）
    SALARY_THRESHOLD = 0.8
    
    def __init__(
        self, 
        target_job: str, 
        target_location: str = None, 
        llm=None,
        resume: "ResumeProfile" = None
    ):
        """
        初始化过滤器
        
        Args:
            target_job: 目标岗位（用户搜索词）
            target_location: 目标工作地点
            llm: LLM实例（用于深度验证，可选）
            resume: 简历信息（用于薪资/技能/经验过滤，可选）
        """
        self.target_job = target_job
        self.target_location = target_location
        self.llm = llm
        self.resume = resume
        
        # 解析目标职位
        self.target_functions, self.target_levels = self._parse_position(target_job)
        
        # 解析简历信息
        self.expected_salary_min: Optional[int] = None
        self.expected_experience: Optional[float] = None
        self.resume_skills: List[str] = []
        
        if resume:
            self._parse_resume(resume)
        
        log_time(f"[过滤器] 目标: {target_job}")
        log_time(f"[过滤器] 职能词: {self.target_functions}, 职级词: {self.target_levels}")
        if resume:
            log_time(f"[过滤器] 简历感知: 期望薪资≥{self.expected_salary_min}K, 技能={len(self.resume_skills)}个")
    
    def _parse_resume(self, resume: "ResumeProfile"):
        """解析简历信息，提取用于过滤的关键字段"""
        # 解析期望薪资（提取数字）
        if resume.expected_salary:
            salary_text = resume.expected_salary.lower()
            # 尝试提取数字（如 "20K"、"20-30K"、"20000"）
            numbers = re.findall(r'(\d+(?:\.\d+)?)', salary_text)
            if numbers:
                min_salary = float(numbers[0])
                # 如果是K为单位，直接使用；否则除以1000
                if 'k' in salary_text or min_salary < 100:
                    self.expected_salary_min = int(min_salary)
                else:
                    self.expected_salary_min = int(min_salary / 1000)
        
        # 解析工作年限
        if resume.years_of_experience:
            try:
                self.expected_experience = float(resume.years_of_experience)
            except (ValueError, TypeError):
                pass
        
        # 提取技能列表
        if resume.skills:
            self.resume_skills = resume.skills.all_skills()
    
    def _parse_position(self, text: str) -> Tuple[Set[str], Set[str]]:
        """解析职位文本，提取职能词和职级词"""
        if not text:
            return set(), set()
        
        text_lower = text.lower()
        functions = set()
        levels = set()
        
        # 提取职级词
        for level in self.LEVEL_WORDS:
            if level.lower() in text_lower:
                levels.add(level)
        
        # 提取职能词（按分类）
        for category, keywords in self.FUNCTION_CATEGORIES.items():
            for kw in keywords:
                if kw.lower() in text_lower:
                    functions.add(category)
                    break
        
        # 特殊处理：如果没有明确分类，提取原始词
        if not functions:
            # 分割文本取前缀作为职能
            parts = re.split(r'[总监经理主管负责人]', text)
            if parts[0]:
                functions.add(parts[0].strip())
        
        return functions, levels
    
    async def quick_filter(self, job: Job) -> Tuple[bool, str]:
        """
        快速筛选（简历感知版）
        
        流程：
        1. 薪资预过滤（低于期望薪资80%直接排除）
        2. 经验校验（岗位要求超出自身经验太多则排除）
        3. 检查通用黑名单（快速排除明显不相关）
        4. 使用LLM判断标题相关性（传入简历技能辅助判断）
        """
        title = job.title or ""
        title_lower = title.lower()
        
        # 1. 薪资预过滤
        salary_result = self._salary_prefilter(job)
        if salary_result is not None:
            return salary_result
        
        # 2. 经验校验
        exp_result = self._experience_check(job)
        if exp_result is not None:
            return exp_result
        
        # 3. 检查通用黑名单（快速预筛）
        for blackword in self.OCCUPATION_BLACKLIST:
            if blackword in title_lower:
                return False, f"通用黑名单: {blackword}"
        
        # 4. 使用LLM进行智能筛选
        if self.llm is None:
            self.get_llm()
        
        if self.llm:
            try:
                result = await self.llm.quick_filter_job(
                    target_job=self.target_job,
                    job_title=job.title,
                    company=job.company or "",
                    resume_skills=self.resume_skills if self.resume_skills else None
                )
                
                relevant = result.get("relevant", False)
                score = result.get("score", 0.0)
                reason = result.get("reason", "LLM判断")
                
                # 降低阈值：score >= 0.5 即通过（避免过度过滤）
                if relevant and score >= 0.5:
                    return True, f"LLM: {reason} (score={score:.2f})"
                elif score >= 0.6:  # 即使 relevant=False，高分也通过
                    return True, f"LLM: 分数较高 (score={score:.2f})"
                else:
                    return False, f"LLM: {reason} (score={score:.2f})"
                    
            except Exception as e:
                log_time(f"[过滤器] LLM筛选失败: {e}，降级到规则匹配")
                return self._rule_quick_filter(job)
        else:
            # 无LLM时使用规则匹配
            return self._rule_quick_filter(job)
    
    def _salary_prefilter(self, job: Job) -> Optional[Tuple[bool, str]]:
        """
        薪资预过滤
        
        规则：
        - 如果岗位最高薪资 < 期望薪资 * 80%，直接排除
        - 如果岗位薪资信息缺失，跳过此检查
        
        Returns:
            (False, reason) 如果需要排除
            None 如果通过或无法判断
        """
        if not self.expected_salary_min:
            return None  # 没有期望薪资，跳过检查
        
        if not job.salary_max:
            return None  # 岗位薪资未知，跳过检查
        
        threshold = int(self.expected_salary_min * self.SALARY_THRESHOLD)
        
        if job.salary_max < threshold:
            return False, f"薪资低于期望 ({job.salary_max}K < {threshold}K)"
        
        return None  # 通过薪资检查
    
    def _experience_check(self, job: Job) -> Optional[Tuple[bool, str]]:
        """
        经验年限校验
        
        规则：
        - 如果岗位要求经验 > 自身经验 + 3年，可能不太匹配，但不直接排除
        - 如果岗位要求经验 > 自身经验 + 5年，直接排除
        
        Returns:
            (False, reason) 如果需要排除
            None 如果通过或无法判断
        """
        if not self.expected_experience:
            return None  # 没有经验信息，跳过检查
        
        if not job.experience:
            return None  # 岗位经验要求未知，跳过检查
        
        # 尝试从岗位经验要求中提取数字
        exp_text = job.experience.lower()
        numbers = re.findall(r'(\d+)', exp_text)
        
        if not numbers:
            return None  # 无法解析经验要求
        
        # 取最小要求年限
        min_required_exp = int(numbers[0])
        
        # 如果要求经验超出自身5年以上，排除
        if min_required_exp > self.expected_experience + 5:
            return False, f"经验要求过高 (要求{min_required_exp}年, 自身{self.expected_experience}年)"
        
        return None  # 通过经验检查
    
    def _rule_quick_filter(self, job: Job) -> Tuple[bool, str]:
        """规则匹配（LLM不可用时的降级方案）"""
        title = job.title or ""
        title_lower = title.lower()
        
        # 解析岗位的职能和职级
        job_functions, job_levels = self._parse_position(title)
        
        # 检查职能交集
        if self.target_functions and job_functions:
            common_functions = self.target_functions & job_functions
            if common_functions:
                return True, f"规则匹配: {common_functions}"
        
        # 检查目标词匹配
        target_words = re.split(r'[\s\-_/|,，、]+', self.target_job)
        for tw in target_words:
            if len(tw) >= 2 and tw.lower() in title_lower:
                return True, f"目标词匹配: {tw}"
        
        return False, f"规则无匹配"
    
    def location_filter(self, job: Job) -> Tuple[bool, str]:
        """地点过滤"""
        if not self.target_location:
            return True, "未指定目标地点"
        
        job_location = job.location or ""
        
        if self.target_location in job_location or job_location in self.target_location:
            return True, f"地点匹配: {job_location}"
        
        if self.target_location in (job.title or ""):
            return True, f"标题包含目标地点"
        
        return True, "地点未明确排除"
    
    async def deep_verify(self, job: Job) -> Tuple[bool, float, str]:
        """AI深度验证"""
        if not self.llm:
            return self._rule_based_verify(job)
        
        job_info = {
            "title": job.title,
            "company": job.company,
            "location": job.location,
            "salary": job.salary,
            "description": job.description or "",
            "requirements": job.requirements,
        }
        
        try:
            result = await self.llm.verify_job_relevance(self.target_job, job_info)
            
            is_relevant = result.get("is_relevant", False)
            confidence = result.get("confidence", 0.0)
            reason = result.get("reason", "AI判断")
            
            return is_relevant, confidence, reason
            
        except Exception as e:
            log_time(f"[过滤器] AI验证失败: {e}")
            return self._rule_based_verify(job)
    
    def _rule_based_verify(self, job: Job) -> Tuple[bool, float, str]:
        """基于规则的验证（不依赖AI）"""
        score = 0.0
        reasons = []
        
        title = job.title.lower() if job.title else ""
        description = (job.description or "").lower()
        
        # 职能匹配加分
        job_functions, job_levels = self._parse_position(job.title or "")
        common_functions = self.target_functions & job_functions
        if common_functions:
            score += 0.4
            reasons.append(f"职能匹配: {common_functions}")
        
        # 职级匹配加分
        common_levels = self.target_levels & job_levels
        if common_levels:
            score += 0.2
            reasons.append(f"职级匹配: {common_levels}")
        
        # 描述中包含目标关键词
        if description:
            target_words = re.split(r'[\s\-_/|,，、]+', self.target_job)
            for tw in target_words:
                if len(tw) >= 2 and tw.lower() in description:
                    score += 0.1
                    reasons.append(f"描述含: {tw}")
        
        score = min(score, 1.0)
        is_relevant = score >= 0.4
        reason = "; ".join(reasons) if reasons else "无明确匹配"
        
        return is_relevant, score, reason
    
    def get_llm(self):
        """延迟加载LLM（使用 Flash 模型节省成本）"""
        if self.llm is None:
            try:
                from src.llm import get_llm_flash
                self.llm = get_llm_flash()
            except Exception as e:
                log_time(f"[过滤器] 加载LLM失败: {e}")
        return self.llm
    
    def quick_match_score(self, job: Job) -> Job:
        """
        快速匹配评分（第三阶段新增）
        
        对通过过滤的岗位进行快速评分，将分数附加到 Job 对象
        
        Args:
            job: 已通过过滤的岗位
            
        Returns:
            附加了 match_score 和 match_status 的 Job 对象
        """
        if not self.resume:
            return job  # 无简历信息时跳过评分
        
        try:
            from src.matching.quick_scorer import QuickScorer
            scorer = QuickScorer(self.resume)
            score, match_status = scorer.quick_score(job)
            
            job.match_score = score
            job.match_status = match_status
            
            log_time(f"[评分] {job.title[:25]} - {score}分 ({match_status})")
            
        except Exception as e:
            log_time(f"[评分] 评分失败: {e}")
        
        return job


class FilterStats:
    """过滤统计"""
    
    def __init__(self):
        self.total_scraped = 0
        self.passed_quick_filter = 0
        self.passed_deep_verify = 0
        self.rejected_blacklist = 0
        self.rejected_no_match = 0
        self.rejected_low_confidence = 0
        self.skipped_duplicate = 0
    
    def report(self) -> str:
        """生成统计报告"""
        if self.total_scraped == 0:
            return "无采集数据"
        
        pass_rate = self.passed_deep_verify / self.total_scraped * 100
        
        return f"""
采集统计:
- 总采集: {self.total_scraped}
- 跳过重复: {self.skipped_duplicate}
- 初筛通过: {self.passed_quick_filter} ({self.passed_quick_filter/self.total_scraped*100:.1f}%)
- 最终保留: {self.passed_deep_verify} ({pass_rate:.1f}%)
- 黑名单拒绝: {self.rejected_blacklist}
- 无匹配拒绝: {self.rejected_no_match}
- 低置信度拒绝: {self.rejected_low_confidence}
"""
