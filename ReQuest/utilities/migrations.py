import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable

from ReQuest.utilities import migration_restrictions, migration_xp
from ReQuest.utilities.constants import CommonFields, DatabaseCollections, SchemaVersionFields
from ReQuest.utilities.db_cache import update_cached_data

logger = logging.getLogger(__name__)

GLOBAL_SCOPE = 'global'
DEFAULT_REPORT_DIRECTORY = 'migration_reports'
REPORT_DIRECTORY_ENV = 'MIGRATION_REPORT_DIR'


class MigrationReport:
    """
    Collects what a migration run changed, or would change in a dry run, grouped by step and by server.
    """

    def __init__(self, dry_run: bool, starting_version: int = 0):
        self.dry_run = dry_run
        self.starting_version = starting_version
        self.ending_version = starting_version
        self.started_at = datetime.now(timezone.utc)
        self.steps = []
        self._current = None

    def begin_step(self, version: int, name: str):
        self._current = {'version': version, 'name': name, 'scopes': {}, 'error': None}
        self.steps.append(self._current)

    def _scope(self, scope):
        if self._current is None:
            raise RuntimeError('No migration step is in progress.')
        return self._current['scopes'].setdefault(scope, {'counts': {}, 'notes': []})

    def count(self, scope, label: str, amount: int = 1):
        counts = self._scope(scope)['counts']
        counts[label] = counts.get(label, 0) + amount

    def note(self, scope, text: str):
        self._scope(scope)['notes'].append(text)

    def fail(self, error: Exception):
        if self._current is None:
            raise RuntimeError('No migration step is in progress.')
        self._current['error'] = f'{type(error).__name__}: {error}'

    @property
    def failed(self) -> bool:
        return any(step['error'] for step in self.steps)

    def render(self) -> str:
        mode = 'DRY RUN (nothing was written)' if self.dry_run else 'APPLIED'
        lines = [
            f'ReQuest migration report: {mode}',
            f'Started: {self.started_at.strftime("%Y-%m-%d %H:%M:%S")} UTC',
            f'Schema version: {self.starting_version} -> {self.ending_version}',
        ]
        if not self.steps:
            lines.append('')
            lines.append('No pending migration steps.')
            return '\n'.join(lines) + '\n'

        for step in self.steps:
            lines.append('')
            lines.append(f'Step {step["version"]}: {step["name"]}')
            if step['error']:
                lines.append(f'  FAILED: {step["error"]}')
            if not step['scopes']:
                lines.append('  Nothing to change.')
            for scope in sorted(step['scopes'], key=lambda value: (value != GLOBAL_SCOPE, str(value))):
                entry = step['scopes'][scope]
                heading = 'All servers' if scope == GLOBAL_SCOPE else f'Server {scope}'
                lines.append(f'  {heading}')
                for label, amount in entry['counts'].items():
                    lines.append(f'    {label}: {amount}')
                for text in entry['notes']:
                    lines.append(f'    - {text}')
        return '\n'.join(lines) + '\n'


class MigrationContext:
    """
    What a migration step is given: the databases, the report, and a write helper that does nothing in a dry run.
    """

    def __init__(self, bot, report: MigrationReport, dry_run: bool):
        self.bot = bot
        self.report = report
        self.dry_run = dry_run

    async def write(self, mongo_database, collection_name, query, update_data, cache_id=None, upsert=False):
        """
        Apply an update and invalidate its cache entry. In a dry run nothing is written and None is returned.
        """
        if self.dry_run:
            return None
        return await update_cached_data(
            bot=self.bot,
            mongo_database=mongo_database,
            collection_name=collection_name,
            query=query,
            update_data=update_data,
            cache_id=cache_id,
            upsert=upsert
        )

    async def invalidate(self, *cache_keys):
        """
        Drop cache entries a write does not cover, such as cached lists. Does nothing in a dry run.
        """
        if self.dry_run or not cache_keys:
            return
        try:
            await self.bot.rdb.delete(*cache_keys)
        except Exception as error:
            logger.warning(f'[Migration] Could not invalidate cache keys {cache_keys}: {error}')


@dataclass(frozen=True)
class MigrationStep:
    version: int
    name: str
    run: Callable[[MigrationContext], Awaitable[None]]


MIGRATION_STEPS: list[MigrationStep] = [
    MigrationStep(1, migration_xp.STEP_NAME, migration_xp.migrate_experience_to_tracks),
    MigrationStep(2, migration_restrictions.STEP_NAME, migration_restrictions.fold_quest_restrictions),
]


def validate_steps(steps):
    versions = [step.version for step in steps]
    if any(version < 1 for version in versions):
        raise ValueError('Migration step versions must be 1 or higher.')
    if len(set(versions)) != len(versions):
        raise ValueError('Migration step versions must be unique.')
    if versions != sorted(versions):
        raise ValueError('Migration steps must be listed in ascending version order.')


async def get_schema_version(bot) -> int:
    document = await bot.cdb[DatabaseCollections.SCHEMA_VERSION].find_one(
        {CommonFields.ID: SchemaVersionFields.DOCUMENT_ID}
    )
    if not document:
        return 0
    return int(document.get(SchemaVersionFields.VERSION, 0))


async def _record_step(bot, step: MigrationStep):
    await bot.cdb[DatabaseCollections.SCHEMA_VERSION].update_one(
        {CommonFields.ID: SchemaVersionFields.DOCUMENT_ID},
        {
            '$set': {SchemaVersionFields.VERSION: step.version},
            '$push': {SchemaVersionFields.HISTORY: {
                SchemaVersionFields.VERSION: step.version,
                SchemaVersionFields.STEP_NAME: step.name,
                SchemaVersionFields.APPLIED_AT: datetime.now(timezone.utc)
            }}
        },
        upsert=True
    )


async def run_migrations(bot, dry_run: bool = False, steps=None) -> MigrationReport:
    """
    Run every migration step newer than the stored schema version, in order.

    A step that raises stops the run; the schema version stays at the last step that finished. In a dry run
    every pending step is run with writes disabled and the schema version is left alone.
    """
    steps = MIGRATION_STEPS if steps is None else steps
    validate_steps(steps)

    current_version = await get_schema_version(bot)
    report = MigrationReport(dry_run=dry_run, starting_version=current_version)
    context = MigrationContext(bot, report, dry_run)

    for step in steps:
        if step.version <= current_version:
            continue
        report.begin_step(step.version, step.name)
        try:
            await step.run(context)
        except Exception as error:
            report.fail(error)
            logger.error(f'[Migration] Step {step.version} ({step.name}) failed', exc_info=True)
            break
        if not dry_run:
            await _record_step(bot, step)
            report.ending_version = step.version

    return report


def save_report(report: MigrationReport, directory=None):
    """
    Write the report to a dated text file and return its path, or None if the file could not be written.
    """
    directory = Path(directory or os.getenv(REPORT_DIRECTORY_ENV) or DEFAULT_REPORT_DIRECTORY)
    suffix = 'dry-run' if report.dry_run else 'applied'
    file_name = f'migration-{report.started_at.strftime("%Y%m%d-%H%M%S")}-{suffix}.txt'
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / file_name
        path.write_text(report.render(), encoding='utf-8')
        return path
    except OSError as error:
        logger.warning(f'[Migration] Could not save the report to {directory}: {error}')
        return None


async def run_startup_migrations(bot) -> MigrationReport:
    """
    Apply pending migrations at bot startup. The report is logged and saved only when a step actually ran.
    """
    report = await run_migrations(bot, dry_run=False)
    if report.steps:
        logger.info('[Migration]\n' + report.render())
        save_report(report)
    return report
