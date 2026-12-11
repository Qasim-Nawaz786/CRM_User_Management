class AppError(Exception):
    def __init__(self, status: int, message: str, fields: dict | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = fields or {}
        self.extra = extra or {}

    def body(self) -> dict:
        payload = {"message": self.message}
        if self.fields:
            payload["fields"] = self.fields
        payload.update(self.extra)
        return payload
