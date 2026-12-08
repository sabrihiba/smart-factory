from shared.config import settings


def main():
    print("=" * 50)
    print(settings.APP_NAME)
    print("=" * 50)

    print(f"Environment: {settings.APP_ENV}")
    print(f"Log level: {settings.LOG_LEVEL}")

    print("\nProject initialized successfully.")


if __name__ == "__main__":
    main()
