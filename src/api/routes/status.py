"""
系统状态相关 API 路由
"""

from fastapi import APIRouter, Depends

from src.api.dependencies import verify_credentials

router = APIRouter(prefix="/api/status", tags=["status"])


@router.get("")
async def get_status(username: str = Depends(verify_credentials)):
    """获取系统状态"""
    from src.config import LLM_PROVIDER, PLATFORM_STATES
    from src.api.routes.tasks import running_tasks
    
    status = {
        "llm_provider": LLM_PROVIDER,
        "running_tasks": len(running_tasks),
        "platforms": {}
    }
    
    for platform, state_file in PLATFORM_STATES.items():
        status["platforms"][platform] = {
            "logged_in": state_file.exists()
        }
    
    return status


@router.get("/llm")
async def test_llm(username: str = Depends(verify_credentials)):
    """测试 LLM 连接"""
    from src.llm import get_llm
    
    try:
        llm = get_llm()
        response = await llm.generate("你好，请回复'连接成功'")
        return {"status": "ok", "response": response[:100]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@router.get("/stats")
async def get_stats(username: str = Depends(verify_credentials)):
    """获取统计数据"""
    from src.database import get_unified_db
    
    db = get_unified_db()
    stats = db.get_stats()
    return stats
