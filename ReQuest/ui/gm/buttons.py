import asyncio
import logging

import discord
from discord import ButtonStyle
from discord.ui import Button

from ReQuest.ui.common.modals import ConfirmModal
from ReQuest.ui.gm import modals
from ReQuest.ui.common.enums import RewardType
from ReQuest.utilities.constants import (QuestFields, QuestStatus, ConfigFields, CommonFields, DatabaseCollections,
                                         DiscordLimits)
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE, resolve_locale
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data, delete_cached_data, build_cache_key
from ReQuest.utilities.discord_utils import (
    setup_view, strip_id, attempt_delete, edit_or_resend, get_guild_member, check_role_hierarchy,
    merge_pending_quest_edits
)
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError

logger = logging.getLogger(__name__)


class CreateQuestButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-create')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.success,
            custom_id='create_quest_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            modal = modals.CreateQuestModal(self.calling_view)
            await interaction.response.send_modal(modal)
        except Exception as e:
            await log_exception(e, interaction)


class EditQuestButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-edit-details')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.primary,
            custom_id='edit_quest_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            from ReQuest.ui.gm.views import EditQuestView
            view = EditQuestView(self.calling_view.selected_quest)
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class EditQuestDetailsComboButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-edit-details-modal')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.primary,
            custom_id='edit_quest_details_combo_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            modal = modals.EditQuestDetailsComboModal(self.calling_view)
            await interaction.response.send_modal(modal)
        except Exception as e:
            await log_exception(e, interaction)


class EditQuestImagesComboButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-edit-images')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.primary,
            custom_id='edit_quest_images_combo_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            modal = modals.EditQuestImagesComboModal(self.calling_view)
            await interaction.response.send_modal(modal)
        except Exception as e:
            await log_exception(e, interaction)


class PublishQuestButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        quest = calling_view.quest
        status = quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED)
        if status == QuestStatus.DRAFT:
            label = t(locale, 'gm-btn-publish')
        else:
            label = t(locale, 'gm-btn-update-post')
        super().__init__(
            label=label[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.success,
            custom_id='publish_quest_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            guild = interaction.guild
            guild_id = self.calling_view.quest[QuestFields.GUILD_ID]
            quest_id = self.calling_view.quest[QuestFields.QUEST_ID]
            locale = getattr(self.calling_view, 'locale', DEFAULT_LOCALE)

            fresh_quest = await bot.gdb[DatabaseCollections.QUESTS].find_one(
                {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id}
            )
            if not fresh_quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')
            status = fresh_quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED)
            pending_edits = fresh_quest.get(QuestFields.PENDING_EDITS) or {}
            quest = merge_pending_quest_edits(fresh_quest)

            current_party_size = len(quest.get(QuestFields.PARTY) or [])
            if pending_edits.get(QuestFields.MAX_PARTY_SIZE, current_party_size) < current_party_size:
                raise UserFeedbackError(
                    message_id='gm-error-party-size-too-small',
                    currentSize=current_party_size
                )

            quest_channel_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_CHANNEL,
                query={CommonFields.ID: guild_id}
            )
            if not quest_channel_query:
                raise UserFeedbackError(
                    t(locale, 'gm-error-no-quest-channel'),
                    message_id='gm-error-no-quest-channel'
                )
            channel_id = strip_id(quest_channel_query[ConfigFields.QUEST_CHANNEL])
            quest_channel = bot.get_channel(channel_id)
            if not quest_channel:
                try:
                    quest_channel = await bot.fetch_channel(channel_id)
                except Exception:
                    raise UserFeedbackError(
                        t(locale, 'gm-error-no-quest-channel'),
                        message_id='gm-error-no-quest-channel'
                    )

            quest_role_mode_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_MODE,
                query={CommonFields.ID: guild_id}
            )
            quest_role_mode = (
                quest_role_mode_query.get(ConfigFields.QUEST_ROLE_MODE, 'temporary')
                if quest_role_mode_query else 'temporary'
            )

            new_role_id = quest.get(QuestFields.PARTY_ROLE_ID)
            role_name = quest.get(QuestFields.PARTY_ROLE_NAME)
            owns_party_role = (
                status != QuestStatus.DRAFT
                and fresh_quest.get(QuestFields.QUEST_ROLE_MODE, 'temporary') == 'temporary'
            )
            old_role_id = fresh_quest.get(QuestFields.PARTY_ROLE_ID) if owns_party_role else None

            if quest_role_mode == 'temporary' and role_name:
                forbidden_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.FORBIDDEN_ROLES,
                    query={CommonFields.ID: guild_id}
                )
                default_forbidden = ['everyone', 'administrator', 'game master', 'gm']
                custom_forbidden = []
                if forbidden_query:
                    custom_forbidden = [
                        n.lower() for n in forbidden_query.get(ConfigFields.FORBIDDEN_ROLES, [])
                    ]
                if role_name.lower() in default_forbidden or role_name.lower() in custom_forbidden:
                    raise UserFeedbackError(
                        message_id='gm-error-role-name-forbidden',
                        roleName=role_name
                    )

                existing_role = discord.utils.find(
                    lambda r: r.name.lower() == role_name.lower(), guild.roles
                )

                if existing_role and existing_role.id != old_role_id:
                    raise UserFeedbackError(
                        message_id='gm-error-role-name-exists',
                        roleName=role_name
                    )

                if old_role_id:
                    old_role = guild.get_role(old_role_id)
                    if old_role and old_role.name.lower() != role_name.lower():
                        await old_role.delete(reason=f'Quest {quest_id}: party role name changed')
                        new_role = await guild.create_role(
                            name=role_name,
                            reason=f'Party role for quest {quest_id}'
                        )
                        new_role_id = new_role.id
                    elif old_role:
                        new_role_id = old_role_id
                    else:
                        new_role = await guild.create_role(
                            name=role_name,
                            reason=f'Party role for quest {quest_id}'
                        )
                        new_role_id = new_role.id
                else:
                    new_role = await guild.create_role(
                        name=role_name,
                        reason=f'Party role for quest {quest_id}'
                    )
                    new_role_id = new_role.id
            elif quest_role_mode == 'temporary':
                old_role = guild.get_role(old_role_id) if old_role_id else None
                if old_role:
                    await old_role.delete(reason=f'Quest {quest_id}: party role removed')
                new_role_id = None

            wait_list_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_WAIT_LIST,
                query={CommonFields.ID: guild_id}
            )
            max_wait_list_size = (
                wait_list_query[ConfigFields.QUEST_WAIT_LIST]
                if wait_list_query else 0
            )

            updates = {
                **pending_edits,
                QuestFields.PARTY_ROLE_ID: new_role_id,
                QuestFields.QUEST_ROLE_MODE: quest_role_mode,
                QuestFields.MAX_WAIT_LIST_SIZE: max_wait_list_size,
            }
            if status == QuestStatus.DRAFT:
                updates[QuestFields.STATUS] = QuestStatus.PUBLISHED
            quest.update(updates)

            from ReQuest.ui.gm.views import QuestPostView, promote_from_wait_list, notify_promoted_players
            quest_view = QuestPostView(quest)

            if status == QuestStatus.DRAFT:
                await quest_view.setup(bot=bot)
                msg = await quest_channel.send(view=quest_view)
                updates[QuestFields.MESSAGE_ID] = msg.id
                quest[QuestFields.MESSAGE_ID] = msg.id

            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                update_data={'$set': updates, '$unset': {QuestFields.PENDING_EDITS: ''}},
                cache_id=f'{guild_id}:{quest_id}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            admin_key = build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', 'quests')
            await bot.rdb.delete(admin_key)
            gm_key = build_cache_key(
                bot.gdb.name, f'gm_quests:{guild_id}:{interaction.user.id}', 'quests'
            )
            await bot.rdb.delete(gm_key)

            if status != QuestStatus.DRAFT:
                promoted = await promote_from_wait_list(bot, guild_id, quest_id)
                roster = await bot.gdb[DatabaseCollections.QUESTS].find_one(
                    {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id}
                )
                if roster:
                    for field in (QuestFields.PARTY, QuestFields.WAIT_LIST):
                        if field in roster:
                            quest[field] = roster[field]
                await notify_promoted_players(bot, guild, quest, promoted)

                message_id = quest.get(QuestFields.MESSAGE_ID)
                if message_id:
                    await quest_view.setup(bot=bot)
                    new_message_id, was_resent = await edit_or_resend(
                        quest_channel, message_id, view=quest_view
                    )
                    if was_resent:
                        result = await update_cached_data(
                            bot=bot,
                            mongo_database=bot.gdb,
                            collection_name=DatabaseCollections.QUESTS,
                            query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                            update_data={'$set': {QuestFields.MESSAGE_ID: new_message_id}},
                            cache_id=f'{guild_id}:{quest_id}',
                            upsert=False
                        )
                        if result.matched_count == 0:
                            raise UserFeedbackError(message_id='gm-error-quest-not-found')
                        quest[QuestFields.MESSAGE_ID] = new_message_id

            self.calling_view.quest = dict(quest)
            await setup_view(self.calling_view, interaction)
            await interaction.edit_original_response(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class DiscardQuestEditsButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-discard-changes')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.danger,
            custom_id='discard_quest_edits_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            quest = self.calling_view.quest
            guild_id = quest[QuestFields.GUILD_ID]
            quest_id = quest[QuestFields.QUEST_ID]

            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                update_data={'$unset': {QuestFields.PENDING_EDITS: ''}},
                cache_id=f'{guild_id}:{quest_id}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')
            quest.pop(QuestFields.PENDING_EDITS, None)

            await setup_view(self.calling_view, interaction)
            await interaction.edit_original_response(view=self.calling_view)
        except Exception as e:
            await log_exception(e, interaction)


class ToggleReadyButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-toggle-ready')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.primary,
            custom_id='toggle_ready_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await self.calling_view.quest_ready_toggle(interaction)
        except Exception as e:
            await log_exception(e, interaction)


class RewardsMenuButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-configure-rewards')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.primary,
            custom_id='rewards_menu_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            from ReQuest.ui.gm.views import RewardsMenuView
            new_view = RewardsMenuView(self.calling_view)
            await setup_view(new_view, interaction)
            await interaction.edit_original_response(view=new_view)
        except Exception as e:
            await log_exception(e, interaction)


class RemovePlayerButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-remove-player')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.danger,
            custom_id='remove_player_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            quest = self.calling_view.selected_quest
            from ReQuest.ui.gm.views import RemovePlayerView
            new_view = RemovePlayerView(quest)
            await setup_view(new_view, interaction)
            await interaction.edit_original_response(view=new_view)
        except Exception as e:
            await log_exception(e, interaction)


class CancelQuestButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-cancel-quest')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.danger,
            custom_id='cancel_quest_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            locale = getattr(self.calling_view, 'locale', DEFAULT_LOCALE)
            confirm_modal = ConfirmModal(
                title=t(locale, 'gm-modal-title-cancel-quest')[:DiscordLimits.MODAL_TITLE],
                prompt_label=t(locale, 'gm-modal-label-cancel-quest')[:DiscordLimits.LABEL_LABEL],
                confirm_callback=self.confirm_callback,
                locale=locale
            )
            await interaction.response.send_modal(confirm_modal)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm_callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            quest = self.calling_view.selected_quest
            guild_id = interaction.guild_id
            guild = interaction.guild

            party = quest[QuestFields.PARTY]
            title = quest[QuestFields.TITLE]
            if party:
                guild_name = guild.name
                for player in party:
                    for member_id in player:
                        member = await get_guild_member(guild, int(member_id))
                        if member:
                            try:
                                member_locale = await resolve_locale(
                                    bot=bot, user_id=int(member_id), guild_id=guild_id
                                )
                                from ReQuest.ui.gm.views import _build_quest_dm_embed
                                cancel_embed = _build_quest_dm_embed(
                                    member_locale, 'gm-dm-title-quest-cancelled', 'gm-dm-desc-quest-cancelled',
                                    quest, guild_name, color=discord.Color.red(), questTitle=title
                                )
                                await member.send(embed=cancel_embed)
                            except discord.errors.Forbidden as e:
                                logger.warning(f'Could not DM {member_id} about quest cancellation: {e}')
                            except Exception as e:
                                logger.warning(f'Unexpected error while attempting to DM {member_id}: {e}')
                        else:
                            logger.warning(f'Could not find member {member_id} in guild {guild_id}.')

            party_role_id = quest[QuestFields.PARTY_ROLE_ID]
            if party_role_id:
                party_role = guild.get_role(party_role_id)
                if party_role:
                    check_role_hierarchy(guild, party_role)
                    role_mode = quest.get(QuestFields.QUEST_ROLE_MODE, 'temporary')
                    if role_mode == 'static':
                        if not guild.chunked:
                            await guild.chunk()
                        remove_tasks = []
                        remove_members = []
                        for player in party:
                            for member_id in player:
                                member = guild.get_member(int(member_id))
                                if member:
                                    remove_tasks.append(member.remove_roles(party_role))
                                    remove_members.append(member)
                        if remove_tasks:
                            results = await asyncio.gather(*remove_tasks, return_exceptions=True)
                            failed_members = []
                            for member, result in zip(remove_members, results):
                                if isinstance(result, Exception):
                                    logger.warning(
                                        f'Failed to remove role {party_role.name} '
                                        f'from {member} (ID: {member.id}): {result}'
                                    )
                                    failed_members.append(member)
                            if failed_members:
                                gm_locale = await resolve_locale(
                                    bot=bot, user_id=interaction.user.id, guild_id=guild_id
                                )
                                failed_list = ', '.join(m.mention for m in failed_members)
                                await interaction.user.send(
                                    t(
                                        gm_locale, 'gm-dm-role-removal-failed',
                                        roleName=party_role.name, members=failed_list
                                    )
                                )
                    else:
                        await party_role.delete(
                            reason=(
                                f'Quest {quest[QuestFields.QUEST_ID]} cancelled '
                                f'by {interaction.user.mention}.'
                            )
                        )
                else:
                    logger.warning(f'Quest role {party_role_id} no longer exists in guild {guild_id}. '
                                   f'Skipping role cleanup for cancelled quest {quest[QuestFields.QUEST_ID]}.')
                    try:
                        gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                        await interaction.user.send(
                            t(gm_locale, 'gm-dm-role-not-found', roleId=str(party_role_id), questTitle=title)
                        )
                    except discord.errors.Forbidden:
                        logger.warning(f'Could not DM {interaction.user.id} about missing quest role.')

            await delete_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                search_filter={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest[QuestFields.QUEST_ID]},
                cache_id=f'{guild_id}:{quest[QuestFields.QUEST_ID]}'
            )

            admin_list_key = build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', 'quests')
            await bot.rdb.delete(admin_list_key)

            gm_list_key = build_cache_key(bot.gdb.name, f'gm_quests:{guild_id}:{quest[QuestFields.GM]}', 'quests')
            await bot.rdb.delete(gm_list_key)

            status = quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED)
            if status != QuestStatus.DRAFT:
                channel_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.QUEST_CHANNEL,
                    query={CommonFields.ID: guild_id}
                )
                if channel_query:
                    channel_id = strip_id(channel_query[ConfigFields.QUEST_CHANNEL])
                    quest_channel = guild.get_channel(channel_id)
                    if quest_channel:
                        message_id = quest.get(QuestFields.MESSAGE_ID)
                        if message_id:
                            message = quest_channel.get_partial_message(message_id)
                            await attempt_delete(message)

            from ReQuest.ui.gm.views import GMQuestMenuView
            view = GMQuestMenuView()
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class PartyRewardsButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-manage-party-rewards')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.secondary,
            custom_id='party_rewards_button'
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            rewards_modal = modals.RewardsModal(self, self.calling_view, RewardType.PARTY)
            await interaction.response.send_modal(rewards_modal)
        except Exception as e:
            await log_exception(e, interaction)

    async def modal_callback(self, interaction: discord.Interaction, xp, items):
        try:
            await interaction.response.defer()
            bot = interaction.client
            view = self.calling_view
            quest = view.quest

            rewards = quest.setdefault(QuestFields.REWARDS, {})
            party_rewards = rewards.setdefault(QuestFields.PARTY, {})

            xp_val = None
            if xp is not None:
                try:
                    xp_int = int(xp)
                    xp_val = xp_int if xp_int >= 0 else None
                except (ValueError, TypeError):
                    xp_val = None

            if items and isinstance(items, dict):
                invalid = [n for n, q in items.items() if not isinstance(q, (int, float)) or q <= 0]
                if invalid:
                    raise ValueError(f"Invalid item quantities: {', '.join(map(str, invalid))}")
                items_val = items
            else:
                items_val = {}
            updates = {
                f'{QuestFields.REWARDS}.{QuestFields.PARTY}.{QuestFields.XP}': xp_val,
                f'{QuestFields.REWARDS}.{QuestFields.PARTY}.{CommonFields.ITEMS}': items_val
            }

            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: quest[QuestFields.GUILD_ID],
                    QuestFields.QUEST_ID: quest[QuestFields.QUEST_ID]
                },
                update_data={'$set': updates},
                cache_id=f'{quest[QuestFields.GUILD_ID]}:{quest[QuestFields.QUEST_ID]}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            party_rewards[QuestFields.XP] = xp_val
            party_rewards[CommonFields.ITEMS] = items_val

            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class IndividualRewardsButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-manage-individual-rewards')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.secondary,
            custom_id='individual_rewards_button',
            disabled=True
        )
        self.calling_view = calling_view

    async def callback(self, interaction: discord.Interaction):
        try:
            rewards_modal = modals.RewardsModal(self, self.calling_view, RewardType.INDIVIDUAL)
            await interaction.response.send_modal(rewards_modal)
        except Exception as e:
            await log_exception(e, interaction)

    async def modal_callback(self, interaction: discord.Interaction, xp, items):
        try:
            await interaction.response.defer()
            bot = interaction.client
            view = self.calling_view
            quest = view.quest
            character_id = view.selected_character_id

            rewards = quest.setdefault(QuestFields.REWARDS, {})
            char_rewards = rewards.setdefault(character_id, {})

            xp_val = None
            if xp is not None:
                try:
                    xp_int = int(xp)
                    xp_val = xp_int if xp_int >= 0 else None
                except (ValueError, TypeError):
                    xp_val = None

            if items and isinstance(items, dict):
                invalid = [n for n, q in items.items() if not isinstance(q, (int, float)) or q <= 0]
                if invalid:
                    raise ValueError(f"Invalid item quantities: {', '.join(invalid)}")
                items_val = items
            else:
                items_val = {}
            updates = {
                f'{QuestFields.REWARDS}.{character_id}.{QuestFields.XP}': xp_val,
                f'{QuestFields.REWARDS}.{character_id}.{CommonFields.ITEMS}': items_val
            }

            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: quest[QuestFields.GUILD_ID],
                    QuestFields.QUEST_ID: quest[QuestFields.QUEST_ID]
                },
                update_data={'$set': updates},
                cache_id=f'{quest[QuestFields.GUILD_ID]}:{quest[QuestFields.QUEST_ID]}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            char_rewards[QuestFields.XP] = xp_val
            char_rewards[CommonFields.ITEMS] = items_val

            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class CompleteQuestButton(Button):
    def __init__(self, calling_view):
        locale = getattr(calling_view, 'locale', DEFAULT_LOCALE)
        super().__init__(
            label=t(locale, 'gm-btn-complete-quest')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.success,
            custom_id='complete_quest_button'
        )
        self.calling_view = calling_view
        self.quest_summary_modal = modals.QuestSummaryModal(self.calling_view)

    async def callback(self, interaction: discord.Interaction):
        try:
            bot = interaction.client

            quest_summary_config_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_SUMMARY,
                query={CommonFields.ID: interaction.guild_id}
            )

            if quest_summary_config_query and quest_summary_config_query['questSummary']:
                await interaction.response.send_modal(self.quest_summary_modal)
            else:
                await self.calling_view.complete_quest(interaction)
        except Exception as e:
            await log_exception(e, interaction)


class ManageQuestRowButton(Button):
    def __init__(self, quest, locale=DEFAULT_LOCALE):
        super().__init__(
            label=t(locale, 'common-btn-manage')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.secondary,
            custom_id=f'manage_quest_{quest[QuestFields.QUEST_ID]}'
        )
        self.quest = quest

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            from ReQuest.ui.gm.views import ManageQuestsView
            view = ManageQuestsView(self.quest)
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class BackToManageQuestButton(Button):
    def __init__(self, quest, locale=DEFAULT_LOCALE):
        super().__init__(
            label=t(locale, 'common-btn-back')[:DiscordLimits.BUTTON_LABEL],
            style=ButtonStyle.secondary,
            custom_id='back_to_manage_quest'
        )
        self.quest = quest

    async def callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            from ReQuest.ui.gm.views import ManageQuestsView
            view = ManageQuestsView(self.quest)
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)
