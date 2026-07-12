"""Research OS CLI 入口。"""

import argparse
import asyncio
import logging
import sys

from research_os.config import settings
from research_os.models.base import async_session_factory, init_db


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def cmd_worker(args: argparse.Namespace) -> None:
    """启动 Pipeline Worker。"""
    from research_os.worker.handlers import _registry  # noqa: F401  触发 handler 注册
    from research_os.services.pipeline import worker_loop

    async def run():
        init_db()  # 确保表存在
        worker_id = f"worker-{args.id}"
        await worker_loop(worker_id, async_session_factory)

    asyncio.run(run())


def cmd_initdb(args: argparse.Namespace) -> None:
    """初始化数据库表。"""
    init_db()
    print(f"Database initialized at: {settings.sync_database_url}")


def main():
    parser = argparse.ArgumentParser(prog="research-os", description="Research OS CLI")
    sub = parser.add_subparsers(title="commands", dest="command")

    # worker
    worker_parser = sub.add_parser("worker", help="启动 Pipeline Worker")
    worker_parser.add_argument("--id", default="1", help="Worker 标识")
    worker_parser.set_defaults(func=cmd_worker)

    # initdb
    init_parser = sub.add_parser("initdb", help="初始化数据库表")
    init_parser.set_defaults(func=cmd_initdb)

    # 解析
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        sys.exit(1)

    setup_logging()
    args.func(args)


if __name__ == "__main__":
    main()
