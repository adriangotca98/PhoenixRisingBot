import asyncio
from pymongo import collection
import time
import discord
import constants


def _get_leaderboard_channel_ids() -> list[tuple[str, int]]:
    crewNames = getCrewNames(constants.configCollection)
    if crewNames is None:
        return []
    channel_ids = []
    for crew in crewNames:
        channelId = getDbField(constants.crewCollection, crew, "leaderboard_id")
        if not isinstance(channelId, int):
            continue
        channel_ids.append((crew, channelId))
    return channel_ids


async def init_bot(bot: discord.Bot):
    channel_ids = await asyncio.to_thread(_get_leaderboard_channel_ids)
    for crew, channel_id in channel_ids:
        channel = bot.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            continue
        constants.scores[crew] = computeScoreFromChannelName(channel.name)


async def getMessage(
    ctx, crewData: dict, keyToGet: str, channelKey: str, initialMessage: str
):
    if keyToGet not in crewData:
        message = await updateMessage(ctx, crewData, keyToGet, initialMessage)
    else:
        channelId = crewData[channelKey]
        channel = ctx.bot.get_channel(channelId)
        if not isinstance(channel, discord.TextChannel):
            return await updateMessage(ctx, crewData, keyToGet, initialMessage)
        try:
            message = await channel.fetch_message(crewData[keyToGet])
        except discord.errors.NotFound:
            message = await updateMessage(ctx, crewData, keyToGet, initialMessage)
    return message


async def updateMessage(
    ctx: discord.ApplicationContext, crewData, keyToSet, initialMessage
):
    key = crewData["key"]
    channelId = crewData["members_channel_id"]
    channel = ctx.bot.get_channel(channelId)
    if isinstance(channel, discord.TextChannel):
        message = await channel.send(initialMessage)
        constants.crewCollection.update_one(
            {"key": key}, {"$set": {keyToSet: message.id}}
        )
        return message
    return None


def updateSelect(select: discord.ui.Select):
    for idx in range(len(select.options)):
        select.options[idx].default = False
        if select.options[idx].label == select.values[0]:
            select.options[idx].default = True
    return select


def resetSelect(view: discord.ui.View, optionsMap):
    for child in view.children:
        if isinstance(child, discord.ui.Select) and child.custom_id in optionsMap:
            child.options = list(
                map(
                    lambda name: discord.SelectOption(label=name, default=False),
                    optionsMap[child.custom_id],
                )
            )


def computeScoreFromChannelName(name: str) -> int:
    digits = "".join(char for char in name if char.isdigit())
    return int(digits or 0)


def getPushCrewNames(crewCollection: collection.Collection) -> list[str]:
    return [
        entry["key"]
        for entry in crewCollection.find(
            {"leaderboard_id": {"$exists": False}}, {"key": True}
        )
        if isinstance(entry.get("key"), str)
    ]


def getScoreWithSeparator(intScore: int) -> str:
    if intScore == 0:
        return "0"
    if intScore < 0:
        raise ValueError("Score must be non-negative.")
    scoreWithSeparator = ""
    while intScore > 0:
        number = str(intScore % 1000)
        while len(number) < 3:
            number = "0" + number
        scoreWithSeparator = "’" + number + scoreWithSeparator
        intScore //= 1000
    return scoreWithSeparator.lstrip("0’")


def getRole(ctx: discord.ApplicationContext, roleId: int) -> discord.Role | None:
    if ctx.guild is None:
        return None
    return ctx.guild.get_role(roleId)


def getDbField(
    mongoCollection: collection.Collection, key: str, subkey: str
) -> str | int | list | dict | None:
    entry = mongoCollection.find_one({"key": key}, {"_id": 0, subkey: 1})
    if entry is None:
        return None
    if subkey not in entry.keys():
        return None
    return entry.get(subkey)


def getCrewNames(_configCollection) -> list:
    del _configCollection
    return constants.configRepository.crew_names()


def getCrewRegion(_configCollection) -> dict:
    del _configCollection
    return constants.configRepository.crew_regions()


def getCurrentSeason(_configCollection) -> int:
    del _configCollection
    timestamp = constants.configRepository.season_start_timestamp()
    return int((time.time() - (timestamp or 0)) / 60 / 60 / 24 / 7 / 2) + 166


def getRegionKey(crew):
    entry = constants.configCollection.find_one({"key": "crew_region"})
    region = entry.get("value") if entry else {}
    if not isinstance(region, dict):
        return ""
    if crew in region.get("EU", []):
        return "EU"
    if crew in region.get("US", []):
        return "US"
    if crew in region.get("AUS/JPN", []):
        return "AUS/JPN"
    return ""
