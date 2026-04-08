import strawberry
from strawberry.types import Info

from ai.pipeline import TextInsightEngine
from apps.auth_api.schema import _user_from_info
from db.mongo import mongo_db
from db.surreal import create_relationship


@strawberry.type
class WellnessInsight:
    mood: str
    polarity: float
    subjectivity: float
    keywords: list[str]
    recommendation: str


@strawberry.type
class WellnessQuery:
    @strawberry.field
    def ping_ai(self) -> str:
        return "AI/NLP service ready"


@strawberry.type
class WellnessMutation:
    @strawberry.mutation
    def analyze_entry(self, info: Info, text: str) -> WellnessInsight:
        user = _user_from_info(info)
        if not user:
            raise ValueError("Authentication required")

        engine = TextInsightEngine()
        result = engine.analyze(text)

        mongo_db()["journal_entries"].insert_one(
            {
                "user_id": user["id"],
                "text": text,
                "analysis": result,
            }
        )

        create_relationship(
            source=f"user:{user['id']}",
            relation="wrote",
            target="entry:last",
            metadata={"mood": result["mood"]},
        )

        return WellnessInsight(**result)
