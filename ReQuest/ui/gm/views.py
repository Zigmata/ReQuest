import asyncio
import logging
import math
from typing import Any, Dict, Iterator, Tuple

import discord
from discord import MediaGalleryItem
from discord.ui import (
    Container,
    TextDisplay,
    Separator,
    ActionRow,
    Section,
    Button,
    Thumbnail,
    MediaGallery
)

from ReQuest.ui.common.buttons import MenuDoneButton, BackButton
from ReQuest.ui.common.modals import PageJumpModal
from ReQuest.ui.common.requirements import RequirementsTarget, RequirementsView
from ReQuest.ui.common.views import MenuBaseView, LocaleLayoutView
from ReQuest.ui.gm import buttons, selects
from ReQuest.utilities.character import batch_update_character
from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, QuestFields, QuestStatus, ConfigFields, CommonFields, DatabaseCollections,
    DiscordLimits, ProgressionFields, RewardFields
)
from ReQuest.utilities.containers import format_inventory_by_container
from ReQuest.utilities.db_cache import (
    get_cached_data, delete_cached_data, update_cached_data, replace_cached_data, build_cache_key,
    run_in_transaction, invalidate_quest_list_cache
)
from ReQuest.utilities.discord_utils import (
    add_list_fields, setup_view, strip_id, attempt_delete, edit_or_resend, escape_markdown, get_guild_member,
    truncate_text, check_role_hierarchy, merge_pending_quest_edits, sanitize_quest_image_urls, get_quest_boards,
    get_quest_post_channel, resolve_quest_board,
)
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE, resolve_locale
from ReQuest.utilities.progression import format_track_lines, resolve_values
from ReQuest.utilities.progression_config import get_progression_config
from ReQuest.utilities.requirements import (
    check_character, clean_requirements, requirement_lines, unmet_requirements
)
from ReQuest.utilities.rewards import (
    RewardPayload, describe_leftover, describe_reward, format_payout_lines, payload_from_document,
    plan_quest_rewards, resolve_payout, split_reward
)

logger = logging.getLogger(__name__)


def _build_quest_dm_embed(locale, title_key, desc_key, quest, guild_name, color=discord.Color.blue(), **kwargs):
    """Build a standardized embed for quest-related DMs."""
    embed = discord.Embed(
        title=t(locale, title_key),
        description=t(locale, desc_key, **kwargs),
        color=color
    )
    quest_id = quest.get(QuestFields.QUEST_ID, '')
    embed.set_footer(text=t(locale, 'gm-dm-footer-quest', questId=quest_id, guildName=guild_name))
    return embed


_MAX_PROMOTION_ATTEMPTS = 100


async def promote_from_wait_list(bot, guild_id, quest_id) -> list[dict]:
    """
    Moves players from the front of the wait list into the party, while the party
    is below its max size.

    :return: A list of promoted dicts ({user_id: {character_id: character}})
    """
    query = {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id}
    promoted = []
    for _ in range(_MAX_PROMOTION_ATTEMPTS):
        quest = await bot.gdb[DatabaseCollections.QUESTS].find_one(query)
        if not quest:
            break
        party = quest.get(QuestFields.PARTY) or []
        wait_list = quest.get(QuestFields.WAIT_LIST) or []
        if not wait_list or len(party) >= quest.get(QuestFields.MAX_PARTY_SIZE, 1):
            break

        entry = wait_list[0]
        user_key = next(iter(entry))
        result = await update_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.QUESTS,
            query={
                **query,
                f'{QuestFields.WAIT_LIST}.0.{user_key}': {'$exists': True},
                '$expr': {'$lt': [{'$size': f'${QuestFields.PARTY}'}, f'${QuestFields.MAX_PARTY_SIZE}']},
            },
            update_data={'$pop': {QuestFields.WAIT_LIST: -1}, '$push': {QuestFields.PARTY: entry}},
            cache_id=f'{guild_id}:{quest_id}',
            upsert=False
        )
        if result.matched_count:
            promoted.append(entry)
    return promoted


async def notify_promoted_players(bot, guild, quest, promoted):
    """
    DMs each promoted player (in their own locale) and, if the roster is locked, gives them the
    party role.

    :param bot: The bot client
    :param guild: The calling guild object
    :param quest: The quest object for party / wait list manipulation
    :param promoted: The list of promoted player dicts ({user_id: {character_id: character}}).
    """
    if not promoted or guild is None:
        return
    guild_id = quest.get(QuestFields.GUILD_ID)
    role = None
    party_role_id = quest.get(QuestFields.PARTY_ROLE_ID)
    if quest.get(QuestFields.LOCK_STATE) and party_role_id:
        role = guild.get_role(party_role_id)

    for entry in promoted:
        for key in entry:
            member = await get_guild_member(guild, int(key))
            if not member:
                logger.warning(f'Could not find member ID {key} in guild {guild.id}.')
                continue
            try:
                promoted_locale = await resolve_locale(bot=bot, user_id=int(key), guild_id=guild_id)
                promo_embed = _build_quest_dm_embed(
                    promoted_locale, 'gm-dm-title-party-promotion',
                    'gm-dm-desc-party-promotion', quest, guild.name,
                    color=discord.Color.green(),
                    questTitle=quest.get(QuestFields.TITLE)
                )
                await member.send(embed=promo_embed)
            except discord.errors.Forbidden as e:
                logger.warning(f'Could not DM {member.id} about party promotion: {e}')
            except Exception as e:
                logger.warning(f'Unhandled exception when attempting to DM {member.id}: {e}')
            if role:
                try:
                    await member.add_roles(role)
                except Exception as e:
                    logger.warning(f'Could not add party role {role.id} to promoted member {member.id}: {e}')


def quest_requirements_text(locale, config, quest, public: bool = True) -> str:
    """
    The requirements block shown under a quest's title
    """
    lines = requirement_lines(locale, config, quest.get(QuestFields.REQUIREMENTS), public=public)
    if not public:
        known = {track.get(ProgressionFields.KEY) for track in (config or {}).get(ProgressionFields.TRACKS) or []}
        lines.extend(
            t(locale, 'progression-requirements-line-deleted', key=requirement[ProgressionFields.SOURCE_TRACK])
            for requirement in clean_requirements(quest.get(QuestFields.REQUIREMENTS))
            if requirement[ProgressionFields.SOURCE_TRACK] not in known
        )
    if not lines:
        return ''
    return '\n'.join([t(locale, 'progression-requirements-label'),
                      *(f'- {escape_markdown(truncate_text(line, 200))}' for line in lines)])


class QuestRequirementsTarget(RequirementsTarget):
    def __init__(self, quest):
        self.quest = quest

    async def _live(self, bot):
        from ReQuest.ui.gm.modals import get_live_quest
        return await get_live_quest(bot, self.quest)

    async def load(self, bot, guild_id) -> list:
        self.quest = await self._live(bot)
        return merge_pending_quest_edits(self.quest).get(QuestFields.REQUIREMENTS) or []

    async def save(self, bot, guild_id, requirements: list):
        from ReQuest.ui.gm.modals import save_quest_edits
        self.quest = await save_quest_edits(bot, await self._live(bot), {QuestFields.REQUIREMENTS: requirements})

    def name(self, locale) -> str:
        return merge_pending_quest_edits(self.quest).get(QuestFields.TITLE, '')

    def back_view(self):
        return EditQuestView(self.quest)


class GMBaseView(MenuBaseView):
    def __init__(self, locale=None):
        locale = locale or DEFAULT_LOCALE
        super().__init__(
            title=t(locale, 'gm-title-main-menu'),
            menu_items=[
                {
                    'name': t(locale, 'gm-menu-quests'),
                    'description': t(locale, 'gm-menu-desc-quests'),
                    'view_class': GMQuestMenuView
                },
                {
                    'name': t(locale, 'gm-menu-players'),
                    'description': t(locale, 'gm-menu-desc-players'),
                    'view_class': GMPlayerMenuView
                }
            ],
            menu_level=0,
            locale=locale
        )


class GMQuestMenuView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.quests = []

        self.items_per_page = 9
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, user, guild):
        try:
            if user.guild_permissions.manage_guild:
                query = {QuestFields.GUILD_ID: guild.id}
                cache_id = f'guild_quests:{guild.id}'
            else:
                query = {
                    QuestFields.GUILD_ID: guild.id, QuestFields.GM: user.id
                }
                cache_id = f'gm_quests:{guild.id}:{user.id}'

            self.quests = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query=query,
                is_single=False,
                cache_id=cache_id
            )

            if self.quests is None:
                self.quests = []

            self.quests.sort(key=lambda x: x.get(QuestFields.TITLE, '').lower())

            self.total_pages = math.ceil(len(self.quests) / self.items_per_page)
            if self.total_pages == 0:
                self.total_pages = 1
            if self.current_page >= self.total_pages:
                self.current_page = max(0, self.total_pages - 1)

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(GMBaseView))
        header_section.add_item(TextDisplay(f'**{t(locale, "gm-title-quest-management")}**'))
        container.add_item(header_section)
        container.add_item(Separator())

        create_quest_section = Section(accessory=buttons.CreateQuestButton(self))
        create_quest_section.add_item(TextDisplay(t(locale, 'gm-desc-create-quest')))
        container.add_item(create_quest_section)
        container.add_item(Separator())

        if not self.quests:
            container.add_item(TextDisplay(t(locale, 'gm-msg-no-quests')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_items = self.quests[start:end]

            for quest in page_items:
                title = quest.get(QuestFields.TITLE, 'Untitled')
                quest_id = quest.get(QuestFields.QUEST_ID, 'Unknown')
                status = quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED)
                if status == QuestStatus.DRAFT:
                    status_label = f" {t(locale, 'gm-label-quest-draft')}"
                elif quest.get(QuestFields.LOCK_STATE):
                    status_label = f" {t(locale, 'gm-label-quest-locked')}"
                else:
                    status_label = ""

                info_text = f"**{truncate_text(title, 80)}**{status_label}\nID: `{quest_id}`"

                section = Section(accessory=buttons.ManageQuestRowButton(
                    quest, locale=getattr(self, 'locale', DEFAULT_LOCALE)
                ))
                section.add_item(TextDisplay(info_text))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_q_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-display',
                    current=self.current_page + 1, total=self.total_pages
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_q_page'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_q_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page
            nav_row.add_item(next_button)

            self.add_item(nav_row)

    async def prev_page(self, interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def next_page(self, interaction):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def show_page_jump_modal(self, interaction):
        try:
            await interaction.response.send_modal(PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ManageQuestsView(LocaleLayoutView):
    def __init__(self, quest):
        super().__init__(timeout=None)
        self.selected_quest = quest
        self.unqualified = []

    async def find_unqualified(self, bot) -> list:
        """
        List the party members whose character no longer meets the quest's requirements.
        """
        quest = self.selected_quest
        requirements = clean_requirements(quest.get(QuestFields.REQUIREMENTS))
        if not requirements:
            return []
        guild_id = quest[QuestFields.GUILD_ID]
        config = await get_progression_config(bot, guild_id)
        found = []
        for member in quest.get(QuestFields.PARTY) or []:
            for member_id, characters in member.items():
                player = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.mdb,
                    collection_name=DatabaseCollections.CHARACTERS,
                    query={CommonFields.ID: int(member_id)}
                ) or {}
                for character_id, snapshot in characters.items():
                    character = (player.get(CharacterFields.CHARACTERS) or {}).get(character_id)
                    if character is None:
                        continue
                    unmet, _ = unmet_requirements(config, character, guild_id, requirements)
                    if unmet:
                        found.append((member_id, snapshot.get(CharacterFields.NAME, '')))
        return found

    async def setup(self, bot):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: self.selected_quest[QuestFields.GUILD_ID],
                    QuestFields.QUEST_ID: self.selected_quest[QuestFields.QUEST_ID]
                },
                cache_id=f"{self.selected_quest[QuestFields.GUILD_ID]}:{self.selected_quest[QuestFields.QUEST_ID]}"
            )
            if query:
                self.selected_quest = query

            self.unqualified = await self.find_unqualified(bot)
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        quest = self.selected_quest
        title = quest.get(QuestFields.TITLE, 'Unknown')
        quest_id = quest.get(QuestFields.QUEST_ID, 'Unknown')

        header_section = Section(accessory=BackButton(GMQuestMenuView))
        header_section.add_item(TextDisplay(
            f'**{t(locale, "gm-title-manage-quest", questTitle=title, questId=quest_id)}**'
        ))
        container.add_item(header_section)
        if self.unqualified:
            container.add_item(TextDisplay(truncate_text('\n'.join([
                t(locale, 'progression-requirements-quest-party-warning'),
                *(f'- {escape_markdown(name)} (<@!{member_id}>)' for member_id, name in self.unqualified)
            ]), 1000)))
        container.add_item(Separator())

        status = quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED)
        is_locked = quest.get(QuestFields.LOCK_STATE, False)

        edit_button = buttons.EditQuestButton(self)
        edit_button.disabled = is_locked
        edit_section = Section(accessory=edit_button)
        edit_section.add_item(TextDisplay(t(locale, 'gm-desc-edit-quest')))
        container.add_item(edit_section)

        if status in (QuestStatus.PUBLISHED, QuestStatus.LOCKED):
            ready_status = (
                t(locale, 'gm-label-ready-locked')
                if is_locked
                else t(locale, 'gm-label-ready-open')
            )
            toggle_section = Section(accessory=buttons.ToggleReadyButton(self))
            toggle_section.add_item(TextDisplay(t(locale, 'gm-desc-toggle-ready', status=ready_status)))
            container.add_item(toggle_section)

            rewards_section = Section(accessory=buttons.RewardsMenuButton(self))
            rewards_section.add_item(TextDisplay(t(locale, 'gm-desc-configure-rewards')))
            container.add_item(rewards_section)

            complete_quest_button = buttons.CompleteQuestButton(self)
            complete_quest_button.disabled = not quest.get(QuestFields.PARTY)
            complete_section = Section(accessory=complete_quest_button)
            complete_section.add_item(TextDisplay(t(locale, 'gm-desc-complete-quest')))
            container.add_item(complete_section)

            remove_player_button = buttons.RemovePlayerButton(self)
            remove_player_button.disabled = not quest.get(QuestFields.PARTY)
            remove_player_section = Section(accessory=remove_player_button)
            remove_player_section.add_item(TextDisplay(t(locale, 'gm-desc-remove-player')))
            container.add_item(remove_player_section)
        container.add_item(Separator())

        cancel_section = Section(accessory=buttons.CancelQuestButton(self))
        cancel_section.add_item(TextDisplay(t(locale, 'gm-desc-cancel-quest')))
        container.add_item(cancel_section)

        self.add_item(container)

    async def quest_ready_toggle(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            guild_id = interaction.guild_id
            guild = interaction.guild

            refreshed_quest = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: guild_id,
                    QuestFields.QUEST_ID: self.selected_quest[QuestFields.QUEST_ID]
                },
                cache_id=f'{guild_id}:{self.selected_quest[QuestFields.QUEST_ID]}'
            )
            if not refreshed_quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')
            self.selected_quest = refreshed_quest
            quest = self.selected_quest

            channel = get_quest_post_channel(bot, quest)

            message_id = quest[QuestFields.MESSAGE_ID]

            role = None
            if quest[QuestFields.PARTY_ROLE_ID]:
                role_id = quest[QuestFields.PARTY_ROLE_ID]
                role = guild.get_role(role_id)
                if role:
                    check_role_hierarchy(guild, role)

            party = quest[QuestFields.PARTY]
            title = quest[QuestFields.TITLE]
            quest_id = quest[QuestFields.QUEST_ID]
            tasks = []

            new_lock_state = not quest[QuestFields.LOCK_STATE]
            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                update_data={'$set': {QuestFields.LOCK_STATE: new_lock_state}},
                cache_id=f'{guild_id}:{quest_id}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')
            quest[QuestFields.LOCK_STATE] = new_lock_state
            await invalidate_quest_list_cache(bot, quest)

            if new_lock_state:
                guild_name = guild.name
                for player in party:
                    for key in player:
                        member = await get_guild_member(guild, int(key))
                        if member:
                            if role:
                                tasks.append(member.add_roles(role))
                            member_locale = await resolve_locale(bot=bot, user_id=int(key), guild_id=guild_id)
                            embed = _build_quest_dm_embed(
                                member_locale, 'gm-dm-title-quest-ready', 'gm-dm-desc-quest-ready',
                                quest, guild_name, color=discord.Color.green(), questTitle=title
                            )
                            tasks.append(member.send(embed=embed))
                        else:
                            logger.warning(
                                f'Could not find member {key} in guild '
                                f'{guild_id} to notify about quest ready state.'
                            )
                gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                gm_embed = _build_quest_dm_embed(
                    gm_locale, 'gm-dm-title-roster-locked', 'gm-dm-desc-roster-locked',
                    quest, guild_name, color=discord.Color.green(), questTitle=title
                )
                await interaction.user.send(embed=gm_embed)
            else:
                if role:
                    for player in party:
                        for key in player:
                            member = await get_guild_member(guild, int(key))
                            if member:
                                tasks.append(member.remove_roles(role))
                            else:
                                logger.warning(
                                    f'Could not find member {key} in guild '
                                    f'{guild_id} to remove quest role.'
                                )

                gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                gm_embed = _build_quest_dm_embed(
                    gm_locale, 'gm-dm-title-roster-unlocked', 'gm-dm-desc-roster-unlocked',
                    quest, guild.name, color=discord.Color.orange(), questTitle=title
                )
                await interaction.user.send(embed=gm_embed)

            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for result in results:
                    if isinstance(result, discord.errors.Forbidden):
                        logger.warning(f'Permission error when updating roles or sending DMs: {result}')
                    elif isinstance(result, Exception):
                        await log_exception(result)

            self.selected_quest = quest

            was_resent = False
            if channel:
                quest_view = QuestPostView(quest)
                await quest_view.setup(bot=interaction.client)
                new_message_id, was_resent = await edit_or_resend(channel, message_id, view=quest_view)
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

            await setup_view(self, interaction)
            await interaction.followup.edit_message(message_id=interaction.message.id, view=self)
            if not channel:
                raise UserFeedbackError(message_id='gm-error-quest-board-missing')
        except Exception as e:
            await log_exception(e, interaction)

    async def complete_quest(self, interaction: discord.Interaction, summary=None):
        try:
            await interaction.response.defer()

            bot = interaction.client
            guild_id = interaction.guild_id
            guild = interaction.guild

            refreshed_quest = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: guild_id,
                    QuestFields.QUEST_ID: self.selected_quest[QuestFields.QUEST_ID]
                },
                cache_id=f'{guild_id}:{self.selected_quest[QuestFields.QUEST_ID]}'
            )

            if not refreshed_quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            self.selected_quest = refreshed_quest
            quest = self.selected_quest

            quest_id = quest[QuestFields.QUEST_ID]
            message_id = quest[QuestFields.MESSAGE_ID]
            title = quest[QuestFields.TITLE]
            description = quest[QuestFields.DESCRIPTION]
            gm = quest[QuestFields.GM]
            party = quest[QuestFields.PARTY]

            if not party:
                raise UserFeedbackError(
                    t(getattr(self, 'locale', DEFAULT_LOCALE), 'gm-error-empty-roster'),
                    message_id='gm-error-empty-roster'
                )

            archive_channel = None
            archive_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ARCHIVE_CHANNEL,
                query={CommonFields.ID: guild_id}
            )
            if archive_query:
                archive_channel = guild.get_channel(strip_id(archive_query[ConfigFields.ARCHIVE_CHANNEL]))

            failed_members = []
            party_role_id = quest[QuestFields.PARTY_ROLE_ID]
            if party_role_id:
                role = guild.get_role(party_role_id)
                if role:
                    check_role_hierarchy(guild, role)
                    role_mode = quest.get(QuestFields.QUEST_ROLE_MODE, 'temporary')
                    if role_mode == 'static':
                        if not guild.chunked:
                            await guild.chunk()
                        remove_tasks = []
                        remove_members = []
                        for entry in party:
                            for player_id in entry:
                                member = guild.get_member(int(player_id))
                                if member:
                                    remove_tasks.append(member.remove_roles(role))
                                    remove_members.append(member)
                        failed_members = []
                        if remove_tasks:
                            results = await asyncio.gather(*remove_tasks, return_exceptions=True)
                            for member, result in zip(remove_members, results):
                                if isinstance(result, Exception):
                                    logger.warning(
                                        f'Failed to remove role {role.name} from '
                                        f'{member} (ID: {member.id}): {result}'
                                    )
                                    failed_members.append(member)
                    else:
                        await role.delete(
                            reason=(
                                f'Quest ID {quest[QuestFields.QUEST_ID]} was '
                                f'completed by {interaction.user.mention}.'
                            )
                        )
                else:
                    logger.warning(f'Quest role {party_role_id} no longer exists in guild {guild_id}. '
                                   f'Skipping role cleanup for completed quest {quest[QuestFields.QUEST_ID]}.')
                    try:
                        gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                        await interaction.user.send(
                            t(
                                gm_locale, 'gm-dm-role-not-found',
                                roleId=str(party_role_id),
                                questTitle=quest[QuestFields.TITLE]
                            )
                        )
                    except discord.errors.Forbidden:
                        logger.warning(f'Could not DM {interaction.user.id} about missing quest role.')

            discord_members = {}
            for entry in party:
                for player_id in entry:
                    member = await get_guild_member(guild, int(player_id))
                    if member:
                        discord_members[str(player_id)] = member

            async def _do_quest_completion(session):
                tx_quest = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.QUESTS,
                    query={
                        QuestFields.GUILD_ID: guild_id,
                        QuestFields.QUEST_ID: quest_id
                    },
                    cache_id=f'{guild_id}:{quest_id}',
                    session=session
                )
                if not tx_quest:
                    raise UserFeedbackError(
                        'Quest no longer exists.', message_id='gm-error-quest-not-found'
                    )

                tx_party = tx_quest[QuestFields.PARTY]
                tx_rewards = tx_quest[QuestFields.REWARDS]

                if not tx_party:
                    raise UserFeedbackError(
                        t(getattr(self, 'locale', DEFAULT_LOCALE), 'gm-error-empty-roster'),
                        message_id='gm-error-empty-roster'
                    )

                tx_currency_config = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.CURRENCY,
                    query={CommonFields.ID: guild_id},
                    session=session
                )
                tx_progression_config = await get_progression_config(bot, guild_id, session=session)

                tx_paid_members = []
                for entry in tx_party:
                    for player_id, character_info in entry.items():
                        if str(player_id) not in discord_members:
                            logger.warning(
                                f'Skipping reward for member {player_id}: not in pre-fetched set '
                                f'(quest {quest_id} party may have changed during completion).'
                            )
                            continue

                        character_id = next(iter(character_info))
                        tx_paid_members.append((int(player_id), character_id, character_info[character_id]))

                tx_plan = plan_quest_rewards(
                    tx_rewards, [character_id for _, character_id, _ in tx_paid_members], tx_currency_config
                )

                tx_member_rewards = []
                for player_id, character_id, character in tx_paid_members:
                    payload = tx_plan.member_payloads[character_id]
                    award_result = None
                    if not payload.is_empty:
                        award_result = await batch_update_character(
                            bot, player_id, character_id,
                            items=payload.items or None,
                            currency=payload.currency or None,
                            tracks=payload.tracks or None,
                            currency_config=tx_currency_config,
                            progression_config=tx_progression_config,
                            guild_id=guild_id,
                            source=AwardSource.QUEST,
                            session=session
                        )
                    tx_member_rewards.append({
                        'player_id': player_id,
                        'character_id': character_id,
                        'character': character,
                        'payload': payload,
                        'result': award_result
                    })

                tx_gm_rewards_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.GM_REWARDS,
                    query={CommonFields.ID: guild_id},
                    session=session
                )
                tx_gm_character_id = None
                tx_gm_character_name = None
                tx_gm_payload = RewardPayload()
                tx_gm_result = None
                tx_gm_has_any_character = False
                if tx_gm_rewards_query:
                    tx_gm_saved = payload_from_document(tx_gm_rewards_query)
                    tx_gm_items, tx_gm_currency, _ = resolve_payout(
                        tx_gm_saved.items, tx_gm_saved.currency, tx_currency_config
                    )
                    tx_gm_payload = RewardPayload(
                        tracks=tx_gm_saved.tracks, currency=tx_gm_currency, items=tx_gm_items
                    )
                    tx_gm_character_query = await get_cached_data(
                        bot=bot,
                        mongo_database=bot.mdb,
                        collection_name=DatabaseCollections.CHARACTERS,
                        query={CommonFields.ID: interaction.user.id},
                        session=session
                    )
                    tx_gm_has_any_character = bool(tx_gm_character_query)
                    if (tx_gm_character_query
                            and str(guild_id) in tx_gm_character_query.get(CharacterFields.ACTIVE_CHARACTERS, {})):
                        tx_gm_character_id = tx_gm_character_query[
                            CharacterFields.ACTIVE_CHARACTERS
                        ][str(guild_id)]
                        tx_gm_character_name = tx_gm_character_query[
                            CharacterFields.CHARACTERS
                        ][tx_gm_character_id][CharacterFields.NAME]

                if tx_gm_character_id and not tx_gm_payload.is_empty:
                    tx_gm_result = await batch_update_character(
                        bot, interaction.user.id, tx_gm_character_id,
                        items=tx_gm_payload.items or None,
                        currency=tx_gm_payload.currency or None,
                        tracks=tx_gm_payload.tracks or None,
                        currency_config=tx_currency_config,
                        progression_config=tx_progression_config,
                        guild_id=guild_id,
                        source=AwardSource.QUEST,
                        session=session
                    )

                await delete_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.QUESTS,
                    search_filter={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                    cache_id=f'{guild_id}:{quest_id}',
                    session=session
                )

                return {
                    'member_rewards': tx_member_rewards,
                    'gm_rewards_query': tx_gm_rewards_query,
                    'gm_character_id': tx_gm_character_id,
                    'gm_character_name': tx_gm_character_name,
                    'gm_payload': tx_gm_payload,
                    'gm_result': tx_gm_result,
                    'gm_has_any_character': tx_gm_has_any_character,
                    'plan': tx_plan,
                    'currency_config': tx_currency_config,
                    'progression_config': tx_progression_config,
                }

            tx_result = await run_in_transaction(bot, _do_quest_completion)
            member_rewards = tx_result['member_rewards']
            gm_rewards_query = tx_result['gm_rewards_query']
            gm_character_id = tx_result['gm_character_id']
            gm_character_name = tx_result['gm_character_name']
            gm_payload = tx_result['gm_payload']
            gm_result = tx_result['gm_result']
            gm_has_any_character = tx_result['gm_has_any_character']
            plan = tx_result['plan']
            currency_config = tx_result['currency_config']
            progression_config = tx_result['progression_config']

            def member_lines(reward_data, line_locale, for_gm=False):
                return [
                    escape_markdown(line) for line in format_payout_lines(
                        line_locale, reward_data['payload'], reward_data['result'], progression_config,
                        currency_config, include_hidden=for_gm
                    )
                ]

            def build_reward_summary_lines(line_locale, for_gm=False):
                summary_lines = []
                for reward_data in member_rewards:
                    lines = member_lines(reward_data, line_locale, for_gm)
                    if lines:
                        character_name = escape_markdown(reward_data['character'][CommonFields.NAME])
                        summary_lines.append(f'<@!{reward_data["player_id"]}> as {character_name}:')
                        summary_lines.extend(f'- {line}' for line in lines)
                return summary_lines

            admin_list_key = build_cache_key(bot.gdb.name, f'guild_quests:{guild_id}', 'quests')
            gm_list_key = build_cache_key(bot.gdb.name, f'gm_quests:{guild_id}:{gm}', 'quests')
            try:
                await bot.rdb.delete(admin_list_key, gm_list_key)
            except Exception as e:
                logger.error(f"Redis delete failed (post-commit quest cache): {e}")

            for reward_data in member_rewards:
                member_locale = await resolve_locale(
                    bot=bot, user_id=reward_data['player_id'], guild_id=guild_id
                )
                reward_strings = [f'- {line}' for line in member_lines(reward_data, member_locale)]
                dm_embed = discord.Embed(
                    title=truncate_text(
                        t(member_locale, 'gm-embed-title-quest-complete', questTitle=title), 256
                    ),
                    type='rich'
                )
                if reward_strings:
                    add_list_fields(
                        dm_embed, t(member_locale, 'gm-embed-field-rewards'), reward_strings,
                        empty_text=t(member_locale, 'common-label-none')
                    )
                member = discord_members.get(str(reward_data['player_id']))
                if member is None:
                    continue
                try:
                    await member.send(embed=dm_embed)
                except discord.errors.Forbidden as e:
                    logger.warning(f'Could not DM {reward_data["player_id"]} about quest completion rewards: {e}')

            guild_locale = await resolve_locale(bot=bot, guild_id=guild_id)
            gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)

            formatted_party = []
            for player in party:
                for member_id in player:
                    for character_id in player[str(member_id)]:
                        character = player[str(member_id)][str(character_id)]
                        formatted_party.append(f'- <@!{member_id}> as {character[CommonFields.NAME]}')

            def build_quest_embed(embed_locale, for_gm=False):
                embed = discord.Embed(
                    title=truncate_text(
                        t(embed_locale, 'gm-embed-title-quest-completed', questTitle=title), 256
                    ),
                    description=truncate_text(
                        f'{t(embed_locale, "common-embed-label-gm")} <@!{gm}>\n\n'
                        f'{description}\n\n'
                        f'------',
                        4096
                    ),
                    type='rich'
                )
                embed.add_field(
                    name=t(embed_locale, 'gm-embed-field-party'),
                    value=truncate_text('\n'.join(formatted_party), 1024)
                )
                embed.set_footer(text=t(embed_locale, 'common-embed-footer-quest-id', questId=quest_id))
                if summary:
                    embed.add_field(
                        name=t(embed_locale, 'gm-embed-field-summary'),
                        value=truncate_text(summary, 1024),
                        inline=False
                    )
                summary_lines = build_reward_summary_lines(embed_locale, for_gm)
                if summary_lines:
                    add_list_fields(
                        embed, t(embed_locale, 'gm-embed-field-rewards'), summary_lines,
                        empty_text=t(embed_locale, 'common-label-none'), inline=True
                    )
                if for_gm:
                    undistributed = [
                        escape_markdown(line) for line in describe_leftover(
                            embed_locale, plan.leftover, progression_config, currency_config
                        )
                    ]
                    if undistributed:
                        add_list_fields(
                            embed, t(embed_locale, 'progression-rewards-field-undistributed'),
                            [f'- {line}' for line in undistributed],
                            empty_text=t(embed_locale, 'common-label-none')
                        )
                return embed

            if archive_channel:
                await archive_channel.send(embed=build_quest_embed(guild_locale))

            quest_channel = get_quest_post_channel(bot, quest)
            if quest_channel:
                quest_message = quest_channel.get_partial_message(message_id)
                await attempt_delete(quest_message)

            await interaction.user.send(embed=build_quest_embed(gm_locale, for_gm=True))

            if failed_members:
                gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                failed_list = ', '.join(f'{m.mention}' for m in failed_members)
                await interaction.user.send(
                    t(gm_locale, 'gm-dm-role-removal-failed', roleName=role.name, members=failed_list)
                )

            if gm_rewards_query:
                gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)

                if gm_character_id:
                    character_string = t(
                        gm_locale, 'gm-dm-rewards-issued',
                        characterName=gm_character_name
                    )
                elif not gm_has_any_character:
                    character_string = t(gm_locale, 'gm-dm-rewards-no-characters')
                else:
                    character_string = t(gm_locale, 'gm-dm-rewards-no-active-character')

                gm_rewards_embed = discord.Embed(
                    title=t(gm_locale, 'gm-embed-title-gm-rewards'),
                    description=character_string,
                    color=discord.Color.gold(),
                    type='rich'
                )
                if gm_character_id:
                    gm_lines = [
                        escape_markdown(line) for line in format_payout_lines(
                            gm_locale, gm_payload, gm_result, progression_config, currency_config,
                            include_hidden=True
                        )
                    ]
                    if gm_lines:
                        add_list_fields(
                            gm_rewards_embed, t(gm_locale, 'gm-embed-field-rewards'),
                            [f'- {line}' for line in gm_lines], empty_text=t(gm_locale, 'common-label-none')
                        )

                try:
                    await interaction.user.send(embed=gm_rewards_embed)
                except discord.errors.Forbidden as e:
                    logger.warning(f'Could not DM {interaction.user.id} about GM rewards: {e}')

            view = GMQuestMenuView()
            await setup_view(view, interaction)
            await interaction.followup.edit_message(message_id=interaction.message.id, view=view)
        except Exception as e:
            await log_exception(e, interaction)


class RewardsMenuView(LocaleLayoutView):
    BUCKET_BONUS = 'bonus'
    SECTION_TEXT_LIMIT = 1000

    def __init__(self, calling_view):
        super().__init__(timeout=None)
        self.calling_view = calling_view
        self.quest = calling_view.selected_quest
        self.selected_character = None
        self.selected_character_id = None
        self.progression_config = {}
        self.currency_config = None

        self.build_view()

    async def setup(self, bot, guild):
        try:
            self.progression_config = await get_progression_config(bot, guild.id)
            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )
            if self.selected_character_id:
                self.selected_character = next(
                    (character for _, character_id, character in self._iter_party_members(
                        self.quest.get(QuestFields.PARTY)
                    ) if character_id == self.selected_character_id),
                    None
                )
                if self.selected_character is None:
                    self.selected_character_id = None
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def bucket_key(self, bucket):
        return self.selected_character_id if bucket == self.BUCKET_BONUS else bucket

    def bucket_payload(self, bucket) -> RewardPayload:
        key = self.bucket_key(bucket)
        rewards = self.quest.get(QuestFields.REWARDS) or {}
        return payload_from_document(rewards.get(key) if key else None)

    def party_size(self) -> int:
        return sum(1 for _ in self._iter_party_members(self.quest.get(QuestFields.PARTY)))

    def _describe(self, locale, payload) -> list:
        lines = describe_reward(locale, payload, self.progression_config, self.currency_config,
                                source=AwardSource.QUEST)
        return [escape_markdown(line) for line in lines]

    def _section_text(self, locale, heading, lines, footnotes=()) -> str:
        body = list(lines) if lines else [t(locale, 'common-label-none')]
        footer = list(footnotes)
        budget = self.SECTION_TEXT_LIMIT - len(heading) - sum(len(note) + 1 for note in footer)
        shown = []
        used = 0
        for index, line in enumerate(body):
            if used + len(line) + 1 > budget:
                shown.append(t(locale, 'progression-rewards-more-lines', count=len(body) - index))
                break
            shown.append(line)
            used += len(line) + 1
        return '\n'.join([heading, *shown, *footer])

    def _split_lines(self, locale, payload) -> tuple:
        members = self.party_size()
        if payload.is_empty or members < 1:
            return self._describe(locale, payload), []
        share, leftover = split_reward(payload, self.currency_config, members)
        lines = [
            escape_markdown(line) for line in describe_reward(
                locale, payload, self.progression_config, self.currency_config, source=AwardSource.QUEST,
                shares=share
            )
        ]
        leftover_lines = describe_leftover(locale, leftover, self.progression_config, self.currency_config)
        notes = []
        if leftover_lines:
            notes.append(t(locale, 'progression-rewards-split-leftover'))
            notes.extend(f'- {escape_markdown(line)}' for line in leftover_lines)
        return lines, notes

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=buttons.BackToManageQuestButton(self.quest, locale=locale))
        header_section.add_item(TextDisplay(t(
            locale, 'progression-rewards-title',
            questTitle=escape_markdown(truncate_text(self.quest.get(QuestFields.TITLE, ''), 200))
        )))
        container.add_item(header_section)
        container.add_item(Separator())

        each_section = Section(accessory=buttons.QuestRewardEditButton(self, RewardFields.PARTY))
        each_section.add_item(TextDisplay(self._section_text(
            locale, t(locale, 'progression-rewards-heading-each'),
            self._describe(locale, self.bucket_payload(RewardFields.PARTY))
        )))
        container.add_item(each_section)

        split_payload = self.bucket_payload(RewardFields.PARTY_SPLIT)
        split_section = Section(accessory=buttons.QuestRewardEditButton(self, RewardFields.PARTY_SPLIT))
        split_section.add_item(TextDisplay(self._section_text(
            locale, t(locale, 'progression-rewards-heading-split', count=self.party_size()),
            *self._split_lines(locale, split_payload)
        )))
        container.add_item(split_section)
        container.add_item(Separator())

        options = self._build_party_member_options(self.quest)
        if options:
            container.add_item(ActionRow(selects.QuestRewardCharacterSelect(self, options)))

        bonus_button = buttons.QuestRewardEditButton(self, self.BUCKET_BONUS)
        bonus_button.disabled = self.selected_character_id is None
        bonus_section = Section(accessory=bonus_button)
        if self.selected_character_id is None:
            hint_id = 'progression-rewards-bonus-hint' if options else 'progression-rewards-bonus-no-party'
            bonus_text = f'{t(locale, "progression-rewards-heading-bonus")}\n{t(locale, hint_id)}'
        else:
            name = escape_markdown(truncate_text(self.selected_character.get(CommonFields.NAME, ''), 100))
            bonus_text = self._section_text(
                locale, t(locale, 'progression-rewards-heading-bonus-for', characterName=name),
                self._describe(locale, self.bucket_payload(self.BUCKET_BONUS))
            )
        bonus_section.add_item(TextDisplay(bonus_text))
        container.add_item(bonus_section)

        self.add_item(container)

    def _build_party_member_options(self, quest: Dict[str, Any]) -> list[discord.SelectOption]:
        options: list[discord.SelectOption] = []
        party = quest.get(QuestFields.PARTY) or []

        for member_id, character_id, character in self._iter_party_members(party):
            name = character.get(CommonFields.NAME, f'Character {character_id}')
            options.append(discord.SelectOption(
                label=name[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                value=str(character_id)[:DiscordLimits.STRING_SELECT_OPTION_VALUE],
                default=str(character_id) == self.selected_character_id
            ))

        return options[:DiscordLimits.SELECT_OPTIONS]

    @staticmethod
    def _iter_party_members(party: Any) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        for player in party if isinstance(party, list) else []:
            if not isinstance(player, dict):
                continue
            for member_id, chars in player.items():
                if not isinstance(chars, dict):
                    continue
                for character_id, character in chars.items():
                    if isinstance(character, dict):
                        yield str(member_id), str(character_id), character


class EditQuestView(LocaleLayoutView):
    """View for editing individual quest fields with per-field edit buttons."""

    def __init__(self, quest):
        super().__init__(timeout=None)
        self.quest = quest
        self.quest_role_mode = 'temporary'
        self.assigned_roles = []
        self.quest_boards = []
        self.quest_board = None
        self.post_missing = False
        self.progression_config = {}

    async def setup(self, bot, interaction=None):
        try:
            guild_id = self.quest[QuestFields.GUILD_ID]
            self.progression_config = await get_progression_config(bot, guild_id)

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: self.quest[QuestFields.QUEST_ID]},
                cache_id=f"{guild_id}:{self.quest[QuestFields.QUEST_ID]}"
            )
            if query:
                self.quest = query

            await sanitize_quest_image_urls(bot, self.quest)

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
            self.quest_role_mode = quest_role_mode
            self.assigned_roles = []
            if quest_role_mode == 'static' and interaction:
                assignments_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.QUEST_ROLE_ASSIGNMENTS,
                    query={CommonFields.ID: guild_id}
                )
                if assignments_query:
                    all_assignments = assignments_query.get(ConfigFields.QUEST_ROLE_ASSIGNMENTS, [])
                    guild = interaction.guild
                    bot_top_role = guild.me.top_role
                    self.assigned_roles = [
                        {'userId': a['userId'], 'roleId': a['roleId'], 'roleName': role.name}
                        for a in all_assignments
                        if a['userId'] == str(interaction.user.id)
                        and (role := guild.get_role(a['roleId'])) is not None
                        and not role.managed
                        and role < bot_top_role
                    ]

            self.quest_boards = await get_quest_boards(bot, guild_id)
            self.quest_board = resolve_quest_board(bot, self.quest, self.quest_boards)
            self.post_missing = (
                self.quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED) != QuestStatus.DRAFT
                and get_quest_post_channel(bot, self.quest) is None
            )

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        quest = merge_pending_quest_edits(self.quest)
        has_pending_edits = bool(self.quest.get(QuestFields.PENDING_EDITS))
        not_set = t(locale, 'gm-label-field-not-set')
        container = Container()

        is_draft = self.quest.get(QuestFields.STATUS, QuestStatus.PUBLISHED) == QuestStatus.DRAFT
        if is_draft:
            notice = t(locale, 'progression-quest-draft-notice')
        elif has_pending_edits:
            notice = t(locale, 'gm-label-unpublished-changes', button=t(locale, 'gm-btn-update-post'))
        elif self.post_missing:
            notice = t(locale, 'progression-quest-post-missing', button=t(locale, 'gm-btn-update-post'))
        else:
            notice = None

        if notice:
            container.add_item(TextDisplay(notice))
            publish_row = ActionRow()
            publish_button = buttons.PublishQuestButton(self)
            publish_button.disabled = bool(quest.get(QuestFields.LOCK_STATE, False))
            publish_row.add_item(publish_button)
            if has_pending_edits:
                publish_row.add_item(buttons.DiscardQuestEditsButton(self))
            container.add_item(publish_row)
            container.add_item(Separator())

        gm = quest.get(QuestFields.GM)
        gm_label = t(locale, 'common-embed-label-gm')

        requirements = quest_requirements_text(locale, self.progression_config, quest, public=False)

        title = quest.get(QuestFields.TITLE, '') or not_set
        image_url = quest.get(QuestFields.IMAGE_URL)
        if image_url:
            title_section = Section(accessory=Thumbnail(media=image_url))
            title_section.add_item(TextDisplay(f'# {title}'))
            title_section.add_item(TextDisplay(f'{gm_label} <@!{gm}>'))
            if requirements:
                title_section.add_item(TextDisplay(requirements))
            container.add_item(title_section)
        else:
            container.add_item(TextDisplay(f'# {title}'))
            container.add_item(TextDisplay(f'{gm_label} <@!{gm}>'))
            if requirements:
                container.add_item(TextDisplay(requirements))

        container.add_item(Separator())

        large_image_url = quest.get(QuestFields.LARGE_IMAGE_URL)
        if large_image_url:
            container.add_item(MediaGallery(MediaGalleryItem(media=large_image_url)))
            container.add_item(Separator())

        description = quest.get(QuestFields.DESCRIPTION, '')
        if description:
            container.add_item(TextDisplay(truncate_text(description, 2000)))
        else:
            container.add_item(TextDisplay(f'*{t(locale, "gm-label-description-not-set")}*'))

        container.add_item(Separator())

        max_party_size = quest.get(QuestFields.MAX_PARTY_SIZE, 1)
        container.add_item(TextDisplay(
            t(locale, 'gm-label-current-party-size', value=str(max_party_size))
        ))

        if self.quest_role_mode in ('temporary', 'static'):
            party_role_id = quest.get(QuestFields.PARTY_ROLE_ID)
            party_role_name = quest.get(QuestFields.PARTY_ROLE_NAME)
            if self.quest_role_mode == 'static' and party_role_id:
                role_display = f'<@&{party_role_id}>'
            elif self.quest_role_mode == 'temporary' and party_role_name:
                role_display = party_role_name
            else:
                role_display = not_set
            container.add_item(TextDisplay(
                t(locale, 'gm-label-current-party-role', value=role_display)
            ))

        container.add_item(TextDisplay(t(
            locale, 'gm-label-current-quest-board',
            value=self.quest_board.mention if self.quest_board else not_set
        )))
        if any(board != self.quest_board for board in self.quest_boards):
            container.add_item(ActionRow(
                selects.QuestBoardSelect(self, self.quest_boards, self.quest_board)
            ))

        container.add_item(Separator())

        action_row = ActionRow()
        action_row.add_item(buttons.EditQuestDetailsComboButton(self))
        action_row.add_item(buttons.EditQuestImagesComboButton(self))
        requirements_button = Button(
            label=t(locale, 'progression-requirements-btn-edit')[:DiscordLimits.BUTTON_LABEL],
            style=discord.ButtonStyle.primary,
            custom_id='edit_quest_requirements'
        )
        requirements_button.callback = self.open_requirements
        action_row.add_item(requirements_button)
        container.add_item(action_row)

        nav_row = ActionRow()
        nav_row.add_item(buttons.BackToManageQuestButton(self.quest, locale=locale))
        container.add_item(nav_row)

        self.add_item(container)


    async def open_requirements(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            view = RequirementsView(QuestRequirementsTarget(self.quest))
            await setup_view(view, interaction)
            await interaction.edit_original_response(view=view)
        except Exception as e:
            await log_exception(e, interaction)


class GMPlayerMenuView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(GMBaseView))
        header_section.add_item(TextDisplay(f'**{t(locale, "gm-title-player-management")}**'))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(t(locale, 'gm-desc-player-management')))

        self.add_item(container)


class RemovePlayerView(LocaleLayoutView):
    def __init__(self, quest):
        super().__init__(timeout=None)
        self.quest = quest
        self.selected_member_id = None
        self.selected_character_id = None
        self.remove_player_select = selects.RemovePlayerSelect(self)

        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(
            accessory=buttons.BackToManageQuestButton(self.quest, locale=locale)
        )
        header_section.add_item(TextDisplay(
            f'**{t(locale, "gm-title-remove-player", questTitle=self.quest[QuestFields.TITLE])}**'
        ))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(t(locale, 'gm-desc-remove-player-notes')))

        remove_player_select_row = ActionRow(self.remove_player_select)
        container.add_item(remove_player_select_row)

        self.add_item(container)

    async def setup(self):
        try:
            self.remove_player_select.options.clear()

            options = []
            party = self.quest[QuestFields.PARTY]
            wait_list = self.quest[QuestFields.WAIT_LIST]
            if party:
                for player in party:
                    for member_id in player:
                        for character_id in player[str(member_id)]:
                            character = player[str(member_id)][str(character_id)]
                            char_name = character[CommonFields.NAME]
                            options.append(discord.SelectOption(
                                label=f'{char_name}'[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                                value=member_id[:DiscordLimits.STRING_SELECT_OPTION_VALUE]
                            ))
            if wait_list:
                for player in wait_list:
                    for member_id in player:
                        for character_id in player[str(member_id)]:
                            character = player[str(member_id)][str(character_id)]
                            char_name = character[CommonFields.NAME]
                            options.append(discord.SelectOption(
                                label=f'{char_name}'[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                                value=member_id[:DiscordLimits.STRING_SELECT_OPTION_VALUE]
                            ))
            if not party and not wait_list:
                locale = getattr(self, 'locale', DEFAULT_LOCALE)
                no_players_text = t(locale, 'gm-label-no-players-in-roster')
                options.append(discord.SelectOption(
                    label=no_players_text[:DiscordLimits.STRING_SELECT_OPTION_LABEL],
                    value='None'
                ))
                self.remove_player_select.placeholder = no_players_text[:DiscordLimits.SELECT_PLACEHOLDER]
                self.remove_player_select.disabled = True

            self.remove_player_select.options = options
            self.build_view()
        except Exception as e:
            await log_exception(e)

    async def confirm_callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            guild_id = interaction.guild_id
            guild = interaction.guild

            refreshed_quest = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={
                    QuestFields.GUILD_ID: guild_id,
                    QuestFields.QUEST_ID: self.quest[QuestFields.QUEST_ID]
                },
                cache_id=f'{guild_id}:{self.quest[QuestFields.QUEST_ID]}'
            )
            if not refreshed_quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')
            self.quest = refreshed_quest
            quest = self.quest
            quest_id = quest[QuestFields.QUEST_ID]
            message_id = quest[QuestFields.MESSAGE_ID]
            party = quest[QuestFields.PARTY]
            wait_list = quest[QuestFields.WAIT_LIST]
            max_wait_list_size = quest[QuestFields.MAX_WAIT_LIST_SIZE]
            lock_state = quest[QuestFields.LOCK_STATE]
            rewards = quest[QuestFields.REWARDS]

            removed_member_id = self.selected_member_id
            member = await get_guild_member(guild, int(removed_member_id))

            channel = get_quest_post_channel(bot, quest)

            party_role_id = quest[QuestFields.PARTY_ROLE_ID]

            role = None
            if lock_state and party_role_id:
                role = guild.get_role(party_role_id)
                if role:
                    check_role_hierarchy(guild, role)

                if role and member:
                    await member.remove_roles(role)
                elif not role:
                    logger.warning(f'Quest role {party_role_id} no longer exists in guild {guild_id}. '
                                   f'Skipping role removal for member {removed_member_id}.')
                    try:
                        gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                        await interaction.user.send(
                            t(
                                gm_locale, 'gm-dm-role-not-found',
                                roleId=str(party_role_id),
                                questTitle=quest[QuestFields.TITLE]
                            )
                        )
                    except discord.errors.Forbidden:
                        logger.warning(f'Could not DM {interaction.user.id} about missing quest role.')
                elif not member:
                    logger.warning(f'Could not find member {removed_member_id} in guild {guild_id} to remove quest '
                                   f'role.')

            removal_embed = None
            guild_name = guild.name
            player_found = False
            for waiting_player in wait_list:
                if removed_member_id in waiting_player:
                    wait_list.remove(waiting_player)
                    player_found = True
                    removed_locale = await resolve_locale(bot=bot, user_id=int(removed_member_id), guild_id=guild_id)
                    removal_embed = _build_quest_dm_embed(
                        removed_locale, 'gm-dm-title-player-removed', 'gm-dm-desc-player-removed-waitlist',
                        quest, guild_name, color=discord.Color.red(), questTitle=quest[QuestFields.TITLE]
                    )
                    break

            if not player_found:
                for player in party:
                    if removed_member_id in player:
                        removed_locale = await resolve_locale(
                            bot=bot, user_id=int(removed_member_id), guild_id=guild_id
                        )
                        removal_embed = _build_quest_dm_embed(
                            removed_locale, 'gm-dm-title-player-removed', 'gm-dm-desc-player-removed',
                            quest, guild_name, color=discord.Color.red(), questTitle=quest[QuestFields.TITLE]
                        )
                        party.remove(player)

                        if max_wait_list_size > 0 and wait_list:
                            new_player = wait_list.pop(0)
                            party.append(new_player)

                            for key in new_player:
                                new_member = await get_guild_member(guild, int(key))
                                if new_member:
                                    try:
                                        promoted_locale = await resolve_locale(
                                            bot=bot, user_id=int(key), guild_id=guild_id
                                        )
                                        promo_embed = _build_quest_dm_embed(
                                            promoted_locale, 'gm-dm-title-party-promotion',
                                            'gm-dm-desc-party-promotion', quest, guild_name,
                                            color=discord.Color.green(),
                                            questTitle=quest[QuestFields.TITLE]
                                        )
                                        await new_member.send(embed=promo_embed)

                                        if role and lock_state:
                                            await new_member.add_roles(role)
                                    except discord.errors.Forbidden as e:
                                        logger.warning(f'Could not DM {new_member.id} about party promotion: {e}')
                                    except Exception as e:
                                        logger.warning(f'Unhandled exception when attempting to DM '
                                                       f'{new_member.id}: {e}')
                                else:
                                    logger.warning(f'Could not find member ID {key} in guild {guild.id}.')

                        if rewards:
                            if self.selected_character_id in rewards:
                                del rewards[self.selected_character_id]
                        break

            result = await replace_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                new_data=self.quest,
                cache_id=f'{guild_id}:{quest_id}',
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            gm_member = await get_guild_member(guild, interaction.user.id)
            if gm_member:
                gm_locale = await resolve_locale(bot=bot, user_id=interaction.user.id, guild_id=guild_id)
                gm_embed = _build_quest_dm_embed(
                    gm_locale, 'gm-dm-title-player-removed-confirm', 'gm-dm-desc-player-removed-confirm',
                    quest, guild_name, color=discord.Color.orange(), questTitle=quest[QuestFields.TITLE]
                )
                await gm_member.send(embed=gm_embed)
            else:
                logger.warning(f'Could not find GM member {interaction.user.id} in guild {guild_id} to notify about '
                               f'player removal from quest.')

            was_resent = False
            if channel:
                quest_view = QuestPostView(self.quest)
                await setup_view(quest_view, interaction)
                new_message_id, was_resent = await edit_or_resend(channel, message_id, view=quest_view)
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
                self.quest[QuestFields.MESSAGE_ID] = new_message_id

            await setup_view(self, interaction)
            await interaction.edit_original_response(view=self)

            if member and removal_embed:
                try:
                    await member.send(embed=removal_embed)
                except discord.errors.Forbidden as e:
                    logger.warning(f'Could not DM {member.id} about removal from quest: {e}')
                except Exception as e:
                    logger.error(f'Error sending removal DM to {member.id}: {e}')
            else:
                logger.warning(
                    f'Could not find member {removed_member_id} in guild '
                    f'{guild_id} to notify about removal from quest.'
                )
            if not channel:
                raise UserFeedbackError(message_id='gm-error-quest-board-missing')
        except Exception as e:
            await log_exception(e, interaction)


class QuestPostView(LocaleLayoutView):
    def __init__(self, quest):
        super().__init__(timeout=None)
        self.quest = quest
        self.announce_role = None
        self.progression_config = {}
        self.setup_done = False

    async def setup(self, bot=None):
        try:
            if bot and not self.setup_done:
                guild_id = self.quest.get(QuestFields.GUILD_ID)
                if guild_id:
                    self.locale = await resolve_locale(bot=bot, guild_id=guild_id)
                    announce_query = await get_cached_data(
                        bot=bot,
                        mongo_database=bot.gdb,
                        collection_name=DatabaseCollections.ANNOUNCE_ROLE,
                        query={CommonFields.ID: guild_id}
                    )
                    if announce_query:
                        self.announce_role = announce_query.get(ConfigFields.ANNOUNCE_ROLE)
                    self.setup_done = True
            if bot:
                await sanitize_quest_image_urls(bot, self.quest)
                if self.quest.get(QuestFields.REQUIREMENTS) and self.quest.get(QuestFields.GUILD_ID):
                    self.progression_config = await get_progression_config(
                        bot, self.quest[QuestFields.GUILD_ID]
                    )
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        quest = self.quest
        container = Container()

        title = quest.get(QuestFields.TITLE, '')
        lock_state = quest.get(QuestFields.LOCK_STATE, False)
        if lock_state:
            title = f'{title} {t(locale, "common-label-locked")}'

        gm = quest.get(QuestFields.GM)
        gm_label = t(locale, 'common-embed-label-gm')

        requirements = quest_requirements_text(locale, self.progression_config, quest)

        image_url = quest.get(QuestFields.IMAGE_URL)
        if image_url:
            title_section = Section(accessory=Thumbnail(media=image_url))
            title_section.add_item(TextDisplay(f'# {title}'))
            title_section.add_item(TextDisplay(f'{gm_label} <@!{gm}>'))
            if requirements:
                title_section.add_item(TextDisplay(requirements))
            container.add_item(title_section)
        else:
            container.add_item(TextDisplay(f'# {title}'))
            container.add_item(TextDisplay(f'{gm_label} <@!{gm}>'))
            if requirements:
                container.add_item(TextDisplay(requirements))

        container.add_item(Separator())

        large_image_url = quest.get(QuestFields.LARGE_IMAGE_URL)
        if large_image_url:
            container.add_item(MediaGallery(MediaGalleryItem(media=large_image_url)))
            container.add_item(Separator())

        description = quest.get(QuestFields.DESCRIPTION, '')
        if description:
            container.add_item(TextDisplay(truncate_text(description, 3000)))

        container.add_item(Separator())

        party = quest.get(QuestFields.PARTY, [])
        max_party_size = quest.get(QuestFields.MAX_PARTY_SIZE, 0)
        formatted_party = self._format_player_list(party)
        party_label = t(locale, 'common-embed-field-party')
        party_text = f'**{party_label} ({len(party)}/{max_party_size})**\n'
        party_text += truncate_text(formatted_party, 500) or t(locale, 'common-label-none')
        container.add_item(TextDisplay(party_text))

        wait_list = quest.get(QuestFields.WAIT_LIST, [])
        max_wait_list_size = quest.get(QuestFields.MAX_WAIT_LIST_SIZE, 0)
        if max_wait_list_size > 0:
            formatted_wait_list = self._format_player_list(wait_list)
            wait_label = t(locale, 'common-embed-field-wait-list')
            wait_text = f'**{wait_label} ({len(wait_list)}/{max_wait_list_size})**\n'
            wait_text += truncate_text(formatted_wait_list, 500) or t(locale, 'common-label-none')
            container.add_item(TextDisplay(wait_text))

        container.add_item(Separator())

        if not lock_state:
            actions = ActionRow()
            join_button = Button(
                label=t(locale, 'gm-btn-join')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.success,
                custom_id='join_quest_button'
            )
            join_button.callback = self.join_callback
            leave_button = Button(
                label=t(locale, 'gm-btn-leave')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.danger,
                custom_id='leave_quest_button'
            )
            leave_button.callback = self.leave_callback
            actions.add_item(join_button)
            actions.add_item(leave_button)
            container.add_item(actions)
            container.add_item(Separator())

        if self.announce_role and self.announce_role != 0:
            container.add_item(TextDisplay(f'{self.announce_role}'))

        quest_id = quest.get(QuestFields.QUEST_ID, '')
        container.add_item(TextDisplay(t(locale, 'common-embed-footer-quest-id', questId=quest_id)))

        self.add_item(container)

    @staticmethod
    def _format_player_list(player_list):
        """Format a party or wait list into a string of member mentions with character names."""
        lines = []
        if player_list:
            for player in player_list:
                for member_id in player:
                    for character_id in player[str(member_id)]:
                        character = player[str(member_id)][str(character_id)]
                        lines.append(f'- <@!{member_id}> as {character[CharacterFields.NAME]}')
        return '\n'.join(lines)

    async def join_callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            guild_id = interaction.guild_id
            user_id = interaction.user.id
            quest_id = self.quest[QuestFields.QUEST_ID]

            quest = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                cache_id=f'{guild_id}:{quest_id}'
            )
            if not quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            current_party = quest[QuestFields.PARTY]
            current_wait_list = quest[QuestFields.WAIT_LIST]
            for player_list in (current_party, current_wait_list):
                for player in player_list:
                    if str(user_id) in player:
                        for character_id, character_data in player[str(user_id)].items():
                            raise UserFeedbackError(
                                message_id='gm-error-already-on-quest',
                                characterName=character_data[CommonFields.NAME]
                            )
            max_wait_list_size = quest[QuestFields.MAX_WAIT_LIST_SIZE]
            max_party_size = quest[QuestFields.MAX_PARTY_SIZE]

            player_characters = await get_cached_data(
                bot=bot,
                mongo_database=bot.mdb,
                collection_name=DatabaseCollections.CHARACTERS,
                query={CommonFields.ID: user_id}
            )
            if (not player_characters or
                    CharacterFields.ACTIVE_CHARACTERS not in player_characters or
                    str(guild_id) not in player_characters[CharacterFields.ACTIVE_CHARACTERS]):
                raise UserFeedbackError(
                    t(getattr(self, 'locale', DEFAULT_LOCALE), 'gm-error-no-active-character-long'),
                    message_id='gm-error-no-active-character-long'
                )
            active_character_id = player_characters[CharacterFields.ACTIVE_CHARACTERS][str(guild_id)]
            active_character = player_characters[CharacterFields.CHARACTERS][active_character_id]

            if quest[QuestFields.LOCK_STATE]:
                raise UserFeedbackError(
                    message_id='gm-error-quest-locked',
                    questTitle=quest[QuestFields.TITLE]
                )
            else:
                if quest.get(QuestFields.REQUIREMENTS):
                    member_locale = await resolve_locale(interaction)
                    check_character(
                        member_locale,
                        t(member_locale, 'progression-requirements-quest-failed',
                          characterName=escape_markdown(active_character.get(CharacterFields.NAME, '')),
                          questTitle=escape_markdown(quest.get(QuestFields.TITLE, ''))),
                        await get_progression_config(bot, guild_id), active_character, guild_id,
                        quest[QuestFields.REQUIREMENTS], 'progression-requirements-quest-failed-hidden'
                    )
                new_player_entry = {f'{user_id}': {f'{active_character_id}': active_character}}
                if max_wait_list_size > 0:
                    if len(current_party) < max_party_size:
                        result = await update_cached_data(
                            bot=bot,
                            mongo_database=bot.gdb,
                            collection_name=DatabaseCollections.QUESTS,
                            query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                            update_data={'$push': {QuestFields.PARTY: new_player_entry}},
                            cache_id=f'{guild_id}:{quest_id}',
                            upsert=False
                        )
                        if result.matched_count == 0:
                            raise UserFeedbackError(message_id='gm-error-quest-not-found')
                        current_party.append(new_player_entry)
                    elif len(current_party) >= max_party_size and len(current_wait_list) < max_wait_list_size:
                        result = await update_cached_data(
                            bot=bot,
                            mongo_database=bot.gdb,
                            collection_name=DatabaseCollections.QUESTS,
                            query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                            update_data={'$push': {QuestFields.WAIT_LIST: new_player_entry}},
                            cache_id=f'{guild_id}:{quest_id}',
                            upsert=False
                        )
                        if result.matched_count == 0:
                            raise UserFeedbackError(message_id='gm-error-quest-not-found')
                        current_wait_list.append(new_player_entry)

                    else:
                        raise UserFeedbackError(
                            message_id='gm-error-quest-full',
                            questTitle=quest[QuestFields.TITLE]
                        )
                else:
                    if len(current_party) < max_party_size:
                        result = await update_cached_data(
                            bot=bot,
                            mongo_database=bot.gdb,
                            collection_name=DatabaseCollections.QUESTS,
                            query={QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id},
                            update_data={'$push': {QuestFields.PARTY: new_player_entry}},
                            cache_id=f'{guild_id}:{quest_id}',
                            upsert=False
                        )
                        if result.matched_count == 0:
                            raise UserFeedbackError(message_id='gm-error-quest-not-found')
                        current_party.append(new_player_entry)
                    else:
                        raise UserFeedbackError(
                            message_id='gm-error-quest-full',
                            questTitle=quest[QuestFields.TITLE]
                        )

                self._sync_roster(quest)
                await self.setup(bot=bot)
                await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)

    def _sync_roster(self, quest):
        """
        Copies the live roster from a fresh quest doc into this post's quest object.
        """
        for field in (QuestFields.PARTY, QuestFields.WAIT_LIST, QuestFields.MAX_PARTY_SIZE,
                      QuestFields.REQUIREMENTS):
            if field in quest:
                self.quest[field] = quest[field]

    async def leave_callback(self, interaction: discord.Interaction):
        try:
            await interaction.response.defer()
            bot = interaction.client
            guild_id = interaction.guild_id
            user_id = interaction.user.id
            guild = interaction.client.get_guild(guild_id)
            quest_id = self.quest[QuestFields.QUEST_ID]
            query = {QuestFields.GUILD_ID: guild_id, QuestFields.QUEST_ID: quest_id}
            cache_id = f'{guild_id}:{quest_id}'

            quest = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query=query,
                cache_id=cache_id
            )
            if not quest:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            in_party = any(str(user_id) in player for player in quest.get(QuestFields.PARTY) or [])
            in_wait_list = any(str(user_id) in player for player in quest.get(QuestFields.WAIT_LIST) or [])
            if not in_party and not in_wait_list:
                raise UserFeedbackError(
                    t(getattr(self, 'locale', DEFAULT_LOCALE), 'gm-error-not-signed-up'),
                    message_id='gm-error-not-signed-up'
                )

            roster_field = QuestFields.WAIT_LIST if in_wait_list else QuestFields.PARTY
            result = await update_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUESTS,
                query=query,
                update_data={'$pull': {roster_field: {str(user_id): {'$exists': True}}}},
                cache_id=cache_id,
                upsert=False
            )
            if result.matched_count == 0:
                raise UserFeedbackError(message_id='gm-error-quest-not-found')

            if not in_wait_list:
                promoted = await promote_from_wait_list(bot, guild_id, quest_id)
                await notify_promoted_players(bot, guild, quest, promoted)

            fresh_quest = await bot.gdb[DatabaseCollections.QUESTS].find_one(query)
            if fresh_quest:
                self._sync_roster(fresh_quest)

            await self.setup(bot=bot)
            await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)


class ViewCharacterView(LocaleLayoutView):
    def __init__(self, member_id, character_data, currency_config, progression_config=None, guild_id=None,
                 locale=DEFAULT_LOCALE):
        super().__init__(timeout=None)
        self.locale = locale

        container = Container()

        name = character_data.get(CommonFields.NAME, 'Unknown')
        container.add_item(TextDisplay(content=t(
            locale, 'gm-title-character-sheet',
            characterName=name, memberId=str(member_id)
        )))
        container.add_item(Separator())

        progression_lines = format_track_lines(
            locale, progression_config, resolve_values(progression_config, character_data, guild_id),
            include_hidden=True
        )
        if progression_lines:
            container.add_item(TextDisplay(truncate_text(
                t(locale, 'progression-sheet-heading') + '\n'
                + '\n'.join(escape_markdown(line) for line in progression_lines),
                1500
            )))
            container.add_item(Separator())

        inventory_display = format_inventory_by_container(character_data, currency_config, locale=locale)
        container.add_item(TextDisplay(f'{t(locale, "gm-label-possessions")}\n\n{inventory_display}'))

        self.add_item(container)

        nav_row = ActionRow()
        nav_row.add_item(MenuDoneButton())
        self.add_item(nav_row)
