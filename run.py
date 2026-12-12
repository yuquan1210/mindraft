import argparse

from filelock import Timeout

from scripts.utils import (
    load_config,
    get_process_lock,
    setup_logging,
    migrate_legacy_analysis_state,
)


def main():
    parser = argparse.ArgumentParser(description="Mindraft")
    parser.add_argument("--analyze", action="store_true",
                        help="执行全部 AI 分析（处理新笔记 + 生成 dashboard 数据），不启动服务")
    parser.add_argument("--dashboard", action="store_true",
                        help="只启动 dashboard 服务并打开浏览器，不做任何分析")
    parser.add_argument("--reset-world", action="store_true",
                        help="清空像素世界的场景状态和历史，供下一次分析重新生成")
    parser.add_argument("--rebuild", action="store_true",
                        help="清空分析结果（含像素世界状态），从头重新分析")
    parser.add_argument("--dry-run", action="store_true",
                        help="调用 LLM 但不写入任何业务状态文件、不启动服务")
    parser.add_argument("--refresh-note", metavar="FILENAME",
                        help="仅刷新指定原笔记的单文件产物和 Dashboard 笔记数据")
    parser.add_argument("--summarize-url", nargs=2, metavar=("FILENAME", "URL"),
                        help="为指定原笔记中的一个网页生成摘要，写入单文件产物")
    args = parser.parse_args()

    if args.reset_world and any((args.analyze, args.dashboard, args.rebuild, args.dry_run,
                                 args.refresh_note is not None, args.summarize_url)):
        parser.error("--reset-world 只能单独使用")
    if args.refresh_note is not None and (args.dashboard or args.rebuild):
        parser.error("--refresh-note 不能与 --dashboard / --rebuild 同时使用")
    if args.summarize_url and (args.analyze or args.dashboard or args.rebuild or args.refresh_note):
        parser.error("--summarize-url 只能单独使用或与 --dry-run 同时使用")
    if args.dashboard and (args.dry_run or args.analyze):
        parser.error("--dashboard 不能与 --dry-run / --analyze 同时使用")
    if args.rebuild and args.dry_run:
        parser.error("--rebuild 会删除文件，不能与 --dry-run 同时使用")
    if args.rebuild and args.dashboard:
        parser.error("--rebuild 会做全部分析，不能与 --dashboard 同时使用")

    config = load_config()

    # Display-only mode must not migrate or change analysis state.
    if args.dashboard:
        from scripts.serve import start_server

        setup_logging(config)
        start_server(config, open_browser=True)
        return

    lock = get_process_lock()
    try:
        with lock:
            # Acquire before every mutation, including rebuild, migration and logs.
            removed = []
            if args.rebuild:
                from scripts.utils import reset_analysis_state

                removed = reset_analysis_state(config)
            logger = setup_logging(config)
            logger.info("Mindraft 启动 | dry_run=%s", args.dry_run)
            if args.reset_world:
                from scripts.utils import reset_world_state

                reset_world_state(config)
                logger.info("像素世界已重置，下次分析将根据现有记忆生成新场景")
                return
            if args.summarize_url:
                from scripts.url_summaries import summarize_url

                try:
                    summarize_url(config, *args.summarize_url, dry_run=args.dry_run)
                except (ValueError, OSError) as exc:
                    logger.error("%s", exc)
                    raise SystemExit(1) from exc
                return
            if args.refresh_note is not None:
                from scripts.analyze import export_note_data
                from scripts.process_notes import NoteRefreshError, refresh_note
                from scripts.related_notes import refresh_obsidian_links

                try:
                    memory = refresh_note(config, args.refresh_note, dry_run=args.dry_run)
                    if not args.dry_run:
                        refresh_obsidian_links(config)
                        export_note_data(config, memory)
                except (NoteRefreshError, OSError) as exc:
                    logger.error("%s", exc)
                    raise SystemExit(1) from exc
                return
            if not args.dry_run:
                migrate_legacy_analysis_state(config)
            for path in removed:
                logger.info("--rebuild：已清空 %s", path)

            from scripts.process_notes import process_new_notes
            from scripts.analyze import generate_dashboard_data
            from scripts.related_notes import generate_related_notes
            from scripts.scene import generate_scene

            memory = process_new_notes(config, dry_run=args.dry_run)
            generate_dashboard_data(config, dry_run=args.dry_run, memory=memory)
            generate_related_notes(config, dry_run=args.dry_run)
            generate_scene(config, memory, dry_run=args.dry_run)
            if args.dry_run:
                logger.info("Dry-run 完成")
                return
    except Timeout:
        import logging

        logging.getLogger("mindraft").error("另一个 Mindraft 实例正在运行，请等待其完成后再试")
        raise SystemExit(1)

    # --analyze：只做 AI 分析，不启动服务
    if args.analyze:
        return

    # 默认：完整流程，分析完成后启动 dashboard 服务并打开浏览器
    # 注意：服务在进程锁之外启动，避免服务运行期间长期占用 .mindraft.lock
    from scripts.serve import start_server

    start_server(config, open_browser=True)


if __name__ == "__main__":
    main()
