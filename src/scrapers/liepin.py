"""
猎聘 采集器
https://www.liepin.com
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


class LiepinScraper(BaseScraper):
    """猎聘采集器"""
    
    # 城市DQ代码映射
    CITY_CODES = {
        "全国": "",
        "北京": "010",
        "上海": "020",
        "广州": "050020",
        "深圳": "050090",
        "杭州": "070020",
        "成都": "280020",
        "南京": "060020",
        "武汉": "170020",
        "西安": "200010",
        "苏州": "060090",
    }
    
    def __init__(self):
        super().__init__("liepin", PLATFORM_STATES["liepin"])
        self._captured_jobs = []
    
    @property
    def base_url(self) -> str:
        return "https://www.liepin.com"
    
    async def login(self):
        """
        登录猎聘
        需要用户手动完成登录流程
        """
        log_time("=" * 50)
        log_time("请在浏览器中完成猎聘登录")
        log_time("登录方式: 扫码登录 或 账号密码登录")
        log_time("=" * 50)
        
        # 导航到个人登录页 (C侧)
        # 使用专用的扫码/账号登录页，避免跳到B侧
        login_url = "https://www.liepin.com/c/login-slide/"
        await self.navigate(login_url)
        
        # 尝试点击登录tab (如果有)
        try:
            # 确保在账号登录/扫码登录界面
            pass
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
                # 方法1: 检查 cookies 变化
                current_cookies = await self._context.cookies()
                
                # 猎聘登录成功的关键 cookie:
                # __t: token
                # user_name: 用户名
                # flag: 用户标识
                # lt_auth: 认证信息
                auth_cookies = [c for c in current_cookies if c['name'] in ['__t', 'lt_auth', 'user_name', 'user_kind']]
                
                # 只有当检测到明确的认证 cookie 时才认为登录成功
                if len(auth_cookies) >= 1:
                    # 额外检查：确保不仅是 tracking cookie
                    has_token = any(c['name'] == '__t' or c['name'] == 'lt_auth' for c in auth_cookies)
                    if has_token:
                        log_time(f"检测到登录成功！(发现关键 Auth Cookie: {[c['name'] for c in auth_cookies]})")
                        await self.save_login_state()
                        log_time("登录状态已保存，您可以关闭浏览器窗口")
                        await asyncio.sleep(5)
                        return
                    
                # 方法2: 检查页面元素
                try:
                    # 检查是否有用户头像/名称
                    # .user-nav-info: 顶部导航栏用户信息
                    # .header-quick-menu .name: 个人中心名称
                    user_element = await self._page.query_selector(".user-nav-info, .header-user-info, .username")
                    if user_element:
                        user_text = await user_element.text_content()
                        if user_text and "登录" not in user_text:
                            log_time(f"检测到登录成功！(发现用户元素: {user_text.strip()[:10]})")
                            await self.save_login_state()
                            log_time("登录状态已保存，您可以关闭浏览器窗口")
                            await asyncio.sleep(5)
                            return
                except:
                    pass
                
                # 方法3: 检查 URL 变化
                # 如果跳转回首页且 URL 不包含 login
                if self._page.url == "https://www.liepin.com/" or self._page.url == "https://c.liepin.com/":
                     # 再次检查 cookie 确认
                    current_cookies = await self._context.cookies()
                    if any(c['name'] == '__t' for c in current_cookies):
                        log_time("检测到登录成功！(URL跳转 + Cookie验证)")
                        await self.save_login_state()
                        return

            except Exception as e:
                pass
            
            await asyncio.sleep(check_interval)
            waited += check_interval
            
            if waited % 15 == 0:
                log_time(f"等待登录中... ({waited}秒) - 请确保在【个人版】登录")
        
        log_time("登录等待超时，请重新尝试")
    
    async def is_logged_in(self) -> bool:
        """检查是否已登录"""
        if not self.state_file.exists():
            return False
        
        try:
            await self.navigate(self.base_url)
            # 多种选择器检测登录状态（适配新版猎聘）
            # 1. 右上角用户信息区域
            user_nav = await self._page.query_selector(".user-nav-info")
            if user_nav:
                return True
            # 2. 检查是否有"你好"文字（登录后显示）
            page_content = await self._page.content()
            if "你好，" in page_content or "我的猎聘" in page_content:
                return True
            # 3. 检查是否有头像元素
            avatar = await self._page.query_selector("[class*='avatar'], [class*='user-head']")
            if avatar:
                return True
            return False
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
        city_code = self.CITY_CODES.get(location or "全国", "")
        
        # 构建搜索 URL
        params = {
            "key": keyword,
            "currentPage": 0,
        }
        if city_code:
            params["dq"] = city_code
        
        search_url = f"{self.base_url}/zhaopin/?{urlencode(params)}"
        
        log_time(f"搜索猎聘: {keyword} ({location or '全国'})")
        if enable_filter:
            log_time(f"[过滤] 启用智能过滤，阈值: {filter_threshold}")
        
        try:
            for page_num in range(max_pages):
                # 更新页码
                params["currentPage"] = page_num
                page_url = f"{self.base_url}/zhaopin/?{urlencode(params)}"
                
                log_time(f"采集第 {page_num + 1} 页...")
                
                await self.navigate(page_url)
                await random_sleep(2, 3)
                
                # 等待加载动画消失（猎聘使用 ant-spin 加载动画）
                try:
                    await self._page.wait_for_selector(".ant-spin-spinning", state="hidden", timeout=10000)
                except:
                    pass  # 可能没有加载动画
                
                # 滚动页面触发懒加载
                await self._page.evaluate("window.scrollBy(0, 500)")
                await random_sleep(1, 2)
                await self._page.evaluate("window.scrollBy(0, -200)")
                await random_sleep(1, 2)
                
                # 智能等待职位列表加载（带验证码检测）
                # 增强选择器列表（包含更多猎聘新版页面选择器）
                success, msg = await self.wait_for_content_or_verification(
                    ".job-list-box, .job-card-pc-container, .job-list-item, [data-nick='job-detail-card'], .sojob-list",
                    timeout=15000,
                    max_retries=3
                )
                if not success:
                    log_time(f"页面加载失败: {msg}")
                    if "验证" in msg or "登录" in msg:
                        log_time("请在浏览器中完成验证/登录后，采集将自动继续...")
                        try:
                            await self._page.wait_for_selector(".job-list-box", timeout=120000)
                            log_time("验证完成，继续采集")
                        except:
                            log_time("验证超时，跳过当前页面")
                            break
                    else:
                        break
                
                # ========== Stage 1: 从列表页提取 + 去重 + 快速过滤 ==========
                page_jobs = await self._extract_jobs_from_page()
                stats.total_scraped += len(page_jobs)
                
                log_time(f"本页采集到 {len(page_jobs)} 个岗位")
                
                # 计算评分并去重+过滤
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
                    
                    # 应用过滤
                    if enable_filter and job_filter:
                        passed, reason = await job_filter.quick_filter(job)
                        if passed:
                            passed_jobs.append(job)
                            log_time(f"[过滤✓] {job.title[:30]} - {reason}")
                            stats.passed_quick_filter += 1
                        else:
                            # 记录为不相关
                            history.mark_seen(job.id, job.title, job.company, "liepin", "irrelevant", keyword, job=job)
                            if "黑名单" in reason:
                                stats.rejected_blacklist += 1
                            else:
                                stats.rejected_no_match += 1
                            log_time(f"[过滤✗] {job.title[:30]} - {reason}")
                    else:
                        passed_jobs.append(job)
                        stats.passed_quick_filter += 1
                
                log_time(f"初筛后保留 {len(passed_jobs)} 个岗位")
                
                # ========== Stage 2: 详情页采集（顺序执行避免导航冲突） ==========
                if fetch_details and passed_jobs:
                    log_time(f"[详情] 开始采集 {len(passed_jobs)} 个岗位详情...")
                    
                    # 顺序采集（同一 page 不能并行导航）
                    success_count = 0
                    for idx, job in enumerate(passed_jobs):
                        if job.url:
                            try:
                                # 转换 /a/ 短链接为完整 URL（先跳过短链接）
                                if "/a/" in job.url:
                                    # 短链接需要重定向，先跳过
                                    log_time(f"[详情-] {job.title[:25]} - 跳过短链接")
                                    continue
                                
                                detail = await self.get_job_detail(job.url)
                                if detail and detail.description:
                                    job.description = detail.description
                                    log_time(f"[详情✓] {job.title[:25]} - 获取到 {len(detail.description)} 字描述")
                                    success_count += 1
                                else:
                                    log_time(f"[详情-] {job.title[:25]} - 无详情内容")
                            except Exception as e:
                                log_time(f"[详情✗] {job.title[:25]} - 错误: {e}")
                            
                            # 每采集一个等待一下，避免被封
                            await random_sleep(1, 2)
                        
                        # 每10个显示进度
                        if (idx + 1) % 10 == 0:
                            log_time(f"[详情] 进度 {idx + 1}/{len(passed_jobs)} (成功 {success_count})")
                    
                    log_time(f"[详情] 完成，成功获取 {success_count} 个详情")
                
                # ========== Stage 3: AI深度验证 ==========
                if enable_filter and job_filter and fetch_details:
                    verified_jobs = []
                    # 初始化LLM
                    job_filter.get_llm()
                    
                    for job in passed_jobs:
                        if not job.description:
                            # 无详情的岗位，降低阈值判断
                            is_relevant, confidence, reason = job_filter._rule_based_verify(job)
                        else:
                            # 有详情的岗位，使用AI验证
                            is_relevant, confidence, reason = await job_filter.deep_verify(job)
                        
                        if is_relevant and confidence >= filter_threshold:
                            verified_jobs.append(job)
                            # 标记为相关岗位
                            history.mark_seen(job.id, job.title, job.company, "liepin", "relevant", keyword, job=job)
                            log_time(f"[验证✓] {job.title[:25]} - 置信度: {confidence:.2f} - {reason[:30]}")
                            stats.passed_deep_verify += 1
                        else:
                            # 标记为不相关岗位
                            history.mark_seen(job.id, job.title, job.company, "liepin", "irrelevant", keyword, job=job)
                            log_time(f"[验证✗] {job.title[:25]} - 置信度: {confidence:.2f} - {reason[:30]}")
                            stats.rejected_low_confidence += 1
                    
                    filtered_jobs.extend(verified_jobs)
                else:
                    # 不启用AI验证时直接保留
                    for job in passed_jobs:
                        history.mark_seen(job.id, job.title, job.company, "liepin", "relevant", keyword, job=job)
                    filtered_jobs.extend(passed_jobs)
                    stats.passed_deep_verify += len(passed_jobs)
                
                # 检查是否还有下一页
                next_btn = await self._page.query_selector(".anticon-right")
                if not next_btn:
                    log_time("没有更多页面")
                    break
                
                await random_sleep(2, 4)
            
            # 输出统计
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
        
        # 尝试多种选择器（猎聘页面结构多变）
        selectors_to_try = [
            ".job-list-box .job-card-pc-container",
            ".job-card-pc-container",
            "[data-nick='job-detail-card']",
            ".job-list-item",
            ".sojob-item-main",
            ".job-card",
            ".job-info",
            "div[class*='job-card']",
            "div[class*='JobCard']",
            "a[href*='/job/']",
        ]
        
        job_cards = []
        for selector in selectors_to_try:
            job_cards = await self._page.query_selector_all(selector)
            if job_cards:
                log_time(f"[调试] 选择器 '{selector}' 找到 {len(job_cards)} 个元素")
                break
        
        if not job_cards:
            # 打印页面部分内容用于调试
            try:
                page_content = await self._page.content()
                # 查找可能的岗位相关类名
                import re
                classes = set(re.findall(r'class="([^"]*job[^"]*)"', page_content, re.IGNORECASE))
                if classes:
                    log_time(f"[调试] 页面中包含 job 相关类名: {list(classes)[:5]}")
            except:
                pass
        
        for card in job_cards:
            try:
                # ===== 根据猎聘新版页面结构提取 =====
                # 标题：在 .ellipsis-1[title] 或 job-detail-box 内的第一个 .ellipsis-1
                title = ""
                title_el = await card.query_selector(".ellipsis-1[title]")
                if title_el:
                    title = await title_el.get_attribute("title")
                if not title:
                    title_el = await card.query_selector(".job-detail-box .ellipsis-1")
                    if title_el:
                        title = await title_el.text_content()
                
                # 公司名：在 [data-nick='job-detail-company-info'] 区域内的 .ellipsis-1
                company = ""
                company_el = await card.query_selector("[data-nick='job-detail-company-info'] .ellipsis-1")
                if company_el:
                    company = await company_el.text_content()
                if not company:
                    # 尝试其他选择器
                    company_spans = await card.query_selector_all("span.ellipsis-1")
                    for span in company_spans:
                        text = await span.text_content()
                        if text and len(text) > 4 and "公司" in text or "集团" in text or "有限" in text:
                            company = text
                            break
                
                # 薪资：包含 k 或 K 的 span
                salary = ""
                all_spans = await card.query_selector_all("span")
                for span in all_spans:
                    text = await span.text_content()
                    if text and ("k" in text.lower() or "万" in text) and "-" in text:
                        salary = text.strip()
                        break
                
                # 地点：在【】之间的内容或第二个 .ellipsis-1
                location = ""
                loc_spans = await card.query_selector_all(".ellipsis-1")
                for span in loc_spans:
                    text = await span.text_content()
                    if text and ("-" in text or "区" in text or "市" in text) and len(text) < 20:
                        location = text.strip()
                        break
                
                # 提取链接
                link_el = await card.query_selector("a[href*='/job/']")
                if not link_el:
                    link_el = await card.query_selector("a[href*='/a/']")
                if not link_el:
                    link_el = await card.query_selector("a")
                url = await link_el.get_attribute("href") if link_el else ""
                if url and not url.startswith("http"):
                    url = f"{self.base_url}{url}"
                # 清理 URL 参数
                if url and "?" in url:
                    url = url.split("?")[0]
                
                # 提取标签（经验、学历等）
                tags = []
                tag_spans = await card.query_selector_all("span")
                for tag_el in tag_spans:
                    tag_text = await tag_el.text_content()
                    if tag_text and ("年" in tag_text or "专" in tag_text or "本科" in tag_text or "硕士" in tag_text):
                        tags.append(tag_text.strip())
                
                salary_min, salary_max = parse_salary_text(salary)
                
                job = Job(
                    id=f"liepin_{url.split('/')[-1].replace('.shtml', '') if url else ''}",
                    platform="liepin",
                    title=title.strip() if title else "",
                    company=company.strip() if company else "",
                    location=location.strip() if location else "",
                    salary=salary.strip() if salary else "",
                    salary_min=salary_min,
                    salary_max=salary_max,
                    requirements=tags,
                    url=url,
                )
                
                if job.title and job.company:
                    jobs.append(job)
                elif job.title or job.url:
                    # 调试：打印部分提取到的信息
                    log_time(f"[调试] 提取不完整: title={job.title[:20] if job.title else 'N/A'}, company={job.company or 'N/A'}, url={job.url[:50] if job.url else 'N/A'}")
                    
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
            title = await self.get_text(".job-name")
            salary = await self.get_text(".job-salary")
            company = await self.get_text(".company-name")
            
            # 职位描述
            description = await self.get_text(".job-intro-container")
            
            # 公司信息
            company_info = await self.get_text(".company-info")
            
            # 要求标签
            tag_els = await self._page.query_selector_all(".job-tags span")
            requirements = []
            for tag_el in tag_els:
                tag_text = await tag_el.text_content()
                if tag_text:
                    requirements.append(tag_text.strip())
            
            salary_min, salary_max = parse_salary_text(salary)
            
            return Job(
                id=f"liepin_{job_url.split('/')[-1].replace('.shtml', '')}",
                platform="liepin",
                title=title.strip() if title else "",
                company=company.strip() if company else "",
                salary=salary.strip() if salary else "",
                salary_min=salary_min,
                salary_max=salary_max,
                description=description.strip() if description else "",
                requirements=requirements,
                url=job_url,
            )
            
        except Exception as e:
            log_time(f"获取职位详情失败: {e}")
            return None
