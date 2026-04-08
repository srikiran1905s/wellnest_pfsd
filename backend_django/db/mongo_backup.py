from functools import lru_cache
from pymongo import MongoClient
from django.conf import settings


@lru_cache(maxsize=1)
def mongo_client() -> MongoClient:
    return MongoClient(settings.MONGO_URI)


@lru_cache(maxsize=1)
def mongo_db():
    return mongo_client()[settings.MONGO_DB_NAME]
