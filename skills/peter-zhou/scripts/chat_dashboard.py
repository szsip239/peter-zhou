#!/usr/bin/env python3
"""Render Peter Zhou's live learning state as compact Agent-chat Markdown."""

from __future__ import annotations

import argparse
from datetime import datetime
import html
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from knowledge_overview import overview_report
from learning_access import dashboard_status as learning_access_dashboard_status
from validate_record import ValidationError


MINECRAFT_TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "minecraft-dashboard.html"

SUBJECT_PRESENTATION = {
    "math": ("📐", "数学"),
    "physics": ("⚙️", "物理"),
    "chemistry": ("🧪", "化学"),
    "english": ("🔤", "英语"),
    "chinese": ("📖", "语文"),
    "history": ("🏺", "历史"),
    "politics": ("🏛️", "道法"),
    "biology": ("🧬", "生物"),
    "geography": ("🌏", "地理"),
    "unknown": ("❓", "未分类"),
}

SUBJECT_WORLDS = {
    "math": ("数学红石矿区", "#bd3f35", "#f1b84b"),
    "physics": ("物理动力工坊", "#3c6f94", "#7ec4df"),
    "chemistry": ("化学药水工坊", "#6c4e9a", "#b99ada"),
    "english": ("英语传送门图书馆", "#296b72", "#72c4bd"),
    "chinese": ("语文竹林书院", "#397949", "#8ccf76"),
    "history": ("历史遗迹谷", "#8b5d37", "#d5a35f"),
    "politics": ("道法村民大厅", "#925235", "#db8c59"),
    "biology": ("生物森林实验室", "#34764d", "#78ba67"),
    "geography": ("地理世界地图站", "#346a91", "#76b6d8"),
    "unknown": ("待勘探区域", "#636b62", "#aeb5aa"),
}


def subject_title(subject: str) -> str:
    icon, label = SUBJECT_PRESENTATION.get(subject, ("📚", subject))
    return f"{icon} {label}"


def progress_bar(progress: float) -> str:
    completed = max(0, min(10, round(progress * 10)))
    return "█" * completed + "░" * (10 - completed)


def existing_asset(data_dir: Path, ref: Any) -> Path | None:
    if not isinstance(ref, str) or not ref.strip():
        return None
    data_root = data_dir.resolve()
    target = (data_dir / ref).resolve()
    if not target.is_relative_to(data_root):
        return None
    return target if target.is_file() else None


def discover_knowledge_modules(data_dir: Path) -> list[dict[str, str]]:
    modules: list[dict[str, str]] = []
    module_root = data_dir / "knowledge-modules"
    for metadata_path in module_root.glob("*/topic-*/courseware-metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(metadata, dict) or metadata.get("status") != "rendered_and_validated":
            continue
        required = ("module_id", "subject", "system_topic", "html_ref", "generated_at")
        if any(
            not isinstance(metadata.get(field), str) or not metadata[field].strip()
            for field in required
        ):
            continue
        html_path = existing_asset(data_dir, metadata["html_ref"])
        expected_html_path = (metadata_path.parent / "courseware.html").resolve()
        if (
            html_path is None
            or html_path != expected_html_path
            or metadata["subject"] != metadata_path.parent.parent.name
        ):
            continue
        modules.append(
            {
                "module_id": metadata["module_id"],
                "subject": metadata["subject"],
                "system_topic": metadata["system_topic"],
                "generated_at": metadata["generated_at"],
                "html_ref": metadata["html_ref"],
                "path": str(html_path),
                "status": metadata["status"],
                "storage_scope": "runtime_data",
            }
        )
    return sorted(
        modules,
        key=lambda item: (item["generated_at"], item["module_id"]),
        reverse=True,
    )


def dashboard_links(data_dir: Path, overview: dict[str, Any]) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for paper in overview["recent_correction_papers"]:
        target = existing_asset(data_dir, paper.get("output_pdf_ref"))
        if target:
            links.append(
                {
                    "label": f"打开最近订正卷 {paper['correction_paper_id']}",
                    "path": str(target),
                }
            )
            break
    for item in overview["knowledge_page_recommendations"]:
        target = existing_asset(data_dir, item.get("html_ref"))
        if target:
            links.append({"label": f"复习：{item['tag']}", "path": str(target)})
        if len(links) >= 3:
            break
    return links


def prepared_pending_manifests(
    data_dir: Path, sources: list[dict[str, Any]]
) -> list[Path]:
    paths: list[Path] = []
    pending = sorted(
        (source for source in sources if source.get("status") == "new"),
        key=lambda source: (
            str(source.get("paper_date", "")),
            str(source.get("file_name", "")),
        ),
    )
    for source in pending:
        paper_id = source.get("paper_id")
        if not isinstance(paper_id, str) or not paper_id:
            return []
        path = data_dir / "source-manifests" / f"{paper_id}.json"
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if (
            not isinstance(manifest, dict)
            or manifest.get("paper_id") != paper_id
            or manifest.get("source_file_name") != source.get("file_name")
        ):
            return []
        paths.append(path.resolve())
    return paths


def dashboard_actions(
    data_dir: Path,
    overview: dict[str, Any],
    pending_intake: int,
    pending_reviews: int,
    profile_exists: bool,
    pending_manifest_paths: list[Path],
) -> list[dict[str, Any]]:
    resolved_data_dir = str(data_dir.resolve())
    workflow_script = "skills/peter-zhou/scripts/workflow.py"

    def workflow_action(
        action_id: str,
        icon: str,
        label: str,
        prompt: str,
        workflow_kind: str,
        extra_argv: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "action_id": action_id,
            "icon": icon,
            "label": label,
            "prompt": prompt,
            "workflow_kind": workflow_kind,
            "execution": {
                "kind": "workflow",
                "argv": [
                    "python3",
                    workflow_script,
                    "start",
                    "--data-dir",
                    resolved_data_dir,
                    "--kind",
                    workflow_kind,
                    *(extra_argv or []),
                    "--json",
                ],
            },
        }

    def script_action(
        action_id: str,
        icon: str,
        label: str,
        prompt: str,
        argv: list[str],
    ) -> dict[str, Any]:
        return {
            "action_id": action_id,
            "icon": icon,
            "label": label,
            "prompt": prompt,
            "workflow_kind": None,
            "execution": {"kind": "script", "argv": argv},
        }

    def subskill_action(
        action_id: str,
        icon: str,
        label: str,
        prompt: str,
        subskill: str,
        operation: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "action_id": action_id,
            "icon": icon,
            "label": label,
            "prompt": prompt,
            "workflow_kind": None,
            "execution": {
                "kind": "subskill",
                "subskill": subskill,
                "operation": operation,
                "arguments": arguments,
            },
        }

    actions: list[dict[str, Any]] = []
    if pending_intake and len(pending_manifest_paths) == pending_intake:
        manifest_argv = [
            value
            for path in pending_manifest_paths
            for value in ("--source-manifest", str(path))
        ]
        actions.append(
            workflow_action(
                "process_pending_sources",
                "📥",
                "处理待入库试卷",
                "处理当前待入库试卷",
                "paper_recognition_batch",
                manifest_argv,
            )
        )
    elif pending_intake:
        actions.append(
            subskill_action(
                "process_pending_sources",
                "📥",
                "处理待入库试卷",
                "处理当前待入库试卷",
                "recognition",
                "process_pending_sources",
                {"data_dir": resolved_data_dir},
            )
        )
    else:
        actions.append(
            script_action(
                "refresh_sources",
                "🔄",
                "检查待入库试卷",
                "检查来源文件夹中的待入库试卷",
                [
                    "python3",
                    "skills/peter-zhou/scripts/runtime_config.py",
                    "refresh",
                    "--json",
                ],
            )
        )
    if pending_reviews:
        actions.append(
            subskill_action(
                "review_pending_sources",
                "✅",
                "审核待确认试卷",
                "审核待确认试卷",
                "mistake-bank",
                "review_pending_sources",
                {"data_dir": resolved_data_dir},
            )
        )
    if overview["unmastered_wrong_count"]:
        actions.extend(
            [
                workflow_action(
                    "generate_correction_paper",
                    "📝",
                    "生成订正卷",
                    "按掌握度从低到高生成订正卷",
                    "correction_paper",
                ),
                workflow_action(
                    "start_chat_review",
                    "⏱",
                    "今日 10 分钟复习",
                    "开始今日 10 分钟对话订正",
                    "agent_chat_review",
                ),
            ]
        )
        if overview["correction_candidates"]:
            wrong_question_id = overview["correction_candidates"][0]["wrong_question_id"]
            actions.append(
                workflow_action(
                    "explain_priority_mistake",
                    "🧠",
                    "讲解一道错题",
                    "讲解一道优先级最高的错题",
                    "mistake_explanation",
                    ["--wrong-question-id", wrong_question_id],
                )
            )
        if overview["weak_tags"]:
            weakest = overview["weak_tags"][0]
            actions.append(
                subskill_action(
                    "learn_weakest_topic",
                    "🧩",
                    f"学习最弱知识点：{weakest['tag']}",
                    f"系统学习{weakest['subject']}的{weakest['tag']}",
                    "knowledge-learning",
                    "build_or_reuse_courseware",
                    {
                        "data_dir": resolved_data_dir,
                        "subject": weakest["subject"],
                        "system_topic": weakest["tag"],
                    },
                )
            )
    if pending_intake or not overview["recent_sources"]:
        actions.append(
            subskill_action(
                "recognize_new_sources",
                "📷",
                "识别新试卷",
                "扫描并识别新试卷",
                "recognition",
                "refresh_and_process_sources",
                {"data_dir": resolved_data_dir},
            )
        )
    if not profile_exists:
        actions.append(
            script_action(
                "initialize_learning_profile",
                "🪪",
                "初始化学习档案",
                "初始化我的学习档案",
                [
                    "python3",
                    "skills/peter-zhou/scripts/learning_profile.py",
                    "interview-prompt",
                    "--json",
                ],
            )
        )
    actions.append(
        script_action(
            "show_full_overview",
            "📊",
            "查看完整统计",
            "查看完整错题统计",
            [
                "python3",
                "skills/peter-zhou/scripts/knowledge_overview.py",
                "overview",
                "--data-dir",
                resolved_data_dir,
                "--json",
            ],
        )
    )
    return actions[:6]


def build_dashboard(data_dir: Path, top_n: int, at: str = "") -> dict[str, Any]:
    overview = overview_report(data_dir, top_n)
    knowledge_modules = discover_knowledge_modules(data_dir)
    pending_manifest_paths = prepared_pending_manifests(
        data_dir, overview["recent_sources"]
    )
    status_counts = Counter(
        str(item.get("status", "unknown")) for item in overview["recent_sources"]
    )
    pending_intake = status_counts["new"]
    pending_reviews = status_counts["processed"]
    return {
        "schema_version": "peter_zhou_chat_dashboard.v1",
        "overview": overview,
        "paper_count": len(overview["recent_sources"]),
        "pending_intake_count": pending_intake,
        "pending_review_count": pending_reviews,
        "failed_source_count": status_counts["failed"],
        "source_status_counts": dict(sorted(status_counts.items())),
        "profile_exists": (data_dir / "learning-profile.json").is_file(),
        "knowledge_module_count": len(knowledge_modules),
        "knowledge_modules": knowledge_modules,
        "links": dashboard_links(data_dir, overview),
        "actions": dashboard_actions(
            data_dir,
            overview,
            pending_intake,
            pending_reviews,
            (data_dir / "learning-profile.json").is_file(),
            pending_manifest_paths,
        ),
        "learning_access": learning_access_dashboard_status(
            data_dir,
            at or datetime.now().astimezone().isoformat(timespec="seconds"),
        ),
    }


def render_dashboard_markdown(dashboard: dict[str, Any]) -> str:
    overview = dashboard["overview"]
    total = overview["total_wrong_count"]
    mastered = overview["mastered_wrong_count"]
    total_mastery_score = overview["total_mastery_score"]
    unmastered = overview["unmastered_wrong_count"]
    progress = overview["learning_progress"]
    percent = round(progress * 100)
    lines = [
        "## 🧭 Peter Zhou 学习驾驶舱",
        "",
        (
            f"错题 **{total}** · 已掌握 **{mastered}** "
            f"· 掌握总分 **{total_mastery_score:g}** · 待掌握 **{unmastered}** "
            f"· 学习进度 **{percent}%**"
        ),
        f"`{progress_bar(progress)}` {percent}%",
        (
            f"📄 试卷 **{dashboard['paper_count']}** · "
            f"📥 待入库 **{dashboard['pending_intake_count']}** · "
            f"✅ 待审核 **{dashboard['pending_review_count']}** · "
            f"🧠 课程 **{dashboard['knowledge_module_count']}**"
            + (
                f" · 🔁 再次订正 **{overview['repeat_correction_count']}**"
                if overview["repeat_correction_count"]
                else ""
            )
            + (
                f" · ⚠️ 待重试 **{dashboard['failed_source_count']}**"
                if dashboard["failed_source_count"]
                else ""
            )
        ),
    ]

    access = dashboard.get("learning_access", {})
    if access.get("status") == "configured":
        verified_labels = {
            "locked": "阻断中",
            "unlocked": "已开放",
            "unknown": "未验证",
        }
        lines.append(
            f"🌐 今日解锁进度 **{access['daily_mastery_delta']:g}/"
            f"{access['daily_mastery_threshold']:g}** · 还差 "
            f"**{access['remaining_points']:g}** 分 · 上次验证 "
            f"**{verified_labels[access['last_verified_state']]}**"
        )

    if total == 0:
        lines.extend(["", "> 🌱 错题库还是空的。先导入一份试卷，Peter Zhou 才能开始诊断和规划。"])
    else:
        subject_items = []
        for subject, counts in sorted(
            overview["subjects"].items(),
            key=lambda item: (-item[1]["wrong_count"], item[0]),
        ):
            subject_items.append(
                f"{subject_title(subject)} **{counts['wrong_count']}**"
                f"（掌握 {counts['mastered_count']}）"
            )
        lines.extend(["", "### 📚 学科分布", " · ".join(subject_items)])

        if overview["weak_tags"]:
            lines.extend(["", "### 🔥 当前薄弱点"])
            for index, item in enumerate(overview["weak_tags"], start=1):
                lines.append(
                    f"{index}. **{item['tag']}** · {subject_title(item['subject'])} "
                    f"· 未掌握 {item['unmastered_count']} 题 · 掌握度 {round(item['tag_mastery'] * 100)}%"
                )

    if dashboard["pending_review_count"]:
        lines.extend(
            [
                "",
                f"> 📥 待审核试卷 **{dashboard['pending_review_count']}** 份。审核不是入库前置条件，但能修正误识别。",
            ]
        )

    if dashboard["knowledge_modules"]:
        lines.extend(["", "### 🧠 已归档课程"])
        for item in dashboard["knowledge_modules"][:3]:
            lines.append(
                f"- [系统学习：{item['system_topic']}]({item['path']}) · "
                f"{subject_title(item['subject'])}"
            )

    if dashboard["links"]:
        lines.extend(["", "### 📎 最近资产"])
        lines.extend(f"- [{item['label']}]({item['path']})" for item in dashboard["links"])

    lines.extend(["", "### ⚡ 常用操作"])
    for index, action in enumerate(dashboard["actions"], start=1):
        lines.append(f"{index}. {action['icon']} {action['label']}")
    lines.extend(["", "回复编号或直接说出操作，例如：`生成数学订正卷`。"])
    return "\n".join(lines) + "\n"


def world_title(subject: str) -> str:
    return SUBJECT_WORLDS.get(subject, (f"{subject} 勘探区", "#496c57", "#86ad78"))[0]


def subject_worlds_markup(overview: dict[str, Any]) -> str:
    rows = sorted(
        overview["subjects"].items(),
        key=lambda item: (-item[1]["wrong_count"], item[0]),
    )
    markup = []
    for index, (subject, counts) in enumerate(rows):
        wrong_count = counts["wrong_count"]
        mastered_count = counts["mastered_count"]
        progress = mastered_count / wrong_count if wrong_count else 0
        percent = round(progress * 100)
        repaired_blocks = min(16, round(progress * 16))
        if mastered_count and not repaired_blocks:
            repaired_blocks = 1
        blocks = "".join(
            f'<span class="world-block{" is-repaired" if block < repaired_blocks else ""}" aria-hidden="true"></span>'
            for block in range(16)
        )
        icon, label = SUBJECT_PRESENTATION.get(subject, ("📚", subject))
        title, deep, light = SUBJECT_WORLDS.get(
            subject,
            (f"{label}勘探区", "#496c57", "#86ad78"),
        )
        markup.append(
            f"""
            <button class="world-zone{' is-selected' if index == 0 else ''}" type="button"
              style="--zone-deep:{deep};--zone-light:{light}"
              data-world-zone data-subject="{html.escape(subject)}"
              data-title="{html.escape(title)}" data-icon="{html.escape(icon)}"
              data-wrong="{wrong_count}" data-mastered="{mastered_count}"
              data-unmastered="{counts['unmastered_count']}" data-progress="{percent}">
              <span class="zone-heading"><span aria-hidden="true">{icon}</span><strong>{html.escape(title)}</strong></span>
              <span class="block-structure" aria-label="{label}已修复 {percent}%">{blocks}</span>
              <span class="zone-status">修复 {mastered_count}/{wrong_count}<span>{percent}%</span></span>
            </button>
            """
        )
    return "".join(markup) or (
        '<div class="empty-world"><strong>这里还是一片新大陆</strong>'
        '<span>先让 Agent 识别一份试卷，学科区域就会出现。</span></div>'
    )


def weak_tags_markup(overview: dict[str, Any]) -> str:
    rows = []
    for item in overview["weak_tags"]:
        icon, label = SUBJECT_PRESENTATION.get(item["subject"], ("📚", item["subject"]))
        rows.append(
            f"""
            <li>
              <span class="notice-rank">{len(rows) + 1}</span>
              <span><strong>{html.escape(item['tag'])}</strong><small>{icon} {label} · 待修复 {item['unmastered_count']} 题</small></span>
              <span class="notice-progress">{round(item['tag_mastery'] * 100)}%</span>
            </li>
            """
        )
    return "".join(rows) or '<li class="empty-list">暂时没有薄弱知识点。</li>'


def adventure_actions(dashboard: dict[str, Any]) -> list[dict[str, Any]]:
    preferred = ("今日 10 分钟复习", "生成订正卷", "讲解一道错题", "学习最弱知识点")
    selected = [
        action
        for label in preferred
        for action in dashboard["actions"]
        if label in action["label"]
    ]
    for action in dashboard["actions"]:
        if action not in selected:
            selected.append(action)
    return selected


def adventure_markup(dashboard: dict[str, Any]) -> str:
    rows = []
    for index, action in enumerate(adventure_actions(dashboard), start=1):
        rows.append(
            f"""
            <li>
              <span class="quest-index">{index}</span>
              <span class="quest-copy"><strong>{action['icon']} {html.escape(action['label'])}</strong><small>由 Agent 执行并回写学习记录</small></span>
              <button class="copy-command" type="button"
                data-action-id="{html.escape(action['action_id'], quote=True)}"
                data-copy-prompt="{html.escape(action['prompt'], quote=True)}">复制指令</button>
            </li>
            """
        )
    return "".join(rows)


def archive_markup(dashboard: dict[str, Any]) -> str:
    rows = []
    for module in dashboard["knowledge_modules"][:4]:
        rows.append(
            f'<a class="archive-link" href="{Path(module["path"]).resolve().as_uri()}">'
            f'<span>🧠</span><strong>{html.escape(module["system_topic"])}</strong>'
            f'<small>{html.escape(subject_title(module["subject"]))} · 已校验课程</small></a>'
        )
    for item in dashboard["links"]:
        path = Path(item["path"]).resolve()
        if path.is_file():
            rows.append(
                f'<a class="archive-link" href="{path.as_uri()}">'
                f'<span>📄</span><strong>{html.escape(item["label"])}</strong>'
                '<small>本地已归档资产</small></a>'
            )
    return "".join(rows[:5]) or '<p class="empty-list">还没有可进入的课程或试卷。</p>'


def render_minecraft_dashboard_html(dashboard: dict[str, Any]) -> str:
    template = MINECRAFT_TEMPLATE_PATH.read_text(encoding="utf-8")
    overview = dashboard["overview"]
    total = overview["total_wrong_count"]
    mastered = overview["mastered_wrong_count"]
    total_mastery_score = overview["total_mastery_score"]
    unmastered = overview["unmastered_wrong_count"]
    percent = round(overview["learning_progress"] * 100)
    next_milestone = ((mastered // 3) + 1) * 3
    remaining = next_milestone - mastered
    reward_names = ("点亮红石灯塔", "解锁小黑补给箱", "修复知识传送门", "升起学科旗帜")
    reward_name = reward_names[(next_milestone // 3 - 1) % len(reward_names)]
    access = dashboard.get("learning_access", {})
    access_summary = ""
    if access.get("status") == "configured":
        state_label = {
            "locked": "阻断中",
            "unlocked": "已开放",
            "unknown": "未验证",
        }[access["last_verified_state"]]
        access_summary = (
            f"<span>今日解锁 {access['daily_mastery_delta']:g}/"
            f"{access['daily_mastery_threshold']:g}</span>"
            f"<span>网络状态 {state_label}</span>"
        )
    replacements = {
        "{{total_wrong}}": str(total),
        "{{mastered_wrong}}": str(mastered),
        "{{total_mastery_score}}": f"{total_mastery_score:g}",
        "{{learning_access_summary}}": access_summary,
        "{{unmastered_wrong}}": str(unmastered),
        "{{repeat_correction}}": str(overview["repeat_correction_count"]),
        "{{progress_percent}}": str(percent),
        "{{paper_count}}": str(dashboard["paper_count"]),
        "{{pending_intake}}": str(dashboard["pending_intake_count"]),
        "{{pending_review}}": str(dashboard["pending_review_count"]),
        "{{course_count}}": str(dashboard["knowledge_module_count"]),
        "{{reward_remaining}}": str(remaining),
        "{{reward_name}}": html.escape(reward_name),
        "{{subject_worlds}}": subject_worlds_markup(overview),
        "{{weak_tags}}": weak_tags_markup(overview),
        "{{adventure_actions}}": adventure_markup(dashboard),
        "{{archives}}": archive_markup(dashboard),
    }
    markup = template
    for placeholder, value in replacements.items():
        markup = markup.replace(placeholder, value)
    if "{{" in markup or "}}" in markup:
        raise ValidationError("minecraft dashboard contains unresolved placeholders")
    return markup


def write_minecraft_dashboard(dashboard: dict[str, Any], output_path: Path) -> Path:
    target = output_path.expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_minecraft_dashboard_html(dashboard), encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Peter Zhou Agent-chat dashboard.")
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--top-n", type=int, default=3)
    parser.add_argument("--at", default="")
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--minecraft-html",
        type=Path,
        help="write a read-only Minecraft knowledge-world dashboard HTML",
    )
    args = parser.parse_args()
    try:
        dashboard = build_dashboard(args.data_dir, args.top_n, args.at)
    except ValidationError as exc:
        print(f"chat-dashboard: {exc}", file=sys.stderr)
        return 1
    if args.minecraft_html:
        output_path = write_minecraft_dashboard(dashboard, args.minecraft_html)
        print(output_path)
    elif args.json:
        print(
            json.dumps(
                {**dashboard, "markdown": render_dashboard_markdown(dashboard)},
                ensure_ascii=False,
            )
        )
    else:
        print(render_dashboard_markdown(dashboard), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
