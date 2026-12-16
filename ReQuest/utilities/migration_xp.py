import logging

from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, CommonFields, ConfigFields, DatabaseCollections, ProgressionFields,
    ProgressionLimits, QuestFields, RewardFields, RoleplayFields
)
from ReQuest.utilities.db_cache import build_cache_key
from ReQuest.utilities.localizer import resolve_locale, t
from ReQuest.utilities.progression import build_name_lookup, find_track, get_tracks, is_derived

logger = logging.getLogger(__name__)

STEP_NAME = 'Move experience points to progression tracks'
LEGACY_KEY = ProgressionLimits.LEGACY_XP_KEY

REASON_TOGGLE_ON = 'experience was switched on'
REASON_TOGGLE_OFF = 'experience was switched off'
REASON_EVIDENCE = 'no setting saved, but experience was in use'
REASON_EXISTING = 'an experience track already existed'
REASON_FULL = 'the server already has the maximum number of tracks'


def legacy_amount(value) -> int:
    """
    Read a stored legacy XP value as a whole number. Anything that is not a number counts as zero.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def _guild_key(guild_id):
    try:
        return int(guild_id)
    except (TypeError, ValueError):
        return guild_id


def quest_reward_updates(quest: dict) -> dict:
    """
    Work out the fields to set on a quest so that its saved XP becomes progression rewards. Party XP was split
    among the party, so it moves to the split bucket; a character's own XP stays that character's bonus.
    """
    updates = {}
    rewards = quest.get(QuestFields.REWARDS)
    if not isinstance(rewards, dict):
        return updates
    for bucket_key, bucket in rewards.items():
        if bucket_key == RewardFields.PARTY_SPLIT or not isinstance(bucket, dict):
            continue
        amount = legacy_amount(bucket.get(QuestFields.XP))
        if amount <= 0:
            continue
        target_key = RewardFields.PARTY_SPLIT if bucket_key == RewardFields.PARTY else bucket_key
        target = rewards.get(target_key)
        if isinstance(target, dict) and RewardFields.TRACKS in target:
            continue
        updates[f'{QuestFields.REWARDS}.{target_key}.{RewardFields.TRACKS}.{LEGACY_KEY}'] = amount
    return updates


def quest_has_xp(quest: dict) -> bool:
    rewards = quest.get(QuestFields.REWARDS)
    if not isinstance(rewards, dict):
        return False
    return any(
        isinstance(bucket, dict) and legacy_amount(bucket.get(QuestFields.XP)) > 0 for bucket in rewards.values()
    )


def build_experience_track(name: str, abbr, existing_tracks) -> dict:
    taken = build_name_lookup(existing_tracks)
    if name.strip().lower() in taken:
        name = f'{name} (Legacy)'
    if abbr and abbr.strip().lower() in taken:
        abbr = None
    return {
        ProgressionFields.KEY: LEGACY_KEY,
        ProgressionFields.NAME: name,
        ProgressionFields.ABBR: abbr,
        ProgressionFields.MIN: 0,
        ProgressionFields.MAX: None,
        ProgressionFields.DEFAULT: 0,
        ProgressionFields.AWARD_VIA: list(AwardSource.AWARDABLE),
        ProgressionFields.HIDDEN: False
    }


async def _collect(context) -> dict:
    """
    Read everything the step decides from: each server's saved toggle, where XP is in use, and the documents
    that hold XP rewards.
    """
    bot = context.bot
    found = {
        'toggles': {}, 'evidence': set(), 'quests': [], 'gm_rewards': {}, 'roleplay': {}, 'progression': {}
    }

    async for document in bot.gdb[DatabaseCollections.PLAYER_EXPERIENCE].find({}):
        if ConfigFields.PLAYER_EXPERIENCE in document:
            found['toggles'][_guild_key(document[CommonFields.ID])] = bool(document[ConfigFields.PLAYER_EXPERIENCE])

    async for quest in bot.gdb[DatabaseCollections.QUESTS].find({}):
        if quest_has_xp(quest):
            found['quests'].append(quest)
            found['evidence'].add(_guild_key(quest.get(QuestFields.GUILD_ID)))

    async for document in bot.gdb[DatabaseCollections.GM_REWARDS].find({}):
        if legacy_amount(document.get(CharacterFields.EXPERIENCE)) > 0:
            guild_id = _guild_key(document[CommonFields.ID])
            found['gm_rewards'][guild_id] = document
            found['evidence'].add(guild_id)

    async for document in bot.gdb[DatabaseCollections.ROLEPLAY_CONFIG].find({}):
        rewards = document.get(RoleplayFields.REWARDS)
        if isinstance(rewards, dict) and legacy_amount(rewards.get(RoleplayFields.XP)) > 0:
            guild_id = _guild_key(document[CommonFields.ID])
            found['roleplay'][guild_id] = document
            found['evidence'].add(guild_id)

    async for document in bot.gdb[DatabaseCollections.PROGRESSION].find({}):
        found['progression'][_guild_key(document[CommonFields.ID])] = document

    async for player in bot.mdb[DatabaseCollections.CHARACTERS].find({}):
        characters = player.get(CharacterFields.CHARACTERS) or {}
        for guild_id, character_id in (player.get(CharacterFields.ACTIVE_CHARACTERS) or {}).items():
            attributes = (characters.get(character_id) or {}).get(CharacterFields.ATTRIBUTES) or {}
            if legacy_amount(attributes.get(CharacterFields.EXPERIENCE)):
                found['evidence'].add(_guild_key(guild_id))
    return found


async def _create_tracks(context, found) -> set:
    """
    Decide which servers get an XP track, create it, and return the servers whose characters receive legacy XP.
    """
    bot = context.bot
    report = context.report
    xp_guilds = set()

    for guild_id in sorted(set(found['toggles']) | found['evidence'], key=str):
        toggle = found['toggles'].get(guild_id)
        if toggle is False:
            report.note(guild_id, f'No XP track: {REASON_TOGGLE_OFF}.')
            continue
        if toggle is None and guild_id not in found['evidence']:
            continue
        reason = REASON_TOGGLE_ON if toggle else REASON_EVIDENCE

        config = found['progression'].get(guild_id) or {}
        tracks = list(get_tracks(config))
        existing = find_track(config, LEGACY_KEY)
        if existing is not None:
            if is_derived(existing):
                report.note(guild_id, 'No XP carried over: the existing experience track is a calculated track.')
                continue
            xp_guilds.add(guild_id)
            if config.get(ProgressionFields.LEGACY_XP_TRACK) != LEGACY_KEY:
                report.note(guild_id, f'XP track kept: {REASON_EXISTING}.')
                await context.write(
                    bot.gdb, DatabaseCollections.PROGRESSION, {CommonFields.ID: guild_id},
                    {'$set': {ProgressionFields.LEGACY_XP_TRACK: LEGACY_KEY}}
                )
            continue
        if len(tracks) >= ProgressionLimits.MAX_TRACKS:
            report.note(guild_id, f'No XP track: {REASON_FULL}.')
            continue

        locale = await resolve_locale(bot=bot, guild_id=guild_id)
        track = build_experience_track(
            t(locale, 'progression-default-xp-name'), t(locale, 'progression-default-xp-abbr'), tracks
        )
        xp_guilds.add(guild_id)
        report.count(guild_id, 'XP track created')
        report.note(guild_id, f'XP track "{track[ProgressionFields.NAME]}" created: {reason}.')
        await context.write(
            bot.gdb, DatabaseCollections.PROGRESSION, {CommonFields.ID: guild_id},
            {'$set': {
                ProgressionFields.VERSION: ProgressionLimits.CONFIG_VERSION,
                ProgressionFields.TRACKS: tracks + [track],
                ProgressionFields.LEGACY_XP_TRACK: LEGACY_KEY,
                ProgressionFields.LEGACY_XP_REVIEW: True
            }},
            upsert=True
        )
    return xp_guilds


async def _convert_rewards(context, found, xp_guilds):
    bot = context.bot
    report = context.report

    for quest in found['quests']:
        guild_id = _guild_key(quest.get(QuestFields.GUILD_ID))
        if guild_id not in xp_guilds:
            continue
        updates = quest_reward_updates(quest)
        if not updates:
            continue
        report.count(guild_id, 'Quests with XP rewards converted')
        quest_id = quest.get(QuestFields.QUEST_ID)
        await context.write(
            bot.gdb, DatabaseCollections.QUESTS,
            {QuestFields.GUILD_ID: quest.get(QuestFields.GUILD_ID), QuestFields.QUEST_ID: quest_id},
            {'$set': updates}, cache_id=f'{quest.get(QuestFields.GUILD_ID)}:{quest_id}'
        )
        await context.invalidate(
            build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', DatabaseCollections.QUESTS),
            build_cache_key(
                bot.gdb.name, f'gm_quests:{guild_id}:{quest.get(QuestFields.GM)}', DatabaseCollections.QUESTS
            )
        )

    for guild_id, document in found['gm_rewards'].items():
        if guild_id not in xp_guilds or RewardFields.TRACKS in document:
            continue
        report.count(guild_id, 'GM rewards converted')
        await context.write(
            bot.gdb, DatabaseCollections.GM_REWARDS, {CommonFields.ID: document[CommonFields.ID]},
            {'$set': {f'{RewardFields.TRACKS}.{LEGACY_KEY}': legacy_amount(document[CharacterFields.EXPERIENCE])}}
        )

    for guild_id, document in found['roleplay'].items():
        rewards = document[RoleplayFields.REWARDS]
        if guild_id not in xp_guilds or RewardFields.TRACKS in rewards:
            continue
        report.count(guild_id, 'Roleplay rewards converted')
        await context.write(
            bot.gdb, DatabaseCollections.ROLEPLAY_CONFIG, {CommonFields.ID: document[CommonFields.ID]},
            {'$set': {
                f'{RoleplayFields.REWARDS}.{RewardFields.TRACKS}.{LEGACY_KEY}': legacy_amount(
                    rewards[RoleplayFields.XP]
                )
            }}
        )


async def _migrate_characters(context, xp_guilds):
    """
    Give each active character its legacy XP in the servers that got an XP track, and mark characters that have
    nothing left to decide.
    """
    bot = context.bot
    report = context.report
    scope = 'global'
    prefix = CharacterFields.CHARACTERS

    async for player in bot.mdb[DatabaseCollections.CHARACTERS].find({}):
        characters = player.get(CharacterFields.CHARACTERS) or {}
        active = {}
        for guild_id, character_id in (player.get(CharacterFields.ACTIVE_CHARACTERS) or {}).items():
            active.setdefault(character_id, []).append(guild_id)

        updates = {}
        for character_id, character in characters.items():
            attributes = (character or {}).get(CharacterFields.ATTRIBUTES)
            if not isinstance(attributes, dict) or attributes.get(CharacterFields.LEGACY_XP_RESOLVED):
                continue
            resolved_path = f'{prefix}.{character_id}.{CharacterFields.ATTRIBUTES}.{CharacterFields.LEGACY_XP_RESOLVED}'
            amount = legacy_amount(attributes.get(CharacterFields.EXPERIENCE))
            if not amount:
                updates[resolved_path] = True
                report.count(scope, 'Characters with no XP marked as resolved')
                continue

            stored = attributes.get(CharacterFields.TRACKS) or {}
            written = False
            for guild_id in active.get(character_id, []):
                if _guild_key(guild_id) not in xp_guilds:
                    continue
                if LEGACY_KEY in (stored.get(str(guild_id)) or {}):
                    continue
                updates[
                    f'{prefix}.{character_id}.{CharacterFields.ATTRIBUTES}.{CharacterFields.TRACKS}'
                    f'.{guild_id}.{LEGACY_KEY}'
                ] = amount
                report.count(_guild_key(guild_id), 'Active characters given their XP')
                written = True
            if written:
                updates[resolved_path] = True
                report.count(scope, 'Characters migrated')
            else:
                report.count(scope, 'Characters left pending (the player chooses on activation)')

        if updates:
            await context.write(
                bot.mdb, DatabaseCollections.CHARACTERS, {CommonFields.ID: player[CommonFields.ID]},
                {'$set': updates}
            )


async def migrate_experience_to_tracks(context):
    """
    Migration step 1. Turns the old per-server experience toggle into a progression track, converts saved XP
    rewards, and carries each active character's XP into the servers that used it. Old fields are left in place.
    """
    found = await _collect(context)
    xp_guilds = await _create_tracks(context, found)
    await _convert_rewards(context, found, xp_guilds)
    await _migrate_characters(context, xp_guilds)
