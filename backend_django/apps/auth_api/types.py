import strawberry


@strawberry.type
class UserType:
    id: str
    name: str
    email: str
    phone: str | None
    role: str
    linked_mother_id: str | None


@strawberry.type
class AuthPayload:
    token: str
    user: UserType
