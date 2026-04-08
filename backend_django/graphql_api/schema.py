import strawberry

from apps.auth_api.schema import AuthMutation, AuthQuery
from apps.wellness.schema import WellnessMutation, WellnessQuery


@strawberry.type
class Query(AuthQuery, WellnessQuery):
    pass


@strawberry.type
class Mutation(AuthMutation, WellnessMutation):
    pass


schema = strawberry.Schema(query=Query, mutation=Mutation)
