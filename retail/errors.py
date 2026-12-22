"""Public errors are fixed text. Never include a request or a provider exception."""


class Problem(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.status = status

    def body(self):
        return {"code": self.code, "error": str(self)}
