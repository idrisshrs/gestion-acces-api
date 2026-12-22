from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Publique et sans valeur : elle ne protège que des comptes d'exemple dont le mot de passe est affiché.
# Fixe, pour qu'un jeton reste valable si l'hébergeur répartit les visiteurs sur plusieurs instances.
DEMO_KEY = "demonstration-publique-aucune-donnee-reelle"


class Settings(BaseSettings):
    """Sans DATABASE_URL, l'application tourne en démonstration, avec des données d'exemple (app/demo.py)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str | None = None
    secret_key: str | None = Field(default=None, min_length=32)
    token_minutes: int = Field(default=30, ge=1, le=1440)

    @property
    def demo(self) -> bool:
        return self.database_url is None

    @model_validator(mode="after")
    def check(self):
        if self.demo:
            self.secret_key = DEMO_KEY
        elif self.secret_key is None or self.secret_key == DEMO_KEY:
            raise ValueError("SECRET_KEY est obligatoire dès qu'une base est configurée (32 caractères minimum)")
        else:
            # Les hébergeurs fournissent souvent postgres:// ou postgresql:// ; le pilote installé est psycopg 3.
            for prefix in ("postgres://", "postgresql://"):
                if self.database_url.startswith(prefix):
                    self.database_url = "postgresql+psycopg://" + self.database_url.removeprefix(prefix)
        return self
