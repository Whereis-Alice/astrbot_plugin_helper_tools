"""AstrBot LLM tool definitions grouped by feature."""

from .history import (
    SearchCurrentGroupChatHistoryTool,
)
from .media import (
    Anime1UpdatesTool,
    Anime1WatchURLTool,
    PaymentQRTool,
    RandomVoiceTool,
    SteamSearchTool,
)
from .qq import (
    BotQQProfileTool,
    PokeQQUserTool,
    QQAvatarTool,
    QQGroupInfoTool,
    QQGroupMemberListTool,
    QQGroupMemberTool,
    QQProfileTool,
    SendQQProfileLikeTool,
)
from .web import (
    FindXAccountTool,
    GetXPostTool,
    GetXRecentPostsTool,
    SearchXPostsTool,
    WebBrowserTool,
)

__all__ = [
    "Anime1UpdatesTool",
    "Anime1WatchURLTool",
    "BotQQProfileTool",
    "FindXAccountTool",
    "GetXPostTool",
    "GetXRecentPostsTool",
    "PaymentQRTool",
    "PokeQQUserTool",
    "QQAvatarTool",
    "QQGroupInfoTool",
    "QQGroupMemberListTool",
    "QQGroupMemberTool",
    "QQProfileTool",
    "RandomVoiceTool",
    "SearchCurrentGroupChatHistoryTool",
    "SearchXPostsTool",
    "SendQQProfileLikeTool",
    "SteamSearchTool",
    "WebBrowserTool",
]
