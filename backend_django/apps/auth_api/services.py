from bson import ObjectId
from passlib.context import CryptContext

from db.collections import family_links_col
from db.mongo import mongo_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _users_col():
    return mongo_db()["users"]


def _mother_col():
    return mongo_db()["mother_users"]


def _child_col():
    return mongo_db()["child_users"]


def _cluster_for_role(role: str):
    if role == "MOTHER":
        return _mother_col()
    if role == "FAMILY":
        return _child_col()
    return None


def _sync_role_clusters(doc: dict):
    role = doc.get("role", "GUEST")
    mother = _mother_col()
    child = _child_col()

    # Keep role-cluster collections mutually exclusive.
    if role == "MOTHER":
        mother.update_one({"_id": doc["_id"]}, {"$set": doc}, upsert=True)
        child.delete_one({"_id": doc["_id"]})
    elif role == "FAMILY":
        child.update_one({"_id": doc["_id"]}, {"$set": doc}, upsert=True)
        mother.delete_one({"_id": doc["_id"]})
    else:
        mother.delete_one({"_id": doc["_id"]})
        child.delete_one({"_id": doc["_id"]})


def _find_by_id(user_id: str) -> dict | None:
    oid = ObjectId(user_id)
    return _users_col().find_one({"_id": oid})


def _find_by_email(email: str) -> dict | None:
    normalized = email.lower()
    # Prefer role clusters first, then canonical users fallback.
    return (
        _mother_col().find_one({"email": normalized})
        or _child_col().find_one({"email": normalized})
        or _users_col().find_one({"email": normalized})
    )


def _serialize_user(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "name": doc.get("name", ""),
        "email": doc.get("email", ""),
        "phone": doc.get("phone"),
        "role": doc.get("role", "GUEST"),
        "linked_mother_id": str(doc["linked_mother_id"]) if doc.get("linked_mother_id") else None,
    }


def create_user(name: str, email: str, password: str, phone: str | None = None) -> dict:
    users = _users_col()
    existing = _find_by_email(email)
    if existing:
        raise ValueError("Email already registered")

    doc = {
        "name": name,
        "email": email.lower(),
        "password_hash": pwd_context.hash(password),
        "phone": phone,
        "role": "GUEST",
        "linked_mother_id": None,
    }
    result = users.insert_one(doc)
    doc["_id"] = result.inserted_id
    _sync_role_clusters(doc)
    return _serialize_user(doc)


def authenticate_user(email: str, password: str) -> dict:
    doc = _find_by_email(email)
    if not doc or not pwd_context.verify(password, doc.get("password_hash", "")):
        raise ValueError("Invalid credentials")
    _sync_role_clusters(doc)
    return _serialize_user(doc)


def get_user_by_id(user_id: str) -> dict | None:
    try:
        doc = _find_by_id(user_id)
    except Exception:
        return None
    return _serialize_user(doc) if doc else None


def set_user_role(user_id: str, role: str) -> dict:
    if role not in {"MOTHER", "FAMILY"}:
        raise ValueError("Role must be MOTHER or FAMILY")

    users = _users_col()
    users.update_one({"_id": ObjectId(user_id)}, {"$set": {"role": role}})
    doc = users.find_one({"_id": ObjectId(user_id)})
    if not doc:
        raise ValueError("User not found")
    _sync_role_clusters(doc)
    return _serialize_user(doc)


def link_mother_by_email(family_user_id: str, mother_email: str) -> dict:
    users = _users_col()
    family_doc = _child_col().find_one({"_id": ObjectId(family_user_id)}) or users.find_one({"_id": ObjectId(family_user_id)})
    if not family_doc:
        raise ValueError("User not found")
    if family_doc.get("role") != "FAMILY":
        raise ValueError("Only family accounts can link to a mother")

    mother_doc = _mother_col().find_one({"email": mother_email.lower()}) or users.find_one({"email": mother_email.lower()})
    if not mother_doc:
        raise ValueError("Mother account not found")

    if mother_doc.get("role") != "MOTHER":
        users.update_one({"_id": mother_doc["_id"]}, {"$set": {"role": "MOTHER"}})
        mother_doc = users.find_one({"_id": mother_doc["_id"]})
        _sync_role_clusters(mother_doc)

    users.update_one(
        {"_id": ObjectId(family_user_id)},
        {"$set": {"linked_mother_id": mother_doc["_id"]}},
    )

    _child_col().update_one(
        {"_id": ObjectId(family_user_id)},
        {"$set": {"linked_mother_id": mother_doc["_id"]}},
        upsert=True,
    )

    family_links_col().update_one(
        {"family_user_id": family_user_id},
        {
            "$set": {
                "family_user_id": family_user_id,
                "mother_user_id": str(mother_doc["_id"]),
                "status": "ACTIVE",
            }
        },
        upsert=True,
    )

    updated = users.find_one({"_id": ObjectId(family_user_id)})
    if not updated:
        raise ValueError("User not found")
    _sync_role_clusters(updated)
    return _serialize_user(updated)
