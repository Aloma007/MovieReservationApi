from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    TMDB_READ_ACCESS_TOKEN: str = ""

    seed_admin_name: str = "Salami Idris"
    seed_admin_email: str = "admin@cinema.com"
    seed_admin_password: str = "ChangeMe123!"


settings = Settings()  # type: ignore[call-arg]