from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .db import get_db
from .models import Project, User
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    unauthorized = HTTPException(
        status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    if creds is None:
        raise unauthorized
    user_id = decode_access_token(creds.credentials)
    user = db.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise unauthorized
    return user


def get_owned_project(project_id: str, user: User, db: Session) -> Project:
    """Authorization is enforced here, server-side. Foreign projects look like 404."""
    cond = Project.owner_id == user.id
    if user.organization_id:
        cond = or_(cond, Project.organization_id == user.organization_id)
    project = db.scalar(select(Project).where(Project.id == project_id, cond))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project
