"""业务路由汇总：通用资源路由 + 替班接单专用路由。

专用路由须在通用资源路由之前注册，避免 /api/relief/... 被动态模块路径抢先匹配。
"""
from __future__ import annotations

from app.routers import relief, resource

ROUTERS = [relief, resource]
