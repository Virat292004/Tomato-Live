import secrets
from pathlib import Path

with open(".env", "x") as out:
    for line in Path(".env.example").read_text().splitlines():
        if line.split("=")[0] in (
            "POSTGRES_PASSWORD",
            "RABBITMQ_DEFAULT_PASS",
            "JWT_SECRET",
            "PAYMENT_WEBHOOK_SECRET",
        ):
            line += secrets.token_hex(32)
        print(line, file=out)
