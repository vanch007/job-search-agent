"""
API 通用依赖
"""

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette import status

from src.config import WEB_USERNAME, WEB_PASSWORD

# HTTP Basic 认证
security = HTTPBasic()


def verify_credentials(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    """
    验证 Basic 认证凭据
    
    Args:
        credentials: HTTP Basic 凭据
        
    Returns:
        验证通过的用户名
        
    Raises:
        HTTPException: 认证失败时抛出 401 错误
    """
    if credentials.username == WEB_USERNAME and credentials.password == WEB_PASSWORD:
        return credentials.username
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="认证失败",
        headers={"WWW-Authenticate": "Basic"},
    )
