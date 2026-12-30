import logging
from typing import Any, Iterable

from models import Crew, Move


logger = logging.getLogger(__name__)


class ConfigRepository:
    def __init__(self, collection: Any):
        self.collection = collection

    def get_field(self, key: str, subkey: str) -> Any:
        entry = self.collection.find_one({"key": key}, {"_id": 0, subkey: 1})
        if not isinstance(entry, dict):
            return None
        return entry.get(subkey)

    def crew_names(self) -> list[str]:
        value = self.get_field("crews", "value")
        if not isinstance(value, list):
            return []
        return sorted(name for name in value if isinstance(name, str))

    def crew_regions(self) -> dict[str, list[str]]:
        value = self.get_field("crew_region", "value")
        if not isinstance(value, dict):
            return {}
        return {
            str(region): names
            for region, names in value.items()
            if isinstance(names, list)
        }

    def season_start_timestamp(self) -> int:
        value = self.get_field("time", "value")
        return value if isinstance(value, int) else 0


class CrewRepository:
    def __init__(self, collection: Any):
        self.collection = collection

    def find_by_key(self, key: str) -> Crew | None:
        document = self.collection.find_one({"key": key})
        return Crew.from_document(document) if isinstance(document, dict) else None

    def find_document_by_key(self, key: str) -> dict[str, Any] | None:
        document = self.collection.find_one({"key": key})
        return document if isinstance(document, dict) else None

    def exists(self, key: str) -> bool:
        return self.collection.find_one({"key": key}, {"_id": 1}) is not None


class MoveRepository:
    def __init__(self, collection: Any):
        self.collection = collection

    def history_before(self, player_id: int, season: int) -> list[Move]:
        documents = self.collection.find(
            {"player": player_id, "season": {"$lt": season}}
        )
        return self._parse_moves(documents)

    def find_for_player_from_crew(
        self, player_id: int, crew_name: str, season: int
    ) -> list[Move]:
        documents = self.collection.find(
            {
                "player": player_id,
                "crew_from": crew_name,
                "season": {"$gte": season},
            }
        )
        return self._parse_moves(documents)

    def find_one(
        self, player_id: int, crew_from: str, crew_to: str
    ) -> Move | None:
        document = self.collection.find_one(
            {"player": player_id, "crew_from": crew_from, "crew_to": crew_to}
        )
        return Move.from_document(document) if isinstance(document, dict) else None

    def replace(self, move: Move) -> None:
        self.collection.delete_many(
            {
                "player": move.player_id,
                "crew_from": move.crew_from,
                "crew_to": move.crew_to,
            }
        )
        self.collection.insert_one(move.to_document())

    def delete(self, move: Move) -> None:
        self.collection.delete_one(move.to_document())

    def _parse_moves(self, documents: Iterable[dict[str, Any]]) -> list[Move]:
        moves: list[Move] = []
        for document in documents:
            try:
                moves.append(Move.from_document(document))
            except ValueError as exc:
                logger.warning(
                    "Skipping invalid move document for player %r: %s",
                    document.get("player") if isinstance(document, dict) else None,
                    exc,
                )
                continue
        moves.sort(key=lambda move: move.season)
        return moves


class MultipleAccountsRepository:
    def __init__(self, collection: Any):
        self.collection = collection

    def get_count(self, crew_name: str, player_id: int) -> int:
        document = self.collection.find_one(
            {"key": crew_name}, {"_id": 0, str(player_id): 1}
        )
        if not isinstance(document, dict):
            return 1
        value = document.get(str(player_id), 1)
        return value if isinstance(value, int) and value >= 1 else 1

    def set_count(self, crew_name: str, player_id: int, count: int) -> None:
        if count <= 1:
            self.collection.update_one(
                {"key": crew_name}, {"$unset": {str(player_id): ""}}
            )
            return
        self.collection.update_one(
            {"key": crew_name},
            {"$set": {str(player_id): count}},
            upsert=True,
        )
