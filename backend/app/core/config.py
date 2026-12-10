from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    # 应用配置
    app_name: str = "agents-interview"
    debug: bool = False
    # 数据库配置：优先使用 database_url；未提供时按 mysql_* 字段通过 URL.create 安全构造（自动转义特殊字符密码）
    database_url: str = ""
    mysql_host: str = ""
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_db: str = "agents_interview"
    # 日志配置
    log_level: str = "INFO"
    # JWT配置
    jwt_secret: str  # 必填。缺失启动报错
    # 令牌过期时间（分钟）配置
    token_expire_minutes: int = 120
    # 测试数据库配置
    test_database_url: str = ""
    # LLM配置
    llm_api_key: str  # 必填。缺失启动报错
    llm_base_url: str  # 必填。缺失启动报错
    llm_model: str = "deepseek-r1"
    llm_fast_model: str = ""
    llm_vision_model: str = ""
    llm_timeout: int = 120
    llm_max_retries: int = 2
    # 搜索与上传配置
    search_provider: str = "bing"  # bing | tavily | searxng
    bing_api_key: str = ""
    tavily_api_key: str = ""
    max_request_bytes: int = 12 * 1024 * 1024
    # 语音配置（未填 speech_api_key 时自动降级为纯文字模式）
    speech_api_key: str = ""
    speech_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    asr_model: str = "qwen3-omni-flash"
    tts_model: str = "qwen3-tts-flash"
    # 最大轮数
    max_rounds: int = 3

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @model_validator(mode="after")
    def _assemble_database_url(self) -> "Settings":
        if not self.database_url:
            if not self.mysql_host:
                raise ValueError("必须配置 DATABASE_URL 或 MYSQL_HOST")
            self.database_url = URL.create(
                "mysql+asyncmy",
                username=self.mysql_user,
                password=self.mysql_password,
                host=self.mysql_host,
                port=self.mysql_port,
                database=self.mysql_db,
            ).render_as_string(hide_password=False)
        return self


settings = Settings()
