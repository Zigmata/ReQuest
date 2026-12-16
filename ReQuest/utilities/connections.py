import os
from urllib.parse import quote_plus

import redis.asyncio as redis
from pymongo import AsyncMongoClient as MongoClient

REQUIRED_SETTINGS = (
    'MONGO_USER', 'MONGO_PASSWORD', 'MONGO_HOST', 'MONGO_PORT', 'AUTH_DB', 'REPLICA_SET',
    'MEMBER_DB', 'CONFIG_DB', 'GUILD_DB'
)


def missing_settings() -> list:
    return [name for name in REQUIRED_SETTINGS if not os.getenv(name)]


def build_mongo_uri() -> str:
    username = quote_plus(os.getenv('MONGO_USER'))
    password = quote_plus(os.getenv('MONGO_PASSWORD'))
    mongo_host = os.getenv('MONGO_HOST')
    mongo_port = os.getenv('MONGO_PORT')
    mongo_auth_db = os.getenv('AUTH_DB')
    mongo_replica_set = os.getenv('REPLICA_SET')
    return (f'mongodb://{username}:{password}@{mongo_host}:{mongo_port}/'
            f'?authSource={mongo_auth_db}&replicaSet={mongo_replica_set}')


def connect_mongo():
    """
    Open the MongoDB client and return it with the member, config and guild databases, from environment settings.
    """
    client = MongoClient(build_mongo_uri())
    return client, client[os.getenv('MEMBER_DB')], client[os.getenv('CONFIG_DB')], client[os.getenv('GUILD_DB')]


def connect_redis():
    return redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        password=os.getenv('REDIS_PASSWORD'),
        decode_responses=True,
        socket_keepalive=True,
        health_check_interval=30
    )
