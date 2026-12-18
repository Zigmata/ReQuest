import logging
import math

import discord
import shortuuid
from discord.ui import (
    ActionRow,
    Container,
    TextDisplay,
    Section,
    Separator,
    Thumbnail,
    Button
)

from ReQuest.ui.common.views import LocaleLayoutView
from titlecase import titlecase

from ReQuest.ui.common import modals as common_modals
from ReQuest.ui.shop import buttons
from ReQuest.utilities.constants import (
    CharacterFields, ConfigFields, ShopFields, CommonFields, CartFields, DatabaseCollections, DisplayLimits,
    DiscordLimits
)
from ReQuest.utilities.localizer import t, DEFAULT_LOCALE, resolve_locale
from ReQuest.utilities.character import apply_currency_change_local, apply_item_change_local
from ReQuest.utilities.currency import (
    check_sufficient_funds, find_currency_or_denomination, format_consolidated_totals, consolidate_currency_totals,
    format_complex_cost
)
from ReQuest.utilities.db_cache import get_cached_data, update_cached_data, encode_mongo_key, run_in_transaction
from ReQuest.utilities.discord_utils import add_list_fields, strip_id, escape_markdown, truncate_text
from ReQuest.utilities.exceptions import UserFeedbackError, log_exception
from ReQuest.utilities.progression_config import get_progression_config
from ReQuest.utilities.requirements import requirement_lines
from ReQuest.utilities.shop import (
    get_shop_stock, get_cart, add_item_to_cart, clear_cart_and_release_stock, finalize_cart_purchase
)
from ReQuest.utilities.shop_gates import (
    check_cart_access, check_item_access, check_shop_access, get_active_character, item_is_locked,
    shop_has_requirements
)

logger = logging.getLogger(__name__)


class ShopBaseView(LocaleLayoutView):
    def __init__(self, shop_data, channel_id: str = None):
        super().__init__(timeout=600)
        self.shop_data = shop_data
        self.channel_id = channel_id
        self.all_stock = self.shop_data.get(ShopFields.SHOP_STOCK, [])
        self.items_per_page = 9
        self.current_page = 0
        self.total_pages = math.ceil(len(self.all_stock) / self.items_per_page) if self.all_stock else 1
        self.currency_config = {}
        self.cart = {}
        self.stock_info = {}
        self.guild_id = None
        self.user_id = None
        self.bot = None
        self.progression_config = {}
        self.character = None

    async def load_gates(self):
        """
        Loads progression gates for shops and items, if present.
        """
        if not (self.bot and self.guild_id and self.user_id) or not shop_has_requirements(self.shop_data):
            return
        self.progression_config = await get_progression_config(self.bot, self.guild_id)
        self.character = await get_active_character(self.bot, self.guild_id, self.user_id)

    async def setup(self, bot, guild, user):
        self.bot = bot
        self.guild_id = guild.id
        self.user_id = user.id
        await self.load_gates()

        self.currency_config = await get_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.CURRENCY,
            query={'_id': guild.id}
        )

        if self.user_id and self.channel_id:
            db_cart = await get_cart(self.bot, self.guild_id, self.user_id, self.channel_id)
            if db_cart:
                self.cart = db_cart.get(CartFields.ITEMS, {})

        if self.channel_id:
            self.stock_info = await get_shop_stock(bot, guild.id, self.channel_id)

        self.build_view()

    async def setup_for_user(self, interaction: discord.Interaction):
        self.user_id = interaction.user.id
        self.bot = interaction.client

        if not self.channel_id:
            self.channel_id = str(interaction.channel.id)

        if self.user_id and self.channel_id:
            db_cart = await get_cart(self.bot, self.guild_id, self.user_id, self.channel_id)
            if db_cart:
                self.cart = db_cart.get(CartFields.ITEMS, {})

        self.stock_info = await get_shop_stock(self.bot, self.guild_id, self.channel_id)
        await self.load_gates()

    def build_view(self):
        try:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            self.clear_items()
            container = Container()
            header_items = []

            if shop_name := self.shop_data.get(ShopFields.SHOP_NAME):
                header_items.append(TextDisplay(f'**{truncate_text(shop_name, DisplayLimits.SHOP_NAME)}**'))
            if shop_keeper := self.shop_data.get(ShopFields.SHOP_KEEPER):
                keeper = truncate_text(shop_keeper, DisplayLimits.SHOPKEEPER_NAME)
                header_items.append(TextDisplay(t(locale, 'shop-label-shopkeeper', name=keeper)))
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

            container.add_item(Separator())

            start_index = self.current_page * self.items_per_page
            end_index = start_index + self.items_per_page
            current_stock = self.all_stock[start_index:end_index]

            for item in current_stock:
                costs = item.get(ShopFields.COSTS, [])
                cost_string = format_complex_cost(costs, getattr(self, 'currency_config', {}), locale=locale)

                item_name = item.get(CommonFields.NAME, t(locale, 'shop-label-unknown-item'))
                item_name_display = escape_markdown(item_name)

                item_stock_info = self.stock_info.get(encode_mongo_key(item_name)) if self.stock_info else None

                locked = item_is_locked(self.progression_config, item, self.character, self.guild_id)
                buy_button = buttons.ShopItemButton(item, cost_string, item_stock_info, locale=locale,
                                                    locked=locked)
                section = Section(accessory=buy_button)

                item_description = item.get('description', None)
                item_quantity = item.get(CommonFields.QUANTITY, 1)
                item_display_name = f'{item_name_display} x{item_quantity}' if item_quantity > 1 else item_name_display

                cart_quantity = 0
                for value in self.cart.values():
                    cart_item = value.get(CartFields.ITEM, value)
                    if cart_item.get(CommonFields.NAME) == item_name:
                        cart_quantity += value.get(CartFields.QUANTITY, 0)

                content = item_display_name
                if cart_quantity > 0:
                    content += f' {t(locale, "shop-label-in-cart", quantity=cart_quantity)}'

                if item_stock_info is not None and ShopFields.AVAILABLE in item_stock_info:
                    available = item_stock_info.get(ShopFields.AVAILABLE, 0)
                    if available == 0:
                        content += f'\n**{t(locale, "shop-label-out-of-stock")}**'
                    else:
                        content += f'\n*{t(locale, "shop-label-stock-available", available=available)}*'

                if item_description:
                    content += f'\n*{escape_markdown(truncate_text(item_description, DisplayLimits.ITEM_DESCRIPTION))}*'

                requirement_text = '; '.join(requirement_lines(
                    locale, self.progression_config, item.get(ShopFields.REQUIREMENTS)
                ))
                if requirement_text:
                    content += '\n-# ' + escape_markdown(truncate_text(
                        t(locale, 'progression-requirements-item-label', requirements=requirement_text), 300
                    ))

                section.add_item(TextDisplay(content))
                container.add_item(section)

            self.add_item(container)

            nav_row = ActionRow()
            if self.total_pages > 1:
                prev_button = Button(
                    label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.secondary,
                    custom_id='shop_prev_page',
                    disabled=(self.current_page == 0)
                )
                prev_button.callback = self.prev_page

                page_display = Button(
                    label=t(
                        locale, 'common-page-display',
                        current=self.current_page + 1, total=self.total_pages
                    )[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.secondary,
                    custom_id='shop_page_display'
                )
                page_display.callback = self.show_page_jump_modal

                next_button = Button(
                    label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.primary,
                    custom_id='shop_next_page',
                    disabled=(self.current_page >= self.total_pages - 1)
                )
                next_button.callback = self.next_page

                nav_row.add_item(prev_button)
                nav_row.add_item(page_display)
                nav_row.add_item(next_button)

            cart_item_count = sum(
                item.get(CartFields.QUANTITY, 0) for item in self.cart.values()
            )
            view_cart_button = buttons.ViewCartButton(self)
            view_cart_button.label = (
                t(locale, 'shop-btn-view-cart-count', count=cart_item_count)[:DiscordLimits.BUTTON_LABEL]
                if cart_item_count > 0
                else t(locale, 'shop-btn-view-cart')[:DiscordLimits.BUTTON_LABEL]
            )

            nav_row.add_item(view_cart_button)
            self.add_item(nav_row)

        except Exception as e:
            logging.error(f'Error building shop view: {e}')

    async def add_to_cart_with_option(self, interaction: discord.Interaction, item, option_index=0):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            if not self.user_id:
                await self.setup_for_user(interaction)

            item_name = item.get(CommonFields.NAME)

            if item.get(ShopFields.REQUIREMENTS) or self.shop_data.get(ShopFields.REQUIREMENTS):
                locale = getattr(self, 'locale', DEFAULT_LOCALE)
                config = await get_progression_config(self.bot, self.guild_id)
                character = await get_active_character(self.bot, self.guild_id, self.user_id)
                check_shop_access(locale, config, self.shop_data, character, self.guild_id)
                check_item_access(locale, config, item, character, self.guild_id)

            success = await run_in_transaction(
                self.bot, lambda s: add_item_to_cart(
                    self.bot, self.guild_id, self.user_id, self.channel_id, item, option_index, session=s
                )
            )

            if not success:
                raise UserFeedbackError(
                    message_id='shop-error-item-out-of-stock',
                    itemName=item_name
                )

            db_cart = await get_cart(self.bot, self.guild_id, self.user_id, self.channel_id)
            if db_cart:
                self.cart = db_cart.get(CartFields.ITEMS, {})

            self.stock_info = await get_shop_stock(self.bot, self.guild_id, self.channel_id)

            self.build_view()
            await interaction.edit_original_response(view=self)
        except Exception as e:
            await log_exception(e, interaction)

    async def on_timeout(self):
        try:
            if self.user_id and self.channel_id and self.bot:
                await clear_cart_and_release_stock(self.bot, self.guild_id, self.user_id, self.channel_id)
        except Exception as e:
            logging.error(f'Error releasing stock on timeout: {e}')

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
            await interaction.response.send_message(
                t(locale, 'common-error-page-selector'), ephemeral=True
            )


class ShopCartView(LocaleLayoutView):
    def __init__(self, prev_view: ShopBaseView, currency_config: dict, character_data: dict):
        super().__init__(timeout=None)
        self.locale = getattr(prev_view, 'locale', DEFAULT_LOCALE)
        self.prev_view = prev_view
        self.currency_config = currency_config
        self.character_data = character_data
        self.base_totals = {}

        self.items_per_page = 9
        self.current_page = 0
        self.total_pages = math.ceil(len(self.prev_view.cart) / self.items_per_page)

        self.build_view()

    def build_view(self):
        try:
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            self.clear_items()
            container = Container()

            header_section = Section(accessory=buttons.CartBackButton(self.prev_view))
            header_section.add_item(TextDisplay(t(locale, 'shop-title-cart')))
            container.add_item(header_section)
            container.add_item(Separator())

            raw_totals = {}
            warnings = []
            can_afford_all = True

            cart_length = len(self.prev_view.cart)
            self.total_pages = math.ceil(cart_length / self.items_per_page)
            if self.current_page >= self.total_pages > 0:
                self.current_page = max(0, self.total_pages - 1)

            if not self.prev_view.cart:
                container.add_item(TextDisplay(t(locale, 'shop-msg-cart-empty')))
            else:
                for item_key, data in self.prev_view.cart.items():
                    item = data[CartFields.ITEM]
                    quantity = data[CartFields.QUANTITY]
                    option_index = data.get(CartFields.OPTION_INDEX, 0)

                    costs = item.get(ShopFields.COSTS, [])
                    if 0 <= option_index < len(costs):
                        selected_cost = costs[option_index]
                        for currency_name, amount in selected_cost.items():
                            raw_totals[currency_name] = raw_totals.get(currency_name, 0.0) + (amount * quantity)

                self.base_totals = consolidate_currency_totals(raw_totals, self.currency_config)

                if not self.character_data:
                    warnings.append(t(locale, 'shop-warning-no-active-character'))
                    can_afford_all = False
                else:
                    player_wallet = self.character_data[CharacterFields.ATTRIBUTES].get(CharacterFields.CURRENCY, {})
                    for base_currency, amount in self.base_totals.items():
                        if not find_currency_or_denomination(self.currency_config, base_currency)[0]:
                            can_afford_all = False
                            warnings.append(t(
                                locale, 'error-currency-not-configured',
                                currencyName=titlecase(base_currency)
                            ))
                            continue
                        is_ok, _ = check_sufficient_funds(
                            player_wallet, self.currency_config, base_currency, amount, locale=locale
                        )
                        if not is_ok:
                            can_afford_all = False
                            warnings.append(t(
                                locale, 'shop-warning-insufficient-funds',
                                currency=titlecase(base_currency)
                            ))

                start_index = self.current_page * self.items_per_page
                end_index = start_index + self.items_per_page

                all_cart_items = list(self.prev_view.cart.items())
                current_cart = all_cart_items[start_index:end_index]

                for item_key, data in current_cart:
                    item = data[CartFields.ITEM]
                    quantity = data[CartFields.QUANTITY]
                    quantity_per_item = item.get(CommonFields.QUANTITY, 1)
                    option_index = data.get(CartFields.OPTION_INDEX, 0)
                    total_item_quantity = quantity * quantity_per_item

                    costs = item.get(ShopFields.COSTS, [])
                    price_string = t(locale, 'shop-label-invalid-cost')
                    if not costs:
                        price_string = t(locale, 'common-label-free')
                    elif 0 <= option_index < len(costs):
                        selected_cost = costs[option_index]
                        if not selected_cost:
                            price_string = t(locale, 'common-label-free')
                        else:
                            total_cost = {k: v * quantity for k, v in selected_cost.items()}
                            price_string = format_complex_cost([total_cost], self.currency_config, locale=locale)

                    edit_button = buttons.EditCartItemButton(item_key, quantity, locale=locale)
                    section = Section(accessory=edit_button)

                    item_name = escape_markdown(truncate_text(item[CommonFields.NAME], DisplayLimits.ITEM_NAME))
                    item_line = (f'**{item_name}** x{quantity} '
                                 f'(Total: {total_item_quantity}) - {price_string}')
                    section.add_item(TextDisplay(item_line))
                    container.add_item(section)

                container.add_item(Separator())

                total_strings = format_consolidated_totals(self.base_totals, self.currency_config)
                cost_string = t(locale, 'shop-label-total-cost')
                if total_strings:
                    cost_string += f'\n{", ".join(total_strings)}'
                else:
                    cost_string += f'\n{t(locale, "common-label-free")}'
                if warnings:
                    cost_string += f'\n{t(locale, "shop-label-warning")}\n- ' + '\n- '.join(warnings)

                container.add_item(TextDisplay(cost_string))

            self.add_item(container)

            nav_row = ActionRow()
            if self.total_pages > 1:

                prev_button = Button(
                    label=t(locale, 'common-btn-previous')[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.secondary,
                    custom_id='shop_prev_page',
                    disabled=(self.current_page == 0)
                )
                prev_button.callback = self.prev_page

                page_display = Button(
                    label=t(
                        locale, 'common-page-display',
                        current=self.current_page + 1, total=self.total_pages
                    )[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.secondary,
                    custom_id='shop_page_display'
                )
                page_display.callback = self.show_page_jump_modal

                next_button = Button(
                    label=t(locale, 'common-btn-next')[:DiscordLimits.BUTTON_LABEL],
                    style=discord.ButtonStyle.primary,
                    custom_id='shop_next_page',
                    disabled=(self.current_page >= self.total_pages - 1)
                )
                next_button.callback = self.next_page

                nav_row.add_item(prev_button)
                nav_row.add_item(page_display)
                nav_row.add_item(next_button)

            checkout_button = buttons.CartCheckoutButton(self)
            checkout_button.disabled = not (can_afford_all and self.prev_view.cart)
            cart_clear_button = buttons.CartClearButton(self)
            cart_clear_button.disabled = not self.prev_view.cart
            nav_row.add_item(checkout_button)
            nav_row.add_item(cart_clear_button)

            self.add_item(nav_row)
        except Exception as e:
            logging.error(f'Error building cart view: {e}')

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
            await interaction.response.send_message(
                t(locale, 'common-error-page-selector'), ephemeral=True
            )

    async def checkout(self, interaction: discord.Interaction):
        try:
            if not interaction.response.is_done():
                await interaction.response.defer()
            locale = getattr(self, 'locale', DEFAULT_LOCALE)
            bot = interaction.client
            guild_id = interaction.guild_id
            user_id = interaction.user.id

            channel_id = self.prev_view.channel_id

            async def _do_checkout(session):
                db_cart = await get_cart(bot, guild_id, user_id, channel_id, session=session)
                if not db_cart or not db_cart.get(CartFields.ITEMS):
                    raise UserFeedbackError(
                        t(locale, 'shop-msg-cart-empty'),
                        message_id='shop-msg-cart-empty'
                    )

                tx_currency_config = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.CURRENCY,
                    query={'_id': guild_id},
                    session=session
                )
                if not tx_currency_config:
                    raise UserFeedbackError(
                        t(locale, 'player-error-no-currency-config'),
                        message_id='player-error-no-currency-config'
                    )

                character_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.mdb,
                    collection_name=DatabaseCollections.CHARACTERS,
                    query={'_id': user_id},
                    session=session
                )

                if not character_query or str(guild_id) not in character_query[CharacterFields.ACTIVE_CHARACTERS]:
                    raise UserFeedbackError(
                        t(locale, 'shop-error-no-active-character'),
                        message_id='shop-error-no-active-character'
                    )

                active_char_id = character_query[CharacterFields.ACTIVE_CHARACTERS][str(guild_id)]
                character_data = character_query[CharacterFields.CHARACTERS][active_char_id]

                shop_query = await get_cached_data(
                    bot=bot,
                    mongo_database=bot.gdb,
                    collection_name=DatabaseCollections.SHOPS,
                    query={CommonFields.ID: guild_id},
                    session=session
                )
                current_shop = ((shop_query or {}).get(ShopFields.SHOP_CHANNELS) or {}).get(channel_id) or {}
                if shop_has_requirements(current_shop):
                    check_cart_access(
                        locale, await get_progression_config(bot, guild_id, session=session), current_shop,
                        db_cart[CartFields.ITEMS], character_data, guild_id
                    )

                raw_totals = {}
                for item_key, data in db_cart[CartFields.ITEMS].items():
                    item = data[CartFields.ITEM]
                    quantity = data[CartFields.QUANTITY]
                    option_index = data.get(CartFields.OPTION_INDEX, 0)
                    costs = item.get(ShopFields.COSTS, [])
                    if 0 <= option_index < len(costs):
                        selected_cost = costs[option_index]
                        for currency_name, amount in selected_cost.items():
                            raw_totals[currency_name] = raw_totals.get(currency_name, 0.0) + (amount * quantity)
                base_totals = consolidate_currency_totals(raw_totals, tx_currency_config)

                for base_currency, amount in base_totals.items():
                    if not find_currency_or_denomination(tx_currency_config, base_currency)[0]:
                        raise UserFeedbackError(
                            message_id='error-currency-not-configured',
                            currencyName=titlecase(base_currency)
                        )
                    wallet = character_data[CharacterFields.ATTRIBUTES].get(
                        CharacterFields.CURRENCY, {}
                    )
                    is_ok, msg = check_sufficient_funds(
                        wallet, tx_currency_config, base_currency, amount, locale=locale
                    )
                    if not is_ok:
                        raise UserFeedbackError(
                            message_id='shop-error-checkout-insufficient',
                            currency=titlecase(base_currency)
                        )

                for base_currency, amount in base_totals.items():
                    character_data = apply_currency_change_local(
                        character_data, tx_currency_config, base_currency, -amount
                    )

                items_summary = []
                for item_key, data in db_cart[CartFields.ITEMS].items():
                    item = data[CartFields.ITEM]
                    quantity = data[CartFields.QUANTITY]
                    qty_per_item = item.get(CommonFields.QUANTITY, 1)
                    total_qty = quantity * qty_per_item

                    character_data = apply_item_change_local(character_data, item[CommonFields.NAME], total_qty)
                    summary_string = (
                        (f'{total_qty}x ' if total_qty > 1 else '')
                        + escape_markdown(titlecase(item[CommonFields.NAME]))
                    )
                    items_summary.append(summary_string)

                await update_cached_data(
                    bot=bot,
                    mongo_database=bot.mdb,
                    collection_name=DatabaseCollections.CHARACTERS,
                    query={'_id': user_id},
                    update_data={'$set': {f'characters.{active_char_id}': character_data}},
                    session=session
                )
                await finalize_cart_purchase(
                    bot, guild_id, user_id, channel_id, session=session, cart=db_cart
                )
                return items_summary, character_data[CharacterFields.NAME], base_totals, tx_currency_config

            (added_items_summary, character_name, committed_totals,
             committed_currency_config) = await run_in_transaction(bot, _do_checkout)

            log_channel = None
            log_channel_query = await get_cached_data(
                bot=bot,
                mongo_database=bot.gdb,
                collection_name=DatabaseCollections.SHOP_LOG_CHANNEL,
                query={'_id': guild_id}
            )
            if log_channel_query:
                log_channel_id = strip_id(log_channel_query[ConfigFields.SHOP_LOG_CHANNEL])
                log_channel = interaction.guild.get_channel(log_channel_id)

            total_strs = format_consolidated_totals(committed_totals, committed_currency_config)
            shop_transaction_id = shortuuid.uuid()[:12]

            def build_receipt_embed(loc):
                shop_name = self.prev_view.shop_data.get(ShopFields.SHOP_NAME, t(loc, 'common-label-unknown'))
                embed = discord.Embed(
                    title=t(loc, 'shop-embed-title-report'),
                    description=(
                        f'Player: {interaction.user.mention} as `{character_name}`\n'
                        f'Shop: {shop_name}'
                    ),
                    color=discord.Color.gold()
                )
                add_list_fields(
                    embed, t(loc, 'shop-embed-field-purchased'), added_items_summary,
                    empty_text=t(loc, 'shop-label-no-items')
                )
                add_list_fields(
                    embed, t(loc, 'shop-embed-field-total-paid'), total_strs, empty_text='0', max_fields=1
                )
                embed.set_footer(text=t(
                    loc, 'common-embed-footer-transaction-id',
                    transactionId=shop_transaction_id
                ))
                return embed

            if log_channel:
                guild_locale = await resolve_locale(bot=bot, guild_id=guild_id)
                await log_channel.send(embed=build_receipt_embed(guild_locale))

            self.prev_view.cart.clear()
            self.prev_view.stock_info = await get_shop_stock(bot, guild_id, channel_id)
            self.prev_view.build_view()

            await interaction.edit_original_response(view=self.prev_view)
            await interaction.followup.send(embed=build_receipt_embed(locale), ephemeral=True)
        except Exception as e:
            await log_exception(e, interaction)


class ComplexItemPurchaseView(LocaleLayoutView):
    def __init__(self, parent_view, item):
        super().__init__(timeout=None)
        self.locale = getattr(parent_view, 'locale', DEFAULT_LOCALE)
        self.parent_view = parent_view
        self.item = item
        self.build_view()

    def build_view(self):
        locale = getattr(self, 'locale', DEFAULT_LOCALE)
        self.clear_items()
        container = Container()

        header = Section(accessory=buttons.CartBackButton(self.parent_view))
        title_text = t(
            locale, 'shop-title-purchase-options',
            itemName=escape_markdown(self.item[CommonFields.NAME])
        )
        header.add_item(TextDisplay(f"**{title_text}**"))
        container.add_item(header)
        container.add_item(Separator())

        costs = self.item.get(ShopFields.COSTS, [])
        currency_config = getattr(self.parent_view, 'currency_config', {})

        if not costs:
            container.add_item(TextDisplay(t(locale, 'shop-msg-no-options')))
        else:
            for index, cost_option in enumerate(costs):
                cost_str = format_complex_cost([cost_option], currency_config, locale=locale)

                select_button = buttons.SelectCostOptionButton(self.parent_view, self.item, index)
                section = Section(accessory=select_button)
                section.add_item(TextDisplay(cost_str))
                container.add_item(section)

        self.add_item(container)
