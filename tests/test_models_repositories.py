import unittest

from models import Crew, Move
from repositories import (
    ConfigRepository,
    CrewRepository,
    MoveRepository,
    MultipleAccountsRepository,
)


class CollectionStub:
    def __init__(self, find_one_value=None, find_values=None):
        self.find_one_value = find_one_value
        self.find_values = find_values or []
        self.calls = []

    def find_one(self, *args, **kwargs):
        self.calls.append(("find_one", args, kwargs))
        return self.find_one_value

    def find(self, *args, **kwargs):
        self.calls.append(("find", args, kwargs))
        return list(self.find_values)

    def insert_one(self, *args, **kwargs):
        self.calls.append(("insert_one", args, kwargs))

    def delete_one(self, *args, **kwargs):
        self.calls.append(("delete_one", args, kwargs))

    def delete_many(self, *args, **kwargs):
        self.calls.append(("delete_many", args, kwargs))

    def update_one(self, *args, **kwargs):
        self.calls.append(("update_one", args, kwargs))


class ModelTests(unittest.TestCase):
    def test_crew_from_document_maps_role_ids(self):
        crew = Crew.from_document(
            {
                "key": "ice",
                "name": "Ice Crew",
                "member": 10,
                "admin": 11,
                "leaderboard_id": 12,
                "unexpected": "ignored",
            }
        )
        self.assertEqual("ice", crew.key)
        self.assertEqual("Ice Crew", crew.name)
        self.assertEqual(10, crew.member_role_id)
        self.assertEqual(11, crew.admin_role_id)
        self.assertEqual(12, crew.leaderboard_channel_id)

    def test_move_from_document_normalizes_defaults(self):
        move = Move.from_document(
            {"player": "123", "crew_from": "New to family", "crew_to": "ice",
             "season": "170", "number_of_accounts": 0}
        )
        self.assertEqual(123, move.player_id)
        self.assertEqual(1, move.number_of_accounts)
        self.assertFalse(move.should_kick)
        self.assertEqual(123, move.to_document()["player"])

    def test_move_rejects_missing_and_invalid_player(self):
        with self.assertRaises(ValueError):
            Move.from_document({"crew_from": "ice", "crew_to": "fire",
                                "season": 170})
        with self.assertRaises(ValueError):
            Move.from_document({"player": "bad", "crew_from": "ice",
                                "crew_to": "fire", "season": 170})

    def test_move_rejects_missing_transfer_details(self):
        with self.assertRaises(ValueError):
            Move.from_document({"player": 123, "crew_from": "ice"})


class RepositoryTests(unittest.TestCase):
    def test_config_repository_filters_and_sorts_crew_names(self):
        collection = CollectionStub({"key": "crews", "value": ["fire", 42, "ice"]})
        repo = ConfigRepository(collection)
        self.assertEqual(["fire", "ice"], repo.crew_names())

    def test_config_repository_handles_invalid_region_and_timestamp(self):
        collection = CollectionStub()
        repo = ConfigRepository(collection)
        self.assertEqual({}, repo.crew_regions())
        self.assertEqual(0, repo.season_start_timestamp())

    def test_config_repository_filters_invalid_values(self):
        collection = CollectionStub({"value": ["ice", 42, "fire"]})
        repo = ConfigRepository(collection)
        self.assertEqual(["fire", "ice"], repo.crew_names())
        collection.find_one_value = {"value": {"EU": ["ice"], "invalid": "not-list"}}
        self.assertEqual({"EU": ["ice"]}, repo.crew_regions())
        collection.find_one_value = {"value": "invalid"}
        self.assertEqual([], repo.crew_names())
        self.assertEqual({}, repo.crew_regions())
        self.assertEqual(0, repo.season_start_timestamp())

    def test_crew_repository_find_and_exists(self):
        collection = CollectionStub({"key": "ice", "member": 10})
        repo = CrewRepository(collection)
        crew = repo.find_by_key("ice")
        self.assertIsNotNone(crew)
        self.assertTrue(repo.exists("ice"))

    def test_crew_repository_returns_none_for_non_document(self):
        collection = CollectionStub(["not", "a", "document"])
        repo = CrewRepository(collection)
        self.assertIsNone(repo.find_by_key("ice"))
        self.assertIsNone(repo.find_document_by_key("ice"))
        self.assertTrue(repo.exists("ice"))
        collection.find_one_value = None
        self.assertFalse(repo.exists("ice"))

    def test_move_repository_parses_valid_and_skips_invalid_moves(self):
        collection = CollectionStub(
            find_values=[
                {"player": 1, "crew_from": "ice", "crew_to": "fire", "season": 170},
                {"player": "invalid"},
                {"player": 2, "crew_from": "ice", "crew_to": "fire", "season": 169},
            ]
        )
        repo = MoveRepository(collection)
        moves = repo.history_before(1, 171)
        self.assertEqual([169, 170], [move.season for move in moves])

    def test_move_repository_finds_one_and_player_moves(self):
        document = {
            "player": 1,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 170,
        }
        collection = CollectionStub(document, [document])
        repo = MoveRepository(collection)
        self.assertEqual(170, repo.find_one(1, "ice", "fire").season)
        self.assertEqual(
            [170], [move.season for move in repo.find_for_player_from_crew(1, "ice", 170)]
        )
        collection.find_one_value = None
        self.assertIsNone(repo.find_one(1, "ice", "fire"))

    def test_move_repository_replace_and_delete(self):
        collection = CollectionStub()
        repo = MoveRepository(collection)
        move = Move(1, "ice", "fire", 2, 170)
        repo.replace(move)
        repo.delete(move)
        operations = [call[0] for call in collection.calls]
        self.assertIn("delete_many", operations)
        self.assertIn("insert_one", operations)
        self.assertIn("delete_one", operations)

    def test_multiple_accounts_repository_get_and_set_count(self):
        collection = CollectionStub({"123": 4})
        repo = MultipleAccountsRepository(collection)
        self.assertEqual(4, repo.get_count("ice", 123))
        repo.set_count("ice", 123, 1)
        repo.set_count("ice", 123, 3)
        operations = [call for call in collection.calls]
        self.assertTrue(any("$unset" in call[1][1] for call in operations if len(call) > 1))

    def test_multiple_accounts_repository_defaults_missing_count(self):
        repo = MultipleAccountsRepository(CollectionStub())
        self.assertEqual(1, repo.get_count("ice", 123))

    def test_multiple_accounts_repository_normalizes_invalid_counts(self):
        collection = CollectionStub({"123": 0})
        repo = MultipleAccountsRepository(collection)
        self.assertEqual(1, repo.get_count("ice", 123))
        collection.find_one_value = {"123": "3"}
        self.assertEqual(1, repo.get_count("ice", 123))
        collection.find_one_value = {"123": 3}
        self.assertEqual(3, repo.get_count("ice", 123))
        repo.set_count("ice", 123, 2)
        self.assertTrue(
            any(
                call[0] == "update_one"
                and call[1][1].get("$set") == {"123": 2}
                and call[2].get("upsert") is True
                for call in collection.calls
            )
        )


if __name__ == "__main__":
    unittest.main()
