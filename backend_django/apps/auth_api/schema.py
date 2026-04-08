import strawberry
from strawberry.types import Info

from apps.auth_api.jwt_utils import create_token, decode_token
from apps.auth_api.services import (
    authenticate_user,
    create_user,
    get_user_by_id,
    link_mother_by_email,
    set_user_role,
)
from apps.auth_api.types import AuthPayload, UserType


def _user_from_info(info: Info) -> dict | None:
    auth_header = info.context["request"].headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None

    token = auth_header.replace("Bearer ", "", 1).strip()
    if not token:
        return None

    try:
        payload = decode_token(token)
        return get_user_by_id(payload["sub"])
    except Exception:
        return None


@strawberry.type
class AuthQuery:
    @strawberry.field
    def me(self, info: Info) -> UserType | None:
        user = _user_from_info(info)
        return UserType(**user) if user else None


@strawberry.type
class AuthMutation:
    @strawberry.mutation
    def signup(self, name: str, email: str, password: str, phone: str | None = None) -> AuthPayload:
        user = create_user(name=name, email=email, password=password, phone=phone)
        token = create_token(user_id=user["id"], email=user["email"])
        return AuthPayload(token=token, user=UserType(**user))

    @strawberry.mutation
    def login(self, email: str, password: str) -> AuthPayload:
        user = authenticate_user(email=email, password=password)
        token = create_token(user_id=user["id"], email=user["email"])
        return AuthPayload(token=token, user=UserType(**user))

    @strawberry.mutation
    def set_role(self, info: Info, role: str) -> UserType:
        current = _user_from_info(info)
        if not current:
            raise ValueError("Authentication required")
        user = set_user_role(current["id"], role)
        return UserType(**user)

    @strawberry.mutation
    def link_mother(self, info: Info, mother_email: str) -> UserType:
        current = _user_from_info(info)
        if not current:
            raise ValueError("Authentication required")
        user = link_mother_by_email(current["id"], mother_email)
        return UserType(**user)
