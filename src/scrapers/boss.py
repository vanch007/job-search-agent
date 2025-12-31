"""
Boss直聘 采集器
https://www.zhipin.com
"""

import asyncio
import json
import re
from typing import List, Optional, Dict, Any
from urllib.parse import urlencode, quote

from playwright.async_api import Response

from .base import BaseScraper
from src.config import PLATFORM_STATES
from src.resume.models import Job
from src.utils import random_sleep, log_time, parse_salary_text


class BossScraper(BaseScraper):
    """Boss直聘采集器"""
    
    # API 模式匹配
    JOB_LIST_API = "wapi/zpgeek/search/joblist"
    JOB_DETAIL_API = "wapi/zpgeek/job/detail"
    
    # 城市代码映射
    CITY_CODES = {
        "全国": "100010000",
        "北京": "101010100",
        "上海": "101020100",
        "广州": "101280100",
        "深圳": "101280600",
        "杭州": "101210100",
        "成都": "101270100",
        "南京": "101190100",
        "武汉": "101200100",
        "西安": "101110100",
        "苏州": "101190400",
    }
    
    def __init__(self):
        super().__init__("boss", PLATFORM_STATES["boss"])
        self._captured_jobs = []
    
    @property
    def base_url(self) -> str:
        return "https://www.zhipin.com"
    
    async def login(self):
        """
        登录 Boss直聘
        需要用户手动完成登录流程
        """
        log_time("=" * 50)
        log_time("请在浏览器中完成 Boss直聘 登录")
        log_time("登录方式: 微信扫码 或 手机验证码登录")
        log_time("=" * 50)
        
        # 导航到登录页面
        await self.navigate(f"{self.base_url}/web/user/?ka=header-login")
        
        # 记录初始 cookies
        initial_cookies = await self._context.cookies()
        initial_cookie_names = set(c['name'] for c in initial_cookies)
        log_time(f"初始 cookies 数量: {len(initial_cookies)}")
        
        # 循环检测登录状态
        max_wait_time = 300
        check_interval = 3
        waited = 0
        
        while waited < max_wait_time:
            try:
                # 检查 cookies 变化
                current_cookies = await self._context.cookies()
                new_cookies = [c for c in current_cookies if c['name'] not in initial_cookie_names]
                
                auth_cookies = [c for c in new_cookies if any(k in c['name'].lower() for k in ['token', 'session', 'user', 'auth', 'login', 'wt'])]
                
                if len(auth_cookies) >= 1 or len(current_cookies) > len(initial_cookies) + 3:
                    log_time(f"检测到登录成功！(新增 {len(new_cookies)} 个 cookies)")
                    await self.save_login_state()
                    log_time("登录状态已保存，您可以关闭浏览器窗口")
                    await asyncio.sleep(5)
                    return
                
                # 备用检测：检查页面内容
                try:
                    page_content = await self._page.content()
                    if '退出登录' in page_content or '个人中心' in page_content:
                        log_time("检测到登录成功！(页面内容)")
                        await self.save_login_state()
                        log_time("登录状态已保存，您可以关闭浏览器窗口")
                        await asyncio.sleep(5)
                        return
                except:
                    pass
                
            except Exception as e:
                pass
            
            await asyncio.sleep(check_interval)
            waited += check_interval
            
            if waited % 15 == 0:
                log_time(f"等待登录中... ({waited}秒)")
        
        log_time("登录等待超时，请重新尝试")
    
    async def is_logged_in(self) -> bool:
        """检查是否已登录"""
        # 先检查状态文件
        if not self.state_file.exists():
            return False
        
        # 访问页面检查登录状态
        try:
            await self.navigate(self.base_url)
            # 检查是否有用户头像元素
            avatar = await self._page.query_selector(".nav-figure")
            return avatar is not None
        except:
            return False
    
    async def search_jobs(
        self,
        keyword: str,
        location: str = None,
        salary_min: int = None,
        salary_max: int = None,
        experience: str = None,
        education: str = None,
        max_pages: int = 3,
        enable_filter: bool = True,
        filter_threshold: float = 0.5,
        fetch_details: bool = True,
        resume: "ResumeProfile" = None,
    ) -> List[Job]:
        """
        搜索岗位（支持简历感知的智能过滤）
        
        Args:
            keyword: 搜索关键词
            location: 工作地点
            max_pages: 最大页数
            enable_filter: 是否启用智能过滤
            filter_threshold: AI验证阈值（0-1）
            fetch_details: 是否采集详情页
            resume: 简历信息（用于简历感知过滤）
        """
        from .job_filter import JobRelevanceFilter, FilterStats
        from .job_history import get_history_manager
        from .quick_scorer import QuickScorer
        
        jobs = []
        filtered_jobs = []
        self._captured_jobs = []
        
        # 初始化评分器
        scorer = QuickScorer(resume) if resume else None
        
        # 初始化过滤器、统计和历史记录
        job_filter = None
        stats = FilterStats()
        history = get_history_manager()
        
        if enable_filter:
            job_filter = JobRelevanceFilter(
                target_job=keyword,
                target_location=location,
                resume=resume  # 传递简历信息
            )
        
        # 获取城市代码
        city_code = self.CITY_CODES.get(location or "全国", "100010000")
        
        # 构建搜索 URL
        search_url = f"{self.base_url}/web/geek/job?query={quote(keyword)}&city={city_code}"
        
        log_time(f"搜索 Boss直聘: {keyword} ({location or '全国'})")
        if enable_filter:
            log_time(f"[过滤] 启用智能过滤，阈值: {filter_threshold}")
        
        # 设置 API 响应拦截
        async def handle_response(response: Response):
            if self.JOB_LIST_API in response.url:
                try:
                    data = await response.json()
                    job_list = data.get("zpData", {}).get("jobList", [])
                    self._captured_jobs.extend(job_list)
                    log_time(f"[API] 捕获到 {len(job_list)} 个岗位")
                except Exception as e:
                    log_time(f"[API] 解析响应失败: {e}")
        
        self._page.on("response", handle_response)
        
        try:
            # 导航到搜索页
            await self.navigate(search_url)
            await random_sleep(2, 4)
            
            # 智能等待搜索结果加载（带验证码检测）
            success, msg = await self.wait_for_content_or_verification(
                ".job-list-box",
                timeout=10000,
                max_retries=2
            )
            if not success:
                log_time(f"页面加载失败: {msg}")
                if "验证" in msg:
                    log_time("请在浏览器中完成验证后，采集将自动继续...")
                    try:
                        await self._page.wait_for_selector(".job-list-box", timeout=120000)
                        log_time("验证完成，继续采集")
                    except:
                        log_time("验证超时，采集终止")
                        return filtered_jobs
            
            # 翻页采集
            for page_num in range(1, max_pages + 1):
                log_time(f"采集第 {page_num} 页...")
                
                # 滚动加载更多
                await self.scroll_to_bottom()
                await random_sleep(2, 4)
                
                if page_num < max_pages:
                    # 尝试点击下一页
                    next_btn = await self._page.query_selector(".ui-icon-arrow-right")
                    if next_btn:
                        await next_btn.click()
                        await random_sleep(3, 5)
                    else:
                        log_time("没有更多页面")
                        break
            
            # ========== Stage 1: 解析 + 去重 + 快速过滤 ==========
            for job_data in self._captured_jobs:
                job = self._parse_job_data(job_data)
                if job:
                    # 计算实时评分
                    if scorer:
                        score, status = scorer.score(job)
                        job.match_score = score
                        job.match_status = status
                    
                    stats.total_scraped += 1
                    
                    # 先检查是否已采集过
                    if history.is_seen(job.id):
                        stats.skipped_duplicate += 1
                        log_time(f"[跳过] {job.title[:25]} - 已采集过")
                        continue
                    
                    if enable_filter and job_filter:
                        passed, reason = await job_filter.quick_filter(job)
                        if passed:
                            jobs.append(job)
                            log_time(f"[过滤✓] {job.title[:30]} - {reason}")
                            stats.passed_quick_filter += 1
                        else:
                            # 记录为不相关
                            history.mark_seen(job.id, job.title, job.company, "boss", "irrelevant", keyword, job=job)
                            if "黑名单" in reason:
                                stats.rejected_blacklist += 1
                            else:
                                stats.rejected_no_match += 1
                            log_time(f"[过滤✗] {job.title[:30]} - {reason}")
                    else:
                        jobs.append(job)
                        stats.passed_quick_filter += 1
            
            log_time(f"初筛后保留 {len(jobs)} 个岗位")
            
            # ========== Stage 2: 详情页采集（并行优化） ==========
            if fetch_details and jobs:
                log_time(f"[详情] 开始并行采集 {len(jobs)} 个岗位详情...")
                
                # 并行采集，限制并发数
                semaphore = asyncio.Semaphore(3)  # 最多同时3个请求
                
                async def fetch_job_detail(job: Job):
                    """获取单个岗位详情"""
                    async with semaphore:
                        if job.url:
                            try:
                                detail = await self.get_job_detail(job.url)
                                if detail and detail.description:
                                    job.description = detail.description
                                    log_time(f"[详情✓] {job.title[:25]} - 获取到描述")
                                else:
                                    log_time(f"[详情-] {job.title[:25]} - 无详情内容")
                            except Exception as e:
                                log_time(f"[详情✗] {job.title[:25]} - 错误: {e}")
                            await random_sleep(0.5, 1.5)
                
                # 分批并行采集
                batch_size = 10
                for i in range(0, len(jobs), batch_size):
                    batch = jobs[i:i + batch_size]
                    await asyncio.gather(*[fetch_job_detail(job) for job in batch])
                    log_time(f"[详情] 完成 {min(i + batch_size, len(jobs))}/{len(jobs)}")
            
            # ========== Stage 3: AI深度验证 ==========
            if enable_filter and job_filter and fetch_details:
                job_filter.get_llm()
                
                for job in jobs:
                    if not job.description:
                        is_relevant, confidence, reason = job_filter._rule_based_verify(job)
                    else:
                        is_relevant, confidence, reason = await job_filter.deep_verify(job)
                    
                    if is_relevant and confidence >= filter_threshold:
                        filtered_jobs.append(job)
                        history.mark_seen(job.id, job.title, job.company, "boss", "relevant", keyword, job=job)
                        log_time(f"[验证✓] {job.title[:25]} - 置信度: {confidence:.2f}")
                        stats.passed_deep_verify += 1
                    else:
                        history.mark_seen(job.id, job.title, job.company, "boss", "irrelevant", keyword, job=job)
                        log_time(f"[验证✗] {job.title[:25]} - 置信度: {confidence:.2f}")
                        stats.rejected_low_confidence += 1
            else:
                for job in jobs:
                    history.mark_seen(job.id, job.title, job.company, "boss", "relevant", keyword, job=job)
                filtered_jobs = jobs
                stats.passed_deep_verify = len(jobs)
            
            log_time(stats.report())
            log_time(f"最终保留 {len(filtered_jobs)} 个高质量岗位")
            
        finally:
            self._page.remove_listener("response", handle_response)
        
        # 保存结果
        if filtered_jobs:
            self.save_jobs(filtered_jobs, keyword)
        
        # 保存历史记录
        history.flush()
        
        return filtered_jobs
    
    async def get_job_detail(self, job_url: str) -> Optional[Job]:
        """获取岗位详情"""
        
        job_data = {}
        
        async def handle_response(response: Response):
            if self.JOB_DETAIL_API in response.url:
                try:
                    data = await response.json()
                    job_data.update(data.get("zpData", {}).get("jobInfo", {}))
                except:
                    pass
        
        self._page.on("response", handle_response)
        
        try:
            await self.navigate(job_url)
            await random_sleep(2, 4)
            
            if job_data:
                return self._parse_job_detail(job_data, job_url)
            
            # 备用方案：从页面元素提取
            return await self._parse_job_from_page(job_url)
            
        finally:
            self._page.remove_listener("response", handle_response)
    
    async def _check_verification(self) -> bool:
        """检查是否有验证弹窗"""
        try:
            verify_dialog = await self._page.query_selector(".dialog-wrap")
            return verify_dialog is not None
        except:
            return False
    
    def _parse_job_data(self, data: Dict[str, Any]) -> Optional[Job]:
        """解析 API 返回的岗位数据"""
        try:
            salary_text = data.get("salaryDesc", "")
            salary_min, salary_max = parse_salary_text(salary_text)
            
            job_id = data.get("encryptJobId", "")
            
            return Job(
                id=f"boss_{job_id}",
                platform="boss",
                title=data.get("jobName", ""),
                company=data.get("brandName", ""),
                location=data.get("cityName", ""),
                salary=salary_text,
                salary_min=salary_min,
                salary_max=salary_max,
                experience=data.get("jobExperience", ""),
                education=data.get("jobDegree", ""),
                description=data.get("jobLabels", []),
                requirements=[],
                benefits=data.get("welfareList", []),
                company_size=data.get("brandScaleName", ""),
                company_type=data.get("brandIndustry", ""),
                industry=data.get("brandIndustry", ""),
                url=f"{self.base_url}/job_detail/{job_id}.html",
                hr_name=data.get("bossName", ""),
                hr_title=data.get("bossTitle", ""),
            )
        except Exception as e:
            log_time(f"解析岗位数据失败: {e}")
            return None
    
    def _parse_job_detail(self, data: Dict[str, Any], url: str) -> Optional[Job]:
        """解析岗位详情 API 数据"""
        try:
            salary_text = data.get("salaryDesc", "")
            salary_min, salary_max = parse_salary_text(salary_text)
            
            return Job(
                id=f"boss_{data.get('encryptId', '')}",
                platform="boss",
                title=data.get("jobName", ""),
                company=data.get("brandName", ""),
                location=data.get("locationName", ""),
                salary=salary_text,
                salary_min=salary_min,
                salary_max=salary_max,
                experience=data.get("experienceName", ""),
                education=data.get("degreeName", ""),
                description=data.get("postDescription", ""),
                requirements=[],
                benefits=data.get("welfareList", []),
                company_size=data.get("brandScaleName", ""),
                company_type=data.get("brandStageName", ""),
                industry=data.get("brandIndustry", ""),
                url=url,
                hr_name=data.get("bossName", ""),
                hr_title=data.get("bossTitle", ""),
            )
        except Exception as e:
            log_time(f"解析岗位详情失败: {e}")
            return None
    
    async def _parse_job_from_page(self, url: str) -> Optional[Job]:
        """从页面元素解析岗位信息（备用方案）"""
        try:
            title = await self.get_text(".job-banner .name h1")
            salary = await self.get_text(".job-banner .salary")
            company = await self.get_text(".job-detail-company .company-info .name")
            
            # 获取职位描述
            description = await self.get_text(".job-detail-section .job-sec-text")
            
            salary_min, salary_max = parse_salary_text(salary)
            
            return Job(
                id=f"boss_{url.split('/')[-1].replace('.html', '')}",
                platform="boss",
                title=title,
                company=company,
                salary=salary,
                salary_min=salary_min,
                salary_max=salary_max,
                description=description,
                url=url,
            )
        except Exception as e:
            log_time(f"从页面解析失败: {e}")
            return None
