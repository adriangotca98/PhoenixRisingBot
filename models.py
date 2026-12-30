from dataclasses import dataclass
import logging
from typing import Any


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Crew:
    key: str
    name: str = ""
    member_role_id: int | None = None
    admin_role_id: int | None = None
    leader_role_id: int | None = None
    leaderboard_channel_id: int | None = None
    members_channel_id: int | None = None
    admin_channel_id: int | None = None
    category_id: int | None = None

    @classmethod
    def from_document(cls, document: dict[str, Any]) -> "Crew":
        if not isinstance(document.get("key"), str) or not document["key"]:
            logger.warning("Ignoring crew document without a valid key")
        return cls(
            key=str(document["key"]),
            name=str(document.get("name", "")),
            member_role_id=_optional_int(document.get("member")),
            admin_role_id=_optional_int(document.get("admin")),
            leader_role_id=_optional_int(document.get("leader")),
            leaderboard_channel_id=_optional_int(document.get("leaderboard_id")),
            members_channel_id=_optional_int(document.get("members_channel_id")),
            admin_channel_id=_optional_int(document.get("admin_channel_id")),
            category_id=_optional_int(document.get("category_id")),
        )


@dataclass(frozen=True)
class Move:
    player_id: int
    crew_from: str
    crew_to: str
    number_of_accounts: int
    season: int
    should_kick: bool = False

    @classmethod
    def from_document(cls, document: dict[str, Any]) -> "Move":
        try:
            player_id = int(document["player"])
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Invalid move player id: %r", document.get("player"))
            raise ValueError("Move document has an invalid player id.") from exc
        try:
            crew_from = str(document["crew_from"])
            crew_to = str(document["crew_to"])
            season = int(document["season"])
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning(
                "Move document is missing transfer details: player=%r crew_from=%r crew_to=%r season=%r",
                document.get("player"),
                document.get("crew_from"),
                document.get("crew_to"),
                document.get("season"),
            )
            raise ValueError("Move document is missing transfer details.") from exc
        try:
            number_of_accounts = int(document.get("number_of_accounts", 1))
        except (TypeError, ValueError) as exc:
            logger.warning(
                "Invalid number_of_accounts in move for player %s: %r; defaulting to 1",
                player_id,
                document.get("number_of_accounts"),
                exc_info=False,
            )
            number_of_accounts = 1
        if number_of_accounts < 1:
            number_of_accounts = 1
        return cls(
            player_id=player_id,
            crew_from=crew_from,
            crew_to=crew_to,
            number_of_accounts=number_of_accounts,
            season=season,
            should_kick=bool(document.get("should_kick", False)),
        )

    def to_document(self) -> dict[str, Any]:
        return {
            "player": self.player_id,
            "crew_from": self.crew_from,
            "crew_to": self.crew_to,
            "number_of_accounts": self.number_of_accounts,
            "season": self.season,
            "should_kick": self.should_kick,
        }


@dataclass(frozen=True)
class OperationResult:
    success: bool
    message: str


def _optional_int(value: Any) -> int | None:
    return value if isinstance(value, int) else None
