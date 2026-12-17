from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.models.enums import Role
from app.models.user import User
from app.schemas.ticket import UserSummary

router = APIRouter(prefix="/users", tags=["Utilisateurs"])


@router.get(
    "/assignable",
    response_model=list[UserSummary],
    summary="Lister les utilisateurs assignables (administrateurs actifs)",
)
def list_assignable_users(
    _current_user: User = Depends(require_role(Role.ADMINISTRATEUR)),
    db: Session = Depends(get_db),
) -> list[User]:
    return list(
        db.execute(
            select(User)
            .where(User.role == Role.ADMINISTRATEUR, User.is_active.is_(True))
            .order_by(User.full_name.asc(), User.username.asc())
        )
        .scalars()
        .all()
    )
