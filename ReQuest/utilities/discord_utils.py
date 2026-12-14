import inspect
import logging
import re
from urllib.parse import urlparse

import discord

from ReQuest.utilities.exceptions import UserFeedbackError

logger = logging.getLogger(__name__)

__all__ = [
    'add_list_fields',
    'attempt_delete',
    'check_role_hierarchy',
    'edit_or_resend',
    'group_lines',
    'strip_id',
    'truncate_text',
    'escape_markdown',
    'get_guild_member',
    'get_quest_boards',
    'get_quest_post_channel',
    'is_valid_image_url',
    'merge_pending_quest_edits',
    'resolve_quest_board',
    'sanitize_quest_image_urls',
    'setup_view',
]


IMAGE_URL_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.webp')


def is_valid_image_url(url: str) -> bool:
    """
    Validate a direct image URL: well-formed http(s) with a recognized image extension.
    """
    if not url:
        return False
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return False
    return parsed.path.lower().endswith(IMAGE_URL_EXTENSIONS)


def _redact_url_for_logging(value) -> str:
    """Strip query/fragment (which may carry tokens or signed-URL params) and truncate for safe logging."""
    if not isinstance(value, str):
        return repr(value)[:120]
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return repr(value[:120])
    if parsed.scheme and parsed.netloc:
        redacted = f'{parsed.scheme}://{parsed.netloc}{parsed.path}'
        if parsed.query or parsed.fragment:
            redacted += '?<redacted>'
        return redacted[:200]
    return repr(value[:120])


def merge_pending_quest_edits(quest: dict) -> dict:
    """
    Returns a copy of the quest as it would look once its unpublished edits are published.
    """
    from ReQuest.utilities.constants import QuestFields

    merged = {**quest, **(quest.get(QuestFields.PENDING_EDITS) or {})}
    merged.pop(QuestFields.PENDING_EDITS, None)
    return merged


async def get_quest_boards(bot, guild_id) -> list:
    """
    Returns the guild's configured quest board channels, leaving out any that have been deleted.
    """
    from ReQuest.utilities.constants import CommonFields, ConfigFields, DatabaseCollections
    from ReQuest.utilities.db_cache import get_cached_data

    config = await get_cached_data(
        bot=bot,
        mongo_database=bot.gdb,
        collection_name=DatabaseCollections.QUEST_CHANNEL,
        query={CommonFields.ID: guild_id}
    )
    channel_ids = (config or {}).get(ConfigFields.QUEST_CHANNELS) or []
    return [channel for channel_id in channel_ids if (channel := bot.get_channel(channel_id))]


def get_quest_post_channel(bot, quest: dict):
    """
    Returns the channel a quest is posted in, or None if it has no channel or the channel was deleted.
    """
    from ReQuest.utilities.constants import QuestFields

    channel_id = quest.get(QuestFields.CHANNEL_ID)
    return bot.get_channel(channel_id) if channel_id else None


def resolve_quest_board(bot, quest: dict, boards: list):
    """
    Returns the channel a quest will be posted in the next time it is published: the GM's choice, else the
    channel it is already posted in, else the only configured board. Returns None if the GM has to choose.

    :param bot: The bot client
    :param quest: The quest record, including any pending edits
    :param boards: The configured quest board channels
    """
    from ReQuest.utilities.constants import QuestFields, QuestStatus

    boards_by_id = {board.id: board for board in boards}
    if quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED) == QuestStatus.DRAFT:
        chosen = boards_by_id.get(quest.get(QuestFields.CHANNEL_ID))
    else:
        staged_id = (quest.get(QuestFields.PENDING_EDITS) or {}).get(QuestFields.CHANNEL_ID)
        chosen = boards_by_id.get(staged_id) or get_quest_post_channel(bot, quest)
    return chosen or (boards[0] if len(boards) == 1 else None)


async def sanitize_quest_image_urls(bot, quest: dict) -> bool:
    """
    Blank out malformed image URLs on a quest so renders don't crash, and persist the
    cleanup to the DB/cache so the bad value doesn't resurface on future loads.

    Returns True if any field was blanked.
    """
    from ReQuest.utilities.constants import QuestFields, DatabaseCollections
    from ReQuest.utilities.db_cache import build_cache_key, invalidate_cache_key

    guild_id = quest.get(QuestFields.GUILD_ID)
    quest_id = quest.get(QuestFields.QUEST_ID)
    updates = {}
    for field in (QuestFields.IMAGE_URL, QuestFields.LARGE_IMAGE_URL):
        value = quest.get(field)
        if value and not is_valid_image_url(value):
            logger.warning(
                f'Clearing malformed quest image URL guild={guild_id} quest={quest_id} '
                f'field={field} value={_redact_url_for_logging(value)}'
            )
            quest[field] = None
            updates[field] = None

    if not updates:
        return False

    if not guild_id or not quest_id:
        logger.warning(f'Skipping DB cleanup — missing identifiers guild={guild_id!r} quest={quest_id!r}')
        return True

    try:
        collection = bot.gdb[DatabaseCollections.QUESTS]
        result = await collection.update_one(
            {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
            {'$set': updates},
            upsert=False,
        )
        if result.matched_count == 0:
            logger.warning(f'Sanitize found no quest doc to clean guild={guild_id} quest={quest_id}')
    except Exception:
        logger.exception(f'Failed to persist sanitized quest image URLs for {guild_id}:{quest_id}')

    # Always invalidate caches — the malformed value may be living in Redis regardless of whether
    # the DB update matched. Deleting a missing key is a no-op.
    keys_to_invalidate = [
        build_cache_key(bot.gdb.name, f'{guild_id}:{quest_id}', DatabaseCollections.QUESTS),
        build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', DatabaseCollections.QUESTS),
    ]
    gm_id = quest.get(QuestFields.GM)
    if gm_id:
        keys_to_invalidate.append(
            build_cache_key(bot.gdb.name, f'gm_quests:{guild_id}:{gm_id}', DatabaseCollections.QUESTS)
        )
    for cache_key in keys_to_invalidate:
        await invalidate_cache_key(bot, cache_key, session=None)

    return True


async def attempt_delete(message: discord.Message | discord.PartialMessage):
    """
    Attempts to delete a message
    """
    try:
        await message.delete()
    except discord.NotFound:
        logger.debug(f'attempt_delete: message {getattr(message, "id", "?")} already deleted.')
    except discord.HTTPException as e:
        logger.error(f'HTTPException while deleting message: {e}')
    except Exception as e:
        logger.error(f'Unexpected error while deleting message: {e}')


async def edit_or_resend(channel, message_id: int, **send_kwargs) -> tuple[int, bool]:
    """
    Edit the message at message_id in channel with send_kwargs. If the message is
    gone, send a fresh one.
    """
    message = channel.get_partial_message(message_id)
    try:
        await message.edit(**send_kwargs)
        return message_id, False
    except discord.NotFound as e:
        logger.warning(
            f'edit_or_resend: message {message_id} in channel {getattr(channel, "id", "?")} '
            f'was not found ({e}); resending.'
        )
        new_message = await channel.send(**send_kwargs)
        return new_message.id, True


def check_role_hierarchy(guild: discord.Guild, role: discord.Role):
    """Raises UserFeedbackError if the bot cannot manage the given role due to hierarchy."""
    bot_top_role = guild.me.top_role
    if role >= bot_top_role:
        raise UserFeedbackError(
            message_id='gm-error-role-hierarchy',
            roleName=role.name,
            roleId=str(role.id)
        )


def strip_id(mention: str) -> int:
    """
    Strips a mention string to extract the ID as an integer.

    :param mention: The mention string (e.g., '<@!123456789012345678>')

    :return: The extracted ID as an integer
    """
    stripped_mention = re.sub(r'[<>#!@&]', '', mention)
    parsed_id = int(stripped_mention)
    return parsed_id


def get_guild_channel(guild: discord.Guild, channel_id):
    """
    Returns the cached guild channel for a stored channel ID, or None if the ID is missing, malformed, or not found.
    """
    try:
        return guild.get_channel(int(channel_id))
    except (TypeError, ValueError):
        return None


def truncate_text(text: str, max_length: int) -> str:
    """Truncates text to max_length, appending '...' if truncated."""
    if not text:
        return ''
    if max_length < 4:
        return text[:max(max_length, 0)]
    if len(text) <= max_length:
        return text
    return text[:max_length - 3] + '...'


def group_lines(lines: list[str], max_length: int) -> list[str]:
    """
    Joins lines into as few newline-separated blocks as possible, keeping the lines in order and whole.

    :param lines: The lines to join, each no longer than max_length
    :param max_length: The maximum length of each block

    :return: A list of blocks, or an empty list if there are no lines
    """
    blocks = []
    for line in lines:
        if blocks and len(blocks[-1]) + 1 + len(line) <= max_length:
            blocks[-1] += f'\n{line}'
        else:
            blocks.append(line)
    return blocks


def add_list_fields(embed: discord.Embed, name: str, lines: list[str], empty_text: str, inline: bool = False,
                    max_fields: int = 4) -> None:
    """
    Adds a list to an embed, continuing into further fields when it is too long for one. A list too long for
    max_fields is cut off after the last line that fits, and ends with '...'.

    :param embed: The embed to add the list to
    :param name: The name of the first field; any further fields are unnamed
    :param lines: The lines of the list
    :param empty_text: The text to show if there are no lines
    :param inline: Whether the fields are displayed inline
    :param max_fields: The maximum number of fields to add
    """
    from ReQuest.utilities.constants import DiscordLimits

    marker = '\n...'
    limit = DiscordLimits.EMBED_FIELD_VALUE - len(marker)
    blocks = group_lines([truncate_text(line, limit) for line in lines], limit) or [empty_text]
    if len(blocks) > max_fields:
        blocks = blocks[:max_fields]
        blocks[-1] += marker
    for index, block in enumerate(blocks):
        field_name = name[:DiscordLimits.EMBED_FIELD_NAME] if index == 0 else '\u200b'
        embed.add_field(name=field_name, value=block, inline=inline)


def escape_markdown(text: str) -> str:
    """
    Escapes Discord markdown special characters in text.

    :param text: The text to escape

    :return: Text with markdown characters escaped
    """
    if not text:
        return text
    text = text.replace('\\', '\\\\')
    for char in ('*', '_', '~', '`', '|', '>', '[', ']', '(', ')'):
        text = text.replace(char, f'\\{char}')
    return text


async def setup_view(view, interaction: discord.Interaction):
    """
    Dynamically sets up a view by inspecting its setup method for required parameters.
    Resolves and propagates the user's locale to the view before calling setup().
    """
    from ReQuest.utilities.localizer import resolve_locale

    locale = await resolve_locale(interaction)
    view.locale = locale

    setup_function = view.setup
    sig = inspect.signature(setup_function)
    params = sig.parameters

    kwargs = {}
    if 'bot' in params:
        kwargs['bot'] = interaction.client
    if 'user' in params:
        kwargs['user'] = interaction.user
    if 'guild' in params:
        kwargs['guild'] = interaction.guild
    if 'interaction' in params:
        kwargs['interaction'] = interaction

    await setup_function(**kwargs)


async def get_guild_member(guild: discord.Guild, user_id: int) -> discord.Member | None:
    """
    Retrieves a guild member object, chunking the guild if it is not cached already.

    :param guild: The Discord guild object
    :param user_id: The user ID

    :return: discord.Member object or None if not found
    """
    if not guild.chunked:
        await guild.chunk()

    member = guild.get_member(user_id)
    return member
