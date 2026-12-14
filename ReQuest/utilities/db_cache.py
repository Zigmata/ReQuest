import json
import logging
from contextvars import ContextVar

from ReQuest.utilities.constants import CommonFields, ConfigFields, DatabaseCollections, QuestFields
from ReQuest.utilities.exceptions import log_exception

logger = logging.getLogger(__name__)

_pending_cache_invalidations: ContextVar[set[str] | None] = ContextVar('_pending_cache_invalidations', default=None)

__all__ = [
    'build_cache_key', 'get_cached_data', 'update_cached_data', 'replace_cached_data', 'delete_cached_data',
    'encode_mongo_key', 'decode_mongo_key', 'get_xp_config', 'run_in_transaction', 'invalidate_cache_key',
    'invalidate_quest_list_cache',
]


def build_cache_key(database_name, identifier, collection_name):
    return f'{database_name}:{identifier}:{collection_name}'


def encode_mongo_key(key: str) -> str:
    """
    Encodes a string for safe use as a MongoDB field name.

    MongoDB field names cannot contain:
    - '.' (dot) - interpreted as nested document path
    - '$' (dollar) - reserved for operators
    - null characters - not allowed in field names

    Uses URL-encoding style. The '%' character is encoded first to ensure reversibility.
    """
    if not key:
        return key
    result = key.replace('%', '%25')
    result = result.replace('.', '%2E')
    result = result.replace('$', '%24')
    result = result.replace('\x00', '')
    return result


def decode_mongo_key(key: str) -> str:
    """
    Decodes a MongoDB field name back to its original form.

    Reverses the encoding applied by encode_mongo_key().
    """
    if not key:
        return key
    result = key.replace('%2E', '.')
    result = result.replace('%24', '$')
    result = result.replace('%25', '%')
    return result


async def get_cached_data(bot, mongo_database, collection_name, query, is_single=True, cache_id=None,
                          session=None):
    """
    Fetches a document from mongodb using redis caching.

    When a session is provided (i.e. inside a transaction), Redis cache is bypassed
    so that reads see the transaction's snapshot rather than stale cached data.

    :param bot: the discord bot instance
    :param mongo_database: the mongodb database instance
    :param collection_name: the mongodb collection name
    :param query: mongodb dict query
    :param is_single: whether to fetch a single document or return a list of documents
    :param cache_id: optional identifier for redis caching; if not provided, uses the '_id' from the query
    :param session: optional MongoDB client session for transaction support

    :return: the fetched document(s) or None if not found
    """
    if cache_id is None:
        if CommonFields.ID in query:
            cache_id = query[CommonFields.ID]
        else:
            raise ValueError('cache_id must be provided if "_id" is not in the query.')

    cache_key = build_cache_key(mongo_database.name, cache_id, collection_name)

    if session is None:
        try:
            cached = await bot.rdb.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception as e:
            logger.error(f"Redis read failed: {e}")
            await log_exception(e)

    try:
        if is_single:
            data = await mongo_database[collection_name].find_one(query, session=session)

            if data and session is None:
                try:
                    await bot.rdb.set(cache_key, json.dumps(data, default=str), ex=3600)
                except Exception as e:
                    logger.error(f"Redis write failed: {e}")
        else:
            cursor = mongo_database[collection_name].find(query, session=session)
            data = await cursor.to_list(length=None)

            if data and session is None:
                try:
                    await bot.rdb.set(cache_key, json.dumps(data, default=str), ex=3600)
                except Exception as e:
                    logger.error(f"Redis write failed: {e}")

        return data
    except Exception as e:
        if session is not None:
            raise
        await log_exception(e)
        return None


async def update_cached_data(bot, mongo_database, collection_name, query, update_data,
                             is_single: bool = True, cache_id=None, session=None, upsert: bool = True):
    """
    Updates mongodb and deletes the corresponding key from redis.

    :param bot: the discord bot instance
    :param mongo_database: the mongodb database instance
    :param collection_name: the mongodb collection name
    :param query: mongodb dict query
    :param update_data: the update dict for mongo
    :param is_single: whether to update a single document or multiple
    :param cache_id: identifier for redis; if not provided, uses the '_id' from the query
    :param session: optional MongoDB client session for transaction support
    :param upsert: whether to insert a new document when the query matches nothing

    :return: the pymongo UpdateResult; check matched_count when upsert is False
    """
    if cache_id is None:
        if CommonFields.ID in query:
            cache_id = query[CommonFields.ID]
        else:
            raise ValueError('cache_id must be provided if "_id" is not in the query.')

    cache_key = build_cache_key(mongo_database.name, cache_id, collection_name)

    try:
        mongo_collection = mongo_database[collection_name]
        if is_single:
            result = await mongo_collection.update_one(
                query,
                update_data,
                upsert=upsert,
                session=session
            )
        else:
            result = await mongo_collection.update_many(
                query,
                update_data,
                upsert=upsert,
                session=session
            )
    except Exception as e:
        raise Exception(f'Error updating {collection_name} in database: {e}') from e

    await invalidate_cache_key(bot, cache_key, session)
    return result


async def replace_cached_data(bot, mongo_database, collection_name, query, new_data, cache_id=None,
                              session=None, upsert: bool = True):
    """
    Replaces a document in mongodb and deletes the corresponding key from redis.

    :param bot: the discord bot instance
    :param mongo_database: the mongodb database instance
    :param collection_name: the mongodb collection name
    :param query: mongodb dict query
    :param new_data: the new document data to replace with
    :param cache_id: identifier for redis; if not provided, uses the '_id' from the query
    :param session: optional MongoDB client session for transaction support
    :param upsert: whether to insert a new document when the query matches nothing

    :return: the pymongo UpdateResult; check matched_count when upsert is False
    """
    if cache_id is None:
        if CommonFields.ID in query:
            cache_id = query[CommonFields.ID]
        else:
            raise ValueError('cache_id must be provided if "_id" is not in the query.')

    cache_key = build_cache_key(mongo_database.name, cache_id, collection_name)

    try:
        mongo_collection = mongo_database[collection_name]
        replacement = {k: v for k, v in new_data.items() if k != '_id'}
        result = await mongo_collection.replace_one(
            query,
            replacement,
            upsert=upsert,
            session=session
        )
    except Exception as e:
        raise Exception(f'Error replacing {collection_name} in database: {e}') from e

    await invalidate_cache_key(bot, cache_key, session)
    return result


async def delete_cached_data(bot, mongo_database, collection_name, search_filter,
                             is_single: bool = True, cache_id=None, session=None):
    """
    Deletes documents from mongodb and deletes the corresponding keys from redis.

    :param bot: the discord bot instance
    :param mongo_database: the mongodb database instance
    :param collection_name: the mongodb collection name
    :param search_filter: dict for the delete filter
    :param is_single: whether to delete a single document or multiple
    :param cache_id: identifier for redis; if not provided, uses the '_id' from the query
    :param session: optional MongoDB client session for transaction support
    """
    if cache_id is None:
        if CommonFields.ID in search_filter:
            cache_id = search_filter[CommonFields.ID]
        else:
            raise ValueError('cache_id must be provided if "_id" is not in the query.')

    cache_key = build_cache_key(mongo_database.name, cache_id, collection_name)

    try:
        mongo_collection = mongo_database[collection_name]
        if is_single:
            await mongo_collection.delete_one(search_filter, session=session)
        else:
            await mongo_collection.delete_many(search_filter, session=session)
    except Exception as e:
        raise Exception(f'Error deleting {collection_name} in database: {e}') from e

    await invalidate_cache_key(bot, cache_key, session)


async def invalidate_cache_key(bot, cache_key, session):
    """Invalidates a Redis cache key, or defers it if inside run_in_transaction().

    When session is None (no transaction), deletes the key immediately.
    When session is set AND run_in_transaction() is active, defers the delete
    until after the transaction commits.

    Raises RuntimeError if session is provided but run_in_transaction() is not
    active — this prevents callers from creating a stale-cache race window.
    """
    if session is not None:
        pending = _pending_cache_invalidations.get()
        if pending is None:
            raise RuntimeError(
                'invalidate_cache_key called with a session outside run_in_transaction(). '
                'Transactional cache invalidation requires run_in_transaction() to defer '
                'the Redis delete until after commit.'
            )
        pending.add(cache_key)
        return

    try:
        await bot.rdb.delete(cache_key)
    except Exception as e:
        logger.error(f"Redis delete failed: {e}")


async def invalidate_quest_list_cache(bot, quest: dict):
    """
    Invalidates the cached quest lists that include this quest: the guild-wide list shown to
    admins, and the list belonging to the quest's GM.

    :param bot: the discord bot instance
    :param quest: the quest whose lists should be refreshed
    """
    guild_id = quest[QuestFields.GUILD_ID]
    for identifier in (f'guild_quests:{guild_id}', f'gm_quests:{guild_id}:{quest.get(QuestFields.GM)}'):
        cache_key = build_cache_key(bot.gdb.name, identifier, DatabaseCollections.QUESTS)
        await invalidate_cache_key(bot, cache_key, session=None)


async def run_in_transaction(bot, callback, *args, **kwargs):
    """
    Runs an async callback inside a MongoDB transaction with automatic retry.

    Uses session.with_transaction() which handles:
    - Automatic retry on TransientTransactionError
    - Automatic retry on UnknownTransactionCommitResult
    - Automatic abort on unhandled exception

    The callback receives the session as its first argument and must pass it
    through to all DB operations (db_cache helpers and direct collection calls).

    Redis cache invalidation is deferred until after the transaction commits,
    preventing concurrent requests from re-caching stale pre-commit data.

    :param bot: the discord bot instance (provides bot.mongo_client)
    :param callback: an async callable with signature (session, *args, **kwargs)
    :return: the return value of callback
    """
    pending: set[str] = set()
    token = _pending_cache_invalidations.set(pending)
    try:
        async with bot.mongo_client.start_session() as session:
            result = await session.with_transaction(
                lambda s: callback(s, *args, **kwargs)
            )
        if pending:
            try:
                await bot.rdb.delete(*pending)
            except Exception as e:
                logger.error(
                    f"Redis delete failed (post-commit, {len(pending)} keys): {e}"
                )
        return result
    finally:
        _pending_cache_invalidations.reset(token)


async def get_xp_config(bot, guild_id) -> bool:
    """
    Retrieves the XP configuration for a guild.

    :param bot: The Discord bot instance
    :param guild_id: The Discord guild id

    :return: True if XP is enabled, False if XP is disabled
    """
    try:
        query = await get_cached_data(
            bot=bot,
            mongo_database=bot.gdb,
            collection_name=DatabaseCollections.PLAYER_EXPERIENCE,
            query={CommonFields.ID: guild_id}
        )
        if query is None:
            return True
        return query.get(ConfigFields.PLAYER_EXPERIENCE, True)
    except Exception as e:
        logger.error(f"Error retrieving XP config: {e}")
        await log_exception(e)
        return True
