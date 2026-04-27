from db.mongo import mongo_db


def _db():
    return mongo_db()


def users_col():
    return _db()["users"]


def checkins_col():
    return _db()["checkins"]


def goals_col():
    return _db()["goals"]


def care_pulses_col():
    return _db()["care_pulses"]


def ai_insights_col():
    return _db()["ai_insights"]


def predictions_col():
    return _db()["predictions"]


def family_links_col():
    return _db()["family_links"]
