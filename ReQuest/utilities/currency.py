import logging
import math
import re
import traceback
import unicodedata
from typing import Tuple

from titlecase import titlecase

from ReQuest.utilities.constants import CurrencyFields, CommonFields

logger = logging.getLogger(__name__)

__all__ = [
    'parse_decimal',
    'currency_key',
    'find_currency_or_denomination',
    'normalize_currency_keys',
    'format_currency_display',
    'get_denomination_map',
    'check_sufficient_funds',
    'get_base_currency_info',
    'make_change',
    'split_base_amount',
    'consolidate_currency_totals',
    'format_consolidated_totals',
    'format_currency_amount',
    'format_price_string',
    'format_complex_cost',
]

DECIMAL_PATTERN = re.compile(r'[+-]?(\d+([.,]\d*)?|[.,]\d+)(e[+-]?\d+)?', re.IGNORECASE)
THOUSANDS_PATTERN = re.compile(r'[+-]?0*[1-9]\d{0,2},\d{3}(e[+-]?\d+)?', re.IGNORECASE)
APOSTROPHES = str.maketrans(dict.fromkeys('\u2018\u2019\u201b\u2032\u02b9\u02bb\u02bc\u00b4`\uff07', "'"))


def parse_decimal(text: str) -> float:
    """
    Parses a number typed by a user, accepting either a dot or a comma as the decimal separator. A comma that could
    be a thousands separator, as in '1,000', is rejected because its meaning is unclear.

    :param text: The text to parse

    :return: The parsed number, which may be zero or negative

    :raises ValueError: If the text is not a finite number, or is ambiguous
    """
    text = text.strip()
    if not DECIMAL_PATTERN.fullmatch(text) or THOUSANDS_PATTERN.fullmatch(text):
        raise ValueError(f'Invalid number: {text}')
    number = float(text.replace(',', '.'))
    if not math.isfinite(number):
        raise ValueError(f'Invalid number: {text}')
    return number


def currency_key(name: str) -> str:
    """
    Builds the key used to compare currency and denomination names. Names that differ only by letter case, apostrophe
    style, or the way their accents are encoded share the same key. A missing accent still makes a different name.

    :param name: The name of the currency or denomination

    :return: The key for the name
    """
    return unicodedata.normalize('NFC', unicodedata.normalize('NFC', name).lower()).translate(APOSTROPHES)


def find_currency_or_denomination(currency_def_query, search_name) -> Tuple[str | None, str | None]:
    """
    Finds a currency or denomination by name in the currency definition.

    :param currency_def_query: The server's currency definition dict
    :param search_name: The name of the currency or denomination to search for

    :return: A tuple containing:
                - The found currency or denomination name, or None if not found
                - The parent currency name, or None if not found
    """
    if not currency_def_query:
        return None, None
    search_key = currency_key(search_name)
    for currency in currency_def_query[CurrencyFields.CURRENCIES]:
        if currency_key(currency[CommonFields.NAME]) == search_key:
            return currency[CommonFields.NAME], currency[CommonFields.NAME]
        if CurrencyFields.DENOMINATIONS in currency:
            for denomination in currency[CurrencyFields.DENOMINATIONS]:
                if currency_key(denomination[CommonFields.NAME]) == search_key:
                    return denomination[CommonFields.NAME], currency[CommonFields.NAME]
    return None, None


def normalize_currency_keys(currency_dict):
    """
    Re-keys a dict of currency amounts by ``currency_key``, adding together entries that share a key.
    """
    normalized = {}
    for name, amount in currency_dict.items():
        key = currency_key(name)
        normalized[key] = normalized.get(key, 0) + amount
    return normalized


def format_currency_display(player_currency: dict, currency_config: dict) -> list[str]:
    """
    Formats currency into a list of strings based on the server's currency configuration
    (double vs integer).

    :param player_currency: The player's currency dict
    :param currency_config: The server's currency config dict

    :return: A list of formatted currency strings
    """
    if not player_currency or not currency_config or CurrencyFields.CURRENCIES not in currency_config:
        return []

    output_lines = []
    norm_player_wallet = normalize_currency_keys(player_currency)

    for currency in currency_config[CurrencyFields.CURRENCIES]:
        base_name = currency[CommonFields.NAME]
        denomination_map, _ = get_denomination_map(currency_config, base_name)

        if not denomination_map:
            continue

        denominations_in_wallet = {k for k in norm_player_wallet if k in denomination_map}
        if not denominations_in_wallet:
            continue

        if currency.get(CurrencyFields.IS_DOUBLE, False):
            total_value = 0.0
            for denom_name_lower in denominations_in_wallet:
                quantity = norm_player_wallet.get(denom_name_lower, 0)
                denom_value_in_base = denomination_map[denom_name_lower]
                total_value += quantity * denom_value_in_base

            if total_value > 0:
                output_lines.append(f"{titlecase(base_name)}: **{total_value:.2f}**")

        else:
            sorted_denoms = sorted(denominations_in_wallet, key=lambda d: denomination_map[d], reverse=True)
            for denom_name_lower in sorted_denoms:
                quantity = norm_player_wallet.get(denom_name_lower, 0)
                if quantity > 0:
                    denom_display_name, _ = find_currency_or_denomination(currency_config, denom_name_lower)
                    if denom_display_name:
                        output_lines.append(f"{titlecase(denom_display_name)}: **{quantity}**")

    return output_lines


def get_denomination_map(currency_config: dict, currency_name: str) -> Tuple[dict | None, str | None]:
    """
    Retrieves a mapping of denomination names to their values for a given currency.

    :param currency_config: The server's currency config dict
    :param currency_name: The name of the currency or denomination to look up

    :return: A tuple containing:
             - A dict mapping denomination keys (see ``currency_key``) to their float values, or None if not found
             - The parent currency name, or None if not found
    """
    if not currency_config or CurrencyFields.CURRENCIES not in currency_config:
        return None, None

    _denom_name, parent_name = find_currency_or_denomination(currency_config, currency_name)

    if not parent_name:
        return None, None

    parent_currency_config = next(
        (currency for currency in currency_config[CurrencyFields.CURRENCIES]
         if currency[CommonFields.NAME] == parent_name),
        None
    )

    if not parent_currency_config:
        return None, None

    denomination_map = {currency_key(parent_name): 1.0}
    for denom in parent_currency_config.get(CurrencyFields.DENOMINATIONS, []):
        denomination_map[currency_key(denom[CommonFields.NAME])] = float(denom[CurrencyFields.VALUE])

    return denomination_map, parent_name


def check_sufficient_funds(player_currency: dict, currency_config: dict, cost_currency_name: str,
                           cost_amount: float, locale: str | None = None) -> Tuple[bool, str]:
    """
    Verifies that a player has funds to cover the attempted transaction.

    :param player_currency: The player's currency dict
    :param currency_config: The server's currency config dict
    :param cost_currency_name: The name of the currency or denomination that is being used
    :param cost_amount: The amount of the currency or denomination that is being used
    :param locale: Locale for user-facing messages

    :return: A tuple containing:
             - A boolean indicating if the player has sufficient funds
             - A message string indicating success or the reason for failure
    """
    from ReQuest.utilities.localizer import t, DEFAULT_LOCALE

    if locale is None:
        locale = DEFAULT_LOCALE

    try:
        if cost_amount <= 0:
            return True, "OK"

        denomination_map, _ = get_denomination_map(currency_config, cost_currency_name)

        if not denomination_map:
            return False, t(locale, 'error-currency-not-configured', currencyName=cost_currency_name)

        cost_key = currency_key(cost_currency_name)
        if cost_key not in denomination_map:
            return False, t(locale, 'error-cost-currency-system-mismatch', currencyName=cost_currency_name)

        min_value = min(denomination_map.values())
        if min_value <= 0:
            return False, t(locale, 'error-currency-config-error')

        norm_player_currency = normalize_currency_keys(player_currency)
        player_total_value = 0.0

        for denom_name_lower, denom_value in denomination_map.items():
            player_qty = norm_player_currency.get(denom_name_lower, 0)
            player_total_value += player_qty * (denom_value / min_value)

        cost_denom_value = denomination_map[cost_key]
        cost_total_value = cost_amount * (cost_denom_value / min_value)

        tolerance = 1e-9
        if player_total_value + tolerance < cost_total_value:
            return False, t(locale, 'error-insufficient-funds')

        return True, "OK"
    except Exception as e:
        logger.error(f"Error in check_sufficient_funds: {e}")
        logger.error(traceback.format_exc())
        return False, t(locale, 'error-currency-validation', error=str(e))


def get_base_currency_info(currency_config: dict, currency_name: str):
    """
    Returns base currency info for a given currency name.

    Parameters:
    - currency_config (dict): The currency configuration dictionary.
    - currency_name (str): The name of the currency.

    Returns:
    - Tuple[str | None, float, bool]: A tuple containing the base currency name (or None if not found),
      the multiplier to convert to base currency, and a boolean indicating if it's a double currency.
    """
    normalized_name = currency_key(currency_name)
    is_currency, parent_name = find_currency_or_denomination(currency_config, normalized_name)

    if not is_currency:
        return None, 0, False

    denomination_map, base_name = get_denomination_map(currency_config, normalized_name)
    multiplier = denomination_map.get(normalized_name, 0)

    is_double = False
    for currency in currency_config.get(CurrencyFields.CURRENCIES, []):
        if currency[CommonFields.NAME] == base_name:
            is_double = currency.get(CurrencyFields.IS_DOUBLE, False)
            break

    return base_name, multiplier, is_double


def make_change(total_in_lowest: float, denomination_map: dict, is_double: bool) -> dict:
    """
    Distributes a total across denominations, largest first. Any fraction of the smallest denomination is kept on that
    denomination for decimal currencies, and dropped for whole-number currencies.

    :param total_in_lowest: The total amount, measured in units of the smallest denomination
    :param denomination_map: A dict mapping denomination keys (see ``currency_key``) to their values
    :param is_double: Whether the currency is displayed as a decimal

    :return: A dict mapping denomination keys (see ``currency_key``) to their non-zero quantities
    """
    precision = 6
    tolerance = 1e-6
    min_value = min(denomination_map.values())
    sorted_denominations = sorted(denomination_map.items(), key=lambda x: -x[1])
    remaining = round(total_in_lowest, precision)

    change = {}
    for name, value in sorted_denominations:
        value_in_lowest = value / min_value
        quantity = int(remaining / value_in_lowest + tolerance)
        if quantity > 0:
            change[name] = quantity
            remaining = max(0.0, round(remaining - quantity * value_in_lowest, precision))

    if is_double and remaining > 0:
        smallest_name = sorted_denominations[-1][0]
        change[smallest_name] = round(change.get(smallest_name, 0) + remaining, precision)

    return change


def split_base_amount(amount: float, currency_name: str, currency_config: dict | None) -> dict:
    """
    Splits an amount of a base currency into the denominations it should be shown in. Decimal currencies and
    currencies missing from the config are returned as a single entry.

    :param amount: The amount, measured in the base currency
    :param currency_name: The name of the base currency
    :param currency_config: The server's currency config dict, or None if not configured

    :return: A dict mapping currency or denomination names, as configured, to their quantities
    """
    base_name, _, is_double = get_base_currency_info(currency_config, currency_name)
    if not base_name or is_double:
        return {currency_name: amount}

    denomination_map, _ = get_denomination_map(currency_config, base_name)
    change = make_change(amount / min(denomination_map.values()), denomination_map, is_double)
    if not change:
        return {base_name: 0}
    return {find_currency_or_denomination(currency_config, name)[0]: quantity for name, quantity in change.items()}


def consolidate_currency_totals(raw_totals: dict, currency_config: dict) -> dict:
    """
    Consolidates raw currency totals into base currencies, or in other words, makes change so that a given currency
    is represented by the fewest amount of coins/denominations. Totals of zero are left out.

    :param raw_totals: A dict mapping currency/denomination names to their total amounts
    :param currency_config: The server's currency config dict

    :return: A dict mapping base currency names to their consolidated total amounts
    """
    raw_totals = {name: amount for name, amount in raw_totals.items() if amount}
    if not currency_config:
        return raw_totals

    consolidated = {}

    for currency_name, amount in raw_totals.items():
        base_name, multiplier, _ = get_base_currency_info(currency_config, currency_name)

        if base_name:
            base_key = currency_key(base_name)
            total_value_in_base = amount * multiplier
            consolidated[base_key] = consolidated.get(base_key, 0.0) + total_value_in_base
        else:
            consolidated[currency_name] = consolidated.get(currency_name, 0.0) + amount

    return consolidated


def format_consolidated_totals(base_totals: dict, currency_config: dict) -> list[str]:
    """
    Formats consolidated currency totals into a list of strings for display.

    :param base_totals: A dict mapping base currency names to their total amounts
    :param currency_config: The server's currency config dict

    :return: A list of formatted currency total strings
    """
    output = []

    for base_name, total_value in base_totals.items():
        curr_conf = None
        if currency_config:
            for c in currency_config.get(CurrencyFields.CURRENCIES, []):
                if currency_key(c[CommonFields.NAME]) == currency_key(base_name):
                    curr_conf = c
                    break

        if not curr_conf:
            output.append(f"{titlecase(base_name)}: {total_value}")
            continue

        base_display_name = curr_conf[CommonFields.NAME]

        if curr_conf.get(CurrencyFields.IS_DOUBLE, False):
            output.append(f"{titlecase(base_display_name)}: {total_value:.2f}")
        else:
            denoms = curr_conf.get(CurrencyFields.DENOMINATIONS, [])
            all_denoms = [{CommonFields.NAME: curr_conf[CommonFields.NAME], CurrencyFields.VALUE: 1.0}] + denoms
            all_denoms.sort(key=lambda x: float(x[CurrencyFields.VALUE]), reverse=True)

            parts = []
            remaining_val = total_value

            tolerance = 1e-9

            for d in all_denoms:
                d_val = float(d[CurrencyFields.VALUE])
                if remaining_val + tolerance >= d_val:
                    count = int(remaining_val / d_val + tolerance)
                    if count > 0:
                        parts.append(f'{count} {titlecase(d[CommonFields.NAME])}')
                        remaining_val -= count * d_val

            if parts:
                output.append(', '.join(parts))
            elif total_value == 0:
                output.append(f'{titlecase(base_display_name)}: 0')
            elif total_value > 0:
                output.append(f'{titlecase(base_display_name)}: {total_value:.2f}')

    return output


def format_currency_amount(amount, currency_name, currency_config) -> str:
    """
    Formats a currency amount as a string, respecting the currency's display type (integer vs double).

    :param amount: The amount of currency
    :param currency_name: The name of the currency or denomination
    :param currency_config: The server's currency config dict

    :return: A formatted amount string (e.g. '50' for integer, '2.50' for double)
    """
    _, _, is_double = get_base_currency_info(currency_config, currency_name)
    amount = float(amount)

    if is_double:
        return f'{amount:.2f}'
    else:
        if amount % 1 == 0:
            return str(int(amount))
        else:
            return f'{amount:.2f}'


def format_price_string(amount, currency_name, currency_config) -> str:
    """
    Formats a single price/cost string.

    :param amount: The amount of currency
    :param currency_name: The name of the currency
    :param currency_config: The server's currency config dict

    :return: A formatted price string
    """
    display_name = titlecase(currency_name)
    formatted_amount = format_currency_amount(amount, currency_name, currency_config)
    return f'{formatted_amount} {display_name}'


def format_complex_cost(costs: list, currency_config: dict, locale: str | None = None) -> str:
    """
    Formats a list of complex costs into a readable string. Amounts of zero are left out, and an option with nothing
    left to pay is shown as free.

    :param costs: A list of cost dictionaries, e.g. [{'gold': 10}, {'reputation': 50}]
    :param currency_config: The server's currency config dict
    :param locale: Locale for user-facing labels

    :return: A formatted cost string
    """
    from ReQuest.utilities.localizer import t, DEFAULT_LOCALE

    if locale is None:
        locale = DEFAULT_LOCALE

    if not costs:
        return t(locale, 'common-label-free')

    option_strings = []
    for option in costs:
        component_strings = []
        for currency_name, amount in option.items():
            if amount:
                component_strings.append(format_price_string(amount, currency_name, currency_config))
        option_strings.append(' + '.join(component_strings) or t(locale, 'common-label-free'))

    return ' OR\n'.join(option_strings)
