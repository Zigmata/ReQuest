import datetime
import logging
from datetime import timezone

import discord
from discord.ext import commands
from discord.ext.commands import Cog
from pymongo import ReturnDocument

from discord.ui import LayoutView, Container, TextDisplay
from titlecase import titlecase

from ReQuest.ui.common.enums import ScheduleType, RoleplayMode, DayOfWeek, RoleplayNotificationMode
from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, RoleplayFields, DatabaseCollections, CommonFields, DisplayLimits,
    RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS
)
from ReQuest.utilities.character import batch_update_character
from ReQuest.utilities.containers import get_container_name
from ReQuest.utilities.currency import consolidate_currency_totals, format_consolidated_totals
from ReQuest.utilities.db_cache import get_cached_data
from ReQuest.utilities.discord_utils import escape_markdown, get_guild_channel, truncate_text
from ReQuest.utilities.exceptions import log_exception
from ReQuest.utilities.localizer import t, resolve_locale
from ReQuest.utilities.progression import format_award_lines
from ReQuest.utilities.progression_config import get_progression_config
from ReQuest.utilities.rewards import payload_from_document, resolve_payout

logger = logging.getLogger(__name__)


class Roleplay(Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()
        self.bot = bot

    @staticmethod
    def _get_cycle_key(config, now: datetime.datetime):
        """
        Calculates the current cycle key for Scheduled mode based on the reset time.
        """
        reset_time = config.get(RoleplayFields.RESET_TIME, 0)

        reset_time_today = now.replace(hour=reset_time, minute=0, second=0, microsecond=0)

        if now < reset_time_today:
            target_date = now - datetime.timedelta(days=1)
        else:
            target_date = now

        reset_period = config.get(RoleplayFields.RESET_PERIOD, ScheduleType.HOURLY.value)

        if reset_period == ScheduleType.HOURLY.value:
            return now.strftime('%Y-%m-%d-%H')
        elif reset_period == ScheduleType.WEEKLY.value:
            reset_day_str = config.get(RoleplayFields.RESET_DAY, DayOfWeek.MONDAY.value).lower()
            days = [d.value for d in DayOfWeek]
            target_weekday = days.index(reset_day_str) if reset_day_str in days else 0

            current_weekday = target_date.weekday()

            diff = (current_weekday - target_weekday) % 7
            cycle_start = target_date - datetime.timedelta(days=diff)
            return f"weekly-{cycle_start.strftime('%Y-%m-%d')}"
        else:
            return target_date.strftime('%Y-%m-%d')

    @staticmethod
    def _get_next_reset(config, now: datetime.datetime) -> datetime.datetime:
        """
        Calculates when the current Scheduled mode cycle ends, matching the boundaries used by _get_cycle_key.
        """
        reset_period = config.get(RoleplayFields.RESET_PERIOD, ScheduleType.HOURLY.value)

        if reset_period == ScheduleType.HOURLY.value:
            return now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)

        reset_time = config.get(RoleplayFields.RESET_TIME, 0)
        candidate = now.replace(hour=reset_time, minute=0, second=0, microsecond=0)

        if reset_period == ScheduleType.WEEKLY.value:
            reset_day_str = config.get(RoleplayFields.RESET_DAY, DayOfWeek.MONDAY.value).lower()
            days = [d.value for d in DayOfWeek]
            target_weekday = days.index(reset_day_str) if reset_day_str in days else 0
            candidate += datetime.timedelta(days=(target_weekday - now.weekday()) % 7)
            if candidate <= now:
                candidate += datetime.timedelta(days=7)
        elif candidate <= now:
            candidate += datetime.timedelta(days=1)

        return candidate

    @staticmethod
    def build_reward_notification_text(locale, user_mention, character_name, location_name,
                                       progression_lines=None, items=None, currency=None, currency_config=None,
                                       next_reset: datetime.datetime | None = None) -> str:
        """
        Builds the text of a roleplay reward notification. progression_lines are the already formatted
        progression changes, one per line.
        """
        lines = [
            t(locale, 'player-rp-reward-title'),
            t(locale, 'player-rp-reward-recipient',
              userMention=user_mention, characterName=escape_markdown(character_name))
        ]

        if progression_lines:
            lines.append(t(locale, 'progression-rp-reward-progression'))
            lines.extend(f'- {escape_markdown(line)}' for line in progression_lines)

        if items:
            lines.append(t(locale, 'player-rp-reward-items', location=escape_markdown(location_name)))
            lines.extend(f'- {escape_markdown(titlecase(name))}: {quantity}' for name, quantity in items.items())

        if currency:
            consolidated = consolidate_currency_totals(currency, currency_config)
            lines.append(t(locale, 'player-rp-reward-currency'))
            lines.extend(f'- {line}' for line in format_consolidated_totals(consolidated, currency_config))

        if next_reset:
            timestamp = int(next_reset.timestamp())
            lines.append(t(locale, 'player-rp-reward-next-reset',
                           time=f'<t:{timestamp}:f>', relative=f'<t:{timestamp}:R>'))

        return truncate_text('\n'.join(lines), DisplayLimits.TEXT_DISPLAY_MAX)

    async def _send_reward_notification(self, message: discord.Message, rp_config: dict, character: dict,
                                        award_result, items: dict, currency: dict, currency_config: dict | None,
                                        now: datetime.datetime, progression_config: dict | None = None):
        notification_mode = rp_config.get(RoleplayFields.NOTIFICATION_MODE, RoleplayNotificationMode.DISABLED.value)
        notify_in_channel = notification_mode in (
            RoleplayNotificationMode.CHANNEL.value, RoleplayNotificationMode.BOTH.value
        )
        notify_in_log = notification_mode in (RoleplayNotificationMode.LOG.value, RoleplayNotificationMode.BOTH.value)

        guild = message.guild
        log_channel = None
        if notify_in_log:
            channel_id = rp_config.get(RoleplayFields.NOTIFICATION_CHANNEL)
            log_channel = get_guild_channel(guild, channel_id)
            if not log_channel:
                logger.warning(f'RP reward notification channel {channel_id} not found in guild {guild.id}.')

        if not notify_in_channel and not log_channel:
            return

        locale = await resolve_locale(bot=self.bot, guild_id=guild.id)
        next_reset = None
        if rp_config.get(RoleplayFields.MODE, RoleplayMode.SCHEDULED.value) == RoleplayMode.SCHEDULED.value:
            next_reset = self._get_next_reset(rp_config.get(RoleplayFields.CONFIG, {}), now)

        def lines_for(include_hidden):
            if award_result is None:
                return None
            return format_award_lines(locale, progression_config, award_result, include_hidden=include_hidden)

        def text_for(progression_lines):
            return self.build_reward_notification_text(
                locale=locale,
                user_mention=message.author.mention,
                character_name=character.get(CharacterFields.NAME, t(locale, 'common-label-unknown')),
                location_name=get_container_name(character, None, locale),
                progression_lines=progression_lines,
                items=items,
                currency=currency,
                currency_config=currency_config,
                next_reset=next_reset
            )

        visible_lines = lines_for(False)
        if notify_in_channel and not (visible_lines or items or currency):
            notify_in_channel = False

        if notify_in_channel:
            timeout = rp_config.get(RoleplayFields.NOTIFICATION_TIMEOUT, RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS)
            bot_member = guild.me or guild.get_member(self.bot.user.id)
            can_reply = bool(bot_member) and message.channel.permissions_for(bot_member).read_message_history
            try:
                await message.channel.send(
                    view=self._build_notification_view(text_for(visible_lines)),
                    reference=message if can_reply else None,
                    allowed_mentions=discord.AllowedMentions.none(),
                    delete_after=timeout if timeout and timeout > 0 else None
                )
            except discord.HTTPException as e:
                logger.warning(f'Failed to send RP reward notification in channel {message.channel.id}: {e}')

        if log_channel:
            try:
                await log_channel.send(
                    view=self._build_notification_view(text_for(lines_for(True))),
                    allowed_mentions=discord.AllowedMentions.none()
                )
            except discord.HTTPException as e:
                logger.warning(f'Failed to send RP reward notification in channel {log_channel.id}: {e}')

    @staticmethod
    def _build_notification_view(text: str) -> LayoutView:
        view = LayoutView(timeout=None)
        container = Container()
        container.add_item(TextDisplay(text))
        view.add_item(container)
        return view

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return

        try:
            bot = self.bot
            guild_id = message.guild.id
            user_id = message.author.id

            rp_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
                query={'_id': guild_id}
            )
            if not rp_config:
                logger.debug(f'No roleplay configuration found for guild {guild_id}.')
                return
            rp_settings = rp_config.get(RoleplayFields.CONFIG, {})

            if not rp_config or not rp_config.get(RoleplayFields.ENABLED):
                logger.debug(f'Roleplay not enabled in guild {guild_id}.')
                return

            allowed_channels = rp_config.get(RoleplayFields.CHANNELS, [])

            # Check if message is in an allowed channel
            # For threads, check if the parent channel is allowed
            channel_to_check = message.channel
            if isinstance(message.channel, discord.Thread):
                channel_to_check = message.channel.parent

            if not channel_to_check or str(channel_to_check.id) not in allowed_channels:
                logger.debug(f'Message in channel {message.channel.id} not in allowed RP channels.')
                return

            min_length = rp_settings.get(RoleplayFields.MIN_LENGTH, 0)
            if len(message.content) < min_length:
                logger.debug(f'Message length {len(message.content)} is below minimum {min_length}.')
                return

            character_data = await get_cached_data(
                bot=bot,
                mongo_database=bot.mdb,
                collection_name=DatabaseCollections.CHARACTERS,
                query={'_id': user_id}
            )

            if not character_data or str(guild_id) not in character_data.get(CharacterFields.ACTIVE_CHARACTERS, {}):
                logger.debug(f'User {user_id} has no active character in guild {guild_id}.')
                return

            active_char_id = character_data[CharacterFields.ACTIVE_CHARACTERS][str(guild_id)]

            mode = rp_config.get(RoleplayFields.MODE, RoleplayMode.SCHEDULED.value)
            config_data = rp_config.get(RoleplayFields.CONFIG, {})

            cooldown_time = int(config_data.get(RoleplayFields.COOLDOWN, 20))

            cooldown_state_key = f"rp:{guild_id}:{user_id}:cooldown"
            if await bot.rdb.exists(cooldown_state_key):
                logger.debug(f'User {user_id} is on cooldown in guild {guild_id}.')
                return

            if cooldown_time > 0:
                await bot.rdb.set(cooldown_state_key, "1", ex=cooldown_time)

            collection = bot.gdb[DatabaseCollections.ROLEPLAY_DATA]
            db_key = f"{guild_id}:{user_id}"

            trigger_reward = False
            reset_count = False

            now = datetime.datetime.now(timezone.utc)

            if mode == RoleplayMode.SCHEDULED.value:
                current_cycle = self._get_cycle_key(config_data, now)

                result = await collection.find_one_and_update(
                    {'_id': db_key, 'last_reset': {'$ne': current_cycle}},
                    {
                        '$set': {
                            'message_count': 1,
                            'last_reset': current_cycle,
                            'claimed': False
                        }
                    },
                    upsert=False,
                    return_document=ReturnDocument.AFTER
                )

                if result:
                    current_count = 1
                    claimed = False
                else:
                    result = await collection.find_one_and_update(
                        {'_id': db_key},
                        {
                            '$inc': {'message_count': 1},
                            '$setOnInsert': {'last_reset': current_cycle, 'claimed': False}
                        },
                        upsert=True,
                        return_document=ReturnDocument.AFTER
                    )
                    current_count = result.get('message_count', 1)
                    claimed = result.get('claimed', False)

                threshold = int(config_data.get(RoleplayFields.THRESHOLD, 20))
                if current_count >= threshold and not claimed:
                    trigger_reward = True

                    await collection.update_one(
                        {'_id': db_key},
                        {'$set': {'claimed': True}}
                    )

            else:
                frequency = int(config_data.get(RoleplayFields.FREQUENCY, 5))

                result = await collection.find_one_and_update(
                    {'_id': db_key},
                    {'$inc': {'message_count': 1}},
                    upsert=True,
                    return_document=ReturnDocument.AFTER
                )
                current_count = result.get('message_count', 1)

                if current_count >= frequency:
                    trigger_reward = True
                    reset_count = True

            if trigger_reward:
                if reset_count:
                    await collection.update_one(
                        {'_id': db_key},
                        {'$set': {'message_count': 0}}
                    )

                saved = payload_from_document(rp_config.get(RoleplayFields.REWARDS))

                currency_config = None
                if saved.currency or saved.items:
                    currency_config = await get_cached_data(
                        bot=bot,
                        mongo_database=bot.gdb,
                        collection_name=DatabaseCollections.CURRENCY,
                        query={CommonFields.ID: guild_id}
                    )
                items, currency, dropped = resolve_payout(saved.items, saved.currency, currency_config)
                if dropped:
                    logger.warning(f'Skipping unknown RP reward currencies in guild {guild_id}: {", ".join(dropped)}')

                progression_config = None
                if saved.tracks:
                    progression_config = await get_progression_config(bot, guild_id)

                if not (saved.tracks or items or currency):
                    return

                award_result = await batch_update_character(
                    bot, user_id, active_char_id,
                    items=items or None,
                    currency=currency or None,
                    tracks=saved.tracks or None,
                    currency_config=currency_config,
                    progression_config=progression_config,
                    guild_id=guild_id,
                    source=AwardSource.ROLEPLAY
                )

                if not (items or currency or (award_result is not None and award_result.changed)):
                    return

                await self._send_reward_notification(
                    message=message,
                    rp_config=rp_config,
                    character=character_data.get(CharacterFields.CHARACTERS, {}).get(active_char_id, {}),
                    award_result=award_result,
                    items=items,
                    currency=currency,
                    currency_config=currency_config,
                    now=now,
                    progression_config=progression_config
                )

        except Exception as e:
            await log_exception(e)


async def setup(bot):
    await bot.add_cog(Roleplay(bot))
