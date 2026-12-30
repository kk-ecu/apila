from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.security import ALL_ROLES, AuthUser, create_access_token, get_current_user

router = APIRouter(tags=["identity"])


class DevTokenRequest(BaseModel):
    email: str = "priya.nair@example-corp.local"
    display_name: str = "Priya Nair"
    roles: list[str] = ["VIEWER", "RESEARCHER", "ARCHITECT_REVIEWER", "PUBLICATION_APPROVER", "CONNECTOR_ADMIN", "PLATFORM_ADMIN"]
    acl_groups: list[str] = ["dept-payments-read", "arch-board"]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    auth_mode: str = "dev_jwt"
    user: AuthUser


@router.post("/auth/dev-token", response_model=TokenResponse)
def issue_dev_token(req: DevTokenRequest) -> TokenResponse:
    """Development-only JWT issuer. Disabled when AUTH_MODE=oidc or APP_ENV=production."""
    settings = get_settings()
    if settings.auth_mode != "dev_jwt" or settings.app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Development token issuance is disabled outside dev_jwt mode.",
        )
    invalid = set(req.roles) - ALL_ROLES
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown roles: {sorted(invalid)}",
        )
    user = AuthUser(
        user_id=req.email,
        email=req.email,
        display_name=req.display_name,
        roles=req.roles,
        acl_groups=req.acl_groups,
        auth_source="dev_jwt",
    )
    return TokenResponse(access_token=create_access_token(user), user=user)


@router.get("/me", response_model=AuthUser)
def get_me(user: AuthUser = Depends(get_current_user)) -> AuthUser:
    return user
