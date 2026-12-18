from ReQuest.utilities.constants import DatabaseCollections, DiscordLimits, QuestFields
from ReQuest.utilities.db_cache import build_cache_key
from ReQuest.utilities.localizer import resolve_locale, t

STEP_NAME = 'Move quest restrictions into quest descriptions'
LEGACY = QuestFields.LEGACY_RESTRICTIONS
LIMIT = DiscordLimits.TEXT_DISPLAY_CONTENT


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ''


def fold_restrictions(description, restrictions, label: str) -> tuple:
    """
    Append restriction text to a description under a label. Returns the new description and whether the
    original description had to be trimmed to keep the result within Discord's limit.
    """
    description = description if isinstance(description, str) else ''
    restrictions = _text(restrictions)
    if not restrictions:
        return description, False
    suffix = f'{label} {restrictions}'[:LIMIT]
    if not description.strip():
        return suffix, False
    room = LIMIT - len(suffix) - 2
    trimmed = len(description) > room
    return f'{description[:max(room, 0)]}\n\n{suffix}'[:LIMIT], trimmed


def restriction_updates(quest: dict, label: str) -> tuple:
    """
    Merges the legacy "restriction" field into the description, in order to migrate to the newer "requirements" system.
    """
    live_restrictions = _text(quest.get(LEGACY))
    pending = quest.get(QuestFields.PENDING_EDITS)
    pending = dict(pending) if isinstance(pending, dict) else {}
    if not live_restrictions and LEGACY not in pending:
        return None, False, False, False

    set_fields, unset_fields = {}, {}
    old_description = quest.get(QuestFields.DESCRIPTION)
    new_description, trimmed = fold_restrictions(old_description, live_restrictions, label)
    if live_restrictions:
        set_fields[QuestFields.DESCRIPTION] = new_description
    if LEGACY in quest:
        unset_fields[LEGACY] = ''

    staged_changed = False
    if LEGACY in pending or (QuestFields.DESCRIPTION in pending and live_restrictions):
        effective = pending.get(LEGACY, live_restrictions)
        staged_description, staged_trimmed = fold_restrictions(
            pending.get(QuestFields.DESCRIPTION, old_description), effective, label
        )
        trimmed = trimmed or staged_trimmed
        pending.pop(LEGACY, None)
        if staged_description == new_description:
            pending.pop(QuestFields.DESCRIPTION, None)
        else:
            pending[QuestFields.DESCRIPTION] = staged_description
        staged_changed = True
        if pending:
            set_fields[QuestFields.PENDING_EDITS] = pending
        else:
            unset_fields[QuestFields.PENDING_EDITS] = ''

    update = {}
    if set_fields:
        update['$set'] = set_fields
    if unset_fields:
        update['$unset'] = unset_fields
    return update or None, bool(live_restrictions), staged_changed, trimmed


async def fold_quest_restrictions(context):
    """
    Removes the restrictions field from every quest, appending it to the existing description field.
    """
    bot = context.bot
    report = context.report
    labels = {}

    async for quest in bot.gdb[DatabaseCollections.QUESTS].find({}):
        guild_id = quest.get(QuestFields.GUILD_ID)
        if guild_id not in labels:
            locale = await resolve_locale(bot=bot, guild_id=guild_id)
            labels[guild_id] = t(locale, 'common-embed-label-party-restrictions')
        update, published, staged, trimmed = restriction_updates(quest, labels[guild_id])
        if update is None:
            continue

        quest_id = quest.get(QuestFields.QUEST_ID)
        if published:
            report.count(guild_id, 'Quests with restrictions moved into the description')
        if staged:
            report.count(guild_id, 'Quests with unpublished edits updated')
        if trimmed:
            report.note(guild_id, f'Quest {quest_id} ("{quest.get(QuestFields.TITLE, "")}"): the description '
                                  f'was trimmed to fit the restrictions within {LIMIT} characters')
        await context.write(
            bot.gdb, DatabaseCollections.QUESTS,
            {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
            update, cache_id=f'{guild_id}:{quest_id}'
        )
        await context.invalidate(
            build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', DatabaseCollections.QUESTS),
            build_cache_key(bot.gdb.name, f'gm_quests:{guild_id}:{quest.get(QuestFields.GM)}',
                            DatabaseCollections.QUESTS)
        )
