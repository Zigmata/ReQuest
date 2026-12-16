import copy

from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, CommonFields, DatabaseCollections, ProgressionFields
)
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data
from ReQuest.utilities.exceptions import UserFeedbackError
from ReQuest.utilities.progression import apply_track_changes, find_track, is_derived


def legacy_xp_track(config):
    """
    Return the track that receives legacy XP in a server, or None when the server has none: it never used XP,
    or the track has since been deleted or turned into a calculated track.
    """
    key = (config or {}).get(ProgressionFields.LEGACY_XP_TRACK)
    if not key:
        return None
    track = find_track(config, key)
    if track is None or is_derived(track):
        return None
    return track


def pending_legacy_xp(character) -> int:
    """
    Return the legacy XP a character still has to place, or 0 when there is none or the choice has been made.
    """
    attributes = (character or {}).get(CharacterFields.ATTRIBUTES) or {}
    if attributes.get(CharacterFields.LEGACY_XP_RESOLVED):
        return 0
    amount = attributes.get(CharacterFields.EXPERIENCE)
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return 0
    return int(amount)


def _character_path(character_id, *parts) -> str:
    return '.'.join([CharacterFields.CHARACTERS, character_id, CharacterFields.ATTRIBUTES, *map(str, parts)])


async def _resolve(bot, player_id, guild_id, character_id, updates: dict, activate: bool):
    updates = dict(updates)
    updates[_character_path(character_id, CharacterFields.LEGACY_XP_RESOLVED)] = True
    if activate:
        updates[f'{CharacterFields.ACTIVE_CHARACTERS}.{guild_id}'] = character_id
    result = await update_cached_data(
        bot=bot,
        mongo_database=bot.mdb,
        collection_name=DatabaseCollections.CHARACTERS,
        query={
            CommonFields.ID: player_id,
            f'{CharacterFields.CHARACTERS}.{character_id}': {'$exists': True},
            _character_path(character_id, CharacterFields.LEGACY_XP_RESOLVED): {'$ne': True}
        },
        update_data={'$set': updates},
        cache_id=player_id,
        upsert=False
    )
    if result.matched_count == 0:
        raise UserFeedbackError(message_id='progression-legacy-error-already-resolved')


async def _load_pending(bot, player_id, character_id):
    player = await get_cached_data(
        bot=bot,
        mongo_database=bot.mdb,
        collection_name=DatabaseCollections.CHARACTERS,
        query={CommonFields.ID: player_id}
    )
    character = ((player or {}).get(CharacterFields.CHARACTERS) or {}).get(character_id)
    if not character:
        raise UserFeedbackError(message_id='error-character-not-found')
    amount = pending_legacy_xp(character)
    if not amount:
        raise UserFeedbackError(message_id='progression-legacy-error-already-resolved')
    return character, amount


async def apply_legacy_xp(bot, player_id, guild_id, character_id, config, activate: bool = False):
    """
    Add a character's legacy XP to this server's legacy track, mark the choice as made and, when asked,
    activate the character. All of it is one guarded document update, so the XP can only be placed once.

    Returns the legacy amount and the AwardResult describing the change.
    """
    track = legacy_xp_track(config)
    if track is None:
        raise UserFeedbackError(message_id='progression-legacy-error-no-track')
    character, amount = await _load_pending(bot, player_id, character_id)

    key = track[ProgressionFields.KEY]
    working_copy = copy.deepcopy(character)
    award_result = apply_track_changes(
        config, working_copy, guild_id, {key: amount}, AwardSource.GM, admin_bypass=True
    )
    stored = working_copy[CharacterFields.ATTRIBUTES].get(CharacterFields.TRACKS, {}).get(str(guild_id), {})
    updates = {}
    if key in stored:
        updates[_character_path(character_id, CharacterFields.TRACKS, guild_id, key)] = stored[key]
    await _resolve(bot, player_id, guild_id, character_id, updates, activate)
    return amount, award_result


async def remove_legacy_xp(bot, player_id, guild_id, character_id, activate: bool = False) -> int:
    """
    Give up a character's legacy XP for good: mark the choice as made and, when asked, activate the character.
    Returns the amount given up.
    """
    _, amount = await _load_pending(bot, player_id, character_id)
    await _resolve(bot, player_id, guild_id, character_id, {}, activate)
    return amount
