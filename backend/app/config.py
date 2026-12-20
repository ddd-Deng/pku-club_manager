from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = ""
    token_secret: str = ""
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    finish_interval_seconds: int = Field(default=60, ge=1)
    # 模型服务（OpenAI 兼容）；平台地址与模型名只来自配置。密钥留空即不启用 AI 问答。
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_reasoning_effort: str = ""
    llm_max_tokens: int = Field(default=2048, ge=1)
    llm_timeout_seconds: float = Field(default=60, gt=0)
    # 流式问答从发出请求到结束的总时长上限（秒）；单次读取超时仍用 llm_timeout_seconds
    llm_stream_max_seconds: float = Field(default=120, gt=0)
    llm_user_daily_limit: int = Field(default=20, ge=1)
    # 全文检索相关度须大于该值
    kb_min_score: float = Field(default=0, ge=0)
    # 问答时送入提示词的片段数
    kb_top_k: int = Field(default=3, ge=1, le=20)
    # 追问拼接：当前问题不超过该字数时，检索词前面拼上上一轮的用户问题；0 表示不拼接
    kb_followup_max_chars: int = Field(default=15, ge=0, le=100)
    # pdf 页数上限：解析后文字上限为 100 万字符，按每页约 2000 字即约 500 页
    kb_pdf_max_pages: int = Field(default=500, ge=1)
    # pdf 解析时间上限：须明显短于前端上传超时（60 秒），为传输和入库留出余量
    kb_pdf_timeout_seconds: float = Field(default=30, gt=0)
    # 图片上传（社团头像 / 背景图）存储目录；留空用 backend/uploads，服务器上指向持久目录
    upload_dir: str = ""

    @field_validator("database_url")
    @classmethod
    def mysql_only(cls, value: str) -> str:
        if value and make_url(value).drivername != "mysql+pymysql":
            raise ValueError("DATABASE_URL 必须使用 mysql+pymysql")
        return value

    def require_database(self) -> None:
        if not self.database_url:
            raise RuntimeError("请在 backend/.env 中配置 DATABASE_URL")

    def require_secret(self) -> None:
        if len(self.token_secret) < 32 or self.token_secret.startswith("CHANGE_ME"):
            raise RuntimeError("TOKEN_SECRET 必须是至少 32 字符的随机密钥")

    def resolved_upload_dir(self) -> Path:
        return Path(self.upload_dir) if self.upload_dir else BACKEND_DIR / "uploads"
