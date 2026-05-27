from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Paths
    base_dir: Path = Path(__file__).parent.parent
    data_dir: Path = base_dir / "data"
    pdf_dir: Path = data_dir / "pdfs"
    parsed_dir: Path = data_dir / "parsed"
    structured_dir: Path = data_dir / "structured"
    db_dir: Path = data_dir / "db"
    prompts_dir: Path = base_dir / "prompts"

    # PDF filenames
    uncac_pdf: str = "uncac.pdf"
    bribery_act_pdf: str = "uk_bribery_act.pdf"

    # API Keys (für spätere Schritte)
    anthropic_api_key: str = ""
    openai_api_key: str = ""

    model_config = {"env_file": ["../.env", ".env"], "env_file_encoding": "utf-8"}

    def ensure_dirs(self):
        """Create all data directories if they don't exist."""
        for d in [self.pdf_dir, self.parsed_dir, self.structured_dir, self.db_dir]:
            d.mkdir(parents=True, exist_ok=True)


settings = Settings()