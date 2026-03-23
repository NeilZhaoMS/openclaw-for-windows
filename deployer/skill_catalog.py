"""Bundled skill catalog for the OpenClaw deployer.

Each entry maps a skill directory name → metadata dict.
The ``platform`` list marks which operating systems a skill supports.

Platform rule
-------------
platform=["windows", ...] when the skill:
  • has a working implementation on Windows (native or via standard tooling), OR
  • is a web/API-based service accessible from any OS.
"""

from __future__ import annotations
from typing import TypedDict


class SkillInfo(TypedDict):
    description: str
    platform: list[str]  # e.g. ["windows"], ["macos"], ["windows", "macos", "linux"]


# Complete catalog of the 52 bundled skills shipped with OpenClaw.
# Keep alphabetically sorted by key.
SKILL_CATALOG: dict[str, SkillInfo] = {
    "1password":          {"description": "1Password 密码管理集成",               "platform": ["windows", "macos", "linux"]},
    "apple-notes":        {"description": "Apple 备忘录管理",                     "platform": ["macos"]},
    "apple-reminders":    {"description": "Apple 提醒事项管理",                   "platform": ["macos"]},
    "bear-notes":         {"description": "Bear 笔记管理（需 API 密钥）",         "platform": ["macos"]},
    "blogwatcher":        {"description": "博客和 RSS 订阅监控",                  "platform": ["windows", "macos", "linux"]},
    "blucli":             {"description": "BluOS 音响控制",                       "platform": ["windows", "macos", "linux"]},
    "bluebubbles":        {"description": "iMessage 集成（需 API 密钥）",         "platform": ["windows", "macos", "linux"]},
    "camsnap":            {"description": "RTSP/ONVIF 摄像头抓帧",               "platform": ["windows", "macos", "linux"]},
    "canvas":             {"description": "HTML 内容展示到 OpenClaw 节点",        "platform": ["windows", "macos", "linux"]},
    "clawhub":            {"description": "搜索安装 AgentSkill 市场技能",         "platform": ["windows", "macos", "linux"]},
    "coding-agent":       {"description": "委派编码任务给子代理",                 "platform": ["windows", "macos", "linux"]},
    "discord":            {"description": "Discord 消息操作（需 API 密钥）",      "platform": ["windows", "macos", "linux"]},
    "eightctl":           {"description": "Eight Sleep 床垫控制（需 API 密钥）",  "platform": ["windows", "macos", "linux"]},
    "gemini":             {"description": "Google Gemini AI（需 API 密钥）",      "platform": ["windows", "macos", "linux"]},
    "gh-issues":          {"description": "GitHub Issue 修复代理（需 Token）",    "platform": ["windows", "macos", "linux"]},
    "gifgrep":            {"description": "GIF 搜索工具（需 API 密钥）",          "platform": ["windows", "macos", "linux"]},
    "github":             {"description": "GitHub CLI 操作（需 Token）",          "platform": ["windows", "macos", "linux"]},
    "gog":                {"description": "Google Workspace 集成（需 API 密钥）", "platform": ["windows", "macos", "linux"]},
    "goplaces":           {"description": "Google Places API（需 API 密钥）",     "platform": ["windows", "macos", "linux"]},
    "healthcheck":        {"description": "主机安全加固与风险配置",               "platform": ["windows", "macos", "linux"]},
    "himalaya":           {"description": "CLI 邮件客户端（需 IMAP 配置）",       "platform": ["windows", "macos", "linux"]},
    "imsg":               {"description": "iMessage/SMS 收发",                    "platform": ["macos"]},
    "mcporter":           {"description": "MCP 服务器管理",                       "platform": ["windows", "macos", "linux"]},
    "model-usage":        {"description": "模型用量与成本统计",                   "platform": ["windows", "macos", "linux"]},
    "nano-banana-pro":    {"description": "Gemini 图像生成（需 API 密钥）",       "platform": ["windows", "macos", "linux"]},
    "nano-pdf":           {"description": "自然语言编辑 PDF",                     "platform": ["windows", "macos", "linux"]},
    "notion":             {"description": "Notion 页面与数据库（需 API 密钥）",   "platform": ["windows", "macos", "linux"]},
    "obsidian":           {"description": "Obsidian 笔记库管理",                  "platform": ["windows", "macos", "linux"]},
    "openai-image-gen":   {"description": "OpenAI 图像生成（需 API 密钥）",       "platform": ["windows", "macos", "linux"]},
    "openai-whisper":     {"description": "本地语音转文字（离线）",               "platform": ["windows", "macos", "linux"]},
    "openai-whisper-api": {"description": "OpenAI 语音转文字 API",               "platform": ["windows", "macos", "linux"]},
    "openhue":            {"description": "Philips Hue 灯光控制",                "platform": ["windows", "macos", "linux"]},
    "oracle":             {"description": "AI 代码分析最佳实践",                  "platform": ["windows", "macos", "linux"]},
    "ordercli":           {"description": "Foodora 订单查询（需 API 密钥）",      "platform": ["windows", "macos", "linux"]},
    "peekaboo":           {"description": "macOS UI 自动化与截图",               "platform": ["macos"]},
    "sag":                {"description": "ElevenLabs TTS（需 API 密钥）",       "platform": ["windows", "macos", "linux"]},
    "session-logs":       {"description": "搜索分析会话日志",                     "platform": ["windows", "macos", "linux"]},
    "sherpa-onnx-tts":    {"description": "本地文本转语音（离线）",               "platform": ["windows", "macos", "linux"]},
    "skill-creator":      {"description": "创建和编辑 AgentSkill",               "platform": ["windows", "macos", "linux"]},
    "slack":              {"description": "Slack 消息管理（需 API 密钥）",        "platform": ["windows", "macos", "linux"]},
    "songsee":            {"description": "音频频谱可视化",                       "platform": ["windows", "macos", "linux"]},
    "sonoscli":           {"description": "Sonos 音响控制",                       "platform": ["windows", "macos", "linux"]},
    "spotify-player":     {"description": "Spotify 播放控制（需 API 密钥）",      "platform": ["windows", "macos", "linux"]},
    "summarize":          {"description": "URL/播客/文件摘要（需 API 密钥）",     "platform": ["windows", "macos", "linux"]},
    "things-mac":         {"description": "Things 3 任务管理（需 API 密钥）",     "platform": ["macos"]},
    "tmux":               {"description": "tmux 会话远程控制",                    "platform": ["windows", "macos", "linux"]},
    "trello":             {"description": "Trello 看板管理（需 API 密钥）",       "platform": ["windows", "macos", "linux"]},
    "video-frames":       {"description": "视频帧提取（ffmpeg）",                 "platform": ["windows", "macos", "linux"]},
    "voice-call":         {"description": "语音通话（需 API 密钥）",              "platform": ["windows", "macos", "linux"]},
    "wacli":              {"description": "WhatsApp 消息收发",                    "platform": ["windows", "macos", "linux"]},
    "weather":            {"description": "天气查询（wttr.in/Open-Meteo）",       "platform": ["windows", "macos", "linux"]},
    "xurl":               {"description": "X (Twitter) API 客户端（需 API 密钥）","platform": ["windows", "macos", "linux"]},
}

# Catalog of known managed/workspace skills.
# Skills installed to ~/.agents/skills/ that appear here get platform metadata.
# Skills NOT in this catalog are treated as unknown and disabled by default.
MANAGED_SKILL_CATALOG: dict[str, SkillInfo] = {
    # "microsoft-speedbird":        {"description": "Microsoft Speedbird 内部技能",                              "platform": ["windows"]},
    "microsoft-workiq":           {"description": "Microsoft 365 搜索与交互（邮件/文件/聊天/日历/人员）via WorkIQ MCP", "platform": ["windows", "macos", "linux"]},
    "playwright-browser":         {"description": "本地浏览器自动化控制（默认 Edge，导航/截图/表单/数据提取）via Playwright",  "platform": ["windows", "macos", "linux"]},
    "excel-xlsx":                 {"description": "Microsoft Excel 工作簿创建与编辑",                            "platform": ["windows"]},
    "powerpoint-pptx":            {"description": "Microsoft PowerPoint 演示文稿创建与编辑",                     "platform": ["windows"]},
    "word-docx":                  {"description": "Microsoft Word 文档创建与编辑",                               "platform": ["windows"]},
    "web-search":                 {"description": "Bing 网页搜索（无需 API 密钥，通过 Edge 浏览器）",            "platform": ["windows"]},
    "image-search":               {"description": "Bing 图片搜索（无需 API 密钥，通过 Edge 浏览器）",            "platform": ["windows"]},
    "video-search":               {"description": "Bing 视频搜索（无需 API 密钥，通过 Edge 浏览器）",            "platform": ["windows"]},
}


def get_windows_skills() -> list[str]:
    """Return sorted list of skill names that support Windows."""
    return sorted(k for k, v in SKILL_CATALOG.items() if "windows" in v["platform"])


def get_windows_managed_skills() -> list[str]:
    """Return sorted list of managed skill names that support Windows."""
    return sorted(k for k, v in MANAGED_SKILL_CATALOG.items() if "windows" in v["platform"])


def get_all_skill_names() -> list[str]:
    """Return all skill names sorted alphabetically."""
    return sorted(SKILL_CATALOG.keys())


def export_catalog_json() -> dict[str, dict]:
    """Return the full catalog as a JSON-serializable dict."""
    return {k: dict(v) for k, v in SKILL_CATALOG.items()}


def get_all_managed_skill_names() -> list[str]:
    """Return all managed skill names sorted alphabetically."""
    return sorted(MANAGED_SKILL_CATALOG.keys())


def export_managed_catalog_json() -> dict[str, dict]:
    """Return the managed skill catalog as a JSON-serializable dict."""
    return {k: dict(v) for k, v in MANAGED_SKILL_CATALOG.items()}
