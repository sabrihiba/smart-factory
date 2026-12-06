from shared.config import BASE_DIR, settings


def test_application_name():
    assert settings.APP_NAME == "Z2H SmartFactory AI"


def test_environment():
    assert settings.APP_ENV in [
        "development",
        "testing",
        "production"
    ]


def test_project_root():
    assert (BASE_DIR / "pyproject.toml").is_file()