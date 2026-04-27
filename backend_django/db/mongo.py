from functools import lru_cache

from passlib.context import CryptContext
from django.conf import settings

try:
    from pymongo import ASCENDING, MongoClient
    HAS_PYMONGO = True
except ImportError:
    HAS_PYMONGO = False

try:
    import mongomock
    HAS_MONGOMOCK = True
except ImportError:
    HAS_MONGOMOCK = False


_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _mongo_client_kwargs() -> dict:
    return {
        "appname": getattr(settings, "MONGO_APP_NAME", "wellnest-backend"),
        "retryWrites": bool(getattr(settings, "MONGO_RETRY_WRITES", True)),
        "serverSelectionTimeoutMS": int(getattr(settings, "MONGO_SERVER_SELECTION_TIMEOUT_MS", 4000)),
        "connectTimeoutMS": int(getattr(settings, "MONGO_CONNECT_TIMEOUT_MS", 4000)),
        "socketTimeoutMS": int(getattr(settings, "MONGO_SOCKET_TIMEOUT_MS", 8000)),
        "maxPoolSize": int(getattr(settings, "MONGO_MAX_POOL_SIZE", 100)),
        "minPoolSize": int(getattr(settings, "MONGO_MIN_POOL_SIZE", 5)),
        "tlsAllowInvalidCertificates": bool(getattr(settings, "MONGO_TLS_ALLOW_INVALID_CERTS", False)),
    }


def _ensure_indexes(db):
    db["users"].create_index([("email", ASCENDING)], unique=True, name="uniq_users_email")
    db["mother_users"].create_index([("email", ASCENDING)], unique=True, name="uniq_mother_users_email")
    db["child_users"].create_index([("email", ASCENDING)], unique=True, name="uniq_child_users_email")
    db["family_links"].create_index([("family_user_id", ASCENDING)], unique=True, name="uniq_family_link_user")
    db["family_links"].create_index([("mother_user_id", ASCENDING)], name="idx_family_link_mother")

    db["checkins"].create_index([("user_id", ASCENDING), ("entryDate", ASCENDING)], unique=True, name="uniq_checkin_user_day")
    db["goals"].create_index([("assignedTo", ASCENDING), ("assignedAt", ASCENDING)], name="idx_goals_assigned_to_at")
    db["predictions"].create_index([("user_id", ASCENDING), ("createdAt", ASCENDING)], name="idx_predictions_user_created")
    db["ai_insights"].create_index([("user_id", ASCENDING), ("createdAt", ASCENDING)], name="idx_insights_user_created")
    db["gentle_goals"].create_index([("assignedTo", ASCENDING), ("assignedAt", ASCENDING)], name="idx_goals_assigned_to_at")
    db["nesti_messages"].create_index([("user_id", ASCENDING), ("timestamp", ASCENDING)], name="idx_nesti_user_ts")
    db["care_pulses"].create_index([("receiver_id", ASCENDING), ("sentAt", ASCENDING)], name="idx_pulse_receiver_ts")
    db["love_notes"].create_index([("receiver_id", ASCENDING), ("sentAt", ASCENDING)], name="idx_notes_receiver_ts")
    db["voice_hugs"].create_index([("receiver_id", ASCENDING), ("sentAt", ASCENDING)], name="idx_voice_receiver_ts")
    db["notifications"].create_index([("user_id", ASCENDING), ("createdAt", ASCENDING)], name="idx_notif_user_created")


def _seed_mock_data(db):
    users = db["users"]
    mother_users = db["mother_users"]
    child_users = db["child_users"]
    demo_users = [
        {
            "name": "Mom",
            "email": "mom@gmail.com",
            "password": "mom1234",
            "role": "MOTHER",
            "linked_mother_id": None,
        },
        {
            "name": "Family",
            "email": "family@gmail.com",
            "password": "family1234",
            "role": "FAMILY",
            "linked_mother_id": None,
        },
    ]

    for demo_user in demo_users:
        existing = users.find_one({"email": demo_user["email"]})
        payload = {
            "name": demo_user["name"],
            "email": demo_user["email"],
            "password_hash": _pwd_context.hash(demo_user["password"]),
            "phone": None,
            "role": demo_user["role"],
            "linked_mother_id": demo_user["linked_mother_id"],
        }

        if existing:
            users.update_one(
                {"_id": existing["_id"]},
                {
                    "$set": {
                        "name": payload["name"],
                        "email": payload["email"],
                        "phone": payload["phone"],
                        "role": payload["role"],
                        "linked_mother_id": payload["linked_mother_id"],
                        "password_hash": payload["password_hash"],
                    }
                },
            )
            current_doc = users.find_one({"_id": existing["_id"]})
        else:
            inserted = users.insert_one(payload)
            current_doc = users.find_one({"_id": inserted.inserted_id})

        if not current_doc:
            continue

        if current_doc.get("role") == "MOTHER":
            mother_users.update_one({"_id": current_doc["_id"]}, {"$set": current_doc}, upsert=True)
            child_users.delete_one({"_id": current_doc["_id"]})
        elif current_doc.get("role") == "FAMILY":
            child_users.update_one({"_id": current_doc["_id"]}, {"$set": current_doc}, upsert=True)
            mother_users.delete_one({"_id": current_doc["_id"]})


@lru_cache(maxsize=1)
def mongo_client():
    """Returns MongoDB client, optionally falling back to mongomock in development."""
    strict = bool(getattr(settings, "MONGO_STRICT", False))
    allow_fallback = bool(getattr(settings, "MONGO_ALLOW_MOCK_FALLBACK", True))

    if HAS_PYMONGO:
        try:
            client = MongoClient(settings.MONGO_URI, **_mongo_client_kwargs())
            client.admin.command("ping")
            print("Connected to MongoDB")
            return client
        except Exception as e:
            print(f"MongoDB connection failed: {e}")
            if strict:
                raise RuntimeError("MongoDB strict mode is enabled and real MongoDB connection failed.") from e
            if allow_fallback and HAS_MONGOMOCK:
                print("Using mongomock fallback (in-memory)")
                mock_client = mongomock.MongoClient()
                _seed_mock_data(mock_client[settings.MONGO_DB_NAME])
                return mock_client
            raise
    elif allow_fallback and HAS_MONGOMOCK:
        if strict:
            raise RuntimeError("MongoDB strict mode is enabled but PyMongo is unavailable.")
        print("Using mongomock (PyMongo unavailable)")
        mock_client = mongomock.MongoClient()
        _seed_mock_data(mock_client[settings.MONGO_DB_NAME])
        return mock_client
    else:
        raise RuntimeError("No MongoDB client available. Install PyMongo or enable mongomock fallback.")


@lru_cache(maxsize=1)
def mongo_db():
    db = mongo_client()[settings.MONGO_DB_NAME]
    if HAS_PYMONGO:
        _ensure_indexes(db)
    return db
