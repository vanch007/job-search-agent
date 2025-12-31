"""
LLM 基类定义
"""

from abc import ABC, abstractmethod
from typing import Optional
import json


class BaseLLM(ABC):
    """LLM 基类，定义统一接口"""
    
    @abstractmethod
    async def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        生成文本响应
        
        Args:
            prompt: 用户提示词
            system_prompt: 系统提示词（可选）
        
        Returns:
            生成的文本
        """
        pass
    
    async def analyze_resume(self, resume_text: str) -> dict:
        """
        分析简历，提取关键信息
        
        Args:
            resume_text: 简历文本内容
        
        Returns:
            包含技能、经验、期望等信息的字典
        """
        from src.config import PROMPTS_DIR
        
        prompt_file = PROMPTS_DIR / "resume_analysis.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_resume_prompt()
        
        prompt = prompt_template.format(resume=resume_text)
        print(f"[LLM] 调用 analyze_resume，prompt 长度: {len(prompt)}")
        
        response = await self.generate(prompt)
        print(f"[LLM] 原始响应长度: {len(response)}")
        print(f"[LLM] 原始响应预览: {response[:500]}...")
        
        parsed = self._parse_json_response(response)
        print(f"[LLM] 解析后结果: {parsed}")
        
        return parsed
    
    async def match_job(self, resume: dict, job: dict) -> dict:
        """
        分析简历与岗位的匹配度
        
        Args:
            resume: 简历分析结果
            job: 岗位信息
        
        Returns:
            包含匹配分数和原因的字典
        """
        from src.config import PROMPTS_DIR
        
        prompt_file = PROMPTS_DIR / "job_matching.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_matching_prompt()
        
        prompt = prompt_template.format(
            resume=json.dumps(resume, ensure_ascii=False, indent=2),
            job=json.dumps(job, ensure_ascii=False, indent=2)
        )
        response = await self.generate(prompt)
        
        return self._parse_json_response(response)
    
    async def match_jobs_batch(self, resume: dict, jobs: list, batch_size: int = 5) -> list:
        """
        批量分析简历与多个岗位的匹配度（单次LLM调用处理多个岗位）
        
        Args:
            resume: 简历分析结果
            jobs: 岗位信息列表，每个岗位应包含 id, title, company 等字段
            batch_size: 每批处理的岗位数量（默认5个）
        
        Returns:
            包含每个岗位匹配分数和原因的列表
        """
        from src.config import PROMPTS_DIR
        import asyncio
        
        if not jobs:
            return []
        
        # 加载批量匹配提示词
        prompt_file = PROMPTS_DIR / "job_matching_batch.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_batch_matching_prompt()
        
        all_results = []
        
        # 分批处理
        for i in range(0, len(jobs), batch_size):
            batch = jobs[i:i + batch_size]
            
            # 简化岗位信息以减少 token 消耗
            jobs_for_llm = []
            for job in batch:
                jobs_for_llm.append({
                    "id": job.get("id"),
                    "title": job.get("title"),
                    "company": job.get("company"),
                    "location": job.get("location"),
                    "salary": job.get("salary"),
                    "experience": job.get("experience"),
                    "education": job.get("education"),
                    "description": (job.get("description") or "")[:500],  # 限制描述长度
                    "requirements": job.get("requirements", [])[:5],  # 限制要求数量
                })
            
            prompt = prompt_template.format(
                resume=json.dumps(resume, ensure_ascii=False, indent=2),
                jobs=json.dumps(jobs_for_llm, ensure_ascii=False, indent=2)
            )
            
            print(f"[LLM] 批量匹配: 处理第 {i//batch_size + 1} 批，共 {len(batch)} 个岗位")
            
            try:
                response = await self.generate(prompt)
                batch_results = self._parse_json_response(response)
                
                # 确保返回的是列表
                if isinstance(batch_results, list):
                    all_results.extend(batch_results)
                elif isinstance(batch_results, dict):
                    # 如果返回的是单个结果，包装成列表
                    all_results.append(batch_results)
                    
                print(f"[LLM] 批量匹配: 第 {i//batch_size + 1} 批完成，获取 {len(batch_results) if isinstance(batch_results, list) else 1} 个结果")
                
            except Exception as e:
                print(f"[LLM] 批量匹配失败: {e}")
                # 失败时为该批次的每个岗位返回默认结果
                for job in batch:
                    all_results.append({
                        "job_id": job.get("id"),
                        "score": 0,
                        "match_level": "匹配失败",
                        "reasons": [],
                        "gaps": [f"匹配失败: {str(e)}"],
                        "highlights": [],
                        "recommendation": "无法评估"
                    })
        
        return all_results
    
    def _default_batch_matching_prompt(self) -> str:
        """默认的批量匹配提示词"""
        return """请批量分析简历与多个岗位的匹配程度。

简历信息：
{resume}

岗位列表：
{jobs}

为每个岗位返回匹配结果，格式为 JSON 数组：
[{{"job_id": "岗位ID", "score": 85, "match_level": "高度匹配", "reasons": ["原因"], "gaps": ["不足"], "highlights": ["亮点"], "recommendation": "推荐"}}]

只返回 JSON 数组。"""
    
    async def suggest_optimization(self, resume: dict, job: dict) -> str:
        """
        为特定岗位生成简历优化建议
        
        Args:
            resume: 简历分析结果
            job: 岗位信息
        
        Returns:
            简历优化建议文本
        """
        from src.config import PROMPTS_DIR
        
        prompt_file = PROMPTS_DIR / "resume_optimization.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_optimization_prompt()
        
        prompt = prompt_template.format(
            resume=json.dumps(resume, ensure_ascii=False, indent=2),
            job=json.dumps(job, ensure_ascii=False, indent=2)
        )
        
        return await self.generate(prompt)
    
    async def generate_search_keywords(self, resume: dict) -> list:
        """
        根据简历生成搜索关键词
        
        Args:
            resume: 简历分析结果
        
        Returns:
            搜索关键词列表
        """
        prompt = f"""根据以下简历信息，生成适合在招聘平台搜索的关键词列表。
        
简历信息：
{json.dumps(resume, ensure_ascii=False, indent=2)}

请返回一个 JSON 数组，包含 5-10 个搜索关键词，按相关性排序。
只返回 JSON 数组，不要其他内容。

示例输出：
["Python开发工程师", "后端开发", "数据工程师", "Python", "Django"]
"""
        response = await self.generate(prompt)
        return self._parse_json_response(response) or []
    
    async def verify_job_relevance(self, target_job: str, job_info: dict) -> dict:
        """
        验证岗位是否与目标匹配 - 带缓存
        
        Args:
            target_job: 用户的目标岗位描述
            job_info: 岗位完整信息（含详情描述）
        
        Returns:
            {
                "is_relevant": True/False,
                "confidence": 0.0-1.0,
                "reason": "判断理由"
            }
        """
        from src.config import PROMPTS_DIR
        from .cache import get_verify_cache, cache_key_for_verify
        
        # 检查缓存（使用 job_id 作为唯一标识）
        job_id = job_info.get("id") or job_info.get("title", "")
        cache = get_verify_cache()
        cache_key = cache_key_for_verify(target_job, job_id)
        cached_result = cache.get(cache_key)
        
        if cached_result is not None:
            print(f"[LLM Cache] 命中深度验证缓存: {job_info.get('title', '')[:25]}")
            return cached_result
        
        prompt_file = PROMPTS_DIR / "job_relevance.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_relevance_prompt()
        
        prompt = prompt_template.format(
            target_job=target_job,
            job_info=json.dumps(job_info, ensure_ascii=False, indent=2)
        )
        
        response = await self.generate(prompt)
        result = self._parse_json_response(response)
        
        # 确保返回值格式正确
        parsed_result = {
            "is_relevant": result.get("is_relevant", False),
            "confidence": float(result.get("confidence", 0.0)),
            "reason": result.get("reason", "")
        }
        
        # 存入缓存
        cache.set(cache_key, parsed_result)
        
        return parsed_result
    
    async def quick_filter_job(
        self, 
        target_job: str, 
        job_title: str, 
        company: str,
        resume_skills: list = None
    ) -> dict:
        """
        快速LLM筛选（简历感知版）- 带缓存
        
        Args:
            target_job: 用户的目标岗位描述
            job_title: 岗位标题
            company: 公司名称
            resume_skills: 简历技能列表（可选，用于辅助判断）
        
        Returns:
            {
                "relevant": True/False,
                "score": 0.0-1.0,
                "reason": "判断理由"
            }
        """
        from src.config import PROMPTS_DIR
        from .cache import get_quick_filter_cache, cache_key_for_quick_filter
        
        # 检查缓存（注意：技能变化不影响缓存key，因为技能是辅助信息）
        cache = get_quick_filter_cache()
        cache_key = cache_key_for_quick_filter(target_job, job_title, company)
        cached_result = cache.get(cache_key)
        
        if cached_result is not None:
            print(f"[LLM Cache] 命中快速过滤缓存: {job_title[:25]}")
            return cached_result
        
        prompt_file = PROMPTS_DIR / "quick_filter.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            # 默认 prompt，包含可选的技能信息
            if resume_skills:
                prompt_template = """判断岗位"{job_title}"({company})是否与目标"{target_job}"相关。

求职者核心技能: {skills}

评分标准：
- 0.8-1.0: 岗位与目标高度相关，技能匹配度高
- 0.5-0.7: 岗位部分相关，可以考虑
- 0.0-0.4: 岗位不相关，应排除

返回JSON: {{"relevant": true/false, "score": 0.0-1.0, "reason": "理由"}}"""
            else:
                prompt_template = """判断岗位"{job_title}"({company})是否与目标"{target_job}"相关。
返回JSON: {{"relevant": true/false, "score": 0.0-1.0, "reason": "理由"}}"""
        
        # 构建 prompt
        format_args = {
            "target_job": target_job,
            "job_title": job_title,
            "company": company
        }
        if resume_skills:
            format_args["skills"] = ", ".join(resume_skills[:10])  # 限制技能数量
        
        prompt = prompt_template.format(**format_args)
        
        response = await self.generate(prompt)
        result = self._parse_json_response(response)
        
        parsed_result = {
            "relevant": result.get("relevant", False),
            "score": float(result.get("score", 0.0)),
            "reason": result.get("reason", "")
        }
        
        # 存入缓存
        cache.set(cache_key, parsed_result)
        
        return parsed_result
    
    async def dedupe_jobs(self, company: str, jobs: list) -> dict:
        """
        使用 LLM 分析同一公司的岗位列表，识别重复岗位
        
        Args:
            company: 公司名称
            jobs: 岗位列表，每个岗位包含 id, title, salary, description 等
        
        Returns:
            {
                "groups": [
                    {"representative_id": "主岗位ID", "duplicate_ids": ["重复ID"], "reason": "理由"}
                ],
                "standalone_ids": ["独立岗位ID列表"]
            }
        """
        from src.config import PROMPTS_DIR
        
        # 简化岗位信息用于 LLM 分析（增加描述长度以便分析职责）
        jobs_for_llm = []
        for job in jobs:
            jobs_for_llm.append({
                "id": job.get("id"),
                "title": job.get("title"),
                "salary": job.get("salary"),
                "location": job.get("location"),
                "description": (job.get("description") or "")[:500]  # 增加到500字符以便分析
            })
        
        prompt_file = PROMPTS_DIR / "job_dedup.txt"
        if prompt_file.exists():
            prompt_template = prompt_file.read_text(encoding="utf-8")
        else:
            prompt_template = self._default_dedup_prompt()
        
        prompt = prompt_template.format(
            company=company,
            jobs_json=json.dumps(jobs_for_llm, ensure_ascii=False, indent=2)
        )
        
        try:
            response = await self.generate(prompt)
            
            # 调试日志：打印原始响应的前200个字符
            print(f"[LLM Dedupe] 公司: {company}, 响应预览: {response[:200] if response else 'None'}...")
            
            result = self._parse_json_response(response)
            
            # 验证结果格式
            if not isinstance(result, dict):
                print(f"[LLM Dedupe] 解析结果不是 dict: {type(result)}")
                return {"groups": [], "standalone_ids": [j["id"] for j in jobs_for_llm]}
            
            groups = result.get("groups", [])
            
            # 验证 groups 格式
            valid_groups = []
            for g in groups:
                if isinstance(g, dict) and "representative_id" in g:
                    valid_groups.append({
                        "representative_id": g.get("representative_id"),
                        "duplicate_ids": g.get("duplicate_ids", []),
                        "reason": g.get("reason", "")
                    })
            
            standalone_ids = result.get("standalone_ids", [])
            if not standalone_ids:
                # 计算未分组的岗位
                grouped_ids = set()
                for g in valid_groups:
                    grouped_ids.add(g["representative_id"])
                    grouped_ids.update(g["duplicate_ids"])
                standalone_ids = [j["id"] for j in jobs_for_llm if j["id"] not in grouped_ids]
            
            return {
                "groups": valid_groups,
                "standalone_ids": standalone_ids
            }
            
        except Exception as e:
            # 解析失败，返回所有岗位为独立岗位
            return {
                "groups": [],
                "standalone_ids": [j["id"] for j in jobs_for_llm],
                "error": str(e)
            }
    
    def _default_dedup_prompt(self) -> str:
        """默认的去重提示词（强调分析职责内容）"""
        return """分析以下同一公司的岗位，识别**实际工作内容相同**的重复发布。

**重要判断标准**：
1. **核心依据是职责描述**：重点分析 description 字段的工作职责和要求
2. **忽略薪资差异**：同一职位可能以不同薪资多次发布来获取更多曝光，薪资不同不代表职位不同
3. **忽略标题微小差异**：如"运营总监"和"运营负责人"可能是同一岗位
4. **地点相同是前提**：不同城市的同名岗位是不同岗位

公司: {company}
岗位: {jobs_json}

**只返回JSON，无其他内容**：
{{"groups": [{{"representative_id": "选择描述最详细的岗位ID作为代表", "duplicate_ids": ["内容实质相同的重复岗位ID"], "reason": "简述判断理由"}}], "standalone_ids": ["独立岗位ID"]}}"""
    
    def _default_relevance_prompt(self) -> str:
        """默认的相关性判断提示词"""
        return """请判断以下岗位是否与目标职位相关。

目标职位: {target_job}

岗位信息:
{job_info}

请返回JSON格式:
{{
    "is_relevant": true或false,
    "confidence": 0.0到1.0的置信度,
    "reason": "判断理由"
}}

只返回JSON，不要其他内容。"""
    
    def _parse_json_response(self, response: str) -> dict:
        """解析 JSON 响应"""
        # 尝试提取 JSON 块
        response = response.strip()
        
        # 移除可能的 markdown 代码块标记
        if response.startswith("```json"):
            response = response[7:]
        elif response.startswith("```"):
            response = response[3:]
        if response.endswith("```"):
            response = response[:-3]
        
        response = response.strip()
        
        try:
            return json.loads(response)
        except json.JSONDecodeError:
            # 尝试找到 JSON 对象或数组
            import re
            json_match = re.search(r'[\[{].*[\]}]', response, re.DOTALL)
            if json_match:
                try:
                    return json.loads(json_match.group())
                except json.JSONDecodeError:
                    pass
            return {}
    
    def _default_resume_prompt(self) -> str:
        return """请分析以下简历内容，提取关键信息并返回 JSON 格式。

简历内容：
{resume}

请返回以下格式的 JSON：
{{
    "name": "姓名",
    "contact": {{
        "phone": "手机号",
        "email": "邮箱",
        "location": "所在城市"
    }},
    "education": [
        {{
            "school": "学校名称",
            "degree": "学历",
            "major": "专业",
            "graduation_year": "毕业年份"
        }}
    ],
    "experience": [
        {{
            "company": "公司名称",
            "position": "职位",
            "duration": "工作时间",
            "description": "工作描述"
        }}
    ],
    "skills": ["技能1", "技能2", ...],
    "years_of_experience": "总工作年限",
    "expected_salary": "期望薪资",
    "expected_position": "期望职位",
    "summary": "个人总结（100字以内）"
}}

只返回 JSON，不要其他内容。"""
    
    def _default_matching_prompt(self) -> str:
        return """请分析以下简历与岗位的匹配程度。

简历信息：
{resume}

岗位信息：
{job}

请返回以下格式的 JSON：
{{
    "score": 85,  // 匹配度分数 0-100
    "match_level": "高度匹配",  // 高度匹配/中度匹配/低度匹配/不匹配
    "reasons": [
        "匹配原因1",
        "匹配原因2"
    ],
    "gaps": [
        "不足之处1",
        "不足之处2"
    ],
    "highlights": [
        "亮点1",
        "亮点2"
    ]
}}

只返回 JSON，不要其他内容。"""
    
    def _default_optimization_prompt(self) -> str:
        return """请根据以下岗位要求，为候选人提供简历优化建议。

简历信息：
{resume}

目标岗位：
{job}

请提供具体、可操作的简历优化建议，包括：
1. 需要突出的技能和经验
2. 需要调整的描述方式
3. 可以添加的内容
4. 建议删除或弱化的内容
5. 整体优化方向

请用中文回答，建议要具体且有针对性。"""
