import os
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("PYTHON_TESTING", "1")

import constants
from models import Crew, Move
from push import logic as push_logic
from score import logic as score_logic
from transfers import logic as transfer_logic


class CollectionStub:
    def __init__(self):
        self.calls = []

    def update_one(self, *args, **kwargs):
        self.calls.append(("update_one", args, kwargs))

    def insert_one(self, *args, **kwargs):
        self.calls.append(("insert_one", args, kwargs))

    def delete_one(self, *args, **kwargs):
        self.calls.append(("delete_one", args, kwargs))


class PushLogicTests(unittest.TestCase):
    def test_start_push_updates_all_tracking_collections(self):
        config = CollectionStub()
        vacancies = CollectionStub()
        crews = CollectionStub()
        role = SimpleNamespace(id=10)
        members = SimpleNamespace(id=11)
        chat = SimpleNamespace(id=12)

        with patch.object(constants, "configCollection", config), patch.object(
            constants, "vacanciesCollection", vacancies
        ), patch.object(constants, "crewCollection", crews):
            message = push_logic.startPush(
                cast(Any, role),
                cast(Any, members),
                cast(Any, chat),
                "push-ice",
            )

        self.assertIn("successfully", message)
        self.assertTrue(
            any(call[1][1].get("$push") for call in config.calls)
        )
        self.assertTrue(crews.calls)

    def test_end_push_removes_tracking_data(self):
        config = CollectionStub()
        vacancies = CollectionStub()
        crews = CollectionStub()
        with patch.object(constants, "configCollection", config), patch.object(
            constants, "vacanciesCollection", vacancies
        ), patch.object(constants, "crewCollection", crews):
            message = push_logic.endPush("push-ice")
        self.assertIn("successfully", message)
        self.assertTrue(crews.calls)


class TransferValidationLogicTests(unittest.TestCase):
    def test_check_history_accepts_matching_history(self):
        moves = [Move(123, "new", "ice", 1, 168)]
        with patch.object(
            constants.moveRepository, "history_before", return_value=moves
        ):
            success, reason = transfer_logic.checkHistory(
                cast(Any, SimpleNamespace(id=123)), "ice", 170
            )
        self.assertTrue(success)
        self.assertEqual("history", reason)

    def test_check_history_rejects_wrong_history(self):
        moves = [Move(123, "new", "fire", 1, 168)]
        with patch.object(
            constants.moveRepository, "history_before", return_value=moves
        ):
            success, reason = transfer_logic.checkHistory(
                cast(Any, SimpleNamespace(id=123)), "ice", 170
            )
        self.assertFalse(success)
        self.assertIn("fire", reason)

    def test_check_history_requires_role_when_history_is_empty(self):
        player = SimpleNamespace(id=123, get_role=Mock(return_value=object()))
        with patch.object(
            constants.moveRepository, "history_before", return_value=[]
        ), patch.object(
            constants.crewRepository,
            "find_by_key",
            return_value=Crew("ice", member_role_id=10),
        ):
            success, reason = transfer_logic.checkHistory(
                cast(Any, player), "ice", 170
            )
        self.assertTrue(success)
        self.assertEqual("crew_role", reason)

    def test_check_number_of_accounts_uses_registered_accounts_and_moves(self):
        moves = [Move(123, "ice", "fire", 2, 170)]
        with patch.object(
            constants.multipleAccountsRepository,
            "get_count",
            return_value=5,
        ), patch.object(
            constants.moveRepository,
            "find_for_player_from_crew",
            return_value=moves,
        ):
            self.assertTrue(
                transfer_logic.checkForNumberOfAccounts(
                    cast(Any, SimpleNamespace(id=123)), "ice", 170, 3
                )
            )

    def test_check_role_handles_new_family_and_missing_crew(self):
        player = SimpleNamespace(id=123)
        self.assertTrue(
            transfer_logic.checkRole(cast(Any, player), "New to family")
        )
        with patch.object(
            constants.crewRepository, "find_by_key", return_value=None
        ):
            self.assertFalse(
                transfer_logic.checkRole(cast(Any, player), "ice")
            )


class AsyncLogicTests(unittest.IsolatedAsyncioTestCase):
    async def test_set_score_updates_channel_and_cache(self):
        class FakeTextChannel:
            def __init__(self):
                self.name = "ice-0"
                self.edit = AsyncMock()
                self.move = AsyncMock()

        channel = FakeTextChannel()
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))

        with patch.object(
            score_logic, "discord"
        ) as discord_module, patch(
            "score.logic.utils.getDbField", return_value=123
        ), patch.object(
            score_logic, "reorderChannels", new=AsyncMock()
        ):
            discord_module.TextChannel = FakeTextChannel
            await score_logic.setScore(cast(Any, ctx), "ice", "1234")

        channel.edit.assert_awaited_once()
        self.assertEqual(1234, constants.scores["ice"])


if __name__ == "__main__":
    unittest.main()
