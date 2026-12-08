"""Mount roster, seating and room inspection APIs."""
from fastapi import APIRouter

from domain import announcement_routes, banquet_routes, corridor_routes

router = APIRouter()
router.include_router(banquet_routes.router)
router.include_router(corridor_routes.router)
router.include_router(announcement_routes.router)
