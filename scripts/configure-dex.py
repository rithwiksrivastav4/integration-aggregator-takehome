import json
import os
import secrets
from pathlib import Path

import bcrypt

os.umask(0o077)

local = Path(".local")
local.mkdir(mode=0o700, exist_ok=True)


def get_or_create(name):
    path = local / name

    if not path.exists():
        path.write_text(secrets.token_hex(24))

    return path.read_text().strip()


client_secret = get_or_create("dex-client-secret")
password = get_or_create("dex-password")

config = {
    "issuer": "http://dex.integration.svc.cluster.local:5556/dex",
    "storage": {
        "type": "memory"
    },
    "web": {
        "http": "0.0.0.0:5556"
    },
    "oauth2": {
        "skipApprovalScreen": True
    },
    "enablePasswordDB": True,
    "staticClients": [
        {
            "id": "integration-aggregator",
            "name": "Integration Aggregator",
            "secret": client_secret,
            "redirectURIs": [
                "http://localhost:8000/callback"
            ]
        }
    ],
    "staticPasswords": [
        {
            "email": "test@example.com",
            "username": "testuser",
            "userID": "integration-test-user",
            "hash": bcrypt.hashpw(
                password.encode(),
                bcrypt.gensalt()
            ).decode()
        }
    ]
}

(local / "dex-config.json").write_text(
    json.dumps(config, indent=2)
)

print("Dex configuration generated successfully")
