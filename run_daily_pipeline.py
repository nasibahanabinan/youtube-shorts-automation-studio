import argparse
import sys
from agents.analyzer_agent import run_analyzer_agent
from agents.config import VALID_PUBLISH_MODES, VALID_VIDEO_TYPES, get_upcoming_publish_slots, load_channel_config
from agents.editor_agent import run_editor_agent
from agents.processor_agent import run_processor_agent
from agents.publisher_agent import run_publisher_agent
from agents.research_agent import run_research_agent


def main() -> None:
    cfg = load_channel_config()

    parser = argparse.ArgumentParser(description="Multi-Agent AI YouTube Shorts Automation Studio")
    parser.add_argument("--video-type", choices=VALID_VIDEO_TYPES, default=cfg["video_type"])
    parser.add_argument("--count", type=int, default=int(cfg["videos_per_day"]))
    parser.add_argument("--publish-mode", choices=VALID_PUBLISH_MODES, default=cfg["publish_mode"])
    parser.add_argument("--dry-run", action="store_true", help="Render & QA-check without uploading to YouTube")
    args = parser.parse_args()

    cfg["video_type"] = args.video_type
    cfg["videos_per_day"] = args.count
    cfg["publish_mode"] = args.publish_mode

    slots = get_upcoming_publish_slots(
        count=args.count,
        timezone_offset_hours=cfg["timezone_offset_hours"],
        publish_slots=cfg["publish_slots"],
    )
    print(f"[Pipeline] Mode={args.video_type} | Count={args.count} | Publish={args.publish_mode} | Slots(UTC)={slots}")

    candidates = run_research_agent(needed=args.count + 1, cfg=cfg)
    if not candidates:
        print("[Pipeline] ERROR: ResearchAgent returned 0 candidates!")
        sys.exit(1)

    approved_items: list[dict] = []
    for item in candidates:
        if len(approved_items) >= args.count:
            break
        try:
            item = run_processor_agent(item, cfg=cfg)
            item = run_editor_agent(item, cfg=cfg)
            qa = run_analyzer_agent(item)
            if qa.get("approved"):
                approved_items.append(item)
            else:
                print(f"[Pipeline] Rejected {item['id']}: {qa.get('issues')}")
        except Exception as e:
            print(f"[Pipeline] Error processing {item.get('id')}: {e}")

    if not approved_items:
        print("[Pipeline] ERROR: 0 videos passed processing & QA!")
        sys.exit(1)

    uploaded = 0
    for idx, (item, slot) in enumerate(zip(approved_items, slots)):
        pub_now = (args.publish_mode == "direct_public") or (args.publish_mode == "first_now_rest_scheduled" and idx == 0)
        if args.dry_run:
            print(f"[DryRun] Would upload {item['final_path']} (direct_public={pub_now}, slot={slot})")
            uploaded += 1
        else:
            run_publisher_agent(item, publish_at_utc=None if pub_now else slot, publish_now=pub_now)
            uploaded += 1

    print(f"[Pipeline] Completed: {uploaded}/{args.count} Shorts finished!")
    if uploaded == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
