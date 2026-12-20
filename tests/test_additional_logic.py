import os
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

os.environ.setdefault("PYTHON_TESTING", "1")

import constants
import utils
from crew.logic import GetCrewLogic
from members import logic as members_logic
from members.logic import Member, getMembers
from score import logic as score_logic
from transfers import logic as transfer_logic


class CollectionStub:
    def __init__(self, *, find_one=None, find_values=None, find_batches=None):
        self.find_one_value = find_one
        self.find_values = find_values or []
        self.find_batches = list(find_batches or [])
        self.calls = []

    def find_one(self, *args, **kwargs):
        self.calls.append(("find_one", args, kwargs))
        return self.find_one_value

    def find(self, *args, **kwargs):
        self.calls.append(("find", args, kwargs))
        if self.find_batches:
            return iter(self.find_batches.pop(0))
        return iter(self.find_values)

    def update_one(self, *args, **kwargs):
        self.calls.append(("update_one", args, kwargs))

    def delete_one(self, *args, **kwargs):
        self.calls.append(("delete_one", args, kwargs))

    def delete_many(self, *args, **kwargs):
        self.calls.append(("delete_many", args, kwargs))


class FakeMember:
    def __init__(self, member_id, role_ids=()):
        self.id = member_id
        self.display_name = f"member-{member_id}"
        self.role_ids = set(role_ids)

    def get_role(self, role_id):
        return role_id if role_id in self.role_ids else None


class AdditionalMemberLogicTests(unittest.TestCase):
    def test_get_members_expands_accounts_and_cleans_stale_account(self):
        guild = SimpleNamespace(
            members=[
                FakeMember(101, {1, 2, 3}),
                FakeMember(102, set()),
            ]
        )
        member_role = SimpleNamespace(id=1)
        admin_role = SimpleNamespace(id=2)
        leader_role = SimpleNamespace(id=3)
        collection = CollectionStub()

        with patch.object(constants, "multipleAccountsCollection", collection):
            members = getMembers(
                cast(Any, guild),
                "ice",
                cast(Any, admin_role),
                cast(Any, leader_role),
                cast(Any, member_role),
                ["101", "102"],
                {"101": 3},
            )

        self.assertEqual(3, len(members))
        self.assertTrue(members[0].admin)
        self.assertTrue(members[0].leader)
        self.assertEqual([0, 2, 3], [member.multiple for member in members])
        self.assertTrue(
            any(
                call[0] == "update_one"
                and call[1][1].get("$unset") == {"102": ""}
                for call in collection.calls
            )
        )

    def test_get_members_omits_non_crew_members(self):
        guild = SimpleNamespace(members=[FakeMember(101)])
        members = getMembers(
            cast(Any, guild),
            "ice",
            None,
            None,
            cast(Any, SimpleNamespace(id=1)),
            [],
            None,
        )
        self.assertEqual([], members)

    def test_get_players_response_updates_member_message(self):
        member_role = SimpleNamespace(id=1, name="Ice Crew")
        admin_role = SimpleNamespace(id=2)
        leader_role = SimpleNamespace(id=3)
        message = SimpleNamespace(edit=AsyncMock())
        ctx = SimpleNamespace(guild=SimpleNamespace(members=[]))

        async def run_test():
            with patch.object(
                constants.multipleAccountsCollection,
                "find_one",
                return_value={"key": "ice", "123": 2},
            ), patch.object(
                constants.crewCollection,
                "find_one",
                return_value={"key": "ice", "members_channel_id": 22},
            ), patch.object(
                members_logic.utils,
                "getDbField",
                side_effect=[1, 2, 3],
            ), patch.object(
                members_logic.utils,
                "getRole",
                side_effect=[member_role, admin_role, leader_role],
            ), patch.object(
                members_logic.utils,
                "getMessage",
                new=AsyncMock(return_value=message),
            ), patch.object(
                members_logic, "getMembers", return_value=[Member(True, False, 123, "A", 0)]
            ), patch.object(
                members_logic.transfers_logic,
                "updateVacancies",
                new=AsyncMock(),
            ):
                return await members_logic.getPlayersResponse(
                    cast(Any, ctx), "ice"
                )

        result = self._run_async(run_test())
        self.assertEqual("OK, all good.", result)
        message.edit.assert_awaited_once()
        self.assertIn("Admin", message.edit.await_args.kwargs["content"])

    def test_kick_ban_and_unban_dispatch_to_matching_guild(self):
        guild = SimpleNamespace(
            id=1,
            kick=AsyncMock(),
            ban=AsyncMock(),
            unban=AsyncMock(),
        )
        bot = SimpleNamespace(guilds=[guild])
        user = object()

        async def run_test():
            for operation in ("kick", "ban", "unban"):
                await members_logic.kickOrBanOrUnban(
                    cast(Any, user), operation, cast(Any, bot), "test reason"
                )

        with patch.object(constants, "risingServerId", 1):
            self._run_async(run_test())
        guild.kick.assert_awaited_once_with(user, reason="test reason")
        guild.ban.assert_awaited_once_with(user, reason="test reason")
        guild.unban.assert_awaited_once_with(user, reason="test reason")

    @staticmethod
    def _run_async(coroutine):
        import asyncio

        return asyncio.run(coroutine)


class AdditionalTransferLogicTests(unittest.IsolatedAsyncioTestCase):
    async def test_process_transfer_stops_on_destination_validation(self):
        with patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ):
            result = await transfer_logic.processTransfer(
                cast(Any, object()),
                cast(Any, object()),
                "ice",
                "ice",
                1,
                170,
                False,
                False,
            )
        self.assertIn("same crew", result)

    async def test_process_transfer_delegates_valid_transfer(self):
        process_movement = AsyncMock(return_value="scheduled")
        ctx = object()
        player = object()
        with patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic, "processMovement", new=process_movement
        ):
            result = await transfer_logic.processTransfer(
                cast(Any, ctx),
                cast(Any, player),
                "ice",
                "fire",
                2,
                170,
                True,
                False,
            )
        self.assertEqual("scheduled", result)
        process_movement.assert_awaited_once_with(
            ctx, "ice", "fire", player, 2, 170, True, False
        )

    async def test_process_movement_stops_when_history_is_invalid(self):
        with patch.object(
            transfer_logic, "checkHistory", return_value=(False, "bad history")
        ), patch.object(        constants.moveRepository, "replace") as replace:
            result = await transfer_logic.processMovement(
                cast(Any, object()),
                "ice",
                "fire",
                cast(Any, SimpleNamespace(id=123)),
                1,
                171,
                False,
                False,
            )
        self.assertEqual("bad history", result)
        replace.assert_not_called()

    async def test_process_movement_stops_when_accounts_exceeded(self):
        with patch.object(
            transfer_logic, "checkHistory", return_value=(True, "history")
        ), patch.object(
            transfer_logic, "checkForNumberOfAccounts", return_value=False
        ), patch.object(constants.moveRepository, "replace") as replace:
            result = await transfer_logic.processMovement(
                cast(Any, object()),
                "ice",
                "fire",
                cast(Any, SimpleNamespace(id=123)),
                2,
                171,
                False,
                False,
            )
        self.assertIn("too many accounts", result)
        replace.assert_not_called()

    async def test_process_movement_persists_move_and_updates_side_effects(self):
        ctx = object()
        player = SimpleNamespace(id=123)
        with patch.object(
            transfer_logic, "checkHistory", return_value=(True, "history")
        ), patch.object(
            transfer_logic, "checkForNumberOfAccounts", return_value=True
        ), patch.object(
            constants.moveRepository, "replace"
        ) as replace, patch.object(
            constants.crewCollection, "find_one", return_value=None
        ), patch.object(
            transfer_logic, "updateVacancies", new=AsyncMock()
        ) as update_vacancies, patch.object(
            transfer_logic, "sendMessageToAdminChat", new=AsyncMock()
        ) as send_admin, patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ):
            result = await transfer_logic.processMovement(
                cast(Any, ctx),
                "ice",
                "fire",
                cast(Any, player),
                2,
                171,
                True,
                False,
            )

        self.assertEqual("Transfer processed successfully", result)
        stored_move = replace.call_args.args[0]
        self.assertEqual(123, stored_move.player_id)
        self.assertEqual("ice", stored_move.crew_from)
        self.assertEqual(2, stored_move.number_of_accounts)
        self.assertEqual(2, update_vacancies.await_count)
        self.assertEqual(2, send_admin.await_count)

    async def test_process_movement_executes_current_season_transfers(self):
        with patch.object(
            transfer_logic, "checkHistory", return_value=(True, "history")
        ), patch.object(
            transfer_logic, "checkForNumberOfAccounts", return_value=True
        ), patch.object(
            constants.moveRepository, "replace"
        ), patch.object(
            constants.crewCollection, "find_one", return_value=None
        ), patch.object(
            transfer_logic, "updateVacancies", new=AsyncMock()
        ), patch.object(
            transfer_logic, "sendMessageToAdminChat", new=AsyncMock()
        ), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic, "makeTransfers", new=AsyncMock(return_value="All good")
        ) as make_transfers:
            result = await transfer_logic.processMovement(
                cast(Any, object()),
                "ice",
                "fire",
                cast(Any, SimpleNamespace(id=123)),
                1,
                170,
                False,
                False,
            )
        self.assertEqual("Transfer processed successfully", result)
        make_transfers.assert_awaited_once()

    async def test_unregister_transfer_rejects_incomplete_route(self):
        result = await transfer_logic.unregisterTransfer(
            cast(Any, object()),
            cast(Any, SimpleNamespace(id=123, name="member")),
            "ice",
            None,
        )
        self.assertIn("must give the other", result)

    async def test_unregister_transfer_reports_no_matching_move(self):
        with patch.object(constants.movesCollection, "find_one", return_value=None):
            result = await transfer_logic.unregisterTransfer(
                cast(Any, object()),
                cast(Any, SimpleNamespace(id=123, name="member")),
                "ice",
                "fire",
            )
        self.assertEqual("No matching transfer found.", result)

    async def test_unregister_transfer_reports_zero_or_multiple_moves(self):
        player = cast(Any, SimpleNamespace(id=123, name="member"))
        with patch.object(constants.movesCollection, "find", return_value=[]):
            result = await transfer_logic.unregisterTransfer(
                cast(Any, object()), player, None, None
            )
        self.assertIn("No moves found", result)

        with patch.object(
            constants.movesCollection,
            "find",
            return_value=[{"player": 123}, {"player": 123}],
        ):
            result = await transfer_logic.unregisterTransfer(
                cast(Any, object()), player, None, None
            )
        self.assertIn("Too many moves", result)

    async def test_make_transfers_requires_guild(self):
        result = await transfer_logic.makeTransfers(cast(Any, SimpleNamespace(guild=None)))
        self.assertIn("server admins", result)

    async def test_make_transfers_with_empty_queue_is_successful(self):
        guild = SimpleNamespace()
        ctx = SimpleNamespace(guild=guild)
        with patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            constants.movesCollection, "find", return_value=[]
        ):
            result = await transfer_logic.makeTransfers(cast(Any, ctx))
        self.assertEqual("All good", result)

    async def test_make_transfers_removes_moves_for_unavailable_members(self):
        class FakeNotFound(Exception):
            pass

        move = {
            "player": 123,
            "crew_from": "ice",
            "crew_to": "fire",
            "season": 170,
        }
        moves = CollectionStub(find_values=[move])
        guild = SimpleNamespace(
            fetch_member=AsyncMock(side_effect=FakeNotFound)
        )
        ctx = SimpleNamespace(guild=guild)
        with patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            constants, "movesCollection", moves
        ), patch.object(
            transfer_logic.discord, "NotFound", FakeNotFound
        ):
            result = await transfer_logic.makeTransfers(cast(Any, ctx))
        self.assertEqual("All good", result)
        self.assertTrue(
            any(
                call[0] == "delete_many"
                and call[1][0] == {"player": 123}
                for call in moves.calls
            )
        )

    async def test_update_vacancies_computes_next_season_counts(self):
        vacancies = CollectionStub(find_one={"ice": {"current": 7, "next": 7}})
        moves = CollectionStub(
            find_batches=[
                [{"number_of_accounts": 2}],
                [{"number_of_accounts": 1}],
            ]
        )
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            constants, "movesCollection", moves
        ), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic.utils, "getCrewNames", return_value=["ice"]
        ), patch.object(
            transfer_logic.utils, "getCrewRegion", return_value={"EU": ["ice"]}
        ):
            await transfer_logic.updateVacancies(
                cast(Any, SimpleNamespace(guild=None)), "ice", [1, 2, 3]
            )

        update = next(call for call in vacancies.calls if call[0] == "update_one")
        self.assertEqual({"current": 3, "next": 4}, update[1][1]["$set"]["ice"])

    async def test_update_vacancies_uses_stored_count_when_members_are_not_supplied(self):
        vacancies = CollectionStub(find_one={"ice": {"current": 7, "next": 6}})
        moves = CollectionStub(
            find_batches=[
                [{"number_of_accounts": 2}],
                [{"number_of_accounts": 1}],
            ]
        )
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            constants, "movesCollection", moves
        ), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic.utils, "getCrewNames", return_value=["ice"]
        ), patch.object(
            transfer_logic.utils, "getCrewRegion", return_value={"EU": ["ice"]}
        ):
            await transfer_logic.updateVacancies(
                cast(Any, SimpleNamespace(guild=None)), "ice"
            )
        update = next(call for call in vacancies.calls if call[0] == "update_one")
        self.assertEqual({"current": 7, "next": 8}, update[1][1]["$set"]["ice"])

    async def test_update_vacancies_ignores_family_boundary_crews(self):
        vacancies = CollectionStub(find_one={})
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ):
            await transfer_logic.updateVacancies(
                cast(Any, SimpleNamespace(guild=None)), "Out of family"
            )
        self.assertFalse(any(call[0] == "update_one" for call in vacancies.calls))

    async def test_update_vacancies_edits_existing_discord_message(self):
        class FakeTextChannel:
            def __init__(self):
                self.fetch_message = AsyncMock()

        message = SimpleNamespace(edit=AsyncMock())
        channel = FakeTextChannel()
        channel.fetch_message.return_value = message
        vacancies = CollectionStub(find_one={})
        moves = CollectionStub()
        ctx = SimpleNamespace(guild=SimpleNamespace(get_channel=Mock(return_value=channel)))
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            constants, "movesCollection", moves
        ), patch.object(
            constants, "vacanciesChannelId", 11
        ), patch.object(
            constants, "vacanciesMessageId", 12
        ), patch.object(
            transfer_logic.discord, "TextChannel", FakeTextChannel
        ), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic.utils, "getCrewNames", return_value=["ice"]
        ), patch.object(
            transfer_logic.utils, "getCrewRegion", return_value={"EU": ["ice"]}
        ):
            await transfer_logic.updateVacancies(cast(Any, ctx), "ice", [1, 2])
        channel.fetch_message.assert_awaited_once_with(12)
        message.edit.assert_awaited_once()
        self.assertIn("EU Crews", message.edit.await_args.kwargs["content"])

    async def test_update_vacancies_creates_message_when_previous_message_is_missing(self):
        class FakeNotFound(Exception):
            pass

        class FakeTextChannel:
            def __init__(self):
                self.fetch_message = AsyncMock(side_effect=FakeNotFound)
                self.send = AsyncMock(return_value=SimpleNamespace(id=99))

        channel = FakeTextChannel()
        vacancies = CollectionStub(find_one={})
        config = CollectionStub()
        ctx = SimpleNamespace(guild=SimpleNamespace(get_channel=Mock(return_value=channel)))
        with patch.object(constants, "vacanciesCollection", vacancies), patch.object(
            constants, "movesCollection", CollectionStub()
        ), patch.object(
            constants, "configCollection", config
        ), patch.object(
            constants, "vacanciesChannelId", 11
        ), patch.object(
            constants, "vacanciesMessageId", 12
        ), patch.object(
            transfer_logic.discord, "TextChannel", FakeTextChannel
        ), patch.object(
            transfer_logic.discord.errors, "NotFound", FakeNotFound
        ), patch.object(
            transfer_logic.utils, "getCurrentSeason", return_value=170
        ), patch.object(
            transfer_logic.utils, "getCrewNames", return_value=["ice"]
        ), patch.object(
            transfer_logic.utils, "getCrewRegion", return_value={"EU": ["ice"]}
        ):
            await transfer_logic.updateVacancies(cast(Any, ctx), "ice", [1])
        channel.send.assert_awaited_once()
        self.assertTrue(
            any(
                call[0] == "update_one"
                and call[1][1].get("$set") == {"vacancies_message_id": 99}
                for call in config.calls
            )
        )

    async def test_add_role_updates_account_count(self):
        player = SimpleNamespace(
            id=123,
            get_role=Mock(return_value=None),
            add_roles=AsyncMock(),
            remove_roles=AsyncMock(),
        )
        role = SimpleNamespace(id=10)
        multiple = CollectionStub(find_one={})
        with patch.object(
            transfer_logic.utils, "getDbField", return_value=10
        ), patch.object(
            transfer_logic.utils, "getRole", return_value=role
        ), patch.object(
            constants, "multipleAccountsCollection", multiple
        ):
            await transfer_logic.addOrRemoveRoleAndUpdateMultiple(
                cast(Any, object()),
                cast(Any, player),
                {"number_of_accounts": 2},
                "ice",
                "ADD",
            )

        player.add_roles.assert_awaited_once_with(role)
        update = next(call for call in multiple.calls if call[0] == "update_one")
        self.assertEqual(2, update[1][1]["$set"]["123"])

    async def test_add_or_remove_role_stops_when_role_is_missing(self):
        multiple = CollectionStub()
        with patch.object(
            transfer_logic.utils, "getDbField", return_value=10
        ), patch.object(
            transfer_logic.utils, "getRole", return_value=None
        ), patch.object(
            constants, "multipleAccountsCollection", multiple
        ):
            await transfer_logic.addOrRemoveRoleAndUpdateMultiple(
                cast(Any, object()),
                cast(Any, SimpleNamespace(id=123)),
                {"number_of_accounts": 1},
                "ice",
                "ADD",
            )
        self.assertFalse(any(call[0] == "update_one" for call in multiple.calls))

    async def test_remove_roles_clears_count_and_removes_role(self):
        player = SimpleNamespace(
            id=123,
            get_role=Mock(return_value=10),
            add_roles=AsyncMock(),
            remove_roles=AsyncMock(),
        )
        role = SimpleNamespace(id=10)
        multiple = CollectionStub(find_one={"123": 2})
        with patch.object(
            transfer_logic.utils, "getDbField", return_value=10
        ), patch.object(
            transfer_logic.utils, "getRole", return_value=role
        ), patch.object(
            constants, "multipleAccountsCollection", multiple
        ):
            await transfer_logic.addOrRemoveRoleAndUpdateMultiple(
                cast(Any, object()),
                cast(Any, player),
                {"number_of_accounts": 2},
                "ice",
                "REMOVE",
            )

        player.remove_roles.assert_awaited_once_with(role)
        self.assertTrue(
            any(
                call[0] == "update_one"
                and call[1][1].get("$unset") == {"123": ""}
                for call in multiple.calls
            )
        )


class AdditionalScoreLogicTests(unittest.IsolatedAsyncioTestCase):
    async def test_set_score_rejects_negative_score(self):
        result = await score_logic.setScore(cast(Any, object()), "ice", "-1")
        self.assertEqual("Score must be non-negative.", result)

    async def test_set_score_returns_when_channel_id_missing(self):
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock()))
        with patch("score.logic.utils.getDbField", return_value=-1):
            result = await score_logic.setScore(cast(Any, ctx), "ice", "1")
        self.assertIsNone(result)

    async def test_reorder_channels_moves_highest_to_beginning(self):
        class FakeTextChannel:
            def __init__(self):
                self.move = AsyncMock()

        channel = FakeTextChannel()
        ctx = SimpleNamespace(bot=SimpleNamespace(get_channel=Mock(return_value=channel)))
        with patch.object(score_logic.discord, "TextChannel", FakeTextChannel), patch(
            "score.logic.utils.getDbField", return_value=10
        ):
            await score_logic.reorderChannels(ctx, {"ice": 10, "fire": 5}, "ice")
        channel.move.assert_awaited_once_with(beginning=True)

    async def test_reorder_channels_moves_after_higher_score(self):
        class FakeTextChannel:
            def __init__(self):
                self.move = AsyncMock()

        channel = FakeTextChannel()
        above_channel = FakeTextChannel()
        ctx = SimpleNamespace(
            bot=SimpleNamespace(
                get_channel=Mock(side_effect=[channel, above_channel])
            )
        )
        with patch.object(score_logic.discord, "TextChannel", FakeTextChannel), patch(
            "score.logic.utils.getDbField", side_effect=[10, 11]
        ):
            await score_logic.reorderChannels(
                ctx, {"fire": 20, "ice": 10}, "ice"
            )
        channel.move.assert_awaited_once_with(after=above_channel)


class CrewReadLogicTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_crew_all_regions_omits_leadership(self):
        ctx = object()
        logic = GetCrewLogic(cast(Any, ctx), "all")
        with patch("crew.logic.utils.getCrewNames", return_value=["ice"]), patch(
            "crew.logic.utils.getCrewRegion", return_value={"EU": ["ice"]}
        ), patch.object(
            logic, "_GetCrewLogic__getMessageForSingleCrew", return_value="crew record\n"
        ) as get_message:
            result = await logic.doWork()

        self.assertIn("EU Crews", result)
        get_message.assert_called_once_with(False)

    async def test_get_crew_specific_crew_includes_leadership(self):
        logic = GetCrewLogic(cast(Any, object()), "ice")
        with patch("crew.logic.utils.getCrewNames", return_value=["ice"]), patch.object(
            logic, "_GetCrewLogic__getMessageForSingleCrew", return_value="details"
        ) as get_message:
            result = await logic.doWork()
        self.assertEqual("details", result)
        get_message.assert_called_once_with(True)

    async def test_single_crew_details_include_leader_and_admins(self):
        leader_role = SimpleNamespace(members=[SimpleNamespace(id=101)])
        admin_role = SimpleNamespace(members=[SimpleNamespace(id=102)])
        ctx = SimpleNamespace(guild=object())
        logic = GetCrewLogic(cast(Any, ctx), "ice")
        fields = {
            "name": "Ice Crew",
            "leader": 1,
            "admin": 2,
            "wildcard": "https://example.test",
            "min_rp": 250,
        }

        def get_field(_collection, _key, field):
            return fields.get(field)

        with patch("crew.logic.utils.getDbField", side_effect=get_field), patch(
            "crew.logic.utils.getRole", side_effect=[leader_role, admin_role]
        ):
            result = logic._GetCrewLogic__getMessageForSingleCrew(True)

        self.assertIn("Ice Crew", result)
        self.assertIn("<@101>", result)
        self.assertIn("<@102>", result)
        self.assertIn("https://example.test", result)
        self.assertIn("250", result)
