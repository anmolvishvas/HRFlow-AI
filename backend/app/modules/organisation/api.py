"""HTTP routes for organisation settings (API §5.2)."""

from fastapi import APIRouter, Request

from app.core.auth import CurrentUser
from app.core.permissions import ORGANISATION_SETTINGS_MANAGE, ORGANISATION_SETTINGS_READ
from app.core.routing import API_PREFIX, declare
from app.modules.organisation import service
from app.modules.organisation.schemas import (
    OrganisationSettings,
    UpdateOrganisationSettingsRequest,
)
from app.modules.organisation.service import OrganisationDeps

router = APIRouter(prefix=f"{API_PREFIX}/organisation", tags=["organisation"])


def _deps(request: Request) -> OrganisationDeps:
    return OrganisationDeps(db=request.app.state.db)


@router.get("/settings", openapi_extra=declare(ORGANISATION_SETTINGS_READ))
async def get_settings(request: Request, principal: CurrentUser) -> OrganisationSettings:
    return await service.get_settings(_deps(request), principal)


@router.patch("/settings", openapi_extra=declare(ORGANISATION_SETTINGS_MANAGE))
async def update_settings(
    body: UpdateOrganisationSettingsRequest, request: Request, principal: CurrentUser
) -> OrganisationSettings:
    return await service.update_settings(_deps(request), principal, body)
