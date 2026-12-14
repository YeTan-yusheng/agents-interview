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
    # 单场最大总回答次数安全上限（0 表示关闭硬截断，完全由导演 Agent 按各轮题数推进）
    max_rounds: int = 24

    # 账号安全、配额与管理员白名单
    admin_usernames: str = ""
    max_interviews_per_user: int = 30
    require_email_verification: bool = False
    auth_rate_window_sec: int = 300
    auth_rate_max_attempts: int = 8
    email_code_ttl_minutes: int = 10
    email_code_resend_seconds: int = 60

    # SMTP 邮件配置（未配置 mail_host 时开发模式下直接返回 dev_code 便于测试）
    mail_host: str = ""
    mail_port: int = 465
    mail_username: str = ""
    mail_password: str = ""
    mail_from: str = ""
    mail_ssl_tls: bool = True

    # Checkpoint 生命周期清理策略（interval=0 表示关闭后台自动清理）
    checkpoint_keep_last: int = 20
    checkpoint_ttl_days: int = 14
    checkpoint_prune_interval_min: int = 60

    @property
    def admin_usernames_set(self) -> set[str]:
        return {item.strip().lower() for item in self.admin_usernames.split(",") if item.strip()}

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
