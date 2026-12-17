import re
import secrets
from bisect import bisect_right
from dataclasses import dataclass, field

from ReQuest.utilities.constants import (
    AwardSource, CharacterFields, ProgressDisplay, ProgressionFields, ProgressionLimits
)
from ReQuest.utilities.currency import currency_key
from ReQuest.utilities.localizer import t

KEY_PATTERN = re.compile(r'[a-z0-9_]{1,%d}' % ProgressionLimits.KEY_LENGTH)
AMOUNT_PATTERN = re.compile(r'([+\-=]?)\s*(\d+)')

SKIP_UNDEFINED = 'undefined'
SKIP_DERIVED = 'derived'
SKIP_SOURCE = 'source'

TRACK_FIELDS = {
    ProgressionFields.KEY, ProgressionFields.NAME, ProgressionFields.ABBR, ProgressionFields.MIN,
    ProgressionFields.MAX, ProgressionFields.DEFAULT, ProgressionFields.LABELS, ProgressionFields.AWARD_VIA,
    ProgressionFields.HIDDEN, ProgressionFields.DERIVED_FROM
}
DERIVATION_FIELDS = {
    ProgressionFields.SOURCE_TRACK, ProgressionFields.THRESHOLDS, ProgressionFields.THEN_EVERY,
    ProgressionFields.PROGRESS_DISPLAY
}
CONFIG_FIELDS = {
    '_id', ProgressionFields.VERSION, ProgressionFields.TRACKS, ProgressionFields.LEGACY_XP_TRACK,
    ProgressionFields.LEGACY_XP_REVIEW
}


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    code: str
    params: dict = field(default_factory=dict)

    def render(self, locale) -> str:
        message = t(locale, f'progression-validation-{self.code}', **self.params)
        return t(locale, 'progression-validation-entry', path=self.path, message=message)


@dataclass(frozen=True)
class TrackChange:
    """
    One requested change to a track: a signed amount to add, or an exact value when is_set is true.
    """
    amount: int
    is_set: bool = False


@dataclass
class TrackOutcome:
    key: str
    requested: int
    is_set: bool = False
    before: int | None = None
    after: int | None = None
    applied: int = 0
    clamped: bool = False
    skipped: str | None = None


@dataclass
class DerivedChange:
    key: str
    before: int
    after: int


@dataclass
class AwardResult:
    outcomes: list = field(default_factory=list)
    derived: list = field(default_factory=list)
    values: dict = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return any(outcome.applied for outcome in self.outcomes)

    @property
    def skipped(self) -> list:
        return [outcome for outcome in self.outcomes if outcome.skipped]


@dataclass(frozen=True)
class InputIssue:
    code: str
    params: dict = field(default_factory=dict)

    def render(self, locale) -> str:
        return t(locale, f'progression-input-error-{self.code}', **self.params)


class RenderableInputError(Exception):
    """
    Base for errors that carry a list of problems with something a user typed, each able to render itself in
    the user's language.
    """

    def __init__(self, issues):
        issues = issues if isinstance(issues, list) else [issues]
        super().__init__(f'{len(issues)} problem(s) in user input')
        self.issues = issues

    def render(self, locale) -> str:
        return '\n'.join(issue.render(locale) for issue in self.issues)


class TrackInputError(RenderableInputError):
    """
    Raised by parse_track_input with every problem found in the text, so they can be shown together.
    """


class ConfigValidationError(RenderableInputError):
    """
    Raised when a progression configuration fails validate_config. Carries the validation issues.
    """


def require_valid_config(config):
    issues = validate_config(config)
    if issues:
        raise ConfigValidationError(issues)


def _is_integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def get_tracks(config) -> list:
    if not config:
        return []
    tracks = config.get(ProgressionFields.TRACKS)
    return [track for track in tracks if isinstance(track, dict)] if isinstance(tracks, list) else []


def find_track(config, key):
    for track in get_tracks(config):
        if track.get(ProgressionFields.KEY) == key:
            return track
    return None


def is_derived(track) -> bool:
    return bool(track.get(ProgressionFields.DERIVED_FROM))


def track_min(track) -> int:
    value = track.get(ProgressionFields.MIN)
    return value if _is_integer(value) else 0


def track_max(track):
    value = track.get(ProgressionFields.MAX)
    return value if _is_integer(value) else None


def track_default(track) -> int:
    value = track.get(ProgressionFields.DEFAULT)
    return value if _is_integer(value) else track_min(track)


def track_award_via(track) -> tuple:
    if is_derived(track):
        return ()
    value = track.get(ProgressionFields.AWARD_VIA)
    return tuple(value) if isinstance(value, list) else AwardSource.AWARDABLE


def is_hidden(track) -> bool:
    return bool(track.get(ProgressionFields.HIDDEN))


def clamp_value(track, value: int) -> int:
    low = max(track_min(track), -ProgressionLimits.MAX_VALUE)
    high = track_max(track)
    high = ProgressionLimits.MAX_VALUE if high is None else min(high, ProgressionLimits.MAX_VALUE)
    return max(low, min(high, value))


def generate_key(name: str, existing_keys) -> str:
    """
    Build a track key from its name. Falls back to a short random id when the name has no usable characters,
    and adds a numeric suffix when the key is already taken.
    """
    existing = set(existing_keys)
    base = re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')[:ProgressionLimits.KEY_LENGTH].strip('_')
    if not base:
        base = f'track_{secrets.token_hex(3)}'
    candidate = base
    suffix = 2
    while candidate in existing:
        tail = f'_{suffix}'
        candidate = base[:ProgressionLimits.KEY_LENGTH - len(tail)].rstrip('_') + tail
        suffix += 1
    return candidate


def _check_integer(issues, path, value, required=True):
    if value is None and not required:
        return False
    if not _is_integer(value):
        issues.append(ValidationIssue(path, 'integer-required'))
        return False
    if abs(value) > ProgressionLimits.MAX_VALUE:
        issues.append(ValidationIssue(path, 'number-out-of-bounds', {'max': ProgressionLimits.MAX_VALUE}))
        return False
    return True


def _validate_text(value, max_length) -> bool:
    return isinstance(value, str) and 1 <= len(value.strip()) and len(value) <= max_length


def _validate_derivation(issues, path, track, derivation, low, high, keys):
    if not isinstance(derivation, dict):
        issues.append(ValidationIssue(path, 'derived-not-object'))
        return
    for unknown in sorted(set(derivation) - DERIVATION_FIELDS):
        issues.append(ValidationIssue(path, 'unknown-field', {'field': unknown}))

    source_key = derivation.get(ProgressionFields.SOURCE_TRACK)
    source_path = f'{path}.{ProgressionFields.SOURCE_TRACK}'
    if source_key == track.get(ProgressionFields.KEY) and source_key is not None:
        issues.append(ValidationIssue(source_path, 'source-self'))
    elif source_key not in keys:
        issues.append(ValidationIssue(source_path, 'source-missing', {'key': str(source_key)}))

    thresholds = derivation.get(ProgressionFields.THRESHOLDS)
    thresholds_path = f'{path}.{ProgressionFields.THRESHOLDS}'
    thresholds_valid = (
        isinstance(thresholds, list)
        and 1 <= len(thresholds) <= ProgressionLimits.MAX_THRESHOLDS
        and all(_is_integer(entry) and abs(entry) <= ProgressionLimits.MAX_VALUE for entry in thresholds)
    )
    if not thresholds_valid:
        issues.append(ValidationIssue(thresholds_path, 'thresholds-invalid', {'max': ProgressionLimits.MAX_THRESHOLDS}))
    elif any(later <= earlier for earlier, later in zip(thresholds, thresholds[1:])):
        issues.append(ValidationIssue(thresholds_path, 'thresholds-not-ascending'))

    then_every = derivation.get(ProgressionFields.THEN_EVERY)
    if then_every is not None and (not _is_integer(then_every) or then_every < 1
                                   or then_every > ProgressionLimits.MAX_VALUE):
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.THEN_EVERY}', 'then-every-invalid'))
        then_every = None
        thresholds_valid = False

    display = derivation.get(ProgressionFields.PROGRESS_DISPLAY, ProgressDisplay.TOTAL)
    if display not in ProgressDisplay.ALL:
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.PROGRESS_DISPLAY}', 'progress-display-invalid'))

    if thresholds_valid and then_every is None and low is not None:
        expected = low + len(thresholds) - 1
        if high != expected:
            issues.append(ValidationIssue(
                path.rsplit('.', 1)[0] + f'.{ProgressionFields.MAX}', 'derived-max-mismatch', {'expected': expected}
            ))


def _validate_track(issues, path, track, keys):
    for unknown in sorted(set(track) - TRACK_FIELDS):
        issues.append(ValidationIssue(path, 'unknown-field', {'field': unknown}))

    key = track.get(ProgressionFields.KEY)
    if not isinstance(key, str) or not KEY_PATTERN.fullmatch(key):
        issues.append(ValidationIssue(
            f'{path}.{ProgressionFields.KEY}', 'key-invalid', {'max': ProgressionLimits.KEY_LENGTH}
        ))

    if not _validate_text(track.get(ProgressionFields.NAME), ProgressionLimits.NAME_LENGTH):
        issues.append(ValidationIssue(
            f'{path}.{ProgressionFields.NAME}', 'name-invalid', {'max': ProgressionLimits.NAME_LENGTH}
        ))
    abbr = track.get(ProgressionFields.ABBR)
    if abbr is not None and not _validate_text(abbr, ProgressionLimits.ABBR_LENGTH):
        issues.append(ValidationIssue(
            f'{path}.{ProgressionFields.ABBR}', 'abbr-invalid', {'max': ProgressionLimits.ABBR_LENGTH}
        ))

    low = track.get(ProgressionFields.MIN, 0)
    high = track.get(ProgressionFields.MAX)
    low_valid = _check_integer(issues, f'{path}.{ProgressionFields.MIN}', low)
    high_valid = _check_integer(issues, f'{path}.{ProgressionFields.MAX}', high, required=False)
    range_valid = low_valid and (high is None or high_valid)
    if low_valid and high_valid and high < low:
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.MAX}', 'max-below-min'))
        range_valid = False

    def in_range(value) -> bool:
        return value >= low and (high is None or value <= high)

    hidden = track.get(ProgressionFields.HIDDEN, False)
    if not isinstance(hidden, bool):
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.HIDDEN}', 'hidden-invalid'))

    labels = track.get(ProgressionFields.LABELS)
    labels_path = f'{path}.{ProgressionFields.LABELS}'
    if labels is not None and not isinstance(labels, dict):
        issues.append(ValidationIssue(labels_path, 'labels-invalid'))
    elif labels:
        for label_key, label_name in labels.items():
            is_number = isinstance(label_key, str) and re.fullmatch(r'-?\d+', label_key)
            if not is_number or (range_valid and not in_range(int(label_key))):
                issues.append(ValidationIssue(labels_path, 'label-key-invalid', {'key': str(label_key)}))
            if not _validate_text(label_name, ProgressionLimits.NAME_LENGTH):
                issues.append(ValidationIssue(
                    labels_path, 'label-name-invalid', {'key': str(label_key), 'max': ProgressionLimits.NAME_LENGTH}
                ))

    derivation = track.get(ProgressionFields.DERIVED_FROM)
    if derivation is None:
        default = track.get(ProgressionFields.DEFAULT)
        default_path = f'{path}.{ProgressionFields.DEFAULT}'
        if default is not None and _check_integer(issues, default_path, default) and range_valid:
            if not in_range(default):
                issues.append(ValidationIssue(default_path, 'default-out-of-range'))
        award_via = track.get(ProgressionFields.AWARD_VIA)
        if award_via is not None:
            valid = (isinstance(award_via, list) and len(set(award_via)) == len(award_via)
                     and all(entry in AwardSource.AWARDABLE for entry in award_via))
            if not valid:
                issues.append(ValidationIssue(f'{path}.{ProgressionFields.AWARD_VIA}', 'award-via-invalid'))
        return

    if track.get(ProgressionFields.DEFAULT) is not None:
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.DEFAULT}', 'default-on-derived'))
    if track.get(ProgressionFields.AWARD_VIA) is not None:
        issues.append(ValidationIssue(f'{path}.{ProgressionFields.AWARD_VIA}', 'award-via-on-derived'))
    _validate_derivation(
        issues, f'{path}.{ProgressionFields.DERIVED_FROM}', track, derivation,
        low if range_valid else None, high, keys
    )


def _find_cycle_members(tracks) -> set:
    sources = {}
    for track in tracks:
        derivation = track.get(ProgressionFields.DERIVED_FROM)
        if isinstance(derivation, dict) and isinstance(track.get(ProgressionFields.KEY), str):
            sources[track[ProgressionFields.KEY]] = derivation.get(ProgressionFields.SOURCE_TRACK)
    members = set()
    for start in sources:
        seen = []
        current = start
        while current in sources and current not in seen:
            seen.append(current)
            current = sources[current]
        if current in seen:
            members.update(seen[seen.index(current):])
    return members


def validate_config(config) -> list:
    """
    Check a whole progression configuration and return every problem found. An empty list means it is valid.
    """
    issues = []
    if not isinstance(config, dict):
        return [ValidationIssue('config', 'config-not-object')]
    for unknown in sorted(set(config) - CONFIG_FIELDS):
        issues.append(ValidationIssue('config', 'unknown-field', {'field': unknown}))
    version = config.get(ProgressionFields.VERSION, ProgressionLimits.CONFIG_VERSION)
    if version != ProgressionLimits.CONFIG_VERSION or isinstance(version, bool):
        issues.append(ValidationIssue(
            ProgressionFields.VERSION, 'version-unsupported', {'version': ProgressionLimits.CONFIG_VERSION}
        ))

    tracks = config.get(ProgressionFields.TRACKS, [])
    if not isinstance(tracks, list):
        issues.append(ValidationIssue(ProgressionFields.TRACKS, 'tracks-not-list'))
        return issues
    if len(tracks) > ProgressionLimits.MAX_TRACKS:
        issues.append(ValidationIssue(
            ProgressionFields.TRACKS, 'too-many-tracks', {'max': ProgressionLimits.MAX_TRACKS}
        ))

    keys = {track.get(ProgressionFields.KEY) for track in tracks
            if isinstance(track, dict) and isinstance(track.get(ProgressionFields.KEY), str)}
    seen_keys = set()
    seen_names = {}
    for index, track in enumerate(tracks):
        path = f'{ProgressionFields.TRACKS}[{index}]'
        if not isinstance(track, dict):
            issues.append(ValidationIssue(path, 'track-not-object'))
            continue
        _validate_track(issues, path, track, keys)

        key = track.get(ProgressionFields.KEY)
        if isinstance(key, str):
            if key in seen_keys:
                issues.append(ValidationIssue(f'{path}.{ProgressionFields.KEY}', 'key-duplicate', {'key': key}))
            seen_keys.add(key)

        for field_name in (ProgressionFields.NAME, ProgressionFields.ABBR):
            text = track.get(field_name)
            if not isinstance(text, str) or not text.strip():
                continue
            normalised = currency_key(text.strip())
            owner = seen_names.get(normalised)
            if owner is not None and owner != index:
                issues.append(ValidationIssue(f'{path}.{field_name}', 'name-duplicate', {'name': text}))
            seen_names.setdefault(normalised, index)

    cycle_members = _find_cycle_members([track for track in tracks if isinstance(track, dict)])
    for index, track in enumerate(tracks):
        if isinstance(track, dict) and track.get(ProgressionFields.KEY) in cycle_members:
            derivation = track.get(ProgressionFields.DERIVED_FROM)
            if derivation.get(ProgressionFields.SOURCE_TRACK) != track.get(ProgressionFields.KEY):
                issues.append(ValidationIssue(
                    f'{ProgressionFields.TRACKS}[{index}].{ProgressionFields.DERIVED_FROM}'
                    f'.{ProgressionFields.SOURCE_TRACK}', 'cycle'
                ))

    legacy_key = config.get(ProgressionFields.LEGACY_XP_TRACK)
    if legacy_key is not None and not isinstance(legacy_key, str):
        issues.append(ValidationIssue(ProgressionFields.LEGACY_XP_TRACK, 'legacy-track-invalid'))
    return issues


def derive_value(track, source_value: int) -> int:
    """
    Compute a derived track's value from its source track's value, using the track's threshold table.
    """
    derivation = track.get(ProgressionFields.DERIVED_FROM) or {}
    thresholds = derivation.get(ProgressionFields.THRESHOLDS) or []
    low = track_min(track)
    if not thresholds or source_value < thresholds[0]:
        return clamp_value(track, low)
    value = low + bisect_right(thresholds, source_value) - 1
    then_every = derivation.get(ProgressionFields.THEN_EVERY)
    if then_every and source_value >= thresholds[-1]:
        value += (source_value - thresholds[-1]) // then_every
    return clamp_value(track, value)


def required_source_value(track, value: int):
    """
    The source total at which a derived track reaches the given value, or None if it can never reach it.
    """
    derivation = track.get(ProgressionFields.DERIVED_FROM) or {}
    thresholds = derivation.get(ProgressionFields.THRESHOLDS) or []
    high = track_max(track)
    index = value - track_min(track)
    if not thresholds or index < 0 or (high is not None and value > high):
        return None
    if index < len(thresholds):
        return thresholds[index]
    then_every = derivation.get(ProgressionFields.THEN_EVERY)
    if not then_every:
        return None
    return thresholds[-1] + (index - len(thresholds) + 1) * then_every


def stored_track_values(character, guild_id) -> dict:
    attributes = (character or {}).get(CharacterFields.ATTRIBUTES) or {}
    stored = (attributes.get(CharacterFields.TRACKS) or {}).get(str(guild_id)) or {}
    return stored if isinstance(stored, dict) else {}


def resolve_values(config, character, guild_id) -> dict:
    """
    Return the current value of every track the server defines, for one character.

    Awarded tracks use the stored value, or the default when nothing is stored, clamped to the track's range.
    Derived tracks are computed from their source. Stored keys the server does not define are ignored.
    """
    tracks = {track[ProgressionFields.KEY]: track for track in get_tracks(config) if ProgressionFields.KEY in track}
    stored = stored_track_values(character, guild_id)
    values = {}
    resolving = set()

    def resolve(key):
        if key in values:
            return values[key]
        track = tracks[key]
        if not is_derived(track):
            raw = stored.get(key)
            values[key] = clamp_value(track, raw if _is_integer(raw) else track_default(track))
            return values[key]
        source_key = track[ProgressionFields.DERIVED_FROM].get(ProgressionFields.SOURCE_TRACK)
        if source_key not in tracks or key in resolving:
            return clamp_value(track, track_min(track))
        resolving.add(key)
        source_value = resolve(source_key)
        resolving.discard(key)
        values[key] = derive_value(track, source_value)
        return values[key]

    return {track_key: resolve(track_key) for track_key in tracks}


def is_awardable(track, source, admin_bypass: bool = False) -> bool:
    if is_derived(track):
        return False
    return admin_bypass or source in track_award_via(track)


def awardable_tracks(config, source, admin_bypass: bool = False) -> list:
    return [track for track in get_tracks(config) if is_awardable(track, source, admin_bypass)]


def apply_track_changes(config, character, guild_id, changes, source, admin_bypass: bool = False) -> AwardResult:
    """
    Apply track changes to a character's data in memory and report what happened to each.

    Only attributes.tracks.<guild_id> of the passed character is modified; the caller is responsible for
    saving it. Each change is a TrackChange, or a plain integer meaning a signed amount to add.
    """
    before_values = resolve_values(config, character, guild_id)
    result = AwardResult()
    pending = {}

    for key, change in changes.items():
        if not isinstance(change, TrackChange):
            change = TrackChange(int(change))
        outcome = TrackOutcome(key=key, requested=change.amount, is_set=change.is_set)
        result.outcomes.append(outcome)
        track = find_track(config, key)
        if track is None:
            outcome.skipped = SKIP_UNDEFINED
            continue
        if is_derived(track):
            outcome.skipped = SKIP_DERIVED
            continue
        if not is_awardable(track, source, admin_bypass):
            outcome.skipped = SKIP_SOURCE
            continue
        outcome.before = before_values[key]
        target = change.amount if change.is_set else outcome.before + change.amount
        outcome.after = clamp_value(track, target)
        outcome.clamped = outcome.after != target
        outcome.applied = outcome.after - outcome.before
        if outcome.applied:
            pending[key] = outcome.after

    if pending:
        attributes = character.setdefault(CharacterFields.ATTRIBUTES, {})
        guild_tracks = attributes.setdefault(CharacterFields.TRACKS, {}).setdefault(str(guild_id), {})
        guild_tracks.update(pending)

    result.values = resolve_values(config, character, guild_id) if pending else before_values
    for track in get_tracks(config):
        key = track.get(ProgressionFields.KEY)
        if is_derived(track) and before_values.get(key) != result.values.get(key):
            result.derived.append(DerivedChange(key=key, before=before_values[key], after=result.values[key]))
    return result


def build_name_lookup(tracks) -> dict:
    lookup = {}
    for track in tracks:
        for field_name in (ProgressionFields.NAME, ProgressionFields.ABBR):
            text = track.get(field_name)
            if isinstance(text, str) and text.strip():
                lookup.setdefault(currency_key(text.strip()), track)
    return lookup


def find_track_by_name(config, name: str):
    return build_name_lookup(get_tracks(config)).get(currency_key(name.strip()))


def parse_track_input(text, config, source, allow_negative: bool = False, allow_set: bool = False,
                      admin_bypass: bool = False) -> dict:
    """
    Parse reward text with one 'Name: amount' entry per line into a map of track key to TrackChange.

    Blank lines and zero amounts are ignored, except '=0', which sets a value to zero. Every problem in the
    text is collected and raised together as a TrackInputError.
    """
    lookup = build_name_lookup(get_tracks(config))
    valid_names = ', '.join(track[ProgressionFields.NAME] for track in awardable_tracks(config, source, admin_bypass))
    changes = {}
    issues = []

    for raw_line in (text or '').splitlines():
        line = raw_line.strip()
        if not line:
            continue
        name, separator, amount_text = line.rpartition(':')
        name = name.strip()
        if not separator or not name:
            issues.append(InputIssue('format', {'line': line}))
            continue

        track = lookup.get(currency_key(name))
        if track is None:
            code = 'unknown' if valid_names else 'unknown-none'
            issues.append(InputIssue(code, {'name': name, 'valid': valid_names}))
            continue
        track_name = track[ProgressionFields.NAME]
        if is_derived(track):
            source_track = find_track(config, track[ProgressionFields.DERIVED_FROM].get(ProgressionFields.SOURCE_TRACK))
            issues.append(InputIssue('derived', {
                'name': track_name,
                'source': source_track[ProgressionFields.NAME] if source_track else '?'
            }))
            continue
        if not is_awardable(track, source, admin_bypass):
            issues.append(InputIssue(f'source-{source}', {'name': track_name}))
            continue

        match = AMOUNT_PATTERN.fullmatch(amount_text.strip())
        if not match:
            issues.append(InputIssue('number', {'line': line}))
            continue
        sign, digits = match.groups()
        amount = int(digits)
        if amount > ProgressionLimits.MAX_VALUE:
            issues.append(InputIssue('too-large', {'line': line}))
            continue
        if sign == '=' and not allow_set:
            issues.append(InputIssue('set', {'line': line}))
            continue
        if sign == '-' and amount and not allow_negative:
            issues.append(InputIssue('negative', {'line': line}))
            continue
        key = track[ProgressionFields.KEY]
        if key in changes:
            issues.append(InputIssue('duplicate', {'name': track_name, 'line': line}))
            continue
        if sign == '=':
            changes[key] = TrackChange(amount, is_set=True)
        elif amount:
            changes[key] = TrackChange(-amount if sign == '-' else amount)
        else:
            changes[key] = None

    if issues:
        raise TrackInputError(issues)
    return {key: change for key, change in changes.items() if change is not None}


def build_track_template(config, source, saved=None, admin_bypass: bool = False) -> str:
    """
    Build the text an existing reward shows in a Progression input: one line per awardable track that has a
    saved amount. Tracks with nothing saved are left out.
    """
    saved = saved or {}
    lines = []
    for track in awardable_tracks(config, source, admin_bypass):
        amount = saved.get(track[ProgressionFields.KEY], 0)
        if _is_integer(amount) and amount:
            lines.append(f'{track[ProgressionFields.NAME]}: {amount}')
    return '\n'.join(lines)


def track_example_lines(config, source, admin_bypass: bool = False) -> list:
    """
    Return one example 'Name: amount' line per awardable track, for use as an input's placeholder.
    """
    lines = []
    for track in awardable_tracks(config, source, admin_bypass):
        high = track_max(track)
        amount = 1 if high is not None and high - track_min(track) < 100 else 100
        lines.append((track[ProgressionFields.NAME], amount))
    return lines


def split_amounts(amounts: dict, member_count: int) -> tuple:
    """
    Divide each amount evenly among the members, rounding toward zero.

    Returns the share each member receives and what is left over, both keyed like the input. Zero shares and
    zero leftovers are left out. With no members, everything is left over.
    """
    shares = {}
    leftovers = {}
    for key, amount in amounts.items():
        if member_count < 1:
            share = 0
        else:
            share = abs(amount) // member_count * (1 if amount >= 0 else -1)
        remainder = amount - share * max(member_count, 0)
        if share:
            shares[key] = share
        if remainder:
            leftovers[key] = remainder
    return shares, leftovers


def format_number(locale, value: int) -> str:
    text = t(locale, 'progression-number', value=abs(value))
    return f'-{text}' if value < 0 else text


def format_signed(locale, value: int) -> str:
    return format_number(locale, value) if value < 0 else f'+{format_number(locale, value)}'


def track_label(track, value: int):
    labels = track.get(ProgressionFields.LABELS) or {}
    label = labels.get(str(value))
    return label if isinstance(label, str) and label else None


def format_value(locale, track, value: int) -> str:
    return track_label(track, value) or format_number(locale, value)


def step_progress(config, track, values):
    """
    Describe progress toward a visible per-step derived track that is calculated from this one.

    Returns None when there is no such track, or it is at its top value. Otherwise returns the derived track,
    the value being worked toward, the amount earned within the current step and the size of the step.
    """
    key = track.get(ProgressionFields.KEY)
    for derived in get_tracks(config):
        derivation = derived.get(ProgressionFields.DERIVED_FROM) or {}
        if derivation.get(ProgressionFields.SOURCE_TRACK) != key or is_hidden(derived):
            continue
        if derivation.get(ProgressionFields.PROGRESS_DISPLAY) != ProgressDisplay.PER_STEP:
            continue
        current = values.get(derived.get(ProgressionFields.KEY))
        if current is None:
            continue
        step_start = required_source_value(derived, current)
        step_end = required_source_value(derived, current + 1)
        if step_start is None or step_end is None:
            return None
        source_value = values[key]
        return derived, current + 1, max(source_value - step_start, 0), step_end - step_start
    return None


def _award_line(locale, config, track, outcome, values) -> str:
    name = track[ProgressionFields.NAME]
    total = format_value(locale, track, outcome.after)
    if outcome.is_set:
        if not outcome.applied and not outcome.clamped:
            return t(locale, 'progression-line-unchanged', name=name, total=total)
        return t(locale, 'progression-line-set', name=name, total=total,
                 before=format_value(locale, track, outcome.before))

    change = format_signed(locale, outcome.requested)
    if outcome.clamped:
        at_maximum = outcome.requested > 0
        suffix = 'max' if at_maximum else 'min'
        if not outcome.applied:
            return t(locale, f'progression-line-not-applied-{suffix}', name=name, limit=total)
        return t(locale, f'progression-line-limited-{suffix}', name=name,
                 applied=format_signed(locale, outcome.applied), limit=total)

    progress = step_progress(config, track, values)
    if progress:
        derived, next_value, current, needed = progress
        target = track_label(derived, next_value) or t(
            locale, 'progression-target', name=derived[ProgressionFields.NAME],
            value=format_number(locale, next_value)
        )
        return t(locale, 'progression-line-award-progress', name=name, change=change,
                 current=format_number(locale, current), needed=format_number(locale, needed), target=target)
    return t(locale, 'progression-line-award', name=name, change=change, total=total)


def format_award_lines(locale, config, result: AwardResult, include_hidden: bool = False,
                       include_skipped: bool = False) -> list:
    """
    Turn an AwardResult into display lines, in the server's track order.

    Hidden tracks are left out unless include_hidden is set, in which case they are marked as hidden. Skipped
    tracks are reported only when include_skipped is set, for the GM's view.
    """
    outcomes = {outcome.key: outcome for outcome in result.outcomes}
    derived_changes = {change.key: change for change in result.derived}
    lines = []

    for track in get_tracks(config):
        key = track.get(ProgressionFields.KEY)
        name = track[ProgressionFields.NAME]
        hidden = is_hidden(track)
        if hidden and not include_hidden:
            continue
        outcome = outcomes.get(key)
        line = None
        if outcome and outcome.skipped:
            if include_skipped:
                line = t(locale, f'progression-line-skipped-{outcome.skipped}', name=name)
        elif outcome:
            line = _award_line(locale, config, track, outcome, result.values)
        elif key in derived_changes:
            change = derived_changes[key]
            line = t(locale, 'progression-line-derived', name=name,
                     before=format_value(locale, track, change.before),
                     after=format_value(locale, track, change.after))
        if line:
            lines.append(t(locale, 'progression-line-hidden', line=line) if hidden else line)

    if include_skipped:
        for outcome in result.outcomes:
            if outcome.skipped == SKIP_UNDEFINED:
                lines.append(t(locale, 'progression-line-skipped-undefined', name=outcome.key))
    return lines


def format_track_lines(locale, config, values: dict, include_hidden: bool = False) -> list:
    """
    List every track's current value, one per line in the server's order. Hidden tracks are left out unless
    include_hidden is set, in which case they are marked as hidden.
    """
    lines = []
    for track in get_tracks(config):
        key = track.get(ProgressionFields.KEY)
        if key not in values:
            continue
        hidden = is_hidden(track)
        if hidden and not include_hidden:
            continue
        line = t(locale, 'progression-value-line', name=track[ProgressionFields.NAME],
                 value=format_value(locale, track, values[key]))
        lines.append(t(locale, 'progression-line-hidden', line=line) if hidden else line)
    return lines


def format_summary(locale, config, values: dict, limit: int = 3) -> str:
    """
    Summarise a character's first few visible tracks on one line, using abbreviations where a track has one.
    """
    entries = []
    for track in get_tracks(config):
        key = track.get(ProgressionFields.KEY)
        if key not in values or is_hidden(track):
            continue
        entries.append(t(
            locale, 'progression-summary-entry',
            name=track.get(ProgressionFields.ABBR) or track[ProgressionFields.NAME],
            value=format_value(locale, track, values[key])
        ))
        if len(entries) >= limit:
            break
    return t(locale, 'progression-summary-separator').join(entries)


def check_requirements(config, values: dict, requirements) -> list:
    """
    Return the requirements a character does not meet. Requirements naming a track the server no longer
    defines are not enforced.
    """
    unmet = []
    for requirement in requirements or []:
        key = requirement.get(ProgressionFields.SOURCE_TRACK)
        if find_track(config, key) is None or key not in values:
            continue
        value = values[key]
        low = requirement.get(ProgressionFields.MIN)
        high = requirement.get(ProgressionFields.MAX)
        if (_is_integer(low) and value < low) or (_is_integer(high) and value > high):
            unmet.append(requirement)
    return unmet
