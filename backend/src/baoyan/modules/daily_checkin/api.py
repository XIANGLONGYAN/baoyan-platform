from fastapi import APIRouter, Depends
from .schemas import Today


def create_router(store, owner_dependency):
    router = APIRouter(prefix='/web-api/daily-checkin', tags=['daily-checkin'])

    @router.get('/today', response_model=Today)
    def today(owner: str = Depends(owner_dependency)):
        return store.today(owner)

    @router.post('', response_model=Today)
    def checkin(owner: str = Depends(owner_dependency)):
        return store.today(owner, checkin=True)

    return router
