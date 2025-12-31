"""
智联招聘 采集器
https://www.zhaopin.com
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


class ZhaopinScraper(BaseScraper):
    """智联招聘采集器"""
    
    # 城市代码映射
    CITY_CODES = {
        "全国": "",
        "北京": "530",
        "上海": "538",
        "广州": "763",
        "深圳": "765",
        "杭州": "653",
        "成都": "801",
        "南京": "635",
        "武汉": "736",
        "西安": "854",
        "苏州": "639",
    }
    
    def __init__(self):
        super().__init__("zhaopin", PLATFORM_STATES["zhaopin"])
        self._captured_jobs = []
    
    @property
    def base_url(self) -> str:
        return "https://www.zhaopin.com"
    
    async def login(self):
        """
        登录智联招聘
        需要用户手动完成登录流程
        """
        log_time("=" * 50)
        log_time("请在浏览器中完成智联招聘登录")
        log_time("登录方式: 扫码登录 或 账号密码登录")
        log_time("=" * 50)
        
        # 导航到首页
        await self.navigate(self.base_url)
        
        # 点击登录按钮
        try:
            login_btn = await self._page.query_selector(".zp-passport__user--login, [class*='login']")
            if login_btn:
                await login_btn.click()
                await random_sleep(1, 2)
        except:
            pass
        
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
                
                # 更严格的登录检测：必须包含特定的身份验证 cookie
                # at: access token
                # rt: refresh token
                # zp_passport_algo: 智联护照相关
                auth_cookies = [c for c in current_cookies if c['name'] in ['at', 'rt', 'zp_passport_algo']]
                
                # 辅助检测：检查是否有 token 字段
                token_cookies = [c for c in current_cookies if 'token' in c['name'].lower()]
                
                if len(auth_cookies) >= 1:
                    log_time(f"检测到登录成功！(发现关键 Auth Cookie: {[c['name'] for c in auth_cookies]})")
                    await self.save_login_state()
                    log_time("登录状态已保存，您可以关闭浏览器窗口")
                    await asyncio.sleep(5)
                    return
                
                # 备用检测：通过 UI 元素
                try:
                    # 检查是否有用户头像或用户名元素
                    # .zp-passport__user--head: 只有登录后才会出现的用户头像
                    user_element = await self._page.query_selector(".zp-passport__user--head, .user-login-hover")
                    if user_element:
                        log_time("检测到登录成功！(通过页面元素)")
                        await self.save_login_state()
                        log_time("登录状态已保存，您可以关闭浏览器窗口")
                        await asyncio.sleep(5)
                        return
                except:
                    pass
                
                # 再次备用检测: 检查页面文本
                try:
                    if waited > 10:  # 等待加载完成后再检查文本
                        page_content = await self._page.content()
                        # "退出登录" 通常只在登录后出现
                        if "退出登录" in page_content:
                            log_time("检测到登录成功！(发现'退出登录'按钮)")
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
        if not self.state_file.exists():
            return False
        
        try:
            await self.navigate(self.base_url)
            user_head = await self._page.query_selector(".zp-passport__user--head")
            return user_head is not None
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
        city_code = self.CITY_CODES.get(location or "全国", "")
        
        log_time(f"搜索智联招聘: {keyword} ({location or '全国'})")
        if enable_filter:
            log_time(f"[过滤] 启用智能过滤，阈值: {filter_threshold}")
        
        try:
            for page_num in range(1, max_pages + 1):
                # 构建搜索 URL
                search_url = f"https://sou.zhaopin.com/?jl={city_code}&kw={quote(keyword)}&p={page_num}"
                
                log_time(f"采集第 {page_num} 页...")
                
                await self.navigate(search_url)
                await random_sleep(3, 5)
                
                # 智能等待职位列表加载（带验证码检测）
                success, msg = await self.wait_for_content_or_verification(
                    ".positionlist, .joblist-box",
                    timeout=10000,
                    max_retries=2
                )
                if not success:
                    log_time(f"页面加载失败: {msg}")
                    # 如果是验证问题，给用户更多时间
                    if "验证" in msg:
                        log_time("请在浏览器中完成验证后，采集将自动继续...")
                        try:
                            await self._page.wait_for_selector(".positionlist, .joblist-box", timeout=120000)
                            log_time("验证完成，继续采集")
                        except:
                            log_time("验证超时，跳过当前页面")
                            break
                    else:
                        break
                
                # ========== Stage 1: 提取 + 去重 + 快速过滤 ==========
                page_jobs = await self._extract_jobs_from_page()
                stats.total_scraped += len(page_jobs)
                
                log_time(f"本页采集到 {len(page_jobs)} 个岗位")
                
                passed_jobs = []
                for job in page_jobs:
                    # 计算实时评分
                    if scorer:
                        score, status = scorer.score(job)
                        job.match_score = score
                        job.match_status = status
                    
                    # 先检查是否已采集过
                    if history.is_seen(job.id):
                        stats.skipped_duplicate += 1
                        log_time(f"[跳过] {job.title[:25]} - 已采集过")
                        continue
                    
                    if enable_filter and job_filter:
                        passed, reason = await job_filter.quick_filter(job)
                        if passed:
                            passed_jobs.append(job)
                            log_time(f"[过滤✓] {job.title[:30]} - {reason}")
                            stats.passed_quick_filter += 1
                        else:
                            # 记录为不相关
                            history.mark_seen(job.id, job.title, job.company, "zhaopin", "irrelevant", keyword, job=job)
                            if "黑名单" in reason:
                                stats.rejected_blacklist += 1
                            else:
                                stats.rejected_no_match += 1
                            log_time(f"[过滤✗] {job.title[:30]} - {reason}")
                    else:
                        passed_jobs.append(job)
                        stats.passed_quick_filter += 1
                
                jobs.extend(passed_jobs)
                
                if len(page_jobs) == 0:
                    log_time("没有更多结果")
                    break
                
                await random_sleep(2, 4)
            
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
                        history.mark_seen(job.id, job.title, job.company, "zhaopin", "relevant", keyword, job=job)
                        log_time(f"[验证✓] {job.title[:25]} - 置信度: {confidence:.2f}")
                        stats.passed_deep_verify += 1
                    else:
                        history.mark_seen(job.id, job.title, job.company, "zhaopin", "irrelevant", keyword, job=job)
                        log_time(f"[验证✗] {job.title[:25]} - 置信度: {confidence:.2f}")
                        stats.rejected_low_confidence += 1
            else:
                for job in jobs:
                    history.mark_seen(job.id, job.title, job.company, "zhaopin", "relevant", keyword, job=job)
                filtered_jobs = jobs
                stats.passed_deep_verify = len(jobs)
            
            log_time(stats.report())
            log_time(f"最终保留 {len(filtered_jobs)} 个高质量岗位")
            
        except Exception as e:
            log_time(f"搜索出错: {e}")
            import traceback
            traceback.print_exc()
        
        # 保存结果
        if filtered_jobs:
            self.save_jobs(filtered_jobs, keyword)
        
        # 保存历史记录
        history.flush()
        
        return filtered_jobs
    
    async def _extract_jobs_from_page(self) -> List[Job]:
        """从页面提取职位列表"""
        jobs = []
        
        # 智联招聘使用 Vue.js，选择器已更新
        # 首选: .joblist-box__item (新版)
        # 备选: .positionlist .positionItem (旧版)
        job_cards = await self._page.query_selector_all(".joblist-box__item")
        
        if not job_cards:
            # 尝试旧版选择器
            job_cards = await self._page.query_selector_all(".positionlist .positionItem")
        
        if not job_cards:
            # 尝试更通用的选择器
            job_cards = await self._page.query_selector_all("[class*='joblist'] [class*='item']")
            
        log_time(f"找到 {len(job_cards)} 个职位卡片")
        
        for card in job_cards:
            try:
                # 提取职位标题 (新版: a.jobinfo__name)
                title_el = await card.query_selector("a.jobinfo__name")
                if not title_el:
                    title_el = await card.query_selector("[class*='jobname'] span")
                if not title_el:
                    title_el = await card.query_selector("[class*='job-name']")
                if not title_el:
                    title_el = await card.query_selector("a[href*='/job/']")
                title = await title_el.text_content() if title_el else ""
                
                # 提取公司名称 (新版: a.companyinfo__name)
                company_el = await card.query_selector("a.companyinfo__name")
                if not company_el:
                    company_el = await card.query_selector("[class*='compname'] span")
                if not company_el:
                    company_el = await card.query_selector("[class*='company-name']")
                company = await company_el.text_content() if company_el else ""
                
                # 提取薪资 (新版: .jobinfo__salary 或直接在 jobinfo 下的 p 标签)
                salary_el = await card.query_selector(".jobinfo__salary")
                if not salary_el:
                    salary_el = await card.query_selector("[class*='salary']")
                if not salary_el:
                    # 尝试找包含金额的 p 标签
                    salary_el = await card.query_selector("p[class*='salary'], span[class*='salary']")
                salary = await salary_el.text_content() if salary_el else ""
                
                # 提取地点
                location_el = await card.query_selector(".jobinfo__other-info")
                if not location_el:
                    location_el = await card.query_selector("[class*='location'], [class*='city']")
                if not location_el:
                    location_el = await card.query_selector("[class*='jobdesc'] li")
                location = await location_el.text_content() if location_el else ""
                # 清理地点（可能包含多个信息）
                if location and "·" in location:
                    location = location.split("·")[0]
                
                # 提取链接
                link_el = await card.query_selector("a[href*='/job/']")
                if not link_el:
                    link_el = await card.query_selector("a.jobinfo__name")
                if not link_el:
                    link_el = await card.query_selector("a")
                url = await link_el.get_attribute("href") if link_el else ""
                if url and not url.startswith("http"):
                    url = f"https:{url}" if url.startswith("//") else f"https://www.zhaopin.com{url}"
                
                salary_min, salary_max = parse_salary_text(salary)
                
                job = Job(
                    id=f"zhaopin_{url.split('/')[-1].split('.')[0] if url else ''}",
                    platform="zhaopin",
                    title=title.strip() if title else "",
                    company=company.strip() if company else "",
                    location=location.strip() if location else "",
                    salary=salary.strip() if salary else "",
                    salary_min=salary_min,
                    salary_max=salary_max,
                    url=url,
                )
                
                if job.title and job.company:
                    jobs.append(job)
                    
            except Exception as e:
                log_time(f"解析职位卡片失败: {e}")
                continue
        
        return jobs
    
    async def get_job_detail(self, job_url: str) -> Optional[Job]:
        """获取岗位详情"""
        try:
            await self.navigate(job_url)
            await random_sleep(2, 4)
            
            # 提取详情
            title = await self.get_text(".summary-plane__title")
            salary = await self.get_text(".summary-plane__salary")
            company = await self.get_text(".company__title")
            
            # 职位描述 (多选择器兼容：新版 .describtion，旧版 .describtion__detail-content)
            description = await self.get_text(".describtion")
            if not description:
                description = await self.get_text(".describtion__detail-content")
            if not description:
                description = await self.get_text(".job-description")
            if not description:
                description = await self.get_text("[class*='describtion'] p")
            
            # 要求信息
            require_els = await self._page.query_selector_all(".summary-plane__info li")
            requirements = []
            for req_el in require_els:
                req_text = await req_el.text_content()
                if req_text:
                    requirements.append(req_text.strip())
            
            # 福利
            welfare_els = await self._page.query_selector_all(".welfare__tags span")
            benefits = []
            for wel_el in welfare_els:
                wel_text = await wel_el.text_content()
                if wel_text:
                    benefits.append(wel_text.strip())
            
            salary_min, salary_max = parse_salary_text(salary)
            
            return Job(
                id=f"zhaopin_{job_url.split('/')[-1].split('.')[0]}",
                platform="zhaopin",
                title=title.strip() if title else "",
                company=company.strip() if company else "",
                salary=salary.strip() if salary else "",
                salary_min=salary_min,
                salary_max=salary_max,
                description=description.strip() if description else "",
                requirements=requirements,
                benefits=benefits,
                url=job_url,
            )
            
        except Exception as e:
            log_time(f"获取职位详情失败: {e}")
            return None
