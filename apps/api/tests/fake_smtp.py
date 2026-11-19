"""Servidor SMTP falso para los tests: ningún test abre una conexión real (fixture autouse `smtp` en conftest).

`outbox.messages` guarda los EmailMessage enviados; `outbox.fail_next(exc, ...)` hace fallar los próximos envíos en
orden; `outbox.login_error` hace fallar el login.
"""

from dataclasses import dataclass, field
from email.message import EmailMessage


@dataclass
class Outbox:
    messages: list[EmailMessage] = field(default_factory=list)
    connections: list[dict] = field(default_factory=list)
    failures: list[BaseException] = field(default_factory=list)
    login_error: BaseException | None = None

    def fail_next(self, *excs: BaseException) -> None:
        self.failures.extend(excs)

    def to(self) -> list[str]:
        return [m["To"] for m in self.messages]


def make_fake(outbox: Outbox, *, ssl: bool):
    class FakeSMTP:
        def __init__(self, host, port, timeout=None, context=None):
            self.info = {"host": host, "port": port, "ssl": ssl, "starttls": False, "login": None}
            outbox.connections.append(self.info)

        def starttls(self, context=None):
            self.info["starttls"] = True

        def login(self, user, password):
            if outbox.login_error is not None:
                raise outbox.login_error
            self.info["login"] = (user, password)

        def send_message(self, msg):
            if outbox.failures:
                raise outbox.failures.pop(0)
            outbox.messages.append(msg)

        def quit(self):
            pass

        def close(self):
            pass

    return FakeSMTP
