class DuplicateUsernameError(Exception):
    def __init__(self, username: str):
        self.username = username
        super().__init__(f"用户名{username}已存在")


class InvalidCredentialsError(Exception):
    def __init__(self) -> None:
        super().__init__("用户名或密码错误")


class llmError(Exception):
    def __init__(self) -> None:
        super().__init__("AI 服务暂不可用，请稍后再试")


class InterviewNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__("面试不存在")

class InterviewCloseError(Exception):
    def __init__(self) -> None:
        super().__init__("这场面试已经结束了")


class InterviewBusyError(Exception):
    def __init__(self, message: str = "上一条回答还在处理中，请稍候") -> None:
        super().__init__(message)


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        self.status_code = status_code
        super().__init__(message)


class EmailUnverifiedError(Exception):
    def __init__(self, message: str = "邮箱尚未验证，请先完成邮箱验证") -> None:
        super().__init__(message)


class QuotaExceededError(Exception):
    def __init__(self, message: str = "已达到当前账号的面试创建上限") -> None:
        super().__init__(message)


