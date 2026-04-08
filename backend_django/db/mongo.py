from functools import lru_cache

from passlib.context import CryptContext
from django.conf import settings

try:
    from pymongo import MongoClient
    HAS_PYMONGO = True
except ImportError:
    HAS_PYMONGO = False

try:
    import mongomock
    HAS_MONGOMOCK = True
except ImportError:
    HAS_MONGOMOCK = False


_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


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
    """Returns MongoDB client, falling back to mongomock if real MongoDB unavailable."""
    if HAS_PYMONGO:
        try:
            client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=2000)
            # Test connection
            client.admin.command('ping')
            print("✅ Connected to MongoDB!")
            return client
        except Exception as e:
            print(f"❌ MongoDB connection failed: {e}")
            if HAS_MONGOMOCK:
                print("📦 Falling back to mongomock (in-memory database)")
                client = mongomock.MongoClient()
                _seed_mock_data(client[settings.MONGO_DB_NAME])
                return client
            raise
    elif HAS_MONGOMOCK:
        print("📦 Using mongomock (MongoDB not installed)")
        client = mongomock.MongoClient()
        _seed_mock_data(client[settings.MONGO_DB_NAME])
        return client
    else:
        raise RuntimeError("Neither PyMongo nor mongomock available")


@lru_cache(maxsize=1)
def mongo_db():
    return mongo_client()[settings.MONGO_DB_NAME]
