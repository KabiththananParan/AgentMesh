
from fastapi import APIRouter

from app.api.v1.endpoints import (
    health,
    users,
    auth,
    agents,
    tasks,
    planner,
    executions,
    reputation,
    security,
)


api_router = APIRouter()

api_router.include_router(health.router)

api_router.include_router(
    users.router,
    prefix="/users",
    tags=["Users"],
)

api_router.include_router(
    auth.router,
    prefix="/auth",
    tags=["Authentication"],
)

api_router.include_router(
    agents.router,
    prefix="/agents",
    tags=["Agents"],
)

api_router.include_router(
    tasks.router,
    prefix="/tasks",
    tags=["Tasks"],
)

api_router.include_router(
    planner.router,
    prefix="/planner",
    tags=["Planner"],
)

api_router.include_router(
    executions.router,
    prefix="/executions",
    tags=["Executions"],
)

api_router.include_router(
    reputation.router,
    prefix="/reputation",
    tags=["Reputation"],
)

api_router.include_router(
    security.router,
    prefix="/security",
    tags=["Security"],
)