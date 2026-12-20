import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    mongo_uri: str | None
    mongo_username: str | None
    mongo_password: str | None
    discord_bot_token: str | None

    @classmethod
    def from_environment(cls) -> "Settings":
        return cls(
            mongo_uri=os.getenv("MONGO_URI"),
            mongo_username=os.getenv("MONGO_USERNAME"),
            mongo_password=os.getenv("MONGO_PASSWORD"),
            discord_bot_token=os.getenv("DISCORD_BOT_TOKEN"),
        )

    def mongo_connection_uri(self) -> str:
        if self.mongo_uri:
            return self.mongo_uri
        if self.mongo_username and self.mongo_password:
            return (
                f"mongodb+srv://{self.mongo_username}:{self.mongo_password}"
                "@phoenixrisingcluster.p2zno6x.mongodb.net/"
                "?retryWrites=true&w=majority"
            )
        raise RuntimeError(
            "MongoDB configuration missing. Set MONGO_URI or "
            "MONGO_USERNAME/MONGO_PASSWORD."
        )
