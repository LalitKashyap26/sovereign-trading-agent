from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    MONGODB_URL: str = ""
    DB_NAME: str = "sovereign_trading_agent"
    MODEL_DIR: str = "saved_models"

    class Config:
        env_file = ".env"


settings = Settings()