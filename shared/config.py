import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


class Settings:
    APP_NAME = os.getenv(
        "APP_NAME",
        " Smart-Factory"
    )

    APP_ENV = os.getenv(
        "APP_ENV",
        "development"
    )

    LOG_LEVEL = os.getenv(
        "LOG_LEVEL",
        "INFO"
    )

    LLM_PROVIDER = os.getenv("LLM_PROVIDER", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")

    ML_SERVICE_URL = os.getenv(
        "ML_SERVICE_URL",
        "http://localhost:8001"
    )

    MLFLOW_TRACKING_URI = os.getenv(
        "MLFLOW_TRACKING_URI",
        "http://localhost:5000"
    )

    DATABASE_URL = os.getenv("DATABASE_URL", "")


settings = Settings()