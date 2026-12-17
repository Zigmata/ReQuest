from dataclasses import dataclass, field

from titlecase import titlecase

from ReQuest.utilities.constants import CommonFields, CurrencyFields, ProgressionFields, RewardFields
from ReQuest.utilities.currency import (
    consolidate_currency_totals, currency_key, find_currency_or_denomination, format_consolidated_totals,
    format_currency_amount, get_base_currency_info, get_denomination_map, parse_decimal
)
from ReQuest.utilities.localizer import t
from ReQuest.utilities.progression import (
    InputIssue, RenderableInputError, TrackChange, TrackInputError, build_name_lookup, build_track_template,
    find_track, format_award_lines, format_number, format_signed, get_tracks, is_awardable, is_derived, is_hidden,
    parse_track_input, split_amounts, track_example_lines
)

CLEAR_KEYWORD = 'none'
DECIMAL_SPLIT_PRECISION = 100


@dataclass(frozen=True)
class RewardIssue:
    code: str
    params: dict = field(default_factory=dict)

    def render(self, locale) -> str:
        return t(locale, f'progression-reward-error-{self.code}', **self.params)


class RewardInputError(RenderableInputError):
    """
    Raised when the text typed into a reward form cannot be used. Carries every problem from all three fields.
    """


@dataclass
class RewardPayload:
    """
    The parsed contents of a reward form, or the saved contents of a reward document. Tracks, currency and items are
    keyed by their configured names, with amounts as numbers. `moved` is the list of item lines that were moved to
    currency because their name is a configured currency.
    """
    tracks: dict = field(default_factory=dict)
    currency: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    moved: list = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.tracks or self.currency or self.items)

    def to_document(self) -> dict:
        return {
            RewardFields.TRACKS: {
                key: change.amount if isinstance(change, TrackChange) else change
                for key, change in self.tracks.items()
            },
            RewardFields.CURRENCY: dict(self.currency),
            RewardFields.ITEMS: dict(self.items)
        }


def payload_from_document(document) -> RewardPayload:
    document = document if isinstance(document, dict) else {}
    return RewardPayload(
        tracks=dict(document.get(RewardFields.TRACKS) or {}),
        currency=dict(document.get(RewardFields.CURRENCY) or {}),
        items=dict(document.get(RewardFields.ITEMS) or {})
    )


def _field_lines(text) -> list:
    text = (text or '').strip()
    if text.lower() == CLEAR_KEYWORD:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def _split_line(line):
    name, separator, amount_text = line.rpartition(':')
    name = name.strip()
    if not separator or not name:
        return None, None
    return name, amount_text.strip()


def _currency_names(currency_config) -> str:
    names = []
    for currency in (currency_config or {}).get(CurrencyFields.CURRENCIES, []):
        names.append(currency[CommonFields.NAME])
        names.extend(denomination[CommonFields.NAME] for denomination in currency.get(CurrencyFields.DENOMINATIONS, []))
    return ', '.join(titlecase(name) for name in names)


def _add_currency(currency: dict, name: str, amount: float):
    currency[name] = round(currency.get(name, 0) + amount, 6)
    if not currency[name]:
        del currency[name]


def parse_reward_input(progression_text, currency_text, items_text, config, currency_config, source,
                       allow_negative_tracks: bool = False, allow_set: bool = False, admin_bypass: bool = False,
                       signed: bool = False) -> RewardPayload:
    """
    Parse the three fields of a reward form: Progression, Currency and Items, each one 'Name: amount' per line.

    A currency name typed into Items is moved to currency. A progression track name typed into Currency or
    Items is rejected, as is an unknown name in Currency. With `signed`, currency and item amounts may be
    negative, for Modify Player. Every problem from all three fields is raised together.
    """
    issues = []
    payload = RewardPayload()
    track_names = build_name_lookup(get_tracks(config))

    try:
        payload.tracks = parse_track_input(
            progression_text, config, source, allow_negative=allow_negative_tracks, allow_set=allow_set,
            admin_bypass=admin_bypass
        )
    except TrackInputError as error:
        issues.extend(error.issues)

    def currency_amount(line, amount_text):
        try:
            amount = parse_decimal(amount_text)
        except ValueError:
            issues.append(RewardIssue('currency-amount', {'line': line}))
            return None
        if amount < 0 and not signed:
            issues.append(RewardIssue('currency-negative', {'line': line}))
            return None
        return amount

    for line in _field_lines(currency_text):
        name, amount_text = _split_line(line)
        if name is None:
            issues.append(RewardIssue('format', {'line': line}))
            continue
        found_name, _ = find_currency_or_denomination(currency_config, name)
        if not found_name:
            if currency_key(name) in track_names:
                issues.append(RewardIssue('track-in-wrong-field', {'name': name}))
                continue
            valid = _currency_names(currency_config)
            issues.append(RewardIssue('currency-unknown' if valid else 'currency-unknown-none',
                                      {'name': name, 'valid': valid}))
            continue
        amount = currency_amount(line, amount_text)
        if amount:
            _add_currency(payload.currency, found_name, amount)

    for line in _field_lines(items_text):
        name, amount_text = _split_line(line)
        if name is None:
            issues.append(RewardIssue('format', {'line': line}))
            continue
        found_name, _ = find_currency_or_denomination(currency_config, name)
        if found_name:
            amount = currency_amount(line, amount_text)
            if amount:
                _add_currency(payload.currency, found_name, amount)
                payload.moved.append(line)
            continue
        if currency_key(name) in track_names:
            issues.append(RewardIssue('track-in-wrong-field', {'name': name}))
            continue
        try:
            quantity = parse_decimal(amount_text)
            if not quantity.is_integer():
                raise ValueError
        except ValueError:
            issues.append(RewardIssue('item-quantity', {'line': line}))
            continue
        if quantity < 0 and not signed:
            issues.append(RewardIssue('item-negative', {'line': line}))
            continue
        item_name = titlecase(name)
        total = payload.items.get(item_name, 0) + int(quantity)
        if total:
            payload.items[item_name] = total
        else:
            payload.items.pop(item_name, None)

    if issues:
        raise RewardInputError(issues)
    return payload


def known_currency(currency, currency_config) -> dict:
    """
    The part of a saved currency reward the server still defines, keyed by the currency's current name. A
    currency that has since been deleted is left out.
    """
    known = {}
    for name, amount in (currency or {}).items():
        found_name, _ = find_currency_or_denomination(currency_config, name)
        if found_name:
            _add_currency(known, found_name, amount)
    return known


def format_currency_field(currency, currency_config) -> str:
    return '\n'.join(
        f'{titlecase(name)}: {format_currency_amount(amount, name, currency_config)}'
        for name, amount in known_currency(currency, currency_config).items()
    )


def format_items_field(items) -> str:
    return '\n'.join(f'{name}: {quantity}' for name, quantity in (items or {}).items())


def format_progression_field(config, source, tracks, admin_bypass: bool = False) -> str:
    return build_track_template(config, source, tracks, admin_bypass)


def resolve_payout(items, currency, currency_config) -> tuple:
    """
    Work out what a saved reward pays right now. Item lines whose name is a configured currency are paid as
    currency, and currency the server no longer defines is dropped.

    Returns the items to give, the currency to give, and the names of dropped currencies.
    """
    paid_items = {}
    paid_currency = {}
    dropped = []
    for name, amount in (currency or {}).items():
        found_name, _ = find_currency_or_denomination(currency_config, name)
        if found_name and amount:
            _add_currency(paid_currency, found_name, amount)
        elif amount:
            dropped.append(name)
    for name, quantity in (items or {}).items():
        found_name, _ = find_currency_or_denomination(currency_config, name)
        if found_name:
            _add_currency(paid_currency, found_name, quantity)
        elif quantity:
            paid_items[name] = quantity
    return paid_items, paid_currency, dropped


def split_currency(currency, currency_config, member_count: int) -> tuple:
    """
    Divide currency evenly among members, working in each currency's smallest denomination.

    Returns each member's share and the leftover, both as amounts of the base currency keyed by its name.
    """
    shares = {}
    leftovers = {}
    totals = consolidate_currency_totals(currency or {}, currency_config)
    for base_key, base_amount in totals.items():
        base_name, _, is_double = get_base_currency_info(currency_config, base_key)
        if not base_name:
            leftovers[base_key] = base_amount
            continue
        denomination_map, _ = get_denomination_map(currency_config, base_name)
        unit = min(denomination_map.values()) / (DECIMAL_SPLIT_PRECISION if is_double else 1)
        units = int(round(base_amount / unit))
        unit_shares, unit_leftovers = split_amounts({base_name: units}, member_count)
        if base_name in unit_shares:
            shares[base_name] = round(unit_shares[base_name] * unit, 6)
        if base_name in unit_leftovers:
            leftovers[base_name] = round(unit_leftovers[base_name] * unit, 6)
    return shares, leftovers


def split_reward(payload: RewardPayload, currency_config, member_count: int) -> tuple:
    """
    Divide a reward among party members. Returns the share each member receives and what is left over.
    """
    track_shares, track_leftovers = split_amounts(payload.tracks, member_count)
    item_shares, item_leftovers = split_amounts(payload.items, member_count)
    currency_shares, currency_leftovers = split_currency(payload.currency, currency_config, member_count)
    return (
        RewardPayload(tracks=track_shares, currency=currency_shares, items=item_shares),
        RewardPayload(tracks=track_leftovers, currency=currency_leftovers, items=item_leftovers)
    )


def merge_payloads(*payloads) -> RewardPayload:
    merged = RewardPayload()
    for payload in payloads:
        for key, amount in payload.tracks.items():
            merged.tracks[key] = merged.tracks.get(key, 0) + amount
        for name, amount in payload.currency.items():
            _add_currency(merged.currency, name, amount)
        for name, quantity in payload.items.items():
            merged.items[name] = merged.items.get(name, 0) + quantity
    merged.tracks = {key: amount for key, amount in merged.tracks.items() if amount}
    merged.items = {name: quantity for name, quantity in merged.items.items() if quantity}
    return merged


def format_currency_lines(currency, currency_config) -> list:
    totals = consolidate_currency_totals(known_currency(currency, currency_config), currency_config)
    return format_consolidated_totals(totals, currency_config)


def reward_placeholders(locale, config, currency_config, source, admin_bypass: bool = False,
                        limit: int = 100) -> dict:
    """
    Build the example text for each field of a reward form from the server's own track and currency names.
    """
    def example(name, amount):
        return t(locale, 'progression-reward-placeholder-line', name=name, amount=str(amount))

    track_lines = []
    for name, amount in track_example_lines(config, source, admin_bypass):
        line = example(name, amount)
        if track_lines and len('\n'.join([*track_lines, line])) > limit:
            break
        track_lines.append(line)
    currencies = (currency_config or {}).get(CurrencyFields.CURRENCIES) or []
    return {
        'progression': '\n'.join(track_lines),
        'currency': example(titlecase(currencies[0][CommonFields.NAME]), 50) if currencies else '',
        'items': t(locale, 'progression-reward-placeholder-items')
    }


def _with_share(locale, line: str, share_text) -> str:
    return t(locale, 'progression-rewards-each', line=line, share=share_text)


def _currency_lines_with_shares(locale, currency, shares, currency_config) -> list:
    share_totals = {
        currency_key(name): amount
        for name, amount in consolidate_currency_totals(shares or {}, currency_config).items()
    }
    lines = []
    totals = consolidate_currency_totals(known_currency(currency, currency_config), currency_config)
    for base_name, total in totals.items():
        line = format_consolidated_totals({base_name: total}, currency_config)[0]
        share = share_totals.get(currency_key(base_name), 0)
        share_text = format_consolidated_totals({base_name: share}, currency_config)[0].split(': ', 1)[-1]
        lines.append(_with_share(locale, line, share_text))
    return lines


def describe_reward(locale, payload: RewardPayload, config, currency_config, source=None,
                    include_hidden: bool = True, shares: RewardPayload = None) -> list:
    """
    Describe a saved reward as display lines: tracks in the server's order, then currency, then items.

    A track that would be skipped at payout is flagged when `source` is given: deleted, now calculated, or no
    longer awardable that way. Hidden tracks are marked, or left out when include_hidden is false. When
    `shares` is given, each line also says how much of it one party member receives.
    """
    lines = []
    remaining = dict(payload.tracks)
    for track in get_tracks(config):
        key = track.get(ProgressionFields.KEY)
        if key not in remaining:
            continue
        amount = remaining.pop(key)
        if not amount:
            continue
        if is_hidden(track) and not include_hidden:
            continue
        line = t(locale, 'progression-reward-line-track', name=track[ProgressionFields.NAME],
                 amount=format_signed(locale, amount))
        if shares is not None:
            line = _with_share(locale, line, format_signed(locale, shares.tracks.get(key, 0)))
        if is_derived(track):
            line = t(locale, 'progression-reward-flag-derived', line=line)
        elif source and not is_awardable(track, source):
            line = t(locale, 'progression-reward-flag-source', line=line, source=source)
        if is_hidden(track):
            line = t(locale, 'progression-line-hidden', line=line)
        lines.append(line)
    for key, amount in remaining.items():
        if amount and find_track(config, key) is None:
            lines.append(t(locale, 'progression-reward-flag-undefined',
                           line=t(locale, 'progression-reward-line-track', name=key,
                                  amount=format_signed(locale, amount))))
    if shares is None:
        lines.extend(format_currency_lines(payload.currency, currency_config))
    else:
        lines.extend(_currency_lines_with_shares(locale, payload.currency, shares.currency, currency_config))
    for name, quantity in payload.items.items():
        line = t(locale, 'progression-reward-line-item', name=name, quantity=format_number(locale, quantity))
        if shares is not None:
            line = _with_share(locale, line, format_number(locale, shares.items.get(name, 0)))
        lines.append(line)
    return lines


def describe_leftover(locale, leftover: RewardPayload, config, currency_config) -> list:
    """
    Describe what an uneven split left over, every line in the same `name: amount` form: tracks in the
    server's order, then each currency denomination, then items.
    """
    def line(name, amount):
        return t(locale, 'progression-reward-line-item', name=name, quantity=amount)

    lines = [
        line(track[ProgressionFields.NAME], format_number(locale, leftover.tracks[track[ProgressionFields.KEY]]))
        for track in get_tracks(config) if leftover.tracks.get(track.get(ProgressionFields.KEY))
    ]
    for text in format_currency_lines(leftover.currency, currency_config):
        if ': ' in text:
            lines.append(text)
            continue
        for part in text.split(', '):
            count, _, name = part.partition(' ')
            lines.append(line(name, count))
    lines.extend(line(name, format_number(locale, quantity)) for name, quantity in leftover.items.items() if quantity)
    return lines


@dataclass
class QuestRewardPlan:
    """
    What a quest pays out: the combined reward for each paid character, and what could not be divided evenly.
    """
    member_payloads: dict = field(default_factory=dict)
    leftover: RewardPayload = field(default_factory=RewardPayload)


def _resolved_bucket(document, currency_config) -> RewardPayload:
    payload = payload_from_document(document)
    items, currency, _ = resolve_payout(payload.items, payload.currency, currency_config)
    return RewardPayload(tracks=payload.tracks, currency=currency, items=items)


def plan_quest_rewards(rewards, character_ids, currency_config) -> QuestRewardPlan:
    """
    Work out each paid character's reward from a quest's three buckets: the amount every member receives, the
    amount split among the members who are paid, and each character's own bonus.
    """
    rewards = rewards if isinstance(rewards, dict) else {}
    plan = QuestRewardPlan()
    each = _resolved_bucket(rewards.get(RewardFields.PARTY), currency_config)
    split = _resolved_bucket(rewards.get(RewardFields.PARTY_SPLIT), currency_config)
    share, plan.leftover = split_reward(split, currency_config, len(character_ids))
    for character_id in character_ids:
        bonus = _resolved_bucket(rewards.get(character_id), currency_config)
        plan.member_payloads[character_id] = merge_payloads(each, share, bonus)
    return plan


def format_payout_lines(locale, payload: RewardPayload, award_result, config, currency_config,
                        include_hidden: bool = False, include_skipped: bool = False) -> list:
    """
    Describe what one character was actually given: progression changes with their new totals, then currency,
    then items.
    """
    lines = []
    if award_result is not None:
        lines.extend(format_award_lines(locale, config, award_result, include_hidden=include_hidden,
                                        include_skipped=include_skipped))
    lines.extend(format_currency_lines(payload.currency, currency_config))
    lines.extend(
        t(locale, 'progression-reward-line-item', name=name, quantity=format_number(locale, quantity))
        for name, quantity in payload.items.items()
    )
    return lines


def _signed_amount(locale, amount) -> str:
    if float(amount).is_integer():
        return format_signed(locale, int(amount))
    return f'{amount:+.2f}'


def format_change_lines(locale, payload: RewardPayload, award_result, config, include_hidden: bool = False,
                        include_skipped: bool = False) -> list:
    """
    Describe a manual adjustment to one character: progression changes, then each currency and item amount
    with its sign.
    """
    lines = []
    if award_result is not None:
        lines.extend(format_award_lines(locale, config, award_result, include_hidden=include_hidden,
                                        include_skipped=include_skipped))
    for amounts in (payload.currency, payload.items):
        lines.extend(
            t(locale, 'progression-reward-line-track', name=name, amount=_signed_amount(locale, amount))
            for name, amount in amounts.items()
        )
    return lines


__all__ = [
    'InputIssue', 'QuestRewardPlan', 'RewardIssue', 'RewardInputError', 'RewardPayload', 'describe_leftover',
    'describe_reward', 'known_currency',
    'format_change_lines', 'format_currency_field', 'format_payout_lines',
    'format_currency_lines', 'format_items_field', 'format_progression_field', 'merge_payloads',
    'parse_reward_input', 'payload_from_document', 'plan_quest_rewards', 'resolve_payout', 'reward_placeholders',
    'split_currency',
    'split_reward'
]
