from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

TEST_DB_NAME = "ecosystem_test_db"


def get_test_database_url(database_url: str) -> URL:
    """Construye la URL aislada de pruebas normalizando localhost a 127.0.0.1."""
    url = make_url(database_url)
    if url.host == "localhost":
        url = url.set(host="127.0.0.1")

    test_url = url.set(database=TEST_DB_NAME)
    if test_url.database != TEST_DB_NAME:
        raise RuntimeError(f"Las pruebas deben utilizar {TEST_DB_NAME}")

    return test_url


def ensure_test_database(test_url: URL) -> None:
    """Crea la base de pruebas PostGIS si no existe en el servidor local."""
    if test_url.database != TEST_DB_NAME:
        raise RuntimeError(f"Las pruebas deben utilizar {TEST_DB_NAME}")

    admin_url = test_url.set(database="postgres")
    admin_engine = create_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :db_name"),
                {"db_name": TEST_DB_NAME},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    finally:
        admin_engine.dispose()
