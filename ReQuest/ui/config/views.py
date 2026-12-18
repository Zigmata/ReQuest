import io
import json
import logging
import math
from collections import namedtuple
from datetime import datetime, timezone, time
from typing import List

import discord
from discord import ButtonStyle
from discord.ui import (
    Container,
    Section,
    Separator,
    ActionRow,
    Button,
    TextDisplay,
    Thumbnail
)
from titlecase import titlecase

from ReQuest.ui.common import modals as common_modals, views as common_views
from ReQuest.ui.common.views import LocaleLayoutView
from ReQuest.ui.common.buttons import MenuViewButton, BackButton
from ReQuest.ui.common.requirements import RequirementsTarget, RequirementsView
from ReQuest.ui.common.enums import (
    InventoryType, QuestRoleMode, ShopChannelType, RestockMode, ScheduleType, RoleplayMode,
    RoleplayNotificationMode
)
from ReQuest.ui.config import buttons, modals, selects
from ReQuest.ui.config.buttons import AddShopJSONButton
from ReQuest.utilities.constants import (
    ConfigFields, CurrencyFields, ShopFields, RestockFields, RoleplayFields, CommonFields,
    DatabaseCollections, DiscordLimits, DisplayLimits, MAX_QUEST_ROLES_PER_GM,
    RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS, AwardSource, CharacterFields, ProgressionFields, ProgressionLimits,
    SheetFields, SheetLimits, SheetSection
)
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE
from ReQuest.utilities.currency import (
    format_complex_cost, format_price_string, format_consolidated_totals, find_currency_or_denomination,
    split_base_amount
)
from ReQuest.utilities.db_cache import (
    get_cached_data, update_cached_data, encode_mongo_key, decode_mongo_key
)
from ReQuest.utilities.discord_utils import (
    strip_id, escape_markdown, get_guild_channel, truncate_text, setup_view
)
from ReQuest.utilities.exceptions import log_exception, UserFeedbackError
from ReQuest.utilities.progression import (
    RenderableInputError, find_track, format_value, get_tracks, is_derived, is_hidden, require_valid_config,
    resolve_values, track_default, track_max
)
from ReQuest.utilities.character_sheet import (
    SAMPLE_GUILD_ID, build_sheet_pages, format_summary, get_sheet_config, sample_character, save_sheet_config,
    sheet_sections, sheet_tracks, summary_tracks, visible_tracks
)
from ReQuest.utilities.requirements import requirement_lines
from ReQuest.utilities.progression_config import (
    EXAMPLE_CONFIG, WARNING_SOURCE, add_tracks, available_sources, clear_derivation, clear_track_values,
    dependents_of, export_config, find_reward_warnings, format_diff, format_labels, format_range,
    format_references, format_track_heading, format_track_source_line,
    get_progression_config, get_saved_reward_tracks, paginate_by_length, references_to, remove_track,
    save_progression_tracks, seed_source_from_values, snapshot_derived_values, update_track
)
from ReQuest.utilities.rewards import describe_reward, payload_from_document
from ReQuest.utilities.shop import get_shop_stock

logger = logging.getLogger(__name__)


class ConfigBaseView(common_views.MenuBaseView):
    def __init__(self, locale=None):
        locale = locale or DEFAULT_LOCALE
        super().__init__(
            title=t(locale, 'config-title-main-menu'),
            menu_items=[
                {
                    'name': t(locale, 'config-menu-config-wizard'),
                    'description': t(locale, 'config-menu-desc-config-wizard'),
                    'view_class': ConfigWizardView
                },
                {
                    'name': t(locale, 'config-menu-channels'),
                    'description': t(locale, 'config-menu-desc-channels'),
                    'view_class': ConfigChannelsView
                },
                {
                    'name': t(locale, 'config-menu-currency'),
                    'description': t(locale, 'config-menu-desc-currency'),
                    'view_class': ConfigCurrencyView
                },
                {
                    'name': t(locale, 'progression-menu-name'),
                    'description': t(locale, 'progression-menu-desc'),
                    'view_class': ConfigProgressionView
                },
                {
                    'name': t(locale, 'config-menu-players'),
                    'description': t(locale, 'config-menu-desc-players'),
                    'view_class': ConfigPlayersView
                },
                {
                    'name': t(locale, 'config-menu-quests'),
                    'description': t(locale, 'config-menu-desc-quests'),
                    'view_class': ConfigQuestsView
                },
                {
                    'name': t(locale, 'config-menu-rp-rewards'),
                    'description': t(locale, 'config-menu-desc-rp-rewards'),
                    'view_class': ConfigRoleplayView
                },
                {
                    'name': t(locale, 'config-menu-roles'),
                    'description': t(locale, 'config-menu-desc-roles'),
                    'view_class': ConfigRolesView
                },
                {
                    'name': t(locale, 'config-menu-shops'),
                    'description': t(locale, 'config-menu-desc-shops'),
                    'view_class': ConfigShopsView
                },
                {
                    'name': t(locale, 'config-menu-language'),
                    'description': t(locale, 'config-menu-desc-language'),
                    'view_class': ConfigLanguageView
                }
            ],
            menu_level=0,
            locale=locale
        )


class ConfigWizardView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.pages = []
        self.current_page = 0
        self.total_pages = 5

        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.accessory.label = t(locale, 'config-btn-quit')[:DiscordLimits.BUTTON_LABEL]
        header_section.add_item(TextDisplay(t(locale, 'config-title-wizard')))
        container.add_item(header_section)
        container.add_item(Separator())

        if not self.pages:
            container.add_item(TextDisplay(t(locale, 'config-wizard-intro')))
            container.add_item(Separator())

            container.add_item(ActionRow(buttons.ScanServerButton(self)))
        else:
            page_data = self.pages[self.current_page]

            if 'custom_sections' in page_data:
                if page_data.get('content'):
                    container.add_item(TextDisplay(page_data['content']))
                    container.add_item(Separator())

                for section_data in page_data['custom_sections']:
                    content = section_data.get('content')
                    button = section_data.get('shortcut_button')

                    if content and button:
                        section = Section(accessory=button)
                        section.add_item(TextDisplay(content))
                        container.add_item(section)
                        container.add_item(Separator())
                    elif content:
                        container.add_item(TextDisplay(content))
                        container.add_item(Separator())
            else:
                content_text = page_data['content']
                shortcut_button = page_data.get('shortcut_button')

                if shortcut_button:
                    section = Section(accessory=shortcut_button)
                    section.add_item(TextDisplay(content_text))
                    container.add_item(section)
                    container.add_item(Separator())
                else:
                    container.add_item(TextDisplay(content_text))
                    container.add_item(Separator())

            nav_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='wizard_prev_page',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page_callback
            nav_row.add_item(prev_button)

            page_button = Button(
                label=t(
                    locale, 'common-page-display',
                    current=str(self.current_page + 1), total=str(len(self.pages))
                )[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='wizard_page_indicator'
            )
            page_button.callback = self.show_page_jump_modal
            nav_row.add_item(page_button)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='wizard_next_page',
                disabled=(self.current_page == len(self.pages) - 1)
            )
            next_button.callback = self.next_page_callback
            nav_row.add_item(next_button)

            scan_button = buttons.ScanServerButton(self)
            scan_button.label = t(locale, 'config-btn-re-scan')[:DiscordLimits.BUTTON_LABEL]
            nav_row.add_item(scan_button)

            container.add_item(nav_row)

        self.add_item(container)

    async def prev_page_callback(self, interaction: discord.Interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def show_page_jump_modal(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            logging.error(f'Failed to send PageJumpModal: {e}')
            await interaction.response.send_message(t(locale, 'common-error-page-selector'), ephemeral=True)

    async def next_page_callback(self, interaction: discord.Interaction):
        if self.current_page < len(self.pages) - 1:
            self.current_page += 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    def validate_bot_permission(self, guild, guild_locale=None):
        """
        Validate the bot's global permissions.
        Returns (permissions_text, language_text, has_warnings)
        """
        locale = self.locale
        language_display = (
            guild_locale
            or t(locale, 'config-wizard-server-language-default')
        )
        language_text = (
            t(locale, 'config-wizard-server-language-desc') + '\n' +
            t(locale, 'config-wizard-server-language',
              language=language_display)
        )

        try:
            bot_member = guild.me
            bot_perms = bot_member.guild_permissions

            required_permissions = {
                'view_channel': t(locale, 'config-wizard-perm-view-channels'),
                'manage_roles': t(locale, 'config-wizard-perm-manage-roles'),
                'send_messages': t(locale, 'config-wizard-perm-send-messages'),
                'attach_files': t(locale, 'config-wizard-perm-attach-files'),
                'add_reactions': t(locale, 'config-wizard-perm-add-reactions'),
                'use_external_emojis': t(locale, 'config-wizard-perm-use-external-emoji'),
                'manage_messages': t(locale, 'config-wizard-perm-manage-messages'),
                'read_message_history': t(locale, 'config-wizard-perm-read-message-history')
            }

            missing_perms = []

            for attr, name in required_permissions.items():
                if not getattr(bot_perms, attr):
                    missing_perms.append(t(locale, 'config-wizard-missing-perm', permissionName=name))

            report_lines = [
                t(locale, 'config-wizard-bot-permissions-header'),
                t(locale, 'config-wizard-bot-permissions-desc') + '\n',
                t(locale, 'config-wizard-bot-role', roleMention=bot_member.top_role.mention)
            ]

            if missing_perms:
                report_lines.append(t(locale, 'config-wizard-status-warnings'))
                report_lines.extend(missing_perms)
                report_lines.append('')
                report_lines.append(t(locale, 'config-wizard-ensure-permissions'))
                return '\n'.join(report_lines), language_text, True
            else:
                report_lines.append(t(locale, 'config-wizard-status-ok'))
                report_lines.append(t(locale, 'config-wizard-bot-permissions-ok'))
                return '\n'.join(report_lines), language_text, False

        except Exception as e:
            required_perms_list = [
                t(locale, 'config-wizard-perm-view-channels'),
                t(locale, 'config-wizard-perm-manage-roles'),
                t(locale, 'config-wizard-perm-send-messages'),
                t(locale, 'config-wizard-perm-attach-files'),
                t(locale, 'config-wizard-perm-add-reactions'),
                t(locale, 'config-wizard-perm-use-external-emoji'),
                t(locale, 'config-wizard-perm-manage-messages'),
                t(locale, 'config-wizard-perm-read-message-history')
            ]

            report_lines = [
                t(locale, 'config-wizard-bot-permissions-header'),
                t(locale, 'config-wizard-status-scan-failed'),
                t(locale, 'config-wizard-scan-error'),
                t(locale, 'config-wizard-error-type', errorType=type(e).__name__),
                '',
                t(locale, 'config-wizard-required-permissions'),
                '\n'.join([f'- {p}' for p in required_perms_list])
            ]

            return '\n'.join(report_lines), language_text, True

    def validate_roles(self, guild, gm_roles_config, announcement_role_config):
        """
        Validate the permissions for default and GM roles.
        """
        locale = self.locale
        has_warnings = False
        report_lines = [
            t(locale, 'config-wizard-role-header'),
            t(locale, 'config-wizard-role-desc')
        ]

        default_role = guild.default_role
        default_issues = []

        required_default_permissions = {
            'view_channel': t(locale, 'config-wizard-perm-view-channels'),
            'read_message_history': t(locale, 'config-wizard-perm-read-message-history'),
            'send_messages': t(locale, 'config-wizard-perm-send-messages'),
            'send_messages_in_threads': t(locale, 'config-wizard-perm-send-messages-in-threads'),
            'use_application_commands': t(locale, 'config-wizard-perm-use-application-commands')
        }

        for permission, name in required_default_permissions.items():
            if not getattr(default_role.permissions, permission):
                default_issues.append(t(
                    locale, 'config-wizard-missing-permission',
                    permissionName=name
                ))

        dangerous_permissions = {
            'manage_channels': t(locale, 'config-wizard-perm-manage-channels'),
            'manage_roles': t(locale, 'config-wizard-perm-manage-roles'),
            'manage_webhooks': t(locale, 'config-wizard-perm-manage-webhooks'),
            'manage_guild': t(locale, 'config-wizard-perm-manage-server'),
            'manage_nicknames': t(locale, 'config-wizard-perm-manage-nicknames'),
            'kick_members': t(locale, 'config-wizard-perm-kick-members'),
            'ban_members': t(locale, 'config-wizard-perm-ban-members'),
            'moderate_members': t(locale, 'config-wizard-perm-timeout-members'),
            'mention_everyone': t(locale, 'config-wizard-perm-mention-everyone'),
            'manage_messages': t(locale, 'config-wizard-perm-manage-messages'),
            'manage_threads': t(locale, 'config-wizard-perm-manage-threads'),
            'administrator': t(locale, 'config-wizard-perm-administrator')
        }

        for permission, name in dangerous_permissions.items():
            if getattr(default_role.permissions, permission):
                default_issues.append(f'- `{name}`')

        if default_issues:
            has_warnings = True
            report_lines.append(
                t(locale, 'config-wizard-default-role-label') + '\n' +
                t(locale, 'config-wizard-default-role-dangerous')
            )
            report_lines.extend(default_issues)
        else:
            report_lines.append(
                t(locale, 'config-wizard-default-role-label') + '\n' +
                t(locale, 'config-wizard-default-role-ok')
            )

        if not gm_roles_config or not gm_roles_config.get(ConfigFields.GM_ROLES):
            has_warnings = True
            report_lines.append(
                '\n' + t(locale, 'config-wizard-gm-roles-label') + '\n' +
                t(locale, 'config-wizard-no-gm-roles')
            )
        else:
            report_lines.append('\n' + t(locale, 'config-wizard-gm-roles-label'))
            for role_data in gm_roles_config[ConfigFields.GM_ROLES]:
                try:
                    role_id = strip_id(role_data[CommonFields.MENTION])
                    role = guild.get_role(role_id)

                    if not role:
                        has_warnings = True
                        report_lines.append(t(
                            locale, 'config-wizard-role-not-found',
                            roleName=role_data[CommonFields.NAME]
                        ))
                        continue

                    escalation_report = self._has_escalations(role, default_role)

                    if escalation_report.has_escalations:
                        has_warnings = True
                        report_lines.extend(escalation_report.report_lines)
                    else:
                        report_lines.append(t(
                            locale, 'config-wizard-role-ok',
                            roleMention=role.mention
                        ))
                except Exception as e:
                    logger.error(f'Error validating role {role_data}: {e}')
                    report_lines.append(f'- Error validating {role_data[CommonFields.NAME]}')

        if not announcement_role_config or not announcement_role_config.get(ConfigFields.ANNOUNCE_ROLE):
            has_warnings = True
            report_lines.append(
                '\n' + t(locale, 'config-wizard-announcement-role-label') + '\n' +
                t(locale, 'config-wizard-no-announcement-role')
            )
        else:
            try:
                role_id = strip_id(announcement_role_config[ConfigFields.ANNOUNCE_ROLE])
                role = guild.get_role(role_id)

                if not role:
                    has_warnings = True
                    report_lines.append(
                        '\n' + t(locale, 'config-wizard-announcement-role-label') +
                        '\n' + t(locale, 'config-wizard-announcement-role-not-found')
                    )
                else:
                    escalation_report = self._has_escalations(role, default_role)

                    if escalation_report.has_escalations:
                        has_warnings = True
                        report_lines.append('\n' + t(locale, 'config-wizard-announcement-role-label'))
                        report_lines.extend(escalation_report.report_lines)
                    else:
                        report_lines.append(
                            '\n' + t(locale, 'config-wizard-announcement-role-label') +
                            '\n' + t(locale, 'config-wizard-role-ok',
                                     roleMention=role.mention)
                        )
            except Exception as e:
                logger.error(f'Error validating announcement role: {e}')
                report_lines.append('- Error validating Announcement Role')

        if has_warnings:
            return '\n'.join(report_lines), True
        else:
            return '\n'.join(report_lines), False

    def validate_channels(self, guild, channels: List[dict]):
        """
        Validate configured channels and their permissions.
        """
        locale = self.locale
        report_lines = [
            t(locale, 'config-wizard-channel-header'),
            t(locale, 'config-wizard-channel-desc')
        ]

        has_warnings = False

        bot_member = guild.me

        for channel in channels:
            name = channel['name']
            mention = channel['mention']
            required = channel['required']

            if not mention:
                if required:
                    has_warnings = True
                    report_lines.append(
                        f'\n**{name}:**\n' +
                        t(locale, 'config-wizard-channel-no-config-required')
                    )
                else:
                    report_lines.append(f'\n**{name}:**\n' + t(locale, 'config-wizard-channel-not-configured'))
                continue

            try:
                channel_id = strip_id(mention)
                channel = guild.get_channel(channel_id)

                if not channel:
                    has_warnings = True
                    report_lines.append(f'\n**{name}:**\n' + t(locale, 'config-wizard-channel-not-found'))
                    continue

                bot_permissions = channel.permissions_for(bot_member)
                channel_issues = []

                bot_mention = bot_member.mention

                if not bot_permissions.view_channel:
                    channel_issues.append(t(
                        locale, 'config-wizard-bot-cannot-view',
                        botMention=bot_mention
                    ))
                if not bot_permissions.send_messages:
                    channel_issues.append(t(
                        locale, 'config-wizard-bot-cannot-send',
                        botMention=bot_mention
                    ))

                default_role = guild.default_role
                default_permissions = channel.permissions_for(default_role)
                if default_permissions.send_messages:
                    channel_issues.append(t(locale, 'config-wizard-everyone-can-send'))

                if channel_issues:
                    has_warnings = True
                    report_lines.append(f'\n**{name} ({channel.mention}):**')
                    report_lines.extend(channel_issues)
                else:
                    report_lines.append(
                        f'\n**{name} ({channel.mention}):**\n' +
                        t(locale, 'config-wizard-channel-ok')
                    )
            except Exception as e:
                logger.error(f'Error validating channel {name}: {e}')
                report_lines.append(f'- Error validating {name} channel')
                has_warnings = True

        button = MenuViewButton(
            ConfigChannelsView,
            t(locale, 'config-btn-configure-channels')[:DiscordLimits.BUTTON_LABEL]
        )
        button.disabled = not has_warnings

        return truncate_text('\n'.join(report_lines), 3500), button

    def _has_escalations(self, role, default_role):
        locale = self.locale
        report_lines = []
        escalations = []
        for permission_name, value in role.permissions:
            if value and not getattr(default_role.permissions, permission_name):
                formatted_name = permission_name.replace('_', ' ').title()
                escalations.append(formatted_name)

        result = namedtuple('EscalationResult', ['has_escalations', 'report_lines'])
        if escalations:
            if 'Administrator' in escalations:
                escalations_str = 'Administrator'
            else:
                escalations_str = ', '.join(escalations[:3])
                if len(escalations) > 3:
                    escalations_str += t(
                        locale, 'config-wizard-escalation-more',
                        count=str(len(escalations) - 3)
                    )

            report_lines.append(t(
                locale, 'config-wizard-escalation-detected',
                roleMention=role.mention, escalations=escalations_str
            ))
            return result(True, report_lines)
        else:
            return result(False, report_lines)

    def _format_currency_report(self, currency_config):
        locale = self.locale
        report_lines = []
        if not currency_config or not currency_config.get(CurrencyFields.CURRENCIES):
            report_lines.append(t(locale, 'config-wizard-no-currencies'))
            return '\n'.join(report_lines)

        report_lines.append(t(locale, 'config-wizard-configured-currencies'))
        for currency in currency_config[CurrencyFields.CURRENCIES]:
            name = currency[CommonFields.NAME]
            denominations = currency.get(CurrencyFields.DENOMINATIONS, {})

            lines = [f'- **{name}**']

            if denominations:
                denomination_list = []
                for denomination in denominations:
                    denom_name = denomination[CommonFields.NAME]
                    denom_value = denomination[CurrencyFields.VALUE]
                    denomination_list.append(f'  - {denom_name}: {denom_value}')
                lines.extend(denomination_list)
            else:
                lines.append('  - ' + t(locale, 'config-wizard-no-denominations'))

            report_lines.extend(lines)

        return '\n'.join(report_lines)

    def _format_gm_rewards_report(self, gm_rewards_query, progression_config=None, currency_config=None):
        locale = self.locale
        lines = describe_reward(
            locale, payload_from_document(gm_rewards_query), progression_config, currency_config,
            source=AwardSource.QUEST
        )
        if not lines:
            return t(locale, 'config-wizard-gm-rewards-disabled')

        report_lines = [t(locale, 'config-wizard-gm-rewards-enabled')]
        report_lines.extend(f'- {escape_markdown(line)}' for line in lines)
        return truncate_text('\n'.join(report_lines), 1000)

    def _format_progression_report(self, progression_config, saved_reward_tracks) -> str:
        """
        Summarise the server's progression setup for the dashboard: how many tracks there are, and any saved
        reward that would be skipped at payout.
        """
        locale = self.locale
        tracks = get_tracks(progression_config)
        lines = [t(locale, 'progression-wizard-heading')]
        if tracks:
            lines.append(t(locale, 'progression-wizard-track-count', count=len(tracks)))
        else:
            lines.append(t(locale, 'progression-wizard-no-tracks'))
        if saved_reward_tracks:
            for where, name, reason in find_reward_warnings(progression_config, saved_reward_tracks):
                if reason == WARNING_SOURCE:
                    continue
                lines.append(t(
                    locale, f'progression-wizard-warning-{reason}',
                    where=t(locale, f'progression-wizard-where-{where}'), name=escape_markdown(name)
                ))
        return truncate_text('\n'.join(lines), 1000)

    def validate_quest_settings(self, guild, wait_list_query, quest_summary_query,
                                gm_rewards_query, quest_role_mode_query,
                                quest_role_assignments_query, progression_config=None, currency_config=None):
        """Build page 5: quest settings overview + GM quest role audit."""
        locale = self.locale
        components = []

        wait_list_size = (
            wait_list_query.get(ConfigFields.QUEST_WAIT_LIST, 0)
            if wait_list_query else 0
        )
        summary_enabled = (
            quest_summary_query.get('questSummary', False)
            if quest_summary_query else False
        )
        wait_list_display = (
            str(wait_list_size) if wait_list_size > 0
            else t(locale, 'config-label-rp-disabled')
        )
        summary_display = (
            t(locale, 'config-label-rp-enabled') if summary_enabled
            else t(locale, 'config-label-rp-disabled')
        )

        quest_role_mode = (
            quest_role_mode_query.get(ConfigFields.QUEST_ROLE_MODE, 'temporary')
            if quest_role_mode_query else 'temporary'
        )

        quest_section_content = [
            t(locale, 'config-wizard-quest-settings'),
            t(locale, 'config-wizard-quest-wait-list', size=wait_list_display),
            t(locale, 'config-wizard-quest-summary', status=summary_display),
            t(locale, 'config-wizard-quest-role-mode', mode=quest_role_mode.capitalize()),
            '\n' + t(locale, 'config-wizard-gm-rewards-per-quest'),
            self._format_gm_rewards_report(gm_rewards_query, progression_config, currency_config)
        ]
        components.append({
            'content': '\n'.join(quest_section_content),
            'shortcut_button': MenuViewButton(
                ConfigQuestsView,
                t(locale, 'config-btn-configure-quests')[
                    :DiscordLimits.BUTTON_LABEL]
            )
        })

        quest_roles_content = [t(locale, 'config-wizard-quest-roles-label')]

        if quest_role_mode != 'static':
            quest_roles_content.append(
                '- ' + quest_role_mode.capitalize()
            )
        else:
            assignments = (
                quest_role_assignments_query.get(
                    ConfigFields.QUEST_ROLE_ASSIGNMENTS, [])
                if quest_role_assignments_query else []
            )

            if not assignments:
                quest_roles_content.append(
                    t(locale, 'config-wizard-quest-roles-no-assignments')
                )
            else:
                unique_role_ids = {a['roleId'] for a in assignments}
                quest_roles_content.append(
                    t(locale, 'config-wizard-quest-roles-count',
                      count=str(len(unique_role_ids)))
                )

                default_role = guild.default_role
                all_ok = True

                for role_id in sorted(unique_role_ids):
                    role = guild.get_role(int(role_id))
                    gm_user_ids = [
                        a['userId'] for a in assignments
                        if a['roleId'] == role_id
                    ]

                    if not role:
                        all_ok = False
                        quest_roles_content.append(
                            t(locale,
                              'config-wizard-quest-roles-not-found',
                              roleId=role_id)
                        )
                        continue

                    escalation_report = self._has_escalations(
                        role, default_role
                    )

                    if escalation_report.has_escalations:
                        all_ok = False
                        quest_roles_content.extend(
                            escalation_report.report_lines
                        )
                        gm_mentions = [
                            f'<@{uid}>' for uid in gm_user_ids
                        ]
                        quest_roles_content.append(
                            t(locale,
                              'config-wizard-quest-roles-assigned-to',
                              gmNames=', '.join(gm_mentions))
                        )

                if all_ok:
                    quest_roles_content.append(
                        t(locale, 'config-wizard-quest-roles-all-ok')
                    )

        components.append({
            'content': '\n'.join(quest_roles_content),
            'shortcut_button': MenuViewButton(
                ConfigQuestRolesView,
                t(locale, 'config-btn-quest-roles')[
                    :DiscordLimits.BUTTON_LABEL]
            )
        })

        intro_content = [
            t(locale, 'config-wizard-quest-header'),
            t(locale, 'config-wizard-quest-header-desc') + '\n'
        ]

        return {
            'intro': '\n'.join(intro_content),
            'sections': components
        }

    def _format_rp_notification_report(self, guild, roleplay_config) -> List[str]:
        """
        Returns the rp reward notification mode, and any relevant warnings.
        """
        locale = self.locale
        config = roleplay_config or {}
        mode = config.get(RoleplayFields.NOTIFICATION_MODE, RoleplayNotificationMode.DISABLED.value)
        if mode not in selects.RP_NOTIFICATION_MODE_LABELS:
            mode = RoleplayNotificationMode.DISABLED.value

        report_lines = [
            t(locale, 'config-wizard-rp-notifications', mode=t(locale, selects.RP_NOTIFICATION_MODE_LABELS[mode]))
        ]

        if not config.get(RoleplayFields.ENABLED, False) or guild is None:
            return report_lines

        bot_member = guild.me

        if mode == RoleplayNotificationMode.DISABLED.value:
            report_lines.append(t(locale, 'config-wizard-rp-notify-disabled-hint'))
            return report_lines

        if mode in (RoleplayNotificationMode.LOG.value, RoleplayNotificationMode.BOTH.value):
            channel_id = config.get(RoleplayFields.NOTIFICATION_CHANNEL)
            channel = get_guild_channel(guild, channel_id)
            if not channel_id:
                report_lines.append(t(locale, 'config-wizard-rp-notify-no-channel'))
            elif not channel:
                report_lines.append(t(locale, 'config-wizard-rp-notify-channel-not-found'))
            else:
                report_lines.append(t(locale, 'config-wizard-rp-notify-channel', channelMention=channel.mention))
                if bot_member:
                    permissions = channel.permissions_for(bot_member)
                    if not permissions.view_channel:
                        report_lines.append(t(locale, 'config-wizard-bot-cannot-view', botMention=bot_member.mention))
                    if not permissions.send_messages:
                        report_lines.append(t(locale, 'config-wizard-bot-cannot-send', botMention=bot_member.mention))

        if bot_member and mode in (RoleplayNotificationMode.CHANNEL.value, RoleplayNotificationMode.BOTH.value):
            blocked_channels = []
            for channel_id in config.get(RoleplayFields.CHANNELS, []):
                channel = get_guild_channel(guild, channel_id)
                if not channel:
                    continue
                permissions = channel.permissions_for(bot_member)
                if channel.type == discord.ChannelType.forum:
                    can_send = permissions.send_messages_in_threads
                else:
                    can_send = permissions.send_messages
                if not (permissions.view_channel and can_send):
                    blocked_channels.append(channel.mention)

            if blocked_channels:
                channel_list = ', '.join(blocked_channels[:3])
                if len(blocked_channels) > 3:
                    channel_list += t(
                        locale, 'config-wizard-escalation-more', count=str(len(blocked_channels) - 3)
                    )
                report_lines.append(t(
                    locale, 'config-wizard-rp-notify-blocked-channels',
                    botMention=bot_member.mention, channels=channel_list
                ))

        return report_lines

    def _format_rp_currency_reward_report(self, roleplay_config, currency_config) -> List[str]:
        """
        Returns a warning listing rp currency rewards that do not match any configured currency or denomination.
        """
        config = roleplay_config or {}
        if not config.get(RoleplayFields.ENABLED, False):
            return []

        reward_currency = config.get(RoleplayFields.REWARDS, {}).get(RoleplayFields.CURRENCY, {})
        invalid_names = [
            escape_markdown(titlecase(name)) for name in reward_currency
            if find_currency_or_denomination(currency_config, name)[0] is None
        ]
        if not invalid_names:
            return []

        locale = self.locale
        currency_list = ', '.join(invalid_names[:3])
        if len(invalid_names) > 3:
            currency_list += t(locale, 'config-wizard-escalation-more', count=str(len(invalid_names) - 3))
        return [t(locale, 'config-wizard-rp-invalid-currency', currencies=currency_list)]

    def validate_dashboard_settings(self, wait_list_query, quest_summary_query, gm_rewards_query,
                                    progression_config, currency_config, roleplay_config,
                                    shops_config, inventory_config, new_char_shop, static_kits, guild=None,
                                    saved_reward_tracks=None):
        locale = self.locale

        components = []

        components.append({
            'content': self._format_progression_report(progression_config, saved_reward_tracks),
            'shortcut_button': MenuViewButton(
                ConfigProgressionView,
                t(locale, 'progression-btn-configure')[:DiscordLimits.BUTTON_LABEL]
            )
        })

        currency_section_content = [
            t(locale, 'config-wizard-currency-settings'),
            self._format_currency_report(currency_config)
        ]
        components.append({
            'content': '\n'.join(currency_section_content),
            'shortcut_button': MenuViewButton(
                ConfigCurrencyView,
                t(locale, 'config-btn-configure-currency')[:DiscordLimits.BUTTON_LABEL]
            )
        })

        rp_enabled = roleplay_config.get(RoleplayFields.ENABLED, False) if roleplay_config else False
        rp_mode = roleplay_config.get(RoleplayFields.MODE, 'scheduled') if roleplay_config else 'scheduled'
        rp_channels = roleplay_config.get(RoleplayFields.CHANNELS, []) if roleplay_config else []
        rp_status_display = (
            t(locale, 'config-label-rp-enabled') if rp_enabled
            else t(locale, 'config-label-rp-disabled')
        )
        roleplay_section_content = [
            t(locale, 'config-wizard-rp-rewards'),
            t(locale, 'config-wizard-rp-status', status=rp_status_display),
            t(locale, 'config-wizard-rp-mode', mode=rp_mode.capitalize()),
            t(locale, 'config-wizard-rp-channels', count=str(len(rp_channels)))
        ]
        roleplay_section_content.extend(self._format_rp_notification_report(guild, roleplay_config))
        roleplay_section_content.extend(self._format_rp_currency_reward_report(roleplay_config, currency_config))
        components.append({
            'content': '\n'.join(roleplay_section_content),
            'shortcut_button': MenuViewButton(
                ConfigRoleplayView,
                t(locale, 'config-btn-configure-rp-rewards')[:DiscordLimits.BUTTON_LABEL]
            )
        })

        shop_channels = shops_config.get(ShopFields.SHOP_CHANNELS, {}) if shops_config else {}
        shops_section_content = [
            t(locale, 'config-wizard-shops'),
            t(locale, 'config-wizard-shops-count', count=str(len(shop_channels)))
        ]
        if shop_channels:
            shop_entries = []
            for channel_id, data in shop_channels.items():
                mention = f'<#{channel_id}>'
                has_limited_stock = any(
                    item.get(ShopFields.MAX_STOCK) is not None
                    for item in data.get(ShopFields.SHOP_STOCK, [])
                )
                has_restock = data.get(ShopFields.RESTOCK_CONFIG) is not None
                if has_limited_stock and not has_restock:
                    mention += ' — ' + t(locale, 'config-wizard-shop-restock-not-scheduled')
                shop_entries.append(mention)
            shop_entries.sort(key=str.lower)
            for entry in shop_entries[:3]:
                shops_section_content.append(f'  - {entry}')
            if len(shop_entries) > 3:
                shops_section_content.append(
                    '  - ' + t(locale, 'config-wizard-shops-more',
                               count=str(len(shop_entries) - 3))
                )
        components.append({
            'content': '\n'.join(shops_section_content),
            'shortcut_button': MenuViewButton(
                ConfigShopsView,
                t(locale, 'config-btn-configure-shops')[:DiscordLimits.BUTTON_LABEL]
            )
        })

        inv_type = inventory_config.get(ConfigFields.INVENTORY_TYPE, 'none') if inventory_config else 'none'
        shop_items = new_char_shop.get(ShopFields.SHOP_STOCK, []) if new_char_shop else []
        kits = static_kits.get(ConfigFields.KITS, []) if static_kits else []
        new_char_section_content = [
            t(locale, 'config-wizard-new-char-setup'),
            t(locale, 'config-wizard-inventory-type', type=inv_type.capitalize()),
            t(locale, 'config-wizard-new-char-shop-items', count=str(len(shop_items))),
            t(locale, 'config-wizard-static-kits', count=str(len(kits)))
        ]
        components.append({
            'content': '\n'.join(new_char_section_content),
            'shortcut_button': MenuViewButton(
                ConfigPlayersView,
                t(locale, 'config-btn-new-char-setup')[:DiscordLimits.BUTTON_LABEL]
            )
        })

        intro_content = [
            t(locale, 'config-wizard-dashboard-header'),
            t(locale, 'config-wizard-dashboard-desc') + '\n'
        ]

        return {
            'intro': '\n'.join(intro_content),
            'sections': components
        }

    async def run_scan(self, interaction):
        try:
            locale = self.locale
            bot = interaction.client
            guild = interaction.guild
            gdb = interaction.client.gdb

            guild_locale_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.GUILD_LOCALE,
                query={CommonFields.ID: guild.id}
            )
            guild_locale = guild_locale_query.get('locale') if guild_locale_query else None

            bot_permission_text, language_text, bot_permission_warnings = (
                self.validate_bot_permission(guild, guild_locale)
            )

            announcement_role_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.ANNOUNCE_ROLE,
                query={CommonFields.ID: guild.id}
            )
            gm_roles_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.GM_ROLES,
                query={CommonFields.ID: guild.id}
            )

            channels = []
            quest_channel_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.QUEST_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            quest_channel_ids = (quest_channel_query or {}).get(ConfigFields.QUEST_CHANNELS) or []
            for mention in [f'<#{channel_id}>' for channel_id in quest_channel_ids] or [None]:
                channels.append(
                    {
                        'name': t(locale, 'config-wizard-channel-quest-board'),
                        'mention': mention,
                        'required': True}
                )

            player_channel_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.PLAYER_BOARD_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-player-board'),
                    'mention': (player_channel_query[ConfigFields.PLAYER_BOARD_CHANNEL]
                                if player_channel_query else None),
                    'required': False}
            )

            archive_channel_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.ARCHIVE_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-quest-archive'),
                    'mention': archive_channel_query[ConfigFields.ARCHIVE_CHANNEL] if archive_channel_query else None,
                    'required': False
                }
            )

            gm_log_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.GM_TRANSACTION_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-gm-transaction-log'),
                    'mention': gm_log_query[ConfigFields.GM_TRANSACTION_LOG_CHANNEL] if gm_log_query else None,
                    'required': False
                }
            )

            player_transaction_log_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.PLAYER_TRANSACTION_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-player-transaction-log'),
                    'mention': player_transaction_log_query[ConfigFields.PLAYER_TRANSACTION_LOG_CHANNEL]
                    if player_transaction_log_query else None,
                    'required': False
                }
            )

            shop_log_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.SHOP_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-shop-log'),
                    'mention': shop_log_query[ConfigFields.SHOP_LOG_CHANNEL] if shop_log_query else None,
                    'required': False
                }
            )

            approval_queue_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.APPROVAL_QUEUE_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            channels.append(
                {
                    'name': t(locale, 'config-wizard-channel-approval-queue'),
                    'mention': (approval_queue_query[ConfigFields.APPROVAL_QUEUE_CHANNEL]
                                if approval_queue_query else None),
                    'required': False
                }
            )

            wait_list_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.QUEST_WAIT_LIST,
                query={CommonFields.ID: guild.id}
            )
            quest_summary_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.QUEST_SUMMARY,
                query={CommonFields.ID: guild.id}
            )
            gm_rewards_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.GM_REWARDS,
                query={CommonFields.ID: guild.id}
            )
            progression_config = await get_progression_config(bot, guild.id)
            saved_reward_tracks = await get_saved_reward_tracks(bot, guild.id)
            currency_config_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            roleplay_config_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
                query={CommonFields.ID: guild.id}
            )

            shops_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild.id}
            )

            inventory_config_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.INVENTORY_CONFIG,
                query={CommonFields.ID: guild.id}
            )
            new_char_shop_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.NEW_CHARACTER_SHOP,
                query={CommonFields.ID: guild.id}
            )
            static_kits_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: guild.id}
            )

            quest_role_mode_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_MODE,
                query={CommonFields.ID: guild.id}
            )
            quest_role_assignments_query = await get_cached_data(
                bot=bot,
                mongo_database=gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_ASSIGNMENTS,
                query={CommonFields.ID: guild.id}
            )

            role_text, role_has_warnings = self.validate_roles(guild, gm_roles_query, announcement_role_query)
            role_button = MenuViewButton(
                ConfigRolesView,
                t(locale, 'config-btn-configure-roles')[:DiscordLimits.BUTTON_LABEL]
            )
            role_button.disabled = not role_has_warnings

            channel_text, channel_button = self.validate_channels(guild, channels)

            dashboard_data = self.validate_dashboard_settings(
                wait_list_query, quest_summary_query, gm_rewards_query, progression_config, currency_config_query,
                roleplay_config_query, shops_query, inventory_config_query, new_char_shop_query, static_kits_query,
                guild=guild, saved_reward_tracks=saved_reward_tracks
            )

            quest_page_data = self.validate_quest_settings(
                guild, wait_list_query, quest_summary_query, gm_rewards_query,
                quest_role_mode_query, quest_role_assignments_query,
                progression_config=progression_config, currency_config=currency_config_query
            )

            self.pages = [
                {
                    'custom_sections': [
                        {'content': bot_permission_text},
                        {'content': language_text,
                         'shortcut_button': MenuViewButton(
                             ConfigLanguageView,
                             t(locale, 'config-menu-language')[
                                 :DiscordLimits.BUTTON_LABEL]
                         )}
                    ]
                },
                {
                    'content': role_text,
                    'shortcut_button': role_button
                },
                {
                    'content': channel_text,
                    'shortcut_button': channel_button
                },
                {
                    'content': dashboard_data.get('intro'),
                    'custom_sections': dashboard_data.get('sections', [])
                },
                {
                    'content': quest_page_data.get('intro'),
                    'custom_sections': quest_page_data.get('sections', [])
                }
            ]

            self.current_page = 0
            self.build_view()

            await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)


class ConfigRolesView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale

        self.announcement_role_status = TextDisplay(
            t(locale, 'config-label-announcement-role-default') + '\n' +
            t(locale, 'config-desc-announcement-role')
        )
        self.gm_roles_status = TextDisplay(
            t(locale, 'config-label-gm-roles-default') + '\n' +
            t(locale, 'config-desc-gm-roles')
        )

        self.quest_announce_role_select = selects.QuestAnnounceRoleSelect(self)
        self.quest_announce_role_remove_button = buttons.QuestAnnounceRoleRemoveButton(self)
        self.add_gm_role_select = selects.AddGMRoleSelect(self)
        self.gm_role_remove_view_button = buttons.GMRoleRemoveViewButton(ConfigGMRoleRemoveView, locale=locale)
        self.forbidden_roles_button = buttons.ForbiddenRolesButton(self)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-roles')))

        container.add_item(header_section)
        container.add_item(Separator())

        announcement_role_section = Section(accessory=self.quest_announce_role_remove_button)
        announcement_role_section.add_item(self.announcement_role_status)
        container.add_item(announcement_role_section)
        announce_role_select_row = ActionRow(self.quest_announce_role_select)
        container.add_item(announce_role_select_row)
        container.add_item(Separator())

        gm_role_section = Section(accessory=self.gm_role_remove_view_button)
        gm_role_section.add_item(self.gm_roles_status)
        container.add_item(gm_role_section)
        gm_role_select_row = ActionRow(self.add_gm_role_select)
        container.add_item(gm_role_select_row)
        container.add_item(Separator())

        container.add_item(TextDisplay(
            t(locale, 'config-title-forbidden-roles') + '\n' +
            t(locale, 'config-desc-forbidden-roles')
        ))
        forbidden_role_row = ActionRow(self.forbidden_roles_button)
        container.add_item(forbidden_role_row)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            announcement_role_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ANNOUNCE_ROLE,
                query={CommonFields.ID: guild.id}
            )
            announcement_role = (
                announcement_role_query.get(ConfigFields.ANNOUNCE_ROLE)
                if announcement_role_query else None
            )
            gm_role_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GM_ROLES,
                query={CommonFields.ID: guild.id}
            )
            gm_roles = gm_role_query.get(ConfigFields.GM_ROLES, []) if gm_role_query else []

            if not announcement_role:
                announcement_role_string = (
                    t(locale, 'config-label-announcement-role-default') + '\n' +
                    t(locale, 'config-desc-announcement-role')
                )
                self.quest_announce_role_remove_button.disabled = True
            else:
                announcement_role_string = (
                    t(locale, 'config-label-announcement-role', status=announcement_role) + '\n' +
                    t(locale, 'config-desc-announcement-role')
                )
                self.quest_announce_role_remove_button.disabled = False

            if not gm_roles:
                gm_roles_string = (
                    t(locale, 'config-label-gm-roles-default') + '\n' +
                    t(locale, 'config-desc-gm-roles')
                )
                self.gm_role_remove_view_button.disabled = True
            else:
                role_mentions = []
                for role in gm_roles:
                    role_mentions.append(role[CommonFields.MENTION])

                gm_roles_string = (
                    t(locale, 'config-label-gm-roles', roles=', '.join(role_mentions)) + '\n' +
                    t(locale, 'config-desc-gm-roles')
                )
                self.gm_role_remove_view_button.disabled = False

            self.announcement_role_status.content = announcement_role_string
            self.gm_roles_status.content = gm_roles_string

            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigGMRoleRemoveView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.roles = []

        self.items_per_page = 10
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GM_ROLES,
                query={CommonFields.ID: guild.id}
            )

            self.roles = query.get(ConfigFields.GM_ROLES, []) if query else []
            self.roles.sort(key=lambda x: x.get(CommonFields.NAME, '').lower())

            self.total_pages = math.ceil(len(self.roles) / self.items_per_page)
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

        header_section = Section(accessory=BackButton(ConfigRolesView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-remove-gm-roles')))
        container.add_item(header_section)
        container.add_item(Separator())

        if not self.roles:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-gm-roles')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_roles = self.roles[start:end]

            for role in page_roles:
                name = role.get(CommonFields.NAME, 'Unknown')
                mention = role.get(CommonFields.MENTION, '')

                info = f"{mention}"

                section = Section(accessory=buttons.RemoveGMRoleButton(self, name))
                section.add_item(TextDisplay(info))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_role_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_role_page'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_role_next',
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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigChannelsView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.quest_board_info = TextDisplay(
            t(locale, 'config-label-quest-board-default') + '\n' +
            t(locale, 'config-desc-quest-board')
        )
        self.player_board_info = TextDisplay(
            t(locale, 'config-label-player-board-default') + '\n' +
            t(locale, 'config-desc-player-board')
        )
        self.quest_archive_info = TextDisplay(
            t(locale, 'config-label-quest-archive-default') + '\n' +
            t(locale, 'config-desc-quest-archive')
        )
        self.gm_transaction_log_info = TextDisplay(
            t(locale, 'config-label-gm-transaction-log-default') + '\n' +
            t(locale, 'config-desc-gm-transaction-log')
        )
        self.player_transaction_log_info = TextDisplay(
            t(locale, 'config-label-player-transaction-log-default') + '\n' +
            t(locale, 'config-desc-player-transaction-log')
        )
        self.shop_log_info = TextDisplay(
            t(locale, 'config-label-shop-log-default') + '\n' +
            t(locale, 'config-desc-shop-log')
        )
        self.quest_channel_select = selects.QuestChannelsSelect(self)
        self.player_board_channel_select = selects.SingleChannelConfigSelect(
            calling_view=self,
            config_type=ConfigFields.PLAYER_BOARD_CHANNEL,
            config_name='Player Board'
        )
        self.archive_channel_select = selects.SingleChannelConfigSelect(
            calling_view=self,
            config_type=ConfigFields.ARCHIVE_CHANNEL,
            config_name='Quest Archive'
        )
        self.gm_transaction_log_channel_select = selects.SingleChannelConfigSelect(
            calling_view=self,
            config_type=ConfigFields.GM_TRANSACTION_LOG_CHANNEL,
            config_name='GM Transaction Log'
        )
        self.player_transaction_log_channel_select = selects.SingleChannelConfigSelect(
            calling_view=self,
            config_type=ConfigFields.PLAYER_TRANSACTION_LOG_CHANNEL,
            config_name='Player Transaction Log'
        )
        self.shop_log_channel_select = selects.SingleChannelConfigSelect(
            calling_view=self,
            config_type=ConfigFields.SHOP_LOG_CHANNEL,
            config_name='Shop Log'
        )

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-channels')))

        container.add_item(header_section)
        container.add_item(Separator())

        quest_board_section = Section(accessory=buttons.ClearChannelButton(self, DatabaseCollections.QUEST_CHANNEL))
        quest_board_section.add_item(self.quest_board_info)
        container.add_item(quest_board_section)
        quest_board_select_row = ActionRow(self.quest_channel_select)
        container.add_item(quest_board_select_row)
        container.add_item(Separator())

        player_board_section = Section(accessory=buttons.ClearChannelButton(self, ConfigFields.PLAYER_BOARD_CHANNEL))
        player_board_section.add_item(self.player_board_info)
        container.add_item(player_board_section)
        player_board_select_row = ActionRow(self.player_board_channel_select)
        container.add_item(player_board_select_row)
        container.add_item(Separator())

        quest_archive_section = Section(accessory=buttons.ClearChannelButton(self, ConfigFields.ARCHIVE_CHANNEL))
        quest_archive_section.add_item(self.quest_archive_info)
        container.add_item(quest_archive_section)
        quest_archive_select_row = ActionRow(self.archive_channel_select)
        container.add_item(quest_archive_select_row)
        container.add_item(Separator())

        gm_transaction_log_section = Section(
            accessory=buttons.ClearChannelButton(self, ConfigFields.GM_TRANSACTION_LOG_CHANNEL)
        )
        gm_transaction_log_section.add_item(self.gm_transaction_log_info)
        container.add_item(gm_transaction_log_section)
        gm_transaction_log_select_row = ActionRow(self.gm_transaction_log_channel_select)
        container.add_item(gm_transaction_log_select_row)
        container.add_item(Separator())

        player_transaction_log_section = Section(
            accessory=buttons.ClearChannelButton(self, ConfigFields.PLAYER_TRANSACTION_LOG_CHANNEL)
        )
        player_transaction_log_section.add_item(self.player_transaction_log_info)
        container.add_item(player_transaction_log_section)
        player_transaction_log_select_row = ActionRow(self.player_transaction_log_channel_select)
        container.add_item(player_transaction_log_select_row)
        container.add_item(Separator())

        shop_log_section = Section(accessory=buttons.ClearChannelButton(self, ConfigFields.SHOP_LOG_CHANNEL))
        shop_log_section.add_item(self.shop_log_info)
        container.add_item(shop_log_section)
        shop_log_select_row = ActionRow(self.shop_log_channel_select)
        container.add_item(shop_log_select_row)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            player_board_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.PLAYER_BOARD_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            player_board = player_board_query.get(ConfigFields.PLAYER_BOARD_CHANNEL) if player_board_query else None

            quest_board_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            quest_board_ids = (quest_board_query or {}).get(ConfigFields.QUEST_CHANNELS) or []
            self.quest_channel_select.default_values = [
                discord.SelectDefaultValue(id=channel_id, type=discord.SelectDefaultValueType.channel)
                for channel_id in quest_board_ids if guild.get_channel(channel_id)
            ]

            quest_archive_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ARCHIVE_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            quest_archive = quest_archive_query.get(ConfigFields.ARCHIVE_CHANNEL) if quest_archive_query else None

            gm_log_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GM_TRANSACTION_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            gm_transaction_log = gm_log_query.get(ConfigFields.GM_TRANSACTION_LOG_CHANNEL) if gm_log_query else None

            player_log_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.PLAYER_TRANSACTION_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            player_transaction_log = (
                player_log_query.get(ConfigFields.PLAYER_TRANSACTION_LOG_CHANNEL)
                if player_log_query else None
            )

            shop_log_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOP_LOG_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            shop_log = shop_log_query.get(ConfigFields.SHOP_LOG_CHANNEL) if shop_log_query else None

            self.quest_board_info.content = (
                (t(locale, 'config-label-quest-board', channel=', '.join(f'<#{i}>' for i in quest_board_ids))
                 if quest_board_ids else t(locale, 'config-label-quest-board-default')) + '\n' +
                t(locale, 'config-desc-quest-board')
            )
            self.player_board_info.content = (
                t(locale, 'config-label-player-board', channel=str(player_board)) + '\n' +
                t(locale, 'config-desc-player-board')
            )
            self.quest_archive_info.content = (
                t(locale, 'config-label-quest-archive', channel=str(quest_archive)) + '\n' +
                t(locale, 'config-desc-quest-archive')
            )
            self.gm_transaction_log_info.content = (
                t(locale, 'config-label-gm-transaction-log', channel=str(gm_transaction_log)) + '\n' +
                t(locale, 'config-desc-gm-transaction-log')
            )
            self.player_transaction_log_info.content = (
                t(locale, 'config-label-player-transaction-log',
                  channel=str(player_transaction_log)) + '\n' +
                t(locale, 'config-desc-player-transaction-log')
            )
            self.shop_log_info.content = (
                t(locale, 'config-label-shop-log', channel=str(shop_log)) + '\n' +
                t(locale, 'config-desc-shop-log')
            )

            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigQuestsView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.wait_list_info = TextDisplay(
            t(locale, 'config-label-wait-list-disabled') + '\n' +
            t(locale, 'config-desc-wait-list')
        )
        self.quest_summary_info = TextDisplay(
            t(locale, 'config-label-quest-summary-disabled') + '\n' +
            t(locale, 'config-desc-quest-summary')
        )
        self.quest_role_info = TextDisplay(
            t(locale, 'config-label-quest-role-mode-temporary')
        )
        self.wait_list_select = selects.ConfigWaitListSelect(self)
        self.quest_summary_toggle_button = buttons.QuestSummaryToggleButton(self)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-quests')))

        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(self.wait_list_info)
        wait_list_select_row = ActionRow(self.wait_list_select)
        container.add_item(wait_list_select_row)
        container.add_item(Separator())

        quest_summary_section = Section(accessory=self.quest_summary_toggle_button)
        quest_summary_section.add_item(self.quest_summary_info)
        container.add_item(quest_summary_section)
        container.add_item(Separator())

        gm_rewards_section = Section(
            accessory=MenuViewButton(
                GMRewardsView,
                t(locale, 'config-label-gm-rewards')[:DiscordLimits.BUTTON_LABEL]
            )
        )
        gm_rewards_section.add_item(TextDisplay(
            f"**{t(locale, 'config-label-gm-rewards')}**\n" +
            t(locale, 'config-desc-gm-rewards')
        ))
        container.add_item(gm_rewards_section)
        container.add_item(Separator())

        quest_roles_section = Section(
            accessory=MenuViewButton(
                ConfigQuestRolesView,
                t(locale, 'config-btn-quest-roles')[:DiscordLimits.BUTTON_LABEL]
            )
        )
        quest_roles_section.add_item(self.quest_role_info)
        container.add_item(quest_roles_section)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            quest_summary_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_SUMMARY,
                query={CommonFields.ID: guild.id}
            )
            quest_summary = quest_summary_query.get('questSummary') if quest_summary_query else False

            wait_list_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_WAIT_LIST,
                query={CommonFields.ID: guild.id}
            )
            wait_list = wait_list_query.get(ConfigFields.QUEST_WAIT_LIST, 0) if wait_list_query else 0

            if isinstance(wait_list, int) and wait_list > 0:
                self.wait_list_info.content = (
                    t(locale, 'config-label-wait-list', size=str(wait_list)) + '\n' +
                    t(locale, 'config-desc-wait-list')
                )
            else:
                self.wait_list_info.content = (
                    t(locale, 'config-label-wait-list-disabled') + '\n' +
                    t(locale, 'config-desc-wait-list')
                )

            if quest_summary is True:
                quest_summary_display = t(locale, 'config-label-rp-enabled')
                self.quest_summary_info.content = (
                    t(locale, 'config-label-quest-summary', status=quest_summary_display) + '\n' +
                    t(locale, 'config-desc-quest-summary')
                )
            else:
                self.quest_summary_info.content = (
                    t(locale, 'config-label-quest-summary-disabled') + '\n' +
                    t(locale, 'config-desc-quest-summary')
                )

            quest_role_mode_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_MODE,
                query={CommonFields.ID: guild.id}
            )
            quest_role_mode = (
                quest_role_mode_query.get(ConfigFields.QUEST_ROLE_MODE, 'temporary')
                if quest_role_mode_query else 'temporary'
            )
            mode_label_key = f'config-label-quest-role-mode-{quest_role_mode}'
            self.quest_role_info.content = t(locale, mode_label_key)

            self.build_view()
        except Exception as e:
            await log_exception(e)


class GMRewardsView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.gm_rewards_info = TextDisplay(t(locale, 'config-msg-no-rewards'))
        self.current_rewards = None
        self.progression_config = {}
        self.currency_config = None

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigQuestsView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-gm-rewards')))

        container.add_item(header_section)
        container.add_item(Separator())

        gm_rewards_section = Section(accessory=buttons.GMRewardsButton(self))
        gm_rewards_section.add_item(TextDisplay(t(locale, 'config-desc-gm-rewards-detail')))
        container.add_item(gm_rewards_section)
        container.add_item(Separator())

        container.add_item(self.gm_rewards_info)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            self.progression_config = await get_progression_config(bot, guild.id)
            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )
            self.current_rewards = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GM_REWARDS,
                query={CommonFields.ID: guild.id}
            )
            lines = describe_reward(
                locale, payload_from_document(self.current_rewards), self.progression_config, self.currency_config,
                source=AwardSource.QUEST
            )
            if lines:
                self.gm_rewards_info.content = truncate_text(
                    '\n'.join(f'- {escape_markdown(line)}' for line in lines), 1500
                )
            else:
                self.gm_rewards_info.content = t(locale, 'config-msg-no-rewards')

            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigQuestRolesView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.quest_role_mode = 'temporary'
        self.mode_info = TextDisplay(t(locale, 'config-label-quest-role-mode-temporary'))
        self.mode_select = selects.QuestRoleModeSelect(self)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigQuestsView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-quest-roles')))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(self.mode_info)
        container.add_item(ActionRow(self.mode_select))

        if self.quest_role_mode == QuestRoleMode.STATIC.value:
            container.add_item(Separator())
            static_section = Section(
                accessory=MenuViewButton(
                    ConfigStaticQuestRolesView,
                    t(locale, 'config-label-manage-assignments')[:DiscordLimits.BUTTON_LABEL]
                )
            )
            static_section.add_item(TextDisplay(
                t(locale, 'config-desc-manage-assignments')
            ))
            container.add_item(static_section)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_MODE,
                query={CommonFields.ID: guild.id}
            )
            self.quest_role_mode = query.get(ConfigFields.QUEST_ROLE_MODE, 'temporary') if query else 'temporary'
            mode_label_key = f'config-label-quest-role-mode-{self.quest_role_mode}'
            self.mode_info.content = t(locale, mode_label_key)
            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigStaticQuestRolesView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.gm_members = []
        self.assignments = []
        self.items_per_page = 5
        self.current_page = 0
        self.total_pages = 1

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigQuestRolesView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-static-quest-roles')))
        container.add_item(header_section)
        container.add_item(Separator())

        if not self.gm_members:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-gm-members')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_members = self.gm_members[start:end]

            for member in page_members:
                member_assignments = [
                    a for a in self.assignments
                    if a['userId'] == str(member.id)
                ]
                if member_assignments:
                    max_display = 10
                    displayed = member_assignments[:max_display]
                    role_names = ', '.join(f'<@&{a["roleId"]}>' for a in displayed)
                    if len(member_assignments) > max_display:
                        remaining = len(member_assignments) - max_display
                        role_names += ' ' + t(locale, 'config-label-more-roles', count=remaining)
                else:
                    role_names = t(locale, 'config-label-no-roles-assigned')

                section = Section(accessory=buttons.ManageGMQuestRolesButton(member, locale=locale))
                section.add_item(TextDisplay(f'{member.mention}: {member.name}\n{role_names}'))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='static_qr_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='static_qr_page'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='static_qr_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page
            nav_row.add_item(next_button)

            self.add_item(nav_row)

    async def setup(self, bot, guild):
        try:
            gm_roles_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GM_ROLES,
                query={CommonFields.ID: guild.id}
            )

            gm_role_ids = set()
            if gm_roles_query:
                gm_roles_list = gm_roles_query.get(ConfigFields.GM_ROLES, [])
                for role_entry in gm_roles_list:
                    mention = role_entry.get(CommonFields.MENTION, '')
                    if mention:
                        role_id = int(mention.strip('<@&>'))
                        gm_role_ids.add(role_id)

            if not guild.chunked:
                await guild.chunk()

            gm_member_set = set()
            for role_id in gm_role_ids:
                role = guild.get_role(role_id)
                if role:
                    for member in role.members:
                        if not member.bot:
                            gm_member_set.add(member)

            self.gm_members = list(gm_member_set)

            self.gm_members.sort(key=lambda m: m.name.lower())

            assignments_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_ASSIGNMENTS,
                query={CommonFields.ID: guild.id}
            )
            self.assignments = (
                assignments_query.get(ConfigFields.QUEST_ROLE_ASSIGNMENTS, [])
                if assignments_query else []
            )

            self.total_pages = (
                math.ceil(len(self.gm_members) / self.items_per_page)
                if self.gm_members else 1
            )
            if self.current_page >= self.total_pages:
                self.current_page = max(0, self.total_pages - 1)

            self.build_view()
        except Exception as e:
            await log_exception(e)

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
            from ReQuest.ui.common.modals import PageJumpModal
            await interaction.response.send_modal(PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigGMQuestRoleAssignView(LocaleLayoutView):
    def __init__(self, member):
        super().__init__(timeout=None)
        self.member = member
        self.member_assignments = []
        self.error_message = None
        self.items_per_page = 6
        self.current_page = 0
        self.total_pages = 1

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigStaticQuestRolesView))
        header_section.add_item(TextDisplay(
            t(locale, 'config-title-gm-quest-role-assign', gmName=self.member.name)
        ))
        container.add_item(header_section)
        container.add_item(Separator())

        if not self.member_assignments:
            container.add_item(TextDisplay(t(locale, 'config-label-no-roles-assigned')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_assignments = self.member_assignments[start:end]

            for assignment in page_assignments:
                role_name = assignment['roleName']
                role_id = assignment['roleId']
                section = Section(
                    accessory=buttons.RemoveGMQuestRoleButton(
                        self, self.member.id, role_id, role_name, self.member.name
                    )
                )
                section.add_item(TextDisplay(f'<@&{role_id}> ({role_name})'))
                container.add_item(section)

        container.add_item(Separator())
        assigned_count = len(self.member_assignments)
        container.add_item(TextDisplay(
            t(locale, 'config-label-quest-role-count',
              count=str(assigned_count), limit=str(MAX_QUEST_ROLES_PER_GM))
        ))
        container.add_item(ActionRow(selects.AddGMQuestRoleSelect(self, self.member.id)))

        if self.error_message:
            container.add_item(TextDisplay(self.error_message))

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_qr_assign_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_qr_assign_page'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='gm_qr_assign_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page
            nav_row.add_item(next_button)

            self.add_item(nav_row)

    async def setup(self, bot, guild):
        try:
            assignments_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.QUEST_ROLE_ASSIGNMENTS,
                query={CommonFields.ID: guild.id}
            )
            all_assignments = (
                assignments_query.get(ConfigFields.QUEST_ROLE_ASSIGNMENTS, [])
                if assignments_query else []
            )
            self.member_assignments = [
                a for a in all_assignments if a['userId'] == str(self.member.id)
            ]
            self.member_assignments.sort(key=lambda a: a.get('roleName', '').lower())

            self.total_pages = (
                math.ceil(len(self.member_assignments) / self.items_per_page)
                if self.member_assignments else 1
            )
            if self.current_page >= self.total_pages:
                self.current_page = max(0, self.total_pages - 1)

            self.build_view()
        except Exception as e:
            await log_exception(e)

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
            from ReQuest.ui.common.modals import PageJumpModal
            await interaction.response.send_modal(PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigPlayersView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-players')))
        container.add_item(header_section)
        container.add_item(Separator())

        new_character_section = Section(
            accessory=MenuViewButton(
                ConfigNewCharacterView,
                t(locale, 'config-btn-new-character-settings')[:DiscordLimits.BUTTON_LABEL]
            )
        )
        new_character_section.add_item(TextDisplay(
            t(locale, 'config-label-new-char-settings') + '\n' +
            t(locale, 'config-desc-new-char-settings')
        ))
        container.add_item(new_character_section)
        container.add_item(Separator())

        sheet_section = Section(
            accessory=MenuViewButton(
                ConfigCharacterSheetView,
                t(locale, 'progression-layout-btn-open')[:DiscordLimits.BUTTON_LABEL]
            )
        )
        sheet_section.add_item(TextDisplay(
            t(locale, 'progression-layout-menu-label') + '\n' + t(locale, 'progression-layout-menu-desc')
        ))
        container.add_item(sheet_section)
        container.add_item(Separator())

        player_board_section = Section(accessory=buttons.PlayerBoardPurgeButton(self))
        player_board_section.add_item(TextDisplay(
            t(locale, 'config-label-player-board-purge') + '\n' +
            t(locale, 'config-desc-player-board-purge') + '\n\n'
        ))
        container.add_item(player_board_section)

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigCharacterSheetView(LocaleLayoutView):
    KIND_SECTIONS = 'sections'
    KIND_TRACKS = 'tracks'
    KIND_SUMMARY = 'summary'
    PREVIEW_LIMIT = 1800

    def __init__(self):
        super().__init__(timeout=None)
        self.config = {}
        self.sheet = {}
        self.currency_config = None

    async def setup(self, bot, guild):
        try:
            self.config = await get_progression_config(bot, guild.id)
            self.sheet = await get_sheet_config(bot, guild.id)
            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigPlayersView, locale=locale))
        header_section.add_item(TextDisplay(
            t(locale, 'progression-layout-title') + '\n' + t(locale, 'progression-layout-desc')
        ))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(t(locale, 'progression-layout-label-sections')))
        container.add_item(ActionRow(selects.SheetLayoutSelect(
            self, self.KIND_SECTIONS, 'progression-layout-select-sections',
            [(section, t(locale, f'progression-layout-section-{section}')) for section in SheetSection.ALL],
            sheet_sections(self.sheet), len(SheetSection.ALL)
        )))

        track_options = [
            (track[ProgressionFields.KEY], track.get(ProgressionFields.NAME, ''))
            for track in visible_tracks(self.config)
        ]
        if track_options:
            container.add_item(TextDisplay(t(locale, 'progression-layout-label-tracks')))
            container.add_item(ActionRow(selects.SheetLayoutSelect(
                self, self.KIND_TRACKS, 'progression-layout-select-tracks', track_options,
                [track[ProgressionFields.KEY] for track in sheet_tracks(self.config, self.sheet)],
                len(track_options)
            )))
            container.add_item(TextDisplay(t(locale, 'progression-layout-label-summary',
                                             max=SheetLimits.SUMMARY_TRACKS)))
            container.add_item(ActionRow(selects.SheetLayoutSelect(
                self, self.KIND_SUMMARY, 'progression-layout-select-summary', track_options,
                [track[ProgressionFields.KEY] for track in summary_tracks(self.config, self.sheet)],
                SheetLimits.SUMMARY_TRACKS
            )))
        else:
            container.add_item(TextDisplay(t(locale, 'progression-layout-no-tracks')))
        container.add_item(ActionRow(_progression_button(
            locale, 'progression-layout-btn-reset', ButtonStyle.danger, 'sheet_layout_reset', self.reset,
            disabled=not any(field in self.sheet for field in (
                SheetFields.SECTIONS, SheetFields.EXCLUDED_TRACKS, SheetFields.SUMMARY_TRACKS
            ))
        )))
        container.add_item(Separator())

        sample = sample_character(locale, self.config)
        name = escape_markdown(sample[CharacterFields.NAME])
        summary = format_summary(
            locale, self.config, resolve_values(self.config, sample, SAMPLE_GUILD_ID), self.sheet
        )
        list_line = f'**{name}**' + (f' - {escape_markdown(summary)}' if summary else '')
        container.add_item(TextDisplay(t(locale, 'progression-layout-preview-list') + '\n' + list_line))
        container.add_item(Separator())

        pages = build_sheet_pages(locale, sample, self.config, self.sheet, SAMPLE_GUILD_ID, self.currency_config)
        body = '\n\n'.join(text for _, text in pages[0]) or t(locale, 'progression-sheet-empty')
        container.add_item(TextDisplay(truncate_text(
            t(locale, 'progression-layout-preview-sheet') + '\n'
            + t(locale, 'progression-sheet-title', characterName=name) + '\n' + body,
            self.PREVIEW_LIMIT
        )))
        self.add_item(container)

    async def set_choice(self, interaction, kind, values):
        try:
            await interaction.response.defer()
            config = await get_progression_config(interaction.client, interaction.guild_id)
            keys = [track[ProgressionFields.KEY] for track in visible_tracks(config)]
            if kind == self.KIND_SECTIONS:
                fields = {SheetFields.SECTIONS: [section for section in SheetSection.ALL if section in values]}
            elif kind == self.KIND_TRACKS:
                fields = {SheetFields.EXCLUDED_TRACKS: [key for key in keys if key not in values]}
            else:
                fields = {SheetFields.SUMMARY_TRACKS: [
                    key for key in keys if key in values
                ][:SheetLimits.SUMMARY_TRACKS]}
            await save_sheet_config(interaction.client, interaction.guild_id, set_fields=fields)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def reset(self, interaction):
        try:
            await interaction.response.defer()
            await save_sheet_config(interaction.client, interaction.guild_id, unset_fields=(
                SheetFields.SECTIONS, SheetFields.EXCLUDED_TRACKS, SheetFields.SUMMARY_TRACKS
            ))
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)


class ConfigNewCharacterView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.inventory_type_info = TextDisplay(
            t(locale, 'config-label-inventory-type-disabled') + '\n' +
            t(locale, 'config-desc-inventory-type')
        )
        self.new_character_wealth_info = TextDisplay(
            t(locale, 'config-label-new-char-wealth-disabled') + '\n'
        )
        self.approval_queue_info = TextDisplay(
            t(locale, 'config-label-approval-queue-disabled') + '\n' +
            t(locale, 'config-desc-approval-queue')
        )
        self.inventory_type_select = selects.InventoryTypeSelect(self)
        self.approval_queue_select = selects.SingleChannelConfigSelect(
            self, ConfigFields.APPROVAL_QUEUE_CHANNEL, 'Approval Queue'
        )
        self.approval_queue_clear_button = buttons.ClearChannelButton(self, ConfigFields.APPROVAL_QUEUE_CHANNEL)

        self.inventory_type = InventoryType.DISABLED.value
        self.new_character_wealth = None
        self.currency_config = {}
        self.new_character_shop_button = MenuViewButton(
            ConfigNewCharacterShopView,
            t(locale, 'config-btn-configure-new-character-shop')[:DiscordLimits.BUTTON_LABEL]
        )
        self.new_character_wealth_button = buttons.ConfigNewCharacterWealthButton(self)
        self.static_kits_button = MenuViewButton(
            ConfigStaticKitsView,
            t(locale, 'config-btn-configure-static-kits')[:DiscordLimits.BUTTON_LABEL]
        )

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigPlayersView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-new-character')))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(self.inventory_type_info)
        container.add_item(ActionRow(self.inventory_type_select))
        container.add_item(Separator())

        if self.inventory_type in (InventoryType.SELECTION.value, InventoryType.PURCHASE.value):
            container.add_item(ActionRow(self.new_character_shop_button, self.new_character_wealth_button))
            container.add_item(self.new_character_wealth_info)
            container.add_item(Separator())
        elif self.inventory_type == InventoryType.STATIC.value:
            container.add_item(ActionRow(self.static_kits_button))
            container.add_item(Separator())

        approval_section = Section(accessory=self.approval_queue_clear_button)
        approval_section.add_item(self.approval_queue_info)
        container.add_item(approval_section)
        container.add_item(ActionRow(self.approval_queue_select))
        container.add_item(Separator())

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            inventory_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.INVENTORY_CONFIG,
                query={CommonFields.ID: guild.id}
            )
            inventory_type = (
                inventory_config.get(ConfigFields.INVENTORY_TYPE, 'disabled')
                if inventory_config else 'disabled'
            )
            new_character_wealth = (
                inventory_config.get(ConfigFields.NEW_CHARACTER_WEALTH, None)
                if inventory_config else None
            )
            self.inventory_type = inventory_type
            self.new_character_wealth = new_character_wealth

            type_description = {
                'disabled': t(locale, 'config-desc-inv-type-disabled'),
                'selection': t(locale, 'config-desc-inv-type-selection'),
                'purchase': t(locale, 'config-desc-inv-type-purchase'),
                'open': t(locale, 'config-desc-inv-type-open'),
                'static': t(locale, 'config-desc-inv-type-static')
            }

            self.inventory_type_info.content = (
                t(locale, 'config-label-inventory-type', type=inventory_type.capitalize()) + '\n' +
                type_description.get(inventory_type, '')
            )

            currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )
            self.currency_config = currency_config

            self.new_character_shop_button.disabled = True
            self.new_character_shop_button.label = t(
                locale, 'config-btn-configure-new-character-shop'
            )[:DiscordLimits.BUTTON_LABEL]
            self.new_character_wealth_button.disabled = True
            self.new_character_wealth_button.label = t(
                locale, 'config-btn-configure-new-character-wealth'
            )[:DiscordLimits.BUTTON_LABEL]

            if inventory_type == 'selection':
                self.new_character_shop_button.disabled = False
                if currency_config:
                    self.new_character_wealth_button.disabled = False
                else:
                    self.new_character_wealth_button.label = t(
                        locale, 'config-btn-disabled-no-currency'
                    )[:DiscordLimits.BUTTON_LABEL]

            if inventory_type == 'purchase':
                if not currency_config:
                    self.new_character_shop_button.label = t(
                        locale, 'config-btn-disabled-no-currency'
                    )[:DiscordLimits.BUTTON_LABEL]
                    self.new_character_wealth_button.label = t(
                        locale, 'config-btn-disabled-no-currency'
                    )[:DiscordLimits.BUTTON_LABEL]
                else:
                    self.new_character_wealth_button.disabled = False
                    if not new_character_wealth:
                        self.new_character_shop_button.label = t(
                            locale, 'config-btn-disabled-no-wealth'
                        )[:DiscordLimits.BUTTON_LABEL]
                    else:
                        self.new_character_shop_button.disabled = False

            if new_character_wealth:
                amount = new_character_wealth.get(CommonFields.AMOUNT, 0)
                currency_name = new_character_wealth.get('currency', '')

                formatted_wealth = format_price_string(amount, currency_name, currency_config)

                self.new_character_wealth_info.content = (
                    t(locale, 'config-label-new-char-wealth', wealth=formatted_wealth)
                )
            else:
                self.new_character_wealth_info.content = (
                    t(locale, 'config-label-new-char-wealth-disabled')
                )

            approval_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.APPROVAL_QUEUE_CHANNEL,
                query={CommonFields.ID: guild.id}
            )
            if approval_query and approval_query.get(ConfigFields.APPROVAL_QUEUE_CHANNEL):
                approval_channel = approval_query[ConfigFields.APPROVAL_QUEUE_CHANNEL]
                self.approval_queue_info.content = (
                    t(locale, 'config-label-approval-queue', channel=approval_channel) + '\n' +
                    t(locale, 'config-desc-approval-queue')
                )
            else:
                self.approval_queue_info.content = (
                    t(locale, 'config-label-approval-queue-not-configured') + '\n' +
                    t(locale, 'config-desc-approval-queue')
                )

            self.build_view()
        except Exception as e:
            await log_exception(e)


class ConfigNewCharacterShopView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.all_stock = []
        self.items_per_page = 5
        self.current_page = 0
        self.total_pages = 1
        self.mode_description = ''
        self.currency_config = {}
        self.inventory_type = ''

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigNewCharacterView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-new-char-shop')))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(self.mode_description or t(locale, 'config-msg-define-shop-items')))

        action_row = ActionRow()
        action_row.add_item(buttons.AddNewCharacterShopItemButton(self))
        action_row.add_item(buttons.NewCharacterShopJSONButton(self))
        action_row.add_item(buttons.DownloadNewCharacterShopJSONButton(self))
        action_row.add_item(buttons.ExampleNewCharacterShopJSONButton(locale=locale))
        if self.all_stock:
            action_row.add_item(buttons.ClearNewCharacterShopButton(self))
        container.add_item(action_row)
        container.add_item(Separator())

        start_index = self.current_page * self.items_per_page
        end_index = start_index + self.items_per_page
        current_stock = self.all_stock[start_index:end_index]

        if not current_stock:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-items')))
        else:
            for item in current_stock:
                item_name = escape_markdown(item.get(CommonFields.NAME))
                item_description = item.get('description')
                item_quantity = item.get(CommonFields.QUANTITY, 1)

                costs = item.get(ShopFields.COSTS, [])
                cost_string = format_complex_cost(
                    costs, getattr(self, 'currency_config', {}),
                    locale=getattr(self, 'locale', DEFAULT_LOCALE)
                )

                display_string = f'**{item_name}** (x{item_quantity})'
                if cost_string:
                    display_string += f' - {cost_string}'

                if item_description:
                    display_string += f"\n*{escape_markdown(item_description)}*"

                container.add_item(TextDisplay(display_string))

                item_actions = ActionRow()
                item_actions.add_item(buttons.EditNewCharacterShopItemButton(item, self))
                item_actions.add_item(buttons.DeleteNewCharacterShopItemButton(item, self))
                container.add_item(item_actions)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='ss_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_button = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                disabled=True
            )
            nav_row.add_item(page_button)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.primary,
                custom_id='ss_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page
            nav_row.add_item(next_button)

            self.add_item(nav_row)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            inventory_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.INVENTORY_CONFIG,
                query={CommonFields.ID: guild.id}
            )
            self.inventory_type = (
                inventory_config.get(ConfigFields.INVENTORY_TYPE, 'disabled')
                if inventory_config else 'disabled'
            )

            if self.inventory_type == 'selection':
                self.mode_description = (
                    t(locale, 'config-label-inv-type-selection') + '\n' +
                    t(locale, 'config-desc-inv-type-selection-shop')
                )
            elif self.inventory_type == 'purchase':
                self.mode_description = (
                    t(locale, 'config-label-inv-type-purchase') + '\n' +
                    t(locale, 'config-desc-inv-type-purchase-shop')
                )
            else:
                self.mode_description = (
                    t(locale, 'config-label-inv-type-other',
                      type=titlecase(self.inventory_type)) + '\n' +
                    t(locale, 'config-desc-inv-type-not-in-use')
                )

            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.NEW_CHARACTER_SHOP,
                query={CommonFields.ID: guild.id}
            )
            if query and ShopFields.SHOP_STOCK in query:
                self.update_stock(query[ShopFields.SHOP_STOCK])
            else:
                self.update_stock([])

            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def update_stock(self, new_stock):
        self.all_stock = new_stock
        self.total_pages = math.ceil(len(self.all_stock) / self.items_per_page)
        if self.current_page >= self.total_pages and self.current_page > 0:
            self.current_page = max(0, self.total_pages - 1)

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


class ConfigStaticKitsView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.kits = {}
        self.sorted_kits = []
        self.currency_config = None

        self.items_per_page = 6
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.STATIC_KITS,
                query={CommonFields.ID: guild.id}
            )
            self.kits = query.get(ConfigFields.KITS, {}) if query else {}

            self.sorted_kits = sorted(self.kits.items(), key=lambda x: x[1].get(CommonFields.NAME, '').lower())

            self.total_pages = math.ceil(len(self.sorted_kits) / self.items_per_page)
            if self.total_pages == 0:
                self.total_pages = 1

            if self.current_page >= self.total_pages:
                self.current_page = max(0, self.total_pages - 1)

            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigNewCharacterView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-static-kits')))
        container.add_item(header_section)
        container.add_item(Separator())

        add_section = Section(accessory=buttons.AddStaticKitButton(self))
        add_section.add_item(TextDisplay(t(locale, 'config-desc-create-kit')))
        container.add_item(add_section)
        container.add_item(Separator())

        if not self.sorted_kits:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-kits')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_items = self.sorted_kits[start:end]

            for kit_id, kit_data in page_items:
                kit_name = kit_data.get(CommonFields.NAME, 'Unknown')
                description = kit_data.get('description', '')

                info_text = f"**{titlecase(kit_name)}**"
                if description:
                    info_text += f"\n*{description}*"

                items = kit_data.get(CommonFields.ITEMS, [])
                currency = {decode_mongo_key(k): v for k, v in kit_data.get('currency', {}).items()}
                contents = []

                for item in items[:3]:
                    contents.append(
                        f"{item.get(CommonFields.QUANTITY, 1)}x "
                        f"{escape_markdown(titlecase(item.get(CommonFields.NAME, '')))}"
                    )
                if len(items) > 3:
                    contents.append(t(locale, 'config-label-kit-more-items', count=str(len(items) - 3)))

                if currency:
                    contents.extend(format_consolidated_totals(currency, self.currency_config))

                if contents:
                    info_text += f"\n> {', '.join(contents)}"
                else:
                    info_text += '\n> ' + t(locale, 'config-label-empty-kit')

                container.add_item(TextDisplay(info_text))

                actions = ActionRow()
                actions.add_item(buttons.EditStaticKitButton(kit_id, kit_data, locale=locale))
                actions.add_item(buttons.RemoveStaticKitButton(kit_id, kit_name, locale=locale))
                container.add_item(actions)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='kit_conf_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='kit_conf_page_disp'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='kit_conf_next',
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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class EditStaticKitView(LocaleLayoutView):
    def __init__(self, kit_id, kit_data, currency_config):
        super().__init__(timeout=None)
        self.kit_id = kit_id
        self.kit_data = kit_data
        self.currency_config = currency_config
        self.items_per_page = 6
        self.current_page = 0
        self.total_pages = 0

        self.items = self.kit_data.get(CommonFields.ITEMS, [])

        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)

        self.items = self.kit_data.get(CommonFields.ITEMS, [])
        currencies = self.kit_data.get('currency', {})

        combined_list = []

        for encoded_currency_key, amount in currencies.items():
            decoded_name = decode_mongo_key(encoded_currency_key)
            combined_list.append({'type': 'currency', 'name': decoded_name, 'amount': amount})

        for index, item in enumerate(self.items):
            combined_list.append({'type': 'item', 'index': index, 'data': item})

        self.total_pages = math.ceil(len(combined_list) / self.items_per_page)
        if self.total_pages == 0:
            self.total_pages = 1

        if self.current_page >= self.total_pages and self.current_page > 0:
            self.current_page = max(0, self.total_pages - 1)

        container = Container()

        header_section = Section(accessory=BackButton(ConfigStaticKitsView))
        header_section.add_item(TextDisplay(t(
            locale, 'config-title-editing-kit',
            kitName=titlecase(self.kit_data[CommonFields.NAME])
        )))
        container.add_item(header_section)

        if description := self.kit_data.get('description'):
            container.add_item(
                TextDisplay(f"*{truncate_text(description, DisplayLimits.ITEM_DESCRIPTION)}*")
            )
        container.add_item(Separator())

        kit_actions = ActionRow()
        kit_actions.add_item(buttons.EditKitCurrencyButton(self))
        kit_actions.add_item(buttons.AddKitItemButton(self))
        container.add_item(kit_actions)
        container.add_item(Separator())

        if not combined_list:
            container.add_item(TextDisplay(t(locale, 'config-msg-kit-empty')))
        else:
            start_index = self.current_page * self.items_per_page
            end_index = start_index + self.items_per_page
            page_entries = combined_list[start_index:end_index]

            entry_type = ''
            for entry in page_entries:
                if entry['type'] == 'currency':
                    entry_type = 'currency'
                    currency_name = entry['name']
                    amount = entry['amount']

                    currency_section = Section(accessory=buttons.DeleteKitCurrencyButton(self, currency_name))
                    display = ', '.join(
                        format_price_string(quantity, name, self.currency_config)
                        for name, quantity in split_base_amount(amount, currency_name, self.currency_config).items()
                    )
                    currency_section.add_item(TextDisplay(t(
                        locale, 'config-label-kit-currency',
                        display=display
                    )))
                    container.add_item(currency_section)
                elif entry['type'] == 'item':
                    if entry_type == 'currency':
                        container.add_item(Separator())
                    entry_type = 'item'
                    item_data = entry['data']
                    index = entry['index']

                    item_actions = ActionRow()
                    item_actions.add_item(buttons.EditKitItemButton(self, item_data, index))
                    item_actions.add_item(buttons.DeleteKitItemButton(self, item_data, index))

                    display = t(
                        locale, 'config-label-kit-item',
                        name=escape_markdown(titlecase(item_data[CommonFields.NAME]))
                    )
                    if item_data[CommonFields.QUANTITY] > 1:
                        display += f' (x{item_data[CommonFields.QUANTITY]})'
                    if item_data.get('description'):
                        desc = escape_markdown(truncate_text(item_data['description'], DisplayLimits.ITEM_DESCRIPTION))
                        display += f'\n*{desc}*'

                    container.add_item(TextDisplay(display))
                    container.add_item(item_actions)

            if self.total_pages > 1:
                nav_row = ActionRow()
                prev_button = Button(
                    label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                    style=ButtonStyle.secondary,
                    custom_id='kit_prev',
                    disabled=(self.current_page == 0)
                )
                prev_button.callback = self.prev_page
                nav_row.add_item(prev_button)

                page_button = Button(
                    label=t(
                        locale, 'common-page-label',
                        current=str(self.current_page + 1), total=str(self.total_pages)
                    )[:DiscordLimits.BUTTON_LABEL],
                    style=ButtonStyle.secondary
                )
                page_button.callback = self.show_page_jump_modal
                nav_row.add_item(page_button)

                next_button = Button(
                    label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                    style=ButtonStyle.primary,
                    custom_id='kit_next',
                    disabled=(self.current_page >= self.total_pages - 1)
                )
                next_button.callback = self.next_page
                nav_row.add_item(next_button)
                container.add_item(nav_row)

        self.add_item(container)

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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            logging.error(f'Failed to send PageJumpModal: {e}')
            await interaction.response.send_message(t(locale, 'common-error-page-selector'), ephemeral=True)


class ConfigCurrencyView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.currencies = []

        self.items_per_page = 9
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            self.currencies = query.get(CurrencyFields.CURRENCIES, []) if query else []
            self.currencies.sort(key=lambda x: x.get(CommonFields.NAME, '').lower())

            self.total_pages = math.ceil(len(self.currencies) / self.items_per_page)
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

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-currency')))
        container.add_item(header_section)
        container.add_item(Separator())

        add_currency_section = Section(accessory=buttons.AddCurrencyButton(self))
        add_currency_section.add_item(TextDisplay(t(locale, 'config-desc-create-currency')))
        container.add_item(add_currency_section)
        container.add_item(Separator())

        if not self.currencies:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-currencies')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_items = self.currencies[start:end]

            for currency in page_items:
                currency_name = currency.get(CommonFields.NAME, 'Unknown')
                is_double = currency.get(CurrencyFields.IS_DOUBLE, False)
                denominations = currency.get(CurrencyFields.DENOMINATIONS, [])

                currency_type = (
                    t(locale, 'config-label-currency-type-double')
                    if is_double
                    else t(locale, 'config-label-currency-type-integer')
                )
                denomination_count = len(denominations)

                info = (
                    f'**{titlecase(currency_name)}**\n' +
                    t(locale, 'config-label-currency-display-type',
                      type=currency_type, count=str(denomination_count))
                )

                section = Section(accessory=buttons.ManageCurrencyButton(currency_name, locale=locale))
                section.add_item(TextDisplay(info))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='curr_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='curr_page_disp'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='curr_next',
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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigEditCurrencyView(LocaleLayoutView):
    def __init__(self, currency_name):
        super().__init__(timeout=None)
        self.currency_name = currency_name
        self.currency_data = {}
        self.denominations = []

        self.items_per_page = 6
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            if query:
                self.currency_data = next((c for c in query.get(CurrencyFields.CURRENCIES, [])
                                           if c[CommonFields.NAME] == self.currency_name), {})

            self.denominations = self.currency_data.get(CurrencyFields.DENOMINATIONS, [])
            self.denominations.sort(key=lambda x: x.get(CurrencyFields.VALUE, 0), reverse=True)

            self.total_pages = math.ceil(len(self.denominations) / self.items_per_page)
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
        display_type = (
            t(locale, 'config-label-currency-type-double')
            if self.currency_data.get(CurrencyFields.IS_DOUBLE)
            else t(locale, 'config-label-currency-type-integer')
        )

        header_section = Section(accessory=BackButton(ConfigCurrencyView))
        header_section.add_item(TextDisplay(t(
            locale, 'config-title-manage-currency',
            currencyName=titlecase(self.currency_name)
        )))
        container.add_item(header_section)
        container.add_item(Separator())

        info_text = t(locale, 'config-desc-currency-info')
        container.add_item(TextDisplay(info_text))
        container.add_item(Separator())

        actions = ActionRow()
        toggle_double_button = buttons.ToggleDoubleButton(self)
        toggle_double_button.label = t(
            locale, 'config-btn-toggle-display-current', type=display_type
        )[:DiscordLimits.BUTTON_LABEL]
        actions.add_item(toggle_double_button)
        actions.add_item(buttons.AddDenominationButton(self))
        actions.add_item(buttons.RenameCurrencyButton(self, self.currency_name))
        actions.add_item(buttons.RemoveCurrencyButton(self, self.currency_name))
        container.add_item(actions)
        container.add_item(Separator())

        if not self.denominations:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-denominations')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_items = self.denominations[start:end]

            for denomination in page_items:
                denomination_name = denomination.get(
                    CommonFields.NAME, t(locale, 'common-label-unknown')
                )
                denomination_value = denomination.get(CurrencyFields.VALUE, 0)

                info = t(
                    locale, 'config-label-denomination-info',
                    name=titlecase(denomination_name),
                    value=str(denomination_value)
                )
                container.add_item(TextDisplay(info))

                denom_actions = ActionRow()
                denom_actions.add_item(buttons.RenameDenominationButton(self, denomination_name))
                denom_actions.add_item(buttons.RemoveDenominationButton(self, denomination_name))
                container.add_item(denom_actions)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='denom_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='denom_page_disp'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='denom_next',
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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigShopsView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.shops = []

        self.items_per_page = 7
        self.current_page = 0
        self.total_pages = 1

    async def setup(self, bot, guild):
        try:
            query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild.id}
            )

            unsorted_shops = []
            if query and query.get(ShopFields.SHOP_CHANNELS):
                for channel_id, shop_data in query[ShopFields.SHOP_CHANNELS].items():
                    unsorted_shops.append({
                        'id': channel_id,
                        'data': shop_data
                    })

            self.shops = sorted(unsorted_shops, key=lambda x: x['data'].get(ShopFields.SHOP_NAME, '').lower())

            self.total_pages = math.ceil(len(self.shops) / self.items_per_page)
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

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-shops')))
        container.add_item(header_section)
        container.add_item(Separator())

        add_shop_wizard_section = Section(accessory=buttons.AddShopWizardButton(self))
        add_shop_wizard_section.add_item(TextDisplay(t(locale, 'config-desc-add-shop-wizard')))
        container.add_item(add_shop_wizard_section)

        add_shop_json_section = Section(accessory=AddShopJSONButton(self))
        add_shop_json_section.add_item(TextDisplay(t(locale, 'config-desc-add-shop-json')))
        container.add_item(add_shop_json_section)

        example_json_section = Section(accessory=buttons.ExampleShopJSONButton(locale=locale))
        example_json_section.add_item(TextDisplay(t(locale, 'config-desc-example-json')))
        container.add_item(example_json_section)
        container.add_item(Separator())

        if not self.shops:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-shops')))
        else:
            start = self.current_page * self.items_per_page
            end = start + self.items_per_page
            page_items = self.shops[start:end]

            for shop in page_items:
                shop_name = shop['data'].get(ShopFields.SHOP_NAME, 'Unknown Shop')
                channel_id = shop['id']
                channel_type = shop['data'].get(ShopFields.CHANNEL_TYPE, 'text')
                type_indicator = (
                    ' ' + t(locale, 'config-label-shop-type-forum')
                    if channel_type == ShopChannelType.FORUM_THREAD.value else ''
                )

                info = (
                    f"**{shop_name}**{type_indicator}\n" +
                    t(locale, 'config-label-shop-channel',
                      channelId=channel_id)
                )

                section = Section(accessory=buttons.ManageShopNavButton(
                    channel_id, shop['data'],
                    t(locale, 'common-btn-manage')[:DiscordLimits.BUTTON_LABEL]
                ))
                section.add_item(TextDisplay(info))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='conf_shop_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page
            nav_row.add_item(prev_button)

            page_display = Button(
                label=t(
                    locale, 'common-page-label',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='conf_shop_page'
            )
            page_display.callback = self.show_page_jump_modal
            nav_row.add_item(page_display)

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='conf_shop_next',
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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ShopChannelTypeSelectionView(LocaleLayoutView):
    """Allows user to choose between text channel or forum thread for a new shop."""
    def __init__(self):
        super().__init__(timeout=None)

    async def setup(self):
        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigShopsView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-choose-location')))
        container.add_item(header_section)
        container.add_item(Separator())

        text_section = Section(accessory=buttons.TextChannelShopButton(self))
        text_section.add_item(TextDisplay(
            t(locale, 'config-label-text-channel') + '\n' +
            t(locale, 'config-desc-text-channel')
        ))
        container.add_item(text_section)

        forum_section = Section(accessory=buttons.ForumThreadShopButton(self))
        forum_section.add_item(TextDisplay(
            t(locale, 'config-label-forum-thread') + '\n' +
            t(locale, 'config-desc-forum-thread')
        ))
        container.add_item(forum_section)

        self.add_item(container)


class ForumShopSetupView(LocaleLayoutView):
    """Allows user to configure a forum thread shop - new or existing thread."""
    def __init__(self):
        super().__init__(timeout=None)
        self.selected_forum = None
        self.create_new_thread = True
        self.selected_thread = None
        self.forum_threads = []

    async def setup(self):
        """Populate available forums."""
        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ShopChannelTypeSelectionView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-forum-setup')))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(t(locale, 'config-label-step1')))
        forum_select_row = ActionRow()
        forum_select_row.add_item(selects.ForumChannelSelect(self))
        container.add_item(forum_select_row)
        container.add_item(Separator())

        if self.selected_forum:
            container.add_item(TextDisplay(t(locale, 'config-label-step2')))

            new_thread_row = ActionRow()
            new_thread_btn = Button(
                label=t(locale, 'config-btn-create-new-thread')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.primary if self.create_new_thread else ButtonStyle.secondary,
                custom_id='forum_new_thread_toggle'
            )
            new_thread_btn.callback = self._toggle_new_thread
            new_thread_row.add_item(new_thread_btn)

            existing_thread_btn = Button(
                label=t(locale, 'config-btn-use-existing-thread')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.primary if not self.create_new_thread else ButtonStyle.secondary,
                custom_id='forum_existing_thread_toggle'
            )
            existing_thread_btn.callback = self._toggle_existing_thread
            new_thread_row.add_item(existing_thread_btn)
            container.add_item(new_thread_row)
            container.add_item(Separator())

            if self.create_new_thread:
                proceed_section = Section(accessory=buttons.CreateNewForumThreadButton(self))
                proceed_section.add_item(TextDisplay(t(locale, 'config-desc-create-new-thread')))
                container.add_item(proceed_section)
            else:
                container.add_item(TextDisplay(t(locale, 'config-label-step3')))
                thread_select_row = ActionRow()
                thread_select_row.add_item(selects.ForumThreadSelect(self))
                container.add_item(thread_select_row)

                if self.selected_thread:
                    proceed_section = Section(accessory=buttons.UseExistingThreadButton(self))
                    proceed_section.add_item(TextDisplay(
                        t(locale, 'config-label-selected-thread',
                          threadName=self.selected_thread.name) + '\n' +
                        t(locale, 'config-desc-click-to-configure')
                    ))
                    container.add_item(proceed_section)

        self.add_item(container)

    async def _toggle_new_thread(self, interaction: discord.Interaction):
        self.create_new_thread = True
        self.selected_thread = None
        self.build_view()
        await interaction.response.edit_message(view=self)

    async def _toggle_existing_thread(self, interaction: discord.Interaction):
        self.create_new_thread = False
        self.build_view()
        await interaction.response.edit_message(view=self)


class ManageShopView(LocaleLayoutView):
    def __init__(self, channel_id, shop_data):
        super().__init__(timeout=None)
        self.selected_channel_id = channel_id
        self.shop_data = shop_data

    async def setup(self):
        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        shop_name = self.shop_data.get(ShopFields.SHOP_NAME, t(locale, 'common-label-unknown'))

        header_section = Section(accessory=BackButton(ConfigShopsView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-manage-shop', shopName=shop_name)))
        container.add_item(header_section)
        container.add_item(Separator())

        shop_keeper = self.shop_data.get(ShopFields.SHOP_KEEPER, t(locale, 'common-label-none'))
        shop_description = self.shop_data.get(ShopFields.SHOP_DESCRIPTION, t(locale, 'common-label-none'))
        channel_type = self.shop_data.get(ShopFields.CHANNEL_TYPE, 'text')
        channel_type_display = (
            t(locale, 'config-label-shop-type-forum-thread')
            if channel_type == ShopChannelType.FORUM_THREAD.value
            else t(locale, 'config-label-shop-type-text')
        )

        info_text = (
            t(locale, 'config-label-shop-channel-info', channelId=self.selected_channel_id) + '\n' +
            t(locale, 'config-label-shop-type', type=channel_type_display) + '\n' +
            t(locale, 'config-label-shopkeeper', name=shop_keeper) + '\n' +
            t(locale, 'config-label-shop-description', description=shop_description)
        )
        container.add_item(TextDisplay(info_text))
        container.add_item(Separator())

        wizard_section = Section(accessory=buttons.EditShopButton(self))
        wizard_section.add_item(TextDisplay(t(locale, 'config-desc-edit-wizard')))
        container.add_item(wizard_section)

        json_section = Section(accessory=buttons.UpdateShopJSONButton(self))
        json_section.add_item(TextDisplay(t(locale, 'config-desc-upload-json')))
        container.add_item(json_section)

        download_section = Section(accessory=buttons.DownloadShopJSONButton(self))
        download_section.add_item(TextDisplay(t(locale, 'config-desc-download-json')))
        container.add_item(download_section)
        container.add_item(Separator())

        remove_section = Section(accessory=buttons.RemoveShopButton(self))
        remove_section.add_item(TextDisplay(t(locale, 'config-desc-remove-shop')))
        container.add_item(remove_section)

        self.add_item(container)

    def update_details(self, new_data):
        self.shop_data = new_data


class ShopRequirementsTarget(RequirementsTarget):
    """
    The requirements of a shop, or of one item in it when an item name is given.
    """

    def __init__(self, channel_id: str, shop_data: dict, item_name: str = None):
        self.channel_id = channel_id
        self.shop_data = shop_data
        self.item_name = item_name

    async def _fresh(self, bot, guild_id) -> dict:
        query = await get_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.SHOPS,
            query={CommonFields.ID: guild_id}
        )
        shop_data = ((query or {}).get(ShopFields.SHOP_CHANNELS) or {}).get(self.channel_id)
        if not shop_data:
            raise UserFeedbackError(message_id='config-error-shop-data-not-found')
        self.shop_data = shop_data
        return shop_data

    def _holder(self, shop_data) -> dict:
        if self.item_name is None:
            return shop_data
        for item in shop_data.get(ShopFields.SHOP_STOCK) or []:
            if item.get(CommonFields.NAME) == self.item_name:
                return item
        raise UserFeedbackError(message_id='config-error-item-not-found-in-stock')

    async def load(self, bot, guild_id) -> list:
        return self._holder(await self._fresh(bot, guild_id)).get(ShopFields.REQUIREMENTS) or []

    async def save(self, bot, guild_id, requirements: list):
        shop_data = await self._fresh(bot, guild_id)
        holder = self._holder(shop_data)
        if requirements:
            holder[ShopFields.REQUIREMENTS] = requirements
        else:
            holder.pop(ShopFields.REQUIREMENTS, None)
        await update_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.SHOPS,
            query={CommonFields.ID: guild_id},
            update_data={'$set': {f'{ShopFields.SHOP_CHANNELS}.{self.channel_id}': shop_data}}
        )

    def name(self, locale) -> str:
        shop_name = self.shop_data.get(ShopFields.SHOP_NAME, '')
        if self.item_name is None:
            return t(locale, 'progression-requirements-shop-name', shopName=shop_name)
        return t(locale, 'progression-requirements-item-name', itemName=self.item_name, shopName=shop_name)

    def back_view(self):
        return EditShopView(self.channel_id, self.shop_data)


def format_requirement_summary(locale, config, requirements, public: bool = True) -> str:
    lines = requirement_lines(locale, config, requirements, public=public)
    if not lines:
        return ''
    return t(locale, 'progression-requirements-item-label', requirements='; '.join(lines))


class EditShopView(LocaleLayoutView):
    def __init__(self, channel_id: str, shop_data: dict):
        super().__init__(timeout=None)
        self.channel_id = channel_id
        self.shop_data = shop_data
        self.all_stock = self.shop_data.get(ShopFields.SHOP_STOCK, [])

        self.items_per_page = 4
        self.current_page = 0
        self.total_pages = math.ceil(len(self.all_stock) / self.items_per_page)
        self.currency_config = {}
        self.progression_config = {}

    async def setup(self, bot, guild):
        try:
            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )
            self.progression_config = await get_progression_config(bot, guild.id)

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()
        header_items = [TextDisplay(t(
            locale, 'config-title-editing-shop',
            shopName=self.shop_data.get(ShopFields.SHOP_NAME)
        ))]

        if shop_keeper := self.shop_data.get(ShopFields.SHOP_KEEPER):
            keeper = truncate_text(shop_keeper, DisplayLimits.SHOPKEEPER_NAME)
            header_items.append(TextDisplay(t(
                locale, 'config-label-shop-shopkeeper',
                name=keeper
            )))
        if shop_description := self.shop_data.get(ShopFields.SHOP_DESCRIPTION):
            header_items.append(
                TextDisplay(f'*{truncate_text(shop_description, DisplayLimits.SHOP_DESCRIPTION)}*')
            )

        if shop_image := self.shop_data.get(ShopFields.SHOP_IMAGE):
            shop_image = Thumbnail(media=f'{shop_image}')
            shop_header = Section(accessory=shop_image)

            for item in header_items:
                shop_header.add_item(item)

            container.add_item(shop_header)
        else:
            for item in header_items:
                container.add_item(item)

        header_buttons = ActionRow()
        header_buttons.add_item(buttons.AddItemButton(self))
        header_buttons.add_item(buttons.EditShopDetailsButton(self))
        header_buttons.add_item(buttons.ConfigStockLimitsButton(self))
        header_buttons.add_item(_progression_button(
            locale, 'progression-requirements-btn-open', ButtonStyle.secondary, 'shop_requirements',
            self._requirements_callback(None)
        ))
        container.add_item(header_buttons)
        shop_requirements = format_requirement_summary(
            locale, self.progression_config, self.shop_data.get(ShopFields.REQUIREMENTS), public=False
        )
        if shop_requirements:
            container.add_item(TextDisplay(escape_markdown(truncate_text(shop_requirements, 500))))
        container.add_item(Separator())

        start_index = self.current_page * self.items_per_page
        end_index = start_index + self.items_per_page
        current_stock = self.all_stock[start_index:end_index]

        for item in current_stock:
            item_name = escape_markdown(item.get(CommonFields.NAME))
            item_description = item.get('description', None)
            item_quantity = item.get(CommonFields.QUANTITY, 1)

            costs = item.get(ShopFields.COSTS, [])
            cost_string = format_complex_cost(
                costs, getattr(self, 'currency_config', {}), locale=getattr(self, 'locale', DEFAULT_LOCALE)
            )

            if item_quantity > 1:
                item_text = f'{item_name} x{item_quantity}'
            else:
                item_text = item_name

            display_string = f'**{item_text}** - {cost_string}'

            if item_description:
                desc = escape_markdown(truncate_text(item_description, DisplayLimits.ITEM_DESCRIPTION))
                display_string += f'\n*{desc}*'

            item_requirements = format_requirement_summary(
                locale, self.progression_config, item.get(ShopFields.REQUIREMENTS), public=False
            )
            if item_requirements:
                display_string += f'\n-# {escape_markdown(truncate_text(item_requirements, 300))}'

            container.add_item(TextDisplay(display_string))

            item_buttons = ActionRow()
            item_buttons.add_item(buttons.EditShopItemButton(item, self))
            item_buttons.add_item(_progression_button(
                locale, 'progression-requirements-btn-open', ButtonStyle.secondary,
                f'shop_item_requirements_{item.get(CommonFields.NAME)}',
                self._requirements_callback(item.get(CommonFields.NAME))
            ))
            item_buttons.add_item(buttons.DeleteShopItemButton(item, self))

            container.add_item(item_buttons)

        self.add_item(container)

        done_editing_button = buttons.ManageShopNavButton(
            self.channel_id,
            self.shop_data,
            t(locale, 'config-btn-done-editing')[:DiscordLimits.BUTTON_LABEL],
            ButtonStyle.secondary
        )

        if self.total_pages > 1:
            pagination_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='shop_edit_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page

            page_display = Button(
                label=t(
                    locale, 'common-page-display',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='shop_edit_page'
            )
            page_display.callback = self.show_page_jump_modal

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.primary,
                custom_id='shop_edit_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page

            pagination_row.add_item(prev_button)
            pagination_row.add_item(page_display)
            pagination_row.add_item(next_button)
            pagination_row.add_item(done_editing_button)

            self.add_item(pagination_row)
        else:
            button_row = ActionRow()
            button_row.add_item(done_editing_button)
            self.add_item(button_row)

    async def prev_page(self, interaction: discord.Interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def next_page(self, interaction: discord.Interaction):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def show_page_jump_modal(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            logging.error(f'Failed to send PageJumpModal: {e}')
            await interaction.response.send_message(t(locale, 'common-error-page-selector'), ephemeral=True)

    def _requirements_callback(self, item_name):
        async def callback(interaction):
            try:
                await interaction.response.defer()
                view = RequirementsView(ShopRequirementsTarget(self.channel_id, self.shop_data, item_name))
                await setup_view(view, interaction)
                await interaction.edit_original_response(view=view)
            except Exception as e:
                await log_exception(e, interaction)
        return callback

    def update_stock(self, new_stock: list):
        self.all_stock = new_stock
        self.shop_data[ShopFields.SHOP_STOCK] = new_stock

        self.total_pages = math.ceil(len(self.all_stock) / self.items_per_page)
        if self.current_page >= self.total_pages:
            self.current_page = max(0, self.total_pages - 1)

    def update_details(self, new_shop_data: dict):
        new_shop_data[ShopFields.SHOP_STOCK] = self.all_stock
        self.shop_data = new_shop_data


class ConfigStockLimitsView(LocaleLayoutView):
    def __init__(self, channel_id: str, shop_data: dict):
        super().__init__(timeout=None)
        self.channel_id = channel_id
        self.shop_data = shop_data
        self.all_stock = self.shop_data.get(ShopFields.SHOP_STOCK, [])
        self.stock_info = {}

        self.items_per_page = 6
        self.current_page = 0
        self.total_pages = max(1, math.ceil(len(self.all_stock) / self.items_per_page))

    async def setup(self, bot, guild):
        try:
            shop_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOPS,
                query={CommonFields.ID: guild.id}
            )
            if shop_query:
                self.shop_data = shop_query.get(ShopFields.SHOP_CHANNELS, {}).get(self.channel_id, self.shop_data)
                self.all_stock = self.shop_data.get(ShopFields.SHOP_STOCK, [])

            self.stock_info = await get_shop_stock(bot, guild.id, self.channel_id)

            self.total_pages = max(1, math.ceil(len(self.all_stock) / self.items_per_page))
            if self.current_page >= self.total_pages:
                self.current_page = max(0, self.total_pages - 1)

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        shop_name = self.shop_data.get(ShopFields.SHOP_NAME, 'Unknown Shop')
        header_section = Section(accessory=buttons.BackToEditShopButton(self.channel_id, self.shop_data, locale=locale))
        header_section.add_item(TextDisplay(t(locale, 'config-title-stock-config', shopName=shop_name)))
        container.add_item(header_section)
        container.add_item(Separator())

        now = datetime.now(timezone.utc)
        utc_time_str = now.strftime('%Y-%m-%d %H:%M UTC')
        container.add_item(TextDisplay(t(locale, 'config-label-current-utc', time=utc_time_str)))
        container.add_item(Separator())

        restock_config = self.shop_data.get(ShopFields.RESTOCK_CONFIG, {})
        if restock_config.get(RestockFields.ENABLED):
            schedule = restock_config.get(RestockFields.SCHEDULE, 'none')
            hour = restock_config.get(RestockFields.HOUR, 0)
            minute = restock_config.get(RestockFields.MINUTE, 0)
            day_of_week = restock_config.get(RestockFields.DAY_OF_WEEK, 0)
            mode = restock_config.get(RestockFields.MODE, RestockMode.FULL.value)

            day_name_keys = [
                'common-day-monday', 'common-day-tuesday', 'common-day-wednesday',
                'common-day-thursday', 'common-day-friday', 'common-day-saturday',
                'common-day-sunday'
            ]
            day_name = (
                t(locale, day_name_keys[day_of_week])
                if 0 <= day_of_week <= 6
                else t(locale, 'common-label-unknown')
            )

            schedule_text = t(locale, 'config-label-restock-schedule', schedule=schedule.capitalize())
            if schedule == ScheduleType.HOURLY.value:
                schedule_text += ' ' + t(locale, 'config-label-restock-hourly', minute=f'{minute:02d}')
            elif schedule == ScheduleType.DAILY.value:
                schedule_text += ' ' + t(
                    locale, 'config-label-restock-daily',
                    time=f'{hour:02d}:{minute:02d}'
                )
            elif schedule == ScheduleType.WEEKLY.value:
                schedule_text += ' ' + t(
                    locale, 'config-label-restock-weekly',
                    day=day_name, time=f'{hour:02d}:{minute:02d}'
                )

            mode_text = (
                t(locale, 'config-label-restock-full')
                if mode == RestockMode.FULL.value
                else t(locale, 'config-label-restock-incremental')
            )
            schedule_text += '\n' + t(locale, 'config-label-restock-mode', mode=mode_text)
        else:
            schedule_text = t(locale, 'config-label-restock-disabled')

        schedule_section = Section(accessory=buttons.RestockScheduleButton(self))
        schedule_section.add_item(TextDisplay(schedule_text))
        container.add_item(schedule_section)
        container.add_item(Separator())

        container.add_item(TextDisplay(t(locale, 'config-label-item-stock-limits')))

        if not self.all_stock:
            container.add_item(TextDisplay(t(locale, 'config-msg-no-items-in-shop')))
        else:
            start_index = self.current_page * self.items_per_page
            end_index = start_index + self.items_per_page
            page_items = self.all_stock[start_index:end_index]

            for item in page_items:
                item_name = item.get(CommonFields.NAME, 'Unknown')
                item_name_display = escape_markdown(item_name)
                max_stock = item.get(ShopFields.MAX_STOCK)

                runtime_stock = self.stock_info.get(encode_mongo_key(item_name))
                current_available = None
                reserved = 0
                if runtime_stock and ShopFields.AVAILABLE in runtime_stock:
                    current_available = runtime_stock.get(ShopFields.AVAILABLE, 0)
                    reserved = runtime_stock.get(ShopFields.RESERVED, 0)

                if max_stock is not None:
                    if current_available is not None:
                        stock_text = (
                            f'**{item_name_display}**\n' +
                            t(locale, 'config-label-stock-with-available',
                              max=str(max_stock), available=str(current_available))
                        )
                        restock_mode = restock_config.get(RestockFields.MODE, RestockMode.FULL.value)
                        if restock_config.get(RestockFields.ENABLED) and restock_mode == RestockMode.INCREMENTAL.value:
                            increment = item.get(ShopFields.RESTOCK_INCREMENT, 1)
                            stock_text += ' | ' + t(
                                locale, 'config-label-stock-increment',
                                increment=str(increment)
                            )
                        if reserved > 0:
                            stock_text += ' | ' + t(
                                locale, 'config-label-stock-reserved',
                                reserved=str(reserved)
                            )
                    else:
                        stock_text = (
                            f'**{item_name_display}**\n' +
                            t(locale, 'config-label-stock-not-initialized',
                              max=str(max_stock))
                        )

                    item_row = ActionRow()
                    item_row.add_item(buttons.SetItemStockButton(item, self, current_available))
                    item_row.add_item(buttons.RemoveItemStockLimitButton(item, self))

                    container.add_item(TextDisplay(stock_text))
                    container.add_item(item_row)
                else:
                    stock_text = f'**{item_name_display}**\n' + t(locale, 'config-label-stock-unlimited')
                    item_section = Section(accessory=buttons.SetItemStockButton(item, self))
                    item_section.add_item(TextDisplay(stock_text))
                    container.add_item(item_section)

        self.add_item(container)

        if self.total_pages > 1:
            nav_row = ActionRow()

            prev_button = Button(
                label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='stock_limits_prev',
                disabled=(self.current_page == 0)
            )
            prev_button.callback = self.prev_page

            page_display = Button(
                label=t(
                    locale, 'common-page-display',
                    current=str(self.current_page + 1), total=str(self.total_pages)
                )[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.secondary,
                custom_id='stock_limits_page'
            )
            page_display.callback = self.show_page_jump_modal

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=ButtonStyle.primary,
                custom_id='stock_limits_next',
                disabled=(self.current_page >= self.total_pages - 1)
            )
            next_button.callback = self.next_page

            nav_row.add_item(prev_button)
            nav_row.add_item(page_display)
            nav_row.add_item(next_button)
            self.add_item(nav_row)

    async def prev_page(self, interaction: discord.Interaction):
        if self.current_page > 0:
            self.current_page -= 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def next_page(self, interaction: discord.Interaction):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def show_page_jump_modal(self, interaction: discord.Interaction):
        try:
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigRoleplayView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.config = {}
        self.currency_config = {}
        self.progression_config = {}
        self.roleplay_toggle_button = buttons.RoleplayToggleEnableButton(self)
        self.channel_select = selects.RoleplayChannelSelect(self)
        self.rewards_button = buttons.RoleplayRewardsButton(self)

    async def setup(self, bot, guild):
        try:
            self.config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.ROLEPLAY_CONFIG,
                query={CommonFields.ID: guild.id}
            )
            if not self.config:
                self.config = {RoleplayFields.ENABLED: False, RoleplayFields.MODE: RoleplayMode.SCHEDULED.value}

            self.currency_config = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.CURRENCY,
                query={CommonFields.ID: guild.id}
            )

            self.progression_config = await get_progression_config(bot, guild.id)

            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-roleplay')))
        container.add_item(header_section)
        container.add_item(Separator())

        enabled = self.config.get(RoleplayFields.ENABLED, False)
        mode = self.config.get(RoleplayFields.MODE, 'scheduled')

        now = datetime.now(timezone.utc)
        time_str = now.strftime('%H:%M UTC')

        status_display = (
            t(locale, 'config-label-rp-enabled') if enabled
            else t(locale, 'config-label-rp-disabled')
        )
        status_text = (
            t(locale, 'config-label-rp-status', status=status_display) + '\n' +
            t(locale, 'config-label-rp-server-time', time=time_str)
        )

        status_section = Section(accessory=self.roleplay_toggle_button)
        self.roleplay_toggle_button.label = (
            t(locale, 'common-btn-disable') if enabled
            else t(locale, 'common-btn-enable')
        )[:DiscordLimits.BUTTON_LABEL]
        self.roleplay_toggle_button.style = ButtonStyle.danger if enabled else ButtonStyle.success
        status_section.add_item(TextDisplay(status_text))
        container.add_item(status_section)
        container.add_item(Separator())

        if mode == 'scheduled':
            mode_description = t(locale, 'config-desc-rp-mode-scheduled')
        else:
            mode_description = t(locale, 'config-desc-rp-mode-accrued')

        settings_config = self.config.get(RoleplayFields.CONFIG, {})
        min_length = settings_config.get(RoleplayFields.MIN_LENGTH, 20)
        cooldown = settings_config.get(RoleplayFields.COOLDOWN, 30)
        setting_details = (
            t(locale, 'config-label-rp-config-details') + '\n\n' +
            t(locale, 'config-label-rp-mode', mode=mode.capitalize()) + '\n' +
            mode_description +
            t(locale, 'config-label-rp-min-length', length=str(min_length)) + '\n' +
            t(locale, 'config-label-rp-cooldown', seconds=str(cooldown)) + '\n'
        )

        if mode == 'scheduled':
            frequency = 'hour'
            frequency_config = settings_config.get(RoleplayFields.RESET_PERIOD, 'hourly')
            if frequency_config == 'daily':
                frequency = 'day'
            elif frequency_config == 'weekly':
                frequency = 'week'
            setting_details += t(locale, 'config-label-rp-frequency-once', period=frequency) + '\n'

            if frequency_config in ['daily', 'weekly']:
                reset_time = settings_config.get(RoleplayFields.RESET_TIME, 0)
                formatted_time = time(hour=reset_time, minute=0, tzinfo=timezone.utc).strftime('%H:%M')

                formatted_day = ''
                if frequency_config == 'weekly':
                    reset_day = settings_config.get(RoleplayFields.RESET_DAY, 'monday')
                    formatted_day = f'{reset_day.capitalize()}s at '

                setting_details += t(
                    locale, 'config-label-rp-reset-time',
                    dayAndTime=f'{formatted_day}{formatted_time}'
                ) + '\n'

            message_threshold = settings_config.get(RoleplayFields.THRESHOLD, 20)

            setting_details += t(locale, 'config-label-rp-threshold', count=str(message_threshold))
        else:
            frequency = settings_config.get(RoleplayFields.FREQUENCY, 20)
            setting_details += t(locale, 'config-label-rp-frequency-every', count=str(frequency))

        settings_section = Section(accessory=buttons.RoleplaySettingsButton(self))
        settings_section.add_item(setting_details)
        container.add_item(settings_section)

        mode_select_row = ActionRow()
        mode_select_row.add_item(selects.RoleplayModeSelect(self))
        container.add_item(mode_select_row)

        if mode == 'scheduled':
            frequency_select_row = ActionRow()
            frequency_select_row.add_item(selects.RoleplayResetSelect(self))
            container.add_item(frequency_select_row)

        if mode == 'scheduled' and settings_config.get(RoleplayFields.RESET_PERIOD) in ['daily', 'weekly']:
            reset_time_action_row = ActionRow()
            reset_time_action_row.add_item(selects.RoleplayResetTimeSelect(self))
            container.add_item(reset_time_action_row)

        if mode == 'scheduled' and settings_config.get(RoleplayFields.RESET_PERIOD) == 'weekly':
            reset_day_action_row = ActionRow()
            reset_day_action_row.add_item(selects.RoleplayResetDaySelect(self))
            container.add_item(reset_day_action_row)

        container.add_item(Separator())

        channels = self.config.get(RoleplayFields.CHANNELS, [])
        if not channels:
            channel_lines = t(locale, 'config-msg-rp-no-channels')
        else:
            shown_channels = channels[:6]
            formatted_lines = [f'- <#{chan_id}>' for chan_id in shown_channels]
            remaining = len(channels) - len(shown_channels)
            if remaining > 0:
                formatted_lines.append(t(locale, 'config-label-rp-channels-more', count=str(remaining)))
            channel_lines = '\n'.join(formatted_lines)

        channel_text = t(locale, 'config-label-rp-channels') + '\n' + channel_lines

        channel_section = Section(accessory=buttons.RoleplayClearChannelsButton(self))
        channel_section.add_item(TextDisplay(channel_text))
        channel_select_row = ActionRow()
        channel_select_row.add_item(self.channel_select)
        container.add_item(channel_section)
        container.add_item(channel_select_row)
        container.add_item(Separator())

        notification_mode = self.config.get(
            RoleplayFields.NOTIFICATION_MODE, RoleplayNotificationMode.DISABLED.value
        )
        if notification_mode not in selects.RP_NOTIFICATION_MODE_LABELS:
            notification_mode = RoleplayNotificationMode.DISABLED.value
        notification_lines = [
            t(locale, 'config-label-rp-notifications',
              mode=t(locale, selects.RP_NOTIFICATION_MODE_LABELS[notification_mode])),
            t(locale, 'config-desc-rp-notifications')
        ]
        notify_in_channel = notification_mode in (
            RoleplayNotificationMode.CHANNEL.value, RoleplayNotificationMode.BOTH.value
        )
        notify_in_log = notification_mode in (RoleplayNotificationMode.LOG.value, RoleplayNotificationMode.BOTH.value)
        if notify_in_channel:
            timeout = self.config.get(RoleplayFields.NOTIFICATION_TIMEOUT, RP_NOTIFICATION_DEFAULT_TIMEOUT_SECONDS)
            if timeout and timeout > 0:
                notification_lines.append(t(locale, 'config-label-rp-notification-timeout', seconds=str(timeout)))
            else:
                notification_lines.append(t(locale, 'config-label-rp-notification-timeout-persist'))
        if notify_in_log:
            notification_channel = self.config.get(RoleplayFields.NOTIFICATION_CHANNEL)
            notification_lines.append(t(
                locale, 'config-label-rp-notification-channel',
                channel=f'<#{notification_channel}>' if notification_channel
                else t(locale, 'config-msg-rp-notification-channel-none')
            ))
        notification_text = TextDisplay('\n'.join(notification_lines))
        if notify_in_channel:
            notification_section = Section(accessory=buttons.RoleplayNotificationTimeoutButton(self))
            notification_section.add_item(notification_text)
            container.add_item(notification_section)
        else:
            container.add_item(notification_text)
        container.add_item(ActionRow(selects.RoleplayNotificationModeSelect(self)))
        if notify_in_log:
            container.add_item(ActionRow(selects.RoleplayNotificationChannelSelect(self)))
        container.add_item(Separator())

        rewards_text = t(locale, 'config-label-rp-rewards') + '\n'
        reward_lines = describe_reward(
            locale, payload_from_document(self.config.get(RoleplayFields.REWARDS)), self.progression_config,
            self.currency_config, source=AwardSource.ROLEPLAY
        )
        if reward_lines:
            rewards_text += truncate_text(
                '\n'.join(f'- {escape_markdown(line)}' for line in reward_lines), 1500
            )
        else:
            rewards_text += t(locale, 'config-msg-rp-no-rewards')

        reward_section = Section(accessory=self.rewards_button)
        reward_section.add_item(TextDisplay(rewards_text))
        container.add_item(reward_section)

        self.add_item(container)


class ConfigLanguageView(LocaleLayoutView):
    def __init__(self, locale=None):
        super().__init__(timeout=None)
        self.locale = locale or DEFAULT_LOCALE
        locale = self.locale
        self.language_info = TextDisplay(t(locale, 'config-label-server-language-default'))
        self.language_help = TextDisplay(t(locale, 'config-server-language-help'))
        self.language_select = selects.ConfigLanguageSelect(self)
        self.language_page = 0
        self._current_guild_locale = None

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView))
        header_section.add_item(TextDisplay(t(locale, 'config-title-language')))
        container.add_item(header_section)
        container.add_item(Separator())

        container.add_item(self.language_help)
        container.add_item(Separator())
        container.add_item(self.language_info)

        language_select_row = ActionRow(self.language_select)
        container.add_item(language_select_row)

        from ReQuest.ui.info.selects import get_config_locale_total_pages
        total_pages = get_config_locale_total_pages()
        if total_pages > 1:
            nav_row = ActionRow()
            prev_button = Button(
                label=t(locale, 'common-btn-prev')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='config_lang_prev_page',
                disabled=(self.language_page == 0)
            )
            prev_button.callback = self.prev_page

            page_display = Button(
                label=t(locale, 'common-page-display',
                        current=self.language_page + 1, total=total_pages)[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='config_lang_page_display',
                disabled=True
            )

            next_button = Button(
                label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                style=discord.ButtonStyle.secondary,
                custom_id='config_lang_next_page',
                disabled=(self.language_page >= total_pages - 1)
            )
            next_button.callback = self.next_page

            nav_row.add_item(prev_button)
            nav_row.add_item(page_display)
            nav_row.add_item(next_button)
            container.add_item(nav_row)

        container.add_item(Separator())
        container.add_item(TextDisplay(t(locale, 'common-translation-notice')))

        self.add_item(container)

    async def setup(self, bot, guild):
        try:
            locale = self.locale
            guild_locale_data = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.GUILD_LOCALE,
                query={CommonFields.ID: guild.id}
            )
            self._current_guild_locale = None
            if guild_locale_data and 'locale' in guild_locale_data:
                self._current_guild_locale = guild_locale_data['locale']

            if self._current_guild_locale:
                from ReQuest.ui.info.selects import LOCALE_LABELS
                language_name = t(
                    locale,
                    LOCALE_LABELS.get(self._current_guild_locale, self._current_guild_locale)
                )
                self.language_info.content = t(locale, 'config-label-server-language',
                                               language=language_name)
            else:
                self.language_info.content = t(locale, 'config-label-server-language-default')

            from ReQuest.ui.info.selects import get_config_locale_page
            self.language_page = get_config_locale_page(self._current_guild_locale)
            self.language_select.populate(locale, self._current_guild_locale, page=self.language_page)
            self.build_view()
        except Exception as e:
            await log_exception(e)

    async def prev_page(self, interaction: discord.Interaction):
        if self.language_page > 0:
            locale = self.locale
            self.language_page -= 1
            self.language_select.populate(locale, self._current_guild_locale, page=self.language_page)
            self.build_view()
            await interaction.response.edit_message(view=self)

    async def next_page(self, interaction: discord.Interaction):
        from ReQuest.ui.info.selects import get_config_locale_total_pages
        if self.language_page < get_config_locale_total_pages() - 1:
            locale = self.locale
            self.language_page += 1
            self.language_select.populate(locale, self._current_guild_locale, page=self.language_page)
            self.build_view()
            await interaction.response.edit_message(view=self)


def _progression_button(locale, label_id, style, custom_id, callback, disabled=False, **variables):
    button = Button(
        label=t(locale, label_id, **variables)[:DiscordLimits.BUTTON_LABEL],
        style=style,
        custom_id=custom_id[:DiscordLimits.COMPONENT_CUSTOM_ID],
        disabled=disabled
    )
    button.callback = callback
    return button


async def _refresh_progression_view(view, interaction):
    await setup_view(view, interaction)
    await interaction.edit_original_response(view=view)


class ConfigProgressionView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.config = {}
        self.tracks = []
        self.row_texts = []
        self.pages = [[]]

        self.current_page = 0
        self.total_pages = 1

    def legacy_review_track(self):
        if not self.config.get(ProgressionFields.LEGACY_XP_REVIEW):
            return None
        return find_track(self.config, self.config.get(ProgressionFields.LEGACY_XP_TRACK))

    async def setup(self, bot, guild):
        try:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            self.config = await get_progression_config(bot, guild.id)
            self.tracks = get_tracks(self.config)
            self.row_texts = [
                format_track_heading(locale, track, escape_markdown(track.get(ProgressionFields.NAME, '')))
                + '\n-# ' + escape_markdown(format_track_source_line(locale, self.config, track))
                for track in self.tracks
            ]
            items_per_page = 6 if self.legacy_review_track() else 7
            self.pages = paginate_by_length(self.row_texts, items_per_page, 2400)
            self.total_pages = len(self.pages)
            self.current_page = max(0, min(self.current_page, self.total_pages - 1))
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigBaseView, locale=locale))
        header_section.add_item(TextDisplay(t(locale, 'progression-title-list')))
        container.add_item(header_section)
        container.add_item(Separator())

        review_track = self.legacy_review_track()
        if review_track:
            name = review_track.get(ProgressionFields.NAME, '')
            container.add_item(TextDisplay(t(
                locale, 'progression-legacy-review',
                name=escape_markdown(name), abbr=review_track.get(ProgressionFields.ABBR) or '-'
            )))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-legacy-keep', ButtonStyle.success,
                                    'progression_legacy_keep', self.keep_legacy_name,
                                    name=truncate_text(name, 40)),
                _progression_button(locale, 'common-btn-rename', ButtonStyle.primary,
                                    'progression_legacy_rename', self.rename_legacy_track)
            ))
            container.add_item(Separator())

        at_limit = len(self.tracks) >= ProgressionLimits.MAX_TRACKS
        container.add_item(TextDisplay(t(
            locale, 'progression-desc-list', count=len(self.tracks), max=ProgressionLimits.MAX_TRACKS
        )))
        container.add_item(ActionRow(
            _progression_button(locale, 'progression-btn-add-track', ButtonStyle.success,
                                'progression_add_track', self.add_track, disabled=at_limit),
            _progression_button(locale, 'progression-btn-presets', ButtonStyle.primary,
                                'progression_presets', self.open_presets, disabled=at_limit),
            _progression_button(locale, 'progression-btn-import', ButtonStyle.secondary,
                                'progression_import', self.import_json),
            _progression_button(locale, 'progression-btn-export', ButtonStyle.secondary,
                                'progression_export', self.export_json, disabled=not self.tracks),
            _progression_button(locale, 'progression-btn-example', ButtonStyle.secondary,
                                'progression_example', self.example_json)
        ))
        container.add_item(Separator())

        if not self.tracks:
            container.add_item(TextDisplay(t(locale, 'progression-msg-no-tracks')))
        else:
            for index in self.pages[self.current_page]:
                track = self.tracks[index]
                section = Section(accessory=buttons.ManageTrackButton(track.get(ProgressionFields.KEY), locale))
                section.add_item(TextDisplay(self.row_texts[index]))
                container.add_item(section)

        self.add_item(container)

        if self.total_pages > 1:
            self.add_item(ActionRow(
                _progression_button(locale, 'common-btn-previous', ButtonStyle.secondary, 'progression_prev',
                                    self.prev_page, disabled=self.current_page == 0),
                _progression_button(locale, 'common-page-label', ButtonStyle.secondary, 'progression_page',
                                    self.show_page_jump_modal, current=str(self.current_page + 1),
                                    total=str(self.total_pages)),
                _progression_button(locale, 'common-btn-next', ButtonStyle.secondary, 'progression_next',
                                    self.next_page, disabled=self.current_page >= self.total_pages - 1)
            ))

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
            await interaction.response.send_modal(common_modals.PageJumpModal(self))
        except Exception as e:
            await log_exception(e, interaction)

    async def add_track(self, interaction):
        try:
            await interaction.response.send_modal(modals.ProgressionTrackModal(self))
        except Exception as e:
            await log_exception(e, interaction)

    async def open_presets(self, interaction):
        try:
            await interaction.response.defer()
            view = ConfigProgressionPresetView()
            await _refresh_progression_view(view, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def import_json(self, interaction):
        try:
            await interaction.response.send_modal(modals.ProgressionImportModal(self))
        except Exception as e:
            await log_exception(e, interaction)

    async def _send_json(self, interaction, data, file_name, message_id):
        await interaction.response.defer(ephemeral=True)
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        json_bytes = io.BytesIO(json.dumps(data, indent=4, ensure_ascii=False).encode('utf-8'))
        await interaction.followup.send(
            t(locale, message_id), file=discord.File(json_bytes, filename=file_name), ephemeral=True
        )

    async def export_json(self, interaction):
        try:
            config = await get_progression_config(interaction.client, interaction.guild_id)
            await self._send_json(
                interaction, export_config(config), f'progression_{interaction.guild_id}.json',
                'progression-msg-export'
            )
        except Exception as e:
            await log_exception(e, interaction)

    async def example_json(self, interaction):
        try:
            await self._send_json(interaction, EXAMPLE_CONFIG, 'progression_example.json', 'progression-msg-example')
        except Exception as e:
            await log_exception(e, interaction)

    async def keep_legacy_name(self, interaction):
        try:
            await interaction.response.defer()
            await update_cached_data(
                bot=interaction.client,
                mongo_database=interaction.client.gdb,
                collection_name=DatabaseCollections.PROGRESSION,
                query={CommonFields.ID: interaction.guild_id},
                update_data={'$unset': {ProgressionFields.LEGACY_XP_REVIEW: ''}},
                upsert=False
            )
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def rename_legacy_track(self, interaction):
        try:
            track = self.legacy_review_track()
            if track is None:
                await interaction.response.defer()
                await _refresh_progression_view(self, interaction)
                return
            await interaction.response.send_modal(modals.ProgressionRenameLegacyModal(self, track))
        except Exception as e:
            await log_exception(e, interaction)


class ConfigManageTrackView(LocaleLayoutView):
    PROMPT_LEFTOVER = 'leftover'
    PROMPT_SEED = 'seed'
    PROMPT_STOP = 'stop'
    PROMPT_SOURCE = 'source'

    def __init__(self, track_key):
        super().__init__(timeout=None)
        self.track_key = track_key
        self.config = {}
        self.track = None
        self.references = None
        self.prompt = None
        self.prompt_count = 0

    async def setup(self, bot, guild):
        try:
            self.config = await get_progression_config(bot, guild.id)
            self.track = find_track(self.config, self.track_key)
            if self.track and self.references is None:
                saved = await get_saved_reward_tracks(bot, guild.id)
                self.references = references_to(saved, self.track_key)
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def set_prompt(self, kind, count=0):
        self.prompt = kind
        self.prompt_count = count

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()
        track = self.track

        header_section = Section(accessory=BackButton(ConfigProgressionView, locale=locale))
        if track is None:
            header_section.add_item(TextDisplay(t(locale, 'progression-msg-track-missing')))
            container.add_item(header_section)
            self.add_item(container)
            return

        name = escape_markdown(track.get(ProgressionFields.NAME, ''))
        derived = is_derived(track)
        bounded = track_max(track) is not None

        header_section.add_item(TextDisplay(t(locale, 'progression-title-manage', name=name)))
        container.add_item(header_section)
        container.add_item(Separator())

        info_lines = [
            t(locale, 'progression-detail-abbr', abbr=escape_markdown(track.get(ProgressionFields.ABBR) or '-')),
            t(locale, 'progression-detail-range', range=format_range(locale, track))
        ]
        if not derived:
            info_lines.append(t(locale, 'progression-detail-default',
                                value=format_value(locale, track, track_default(track))))
        if track.get(ProgressionFields.LABELS):
            info_lines.append(t(locale, 'progression-detail-labels'))
            info_lines.extend(
                f'- {escape_markdown(truncate_text(line, 100))}' for line in format_labels(track).splitlines()
            )
        used_by = format_references(locale, self.references) if self.references else ''
        if used_by:
            info_lines.append(used_by)
        container.add_item(TextDisplay('\n'.join(info_lines)))

        container.add_item(ActionRow(
            _progression_button(locale, 'progression-btn-edit-details', ButtonStyle.primary,
                                'track_edit_details', self.edit_details),
            _progression_button(locale, 'progression-btn-value-names', ButtonStyle.primary,
                                'track_value_names', self.edit_labels, disabled=not bounded),
            _progression_button(locale, 'common-btn-delete', ButtonStyle.danger,
                                'track_delete', self.ask_delete)
        ))
        container.add_item(Separator())

        hidden = is_hidden(track)
        hidden_button = _progression_button(
            locale, 'progression-btn-hidden-on' if hidden else 'progression-btn-hidden-off',
            ButtonStyle.success if hidden else ButtonStyle.danger, 'track_hidden', self.toggle_hidden
        )
        if not derived:
            container.add_item(TextDisplay(t(locale, 'progression-desc-award-via')))
            container.add_item(ActionRow(selects.TrackAwardViaSelect(self, track)))
        hidden_section = Section(accessory=hidden_button)
        hidden_section.add_item(TextDisplay(t(locale, 'progression-desc-hidden')))
        container.add_item(hidden_section)
        container.add_item(Separator())

        if derived:
            source = find_track(self.config, track[ProgressionFields.DERIVED_FROM].get(
                ProgressionFields.SOURCE_TRACK))
            container.add_item(TextDisplay(t(
                locale, 'progression-detail-calculated-from',
                source=escape_markdown(source[ProgressionFields.NAME]) if source else t(locale, 'common-label-unknown')
            )))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-edit-table', ButtonStyle.primary,
                                    'track_edit_table', self.edit_table),
                _progression_button(locale, 'progression-btn-change-source', ButtonStyle.secondary,
                                    'track_change_source', self.ask_source),
                _progression_button(locale, 'progression-btn-stop-deriving', ButtonStyle.danger,
                                    'track_stop_deriving', self.ask_stop)
            ))
        else:
            derive_section = Section(accessory=_progression_button(
                locale, 'progression-btn-derive', ButtonStyle.primary, 'track_derive', self.ask_source,
                disabled=not available_sources(self.config, self.track_key)
            ))
            derive_section.add_item(TextDisplay(t(locale, 'progression-desc-derivation-none')))
            container.add_item(derive_section)

        self._add_prompt(container, locale, name)
        self.add_item(container)

    def _add_prompt(self, container, locale, name):
        if self.prompt is None:
            return
        cancel = _progression_button(locale, 'progression-btn-cancel', ButtonStyle.secondary,
                                     'track_prompt_cancel', self.cancel_prompt)
        container.add_item(Separator())
        if self.prompt == self.PROMPT_SOURCE:
            container.add_item(TextDisplay(t(locale, 'progression-prompt-source', name=name)))
            container.add_item(ActionRow(selects.TrackSourceSelect(self, available_sources(self.config,
                                                                                         self.track_key))))
            container.add_item(ActionRow(cancel))
        elif self.prompt == self.PROMPT_LEFTOVER:
            container.add_item(TextDisplay(t(locale, 'progression-prompt-leftover', name=name,
                                             count=self.prompt_count)))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-leftover-keep', ButtonStyle.success,
                                    'track_prompt_keep', self.cancel_prompt),
                _progression_button(locale, 'progression-btn-leftover-clear', ButtonStyle.danger,
                                    'track_prompt_clear', self.confirm_clear)
            ))
        elif self.prompt == self.PROMPT_SEED:
            source = find_track(self.config, self.track[ProgressionFields.DERIVED_FROM].get(
                ProgressionFields.SOURCE_TRACK))
            container.add_item(TextDisplay(t(
                locale, 'progression-prompt-seed', name=name, count=self.prompt_count,
                source=escape_markdown(source[ProgressionFields.NAME]) if source else '?'
            )))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-seed', ButtonStyle.primary,
                                    'track_prompt_seed', self.confirm_seed,
                                    disabled=source is None or is_derived(source)),
                _progression_button(locale, 'progression-btn-recalculate', ButtonStyle.secondary,
                                    'track_prompt_recalculate', self.cancel_prompt)
            ))
        elif self.prompt == self.PROMPT_STOP:
            container.add_item(TextDisplay(t(locale, 'progression-prompt-stop', name=name)))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-stop-keep', ButtonStyle.primary,
                                    'track_prompt_stop_keep', self.confirm_stop_keep),
                _progression_button(locale, 'progression-btn-stop-reset', ButtonStyle.danger,
                                    'track_prompt_stop_reset', self.confirm_stop_reset),
                cancel
            ))

    async def _load(self, interaction):
        config = await get_progression_config(interaction.client, interaction.guild_id)
        track = find_track(config, self.track_key)
        if track is None:
            raise UserFeedbackError(message_id='progression-error-track-missing')
        return config, track

    async def _save(self, interaction, config):
        require_valid_config(config)
        await save_progression_tracks(interaction.client, interaction.guild_id, get_tracks(config))

    async def _apply(self, interaction, change):
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        try:
            await interaction.response.defer()
            config, track = await self._load(interaction)
            await self._save(interaction, change(config, track))
            await _refresh_progression_view(self, interaction)
        except RenderableInputError as error:
            await log_exception(UserFeedbackError(error.render(locale)), interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def _confirm(self, interaction, title_id, label_id, callback):
        try:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            await interaction.response.send_modal(common_modals.ConfirmModal(
                title=t(locale, title_id), prompt_label=t(locale, label_id), confirm_callback=callback,
                locale=locale
            ))
        except Exception as e:
            await log_exception(e, interaction)

    async def cancel_prompt(self, interaction):
        try:
            await interaction.response.defer()
            self.set_prompt(None)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def edit_details(self, interaction):
        try:
            await interaction.response.send_modal(modals.ProgressionTrackModal(self, track=self.track))
        except Exception as e:
            await log_exception(e, interaction)

    async def edit_labels(self, interaction):
        try:
            await interaction.response.send_modal(modals.ProgressionLabelsModal(self, self.track))
        except Exception as e:
            await log_exception(e, interaction)

    async def toggle_hidden(self, interaction):
        await self._apply(interaction, lambda config, track: update_track(
            config, self.track_key, {ProgressionFields.HIDDEN: not is_hidden(track)}
        ))

    async def set_award_via(self, interaction, sources):
        ordered = [source for source in AwardSource.AWARDABLE if source in sources]
        await self._apply(interaction, lambda config, track: update_track(
            config, self.track_key, {ProgressionFields.AWARD_VIA: ordered}
        ))

    async def ask_source(self, interaction):
        try:
            await interaction.response.defer()
            self.set_prompt(self.PROMPT_SOURCE)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def choose_source(self, interaction, source_key):
        try:
            config, track = await self._load(interaction)
            if is_derived(track):
                await interaction.response.defer()
                derivation = dict(track[ProgressionFields.DERIVED_FROM])
                derivation[ProgressionFields.SOURCE_TRACK] = source_key
                await self._save(interaction, update_track(
                    config, self.track_key, {ProgressionFields.DERIVED_FROM: derivation}
                ))
                self.set_prompt(None)
                await _refresh_progression_view(self, interaction)
                return
            await interaction.response.send_modal(modals.ProgressionTableModal(self, track, source_key))
        except RenderableInputError as error:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            await log_exception(UserFeedbackError(error.render(locale)), interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def edit_table(self, interaction):
        try:
            source_key = self.track[ProgressionFields.DERIVED_FROM].get(ProgressionFields.SOURCE_TRACK)
            await interaction.response.send_modal(modals.ProgressionTableModal(self, self.track, source_key))
        except Exception as e:
            await log_exception(e, interaction)

    async def ask_delete(self, interaction):
        try:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            config, track = await self._load(interaction)
            dependents = dependents_of(config, self.track_key)
            if dependents:
                raise UserFeedbackError(
                    message_id='progression-error-delete-has-dependents',
                    names='\n'.join(f'- {dependent[ProgressionFields.NAME]}' for dependent in dependents)
                )
            await interaction.response.send_modal(common_modals.ConfirmModal(
                title=t(locale, 'progression-modal-title-delete'),
                prompt_label=t(locale, 'progression-modal-label-delete'),
                confirm_callback=self._do_delete,
                locale=locale,
                detail=t(locale, 'progression-prompt-delete', name=escape_markdown(track[ProgressionFields.NAME]))
            ))
        except Exception as e:
            await log_exception(e, interaction)

    async def _do_delete(self, interaction):
        try:
            await interaction.response.defer()
            config, _ = await self._load(interaction)
            dependents = dependents_of(config, self.track_key)
            if dependents:
                raise UserFeedbackError(
                    message_id='progression-error-delete-has-dependents',
                    names='\n'.join(f'- {track[ProgressionFields.NAME]}' for track in dependents)
                )
            await self._save(interaction, remove_track(config, self.track_key))
            view = ConfigProgressionView()
            await _refresh_progression_view(view, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm_clear(self, interaction):
        await self._confirm(interaction, 'progression-modal-title-clear', 'progression-modal-label-clear',
                            self._do_clear)

    async def _do_clear(self, interaction):
        try:
            await interaction.response.defer()
            await clear_track_values(interaction.client, interaction.guild_id, self.track_key)
            self.set_prompt(None)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm_seed(self, interaction):
        await self._confirm(interaction, 'progression-modal-title-seed', 'progression-modal-label-seed',
                            self._do_seed)

    async def _do_seed(self, interaction):
        try:
            await interaction.response.defer()
            config, track = await self._load(interaction)
            if is_derived(track):
                await seed_source_from_values(interaction.client, interaction.guild_id, config, self.track_key)
            self.set_prompt(None)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def ask_stop(self, interaction):
        try:
            await interaction.response.defer()
            self.set_prompt(self.PROMPT_STOP)
            await _refresh_progression_view(self, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm_stop_keep(self, interaction):
        await self._confirm(interaction, 'progression-modal-title-stop', 'progression-modal-label-stop-keep',
                            self._do_stop_keep)

    async def confirm_stop_reset(self, interaction):
        await self._confirm(interaction, 'progression-modal-title-stop', 'progression-modal-label-stop-reset',
                            self._do_stop_reset)

    async def _do_stop(self, interaction, keep_values: bool):
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        try:
            await interaction.response.defer()
            config, track = await self._load(interaction)
            if is_derived(track):
                updated = clear_derivation(config, self.track_key)
                require_valid_config(updated)
                if keep_values:
                    await snapshot_derived_values(interaction.client, interaction.guild_id, config,
                                                  self.track_key)
                else:
                    await clear_track_values(interaction.client, interaction.guild_id, self.track_key)
                await self._save(interaction, updated)
            self.set_prompt(None)
            await _refresh_progression_view(self, interaction)
        except RenderableInputError as error:
            await log_exception(UserFeedbackError(error.render(locale)), interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def _do_stop_keep(self, interaction):
        await self._do_stop(interaction, keep_values=True)

    async def _do_stop_reset(self, interaction):
        await self._do_stop(interaction, keep_values=False)


class ConfigProgressionPresetView(LocaleLayoutView):
    def __init__(self):
        super().__init__(timeout=None)
        self.preset_id = None
        self.preview_tracks = None

    async def setup(self, bot, guild):
        try:
            self.build_view()
        except Exception as e:
            await log_exception(e)

    def show_preview(self, preset_id, tracks):
        self.preset_id = preset_id
        self.preview_tracks = tracks
        self.build_view()

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigProgressionView, locale=locale))
        header_section.add_item(TextDisplay(t(locale, 'progression-title-presets')))
        container.add_item(header_section)
        container.add_item(Separator())

        if self.preview_tracks is None:
            container.add_item(TextDisplay(t(locale, 'progression-desc-presets')))
            container.add_item(ActionRow(selects.ProgressionPresetSelect(self)))
        else:
            preview_config = {ProgressionFields.TRACKS: self.preview_tracks}
            lines = [
                format_track_heading(locale, track, escape_markdown(track.get(ProgressionFields.NAME, '')))
                + '\n-# ' + escape_markdown(format_track_source_line(locale, preview_config, track))
                for track in self.preview_tracks
            ]
            container.add_item(TextDisplay(t(
                locale, 'progression-desc-preset-preview',
                preset=t(locale, f'progression-preset-name-{self.preset_id}')
            )))
            container.add_item(TextDisplay(truncate_text('\n'.join(lines), 3000)))
            container.add_item(ActionRow(
                _progression_button(locale, 'progression-btn-preset-confirm', ButtonStyle.success,
                                    'preset_confirm', self.confirm),
                _progression_button(locale, 'progression-btn-cancel', ButtonStyle.secondary,
                                    'preset_cancel', self.cancel)
            ))
        self.add_item(container)

    async def cancel(self, interaction):
        try:
            await interaction.response.defer()
            self.preset_id = None
            self.preview_tracks = None
            self.build_view()
            await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm(self, interaction):
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        try:
            await interaction.response.defer()
            config = await get_progression_config(interaction.client, interaction.guild_id)
            updated = add_tracks(config, self.preview_tracks)
            require_valid_config(updated)
            await save_progression_tracks(interaction.client, interaction.guild_id, get_tracks(updated))
            view = ConfigProgressionView()
            await _refresh_progression_view(view, interaction)
        except RenderableInputError as error:
            await log_exception(UserFeedbackError(error.render(locale)), interaction)
        except Exception as e:
            await log_exception(e, interaction)


class ConfigProgressionImportView(LocaleLayoutView):
    def __init__(self, new_config, diff):
        super().__init__(timeout=None)
        self.new_config = new_config
        self.diff = diff

    def build_view(self):
        self.clear_items()
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        container = Container()

        header_section = Section(accessory=BackButton(ConfigProgressionView, locale=locale))
        header_section.add_item(TextDisplay(t(locale, 'progression-title-import')))
        container.add_item(header_section)
        container.add_item(Separator())
        container.add_item(TextDisplay(t(locale, 'progression-desc-import-preview')))
        container.add_item(TextDisplay(truncate_text(escape_markdown(format_diff(locale, self.diff)), 3000)))
        container.add_item(ActionRow(
            _progression_button(locale, 'progression-btn-import-confirm', ButtonStyle.danger,
                                'import_confirm', self.confirm),
            _progression_button(locale, 'progression-btn-cancel', ButtonStyle.secondary,
                                'import_cancel', self.cancel)
        ))
        self.add_item(container)

    async def cancel(self, interaction):
        try:
            await interaction.response.defer()
            view = ConfigProgressionView()
            await _refresh_progression_view(view, interaction)
        except Exception as e:
            await log_exception(e, interaction)

    async def confirm(self, interaction):
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        try:
            await interaction.response.defer()
            require_valid_config(self.new_config)
            await save_progression_tracks(interaction.client, interaction.guild_id, get_tracks(self.new_config))
            view = ConfigProgressionView()
            await _refresh_progression_view(view, interaction)
        except RenderableInputError as error:
            await log_exception(UserFeedbackError(error.render(locale)), interaction)
        except Exception as e:
            await log_exception(e, interaction)
