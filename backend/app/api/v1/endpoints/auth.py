import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import (
    get_auth_service,
    get_current_user,
    require_csrf,
    verify_request_origin,
)
from app.auth.errors import AuthenticationError, AuthenticationUnavailableError
from app.auth.service import AuthService
from app.core.database import get_db
from app.core.security import (
    ACCESS_TOKEN_COOKIE,
    TokenError,
    clear_auth_cookies,
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    set_auth_cookies,
)
from app.models.user import User
from app.schemas.auth import LoginRequest, LoginResponse, UserRead

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentification"])


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Authentifier un compte local ou Active Directory",
    responses={
        401: {"description": "Identifiants invalides"},
        403: {"description": "Origine refusée"},
        503: {"description": "Service d'authentification indisponible"},
    },
)
def login(
    payload: LoginRequest,
    response: Response,
    _origin: None = Depends(verify_request_origin),
    auth_service: AuthService = Depends(get_auth_service),
) -> LoginResponse:
    try:
        user = auth_service.authenticate(payload.username, payload.password)
    except AuthenticationUnavailableError:
        logger.warning("Authentication backend unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service d'authentification temporairement indisponible.",
        ) from None
    except AuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Identifiants invalides.",
        ) from None

    access_token, _expires_at = create_access_token(user)
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access_token, csrf_token)

    return LoginResponse(
        user=UserRead.model_validate(user),
        csrf_token=csrf_token,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Fermer la session et révoquer les jetons de l'utilisateur",
    dependencies=[Depends(verify_request_origin), Depends(require_csrf)],
)
def logout(
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if token:
        try:
            claims = decode_access_token(token)
        except TokenError:
            pass
        else:
            try:
                AuthService(db).revoke_user_sessions(claims.user_id)
            except SQLAlchemyError:
                db.rollback()
                logger.warning("Unable to revoke access tokens during logout")

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@router.get(
    "/me",
    response_model=UserRead,
    summary="Retourner le compte authentifié",
)
def me(current_user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)
