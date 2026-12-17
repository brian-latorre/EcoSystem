from functools import lru_cache
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "EcoSystem API"
    API_V1_STR: str = "/api/v1"
    DATABASE_URL: str = "postgresql+psycopg2://ecosystem_user:ecosystem_pass_2026@127.0.0.1:5432/ecosystem_rimac_db"
    DEFAULT_CONTAINER_REPORT_THRESHOLD: int = 3
    MUNICIPAL_DEPOT_LAT: float = -12.0298
    MUNICIPAL_DEPOT_LON: float = -77.0285
    OPENROUTESERVICE_API_KEY: str = "demo_key_protected_by_adapter"
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    ROUTING_HTTP_TIMEOUT_SECONDS: float = 6.0
    JWT_SECRET_KEY: str = "ecosystem_rimac_jwt_secret_2026"
    JWT_EXPIRE_MINUTES: int = 480
    ENABLE_DEMO_SEED: bool = True
    CORS_ORIGINS: str = "*"
    MEDIA_UPLOAD_DIR: str = "storage/uploads"

    class Config:
        env_file = ".env"

@lru_cache()
def get_settings() -> Settings:
    return Settings()