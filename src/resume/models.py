"""
简历数据模型
"""

from datetime import datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


class Contact(BaseModel):
    """联系方式"""
    phone: Optional[str] = None
    email: Optional[str] = None
    location: Optional[str] = None
    wechat: Optional[str] = None
    linkedin: Optional[str] = None


class Education(BaseModel):
    """教育经历"""
    school: str
    degree: str  # 学历：博士/硕士/本科/大专等
    major: Optional[str] = None
    graduation_year: Optional[str] = None
    start_year: Optional[str] = None


class Experience(BaseModel):
    """工作经历"""
    company: str
    position: str
    duration: Optional[str] = None  # 如：2020.03-2023.05
    years: Optional[float] = None  # 工作年限
    description: Optional[str] = None
    achievements: List[str] = Field(default_factory=list)


class Skills(BaseModel):
    """技能信息"""
    programming_languages: List[str] = Field(default_factory=list)
    frameworks: List[str] = Field(default_factory=list)
    tools: List[str] = Field(default_factory=list)
    databases: List[str] = Field(default_factory=list)
    soft_skills: List[str] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    
    def all_skills(self) -> List[str]:
        """获取所有技能列表"""
        return (
            self.programming_languages +
            self.frameworks +
            self.tools +
            self.databases +
            self.soft_skills +
            self.certifications
        )


class ResumeProfile(BaseModel):
    """简历解析结果"""
    name: Optional[str] = None
    contact: Contact = Field(default_factory=Contact)
    education: List[Education] = Field(default_factory=list)
    experience: List[Experience] = Field(default_factory=list)
    skills: Skills = Field(default_factory=Skills)
    years_of_experience: Optional[float] = None
    highest_education: Optional[str] = None
    expected_salary: Optional[str] = None
    expected_position: Optional[str] = None
    expected_location: Optional[str] = None
    summary: Optional[str] = None
    strengths: List[str] = Field(default_factory=list)
    industries: List[str] = Field(default_factory=list)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ResumeProfile":
        """从字典创建实例，处理各种数据格式问题"""
        if not data:
            return cls()
        
        # 清理数据，处理 None 值
        cleaned = {}
        
        # 简单字段
        for field in ['name', 'years_of_experience', 'highest_education', 
                      'expected_salary', 'expected_position', 'expected_location', 'summary']:
            if data.get(field) is not None:
                cleaned[field] = data[field]
        
        # 联系方式
        if data.get('contact') and isinstance(data['contact'], dict):
            cleaned['contact'] = {k: v for k, v in data['contact'].items() if v is not None}
        
        # 教育经历 - 过滤掉无效条目
        if data.get('education') and isinstance(data['education'], list):
            valid_edu = []
            for edu in data['education']:
                if isinstance(edu, dict) and edu.get('school'):
                    # 确保必填字段有默认值
                    valid_edu.append({
                        'school': edu.get('school', '未知'),
                        'degree': edu.get('degree', '未知'),
                        'major': edu.get('major'),
                        'graduation_year': edu.get('graduation_year'),
                        'start_year': edu.get('start_year')
                    })
            if valid_edu:
                cleaned['education'] = valid_edu
        
        # 工作经历 - 过滤掉无效条目
        if data.get('experience') and isinstance(data['experience'], list):
            valid_exp = []
            for exp in data['experience']:
                if isinstance(exp, dict) and (exp.get('company') or exp.get('position')):
                    valid_exp.append({
                        'company': exp.get('company', '未知'),
                        'position': exp.get('position', '未知'),
                        'duration': exp.get('duration'),
                        'years': exp.get('years'),
                        'description': exp.get('description'),
                        'achievements': exp.get('achievements', [])
                    })
            if valid_exp:
                cleaned['experience'] = valid_exp
        
        # 技能 - 处理可能是列表或对象的情况
        skills_data = data.get('skills')
        if skills_data:
            if isinstance(skills_data, list):
                # 如果是列表，放到 soft_skills
                cleaned['skills'] = {'soft_skills': [s for s in skills_data if s]}
            elif isinstance(skills_data, dict):
                cleaned_skills = {}
                for key in ['programming_languages', 'frameworks', 'tools', 'databases', 'soft_skills', 'certifications']:
                    val = skills_data.get(key)
                    if val and isinstance(val, list):
                        cleaned_skills[key] = [s for s in val if s]
                    else:
                        cleaned_skills[key] = []
                cleaned['skills'] = cleaned_skills
        
        # 列表字段
        for field in ['strengths', 'industries']:
            if data.get(field) and isinstance(data[field], list):
                cleaned[field] = [s for s in data[field] if s]
        
        return cls(**cleaned)


class Resume(BaseModel):
    """简历完整信息"""
    id: Optional[str] = None
    filename: Optional[str] = None
    raw_text: str  # 原始文本
    profile: Optional[ResumeProfile] = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return {
            "id": self.id,
            "filename": self.filename,
            "raw_text": self.raw_text,
            "profile": self.profile.model_dump() if self.profile else None,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


class Job(BaseModel):
    """岗位信息"""
    id: Optional[str] = None
    platform: str  # boss/liepin/zhaopin
    title: str
    company: str
    location: Optional[str] = None
    salary: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    experience: Optional[str] = None
    education: Optional[str] = None
    description: Optional[str] = None
    requirements: List[str] = Field(default_factory=list)
    benefits: List[str] = Field(default_factory=list)
    company_size: Optional[str] = None
    company_type: Optional[str] = None
    industry: Optional[str] = None
    url: str
    hr_name: Optional[str] = None
    hr_title: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    
    # 采集时评分字段（第三阶段新增）
    match_score: Optional[int] = None  # 快速匹配评分 0-100
    match_status: Optional[str] = None  # high_match / medium_match / low_match
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        data = self.model_dump()
        # 转换 datetime 为 ISO 字符串
        if data.get('created_at'):
            data['created_at'] = data['created_at'].isoformat() if hasattr(data['created_at'], 'isoformat') else str(data['created_at'])
        return data


class MatchResult(BaseModel):
    """匹配结果"""
    job: Job
    score: int  # 0-100
    match_level: str  # 高度匹配/中度匹配/低度匹配/不匹配
    reasons: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    highlights: List[str] = Field(default_factory=list)
    recommendation: Optional[str] = None
    resume_suggestions: Optional[str] = None
    dimensions: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)
