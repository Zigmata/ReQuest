import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Cog

from ReQuest.ui.player import modals, views
from ReQuest.utilities.checks import has_active_character
from ReQuest.utilities.localizer import resolve_locale
from ReQuest.utilities.exceptions import UserFeedbackError, log_exception
from ReQuest.utilities.discord_utils import setup_view


class Player(Cog):
    def __init__(self, bot: commands.Bot):
        super().__init__()
        self.trade_menu = app_commands.ContextMenu(
            name=app_commands.locale_str('Trade'),
            callback=self.trade_menu
        )
        self.bot = bot
        self.bot.tree.add_command(self.trade_menu)

    async def cog_unload(self) -> None:
        self.bot.tree.remove_command(self.trade_menu.name, type=self.trade_menu.type)

    @app_commands.command(
        name='player',
        description=app_commands.locale_str('Player Menus')
    )
    @app_commands.guild_only()
    async def player(self, interaction):
        try:
            await interaction.response.defer(ephemeral=True)
            locale = await resolve_locale(interaction)

            new_view = views.PlayerBaseView()
            new_view.locale = locale
            await setup_view(new_view, interaction)
            await interaction.edit_original_response(view=new_view)
        except Exception as e:
            await log_exception(e, interaction)

    @has_active_character()
    @app_commands.guild_only()
    async def trade_menu(self, interaction: discord.Interaction, target: discord.Member):
        try:
            if target.id == interaction.user.id:
                raise UserFeedbackError(message_id='player-error-trade-self')

            locale = await resolve_locale(interaction)

            modal = modals.TradeModal(target=target, locale=locale)
            await interaction.response.send_modal(modal)
        except Exception as e:
            await log_exception(e, interaction)


async def setup(bot):
    await bot.add_cog(Player(bot))
