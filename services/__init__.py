__all__ = [
    "get_storage_db",
]

# import modules
from strelka.databases import get_db_conn
from strelka.exceptions import ServiceUnavailableError


def get_storage_db():
    storage_db = get_db_conn(alias="storage")
    if storage_db is None:
        raise ServiceUnavailableError(
            "Database connection 'storage' is not configured.",
            code="DATABASE_NOT_CONFIGURED",
        )
    return storage_db
