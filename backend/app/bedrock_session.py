"""Install only a temporary, scoped session in the local API container's private tmpfs."""

import json
import os
import sys
from datetime import UTC, datetime, timedelta


def credentials(data):
    names = ("AccessKeyId", "SecretAccessKey", "SessionToken")
    values = [data.get(name) for name in names]
    if not all(isinstance(v, str) and v and not any(c.isspace() for c in v) for v in values):
        raise ValueError
    expiry = datetime.fromisoformat(data["Expiration"].replace("Z", "+00:00"))
    if expiry < datetime.now(UTC) + timedelta(minutes=5):
        raise ValueError
    return (
        "[default]\n"
        f"aws_access_key_id = {values[0]}\n"
        f"aws_secret_access_key = {values[1]}\n"
        f"aws_session_token = {values[2]}\n"
    )


if __name__ == "__main__":
    try:
        session = credentials(json.load(sys.stdin))
        path = os.environ["AWS_SHARED_CREDENTIALS_FILE"]
        if path != "/dev/shm/fog-bedrock-session":
            raise ValueError
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(session)
    except (ValueError, TypeError, AttributeError, KeyError, OSError):
        sys.exit("Use a temporary AWS session with at least five minutes remaining.")
