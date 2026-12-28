
from pydantic import BaseModel

from app.models.user import UserRole


class TokenResponse(BaseModel):
    """Schema returned after successful authentication."""

    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    """Identity information extracted from a validated access token."""

    user_id: int
    role: UserRole
