# AstrBot 辅助工具合集

<img src="logo.png" alt="辅助工具合集" width="104">

给 AstrBot 添一组日常实用能力：QQ 资料查询、随机语音、群聊回顾、防撤回、壁纸图库，以及网页、X/Twitter 和 Steam 查询。可以发命令，也可以让当前人格按需调用工具。

## 安装

在 AstrBot 的插件管理页选择「从链接安装」，填入：

```text
https://github.com/Whereis-Alice/astrbot_plugin_helper_tools
```

安装后重载插件，在插件详情页打开「辅助工具控制台」。这里可以开关模块、修改配置、管理壁纸和查看运行记录，不需要另开端口或单独登录。

需要 AstrBot `>=4.16,<5`。QQ 专属功能主要面向 OneBot v11；QQ 官方机器人能用的功能见[平台兼容说明](docs/PLATFORMS.md)。

## 先用起来

1. 进入控制台，按需开启模块。防撤回、群聊历史、X/Twitter、网页浏览、点赞和戳一戳默认关闭。
2. 用 `/qq_avatar` 测试 QQ 头像查询。本文用 `/` 举例；你的 AstrBot 前缀不同，请换成实际前缀。
3. 要用随机语音，先把音频放入插件数据目录下的 `voice_library` 文件夹，再发 `/随机语音`。[语音库设置](docs/USAGE.md#随机语音)
4. 保存配置后，涉及定时任务、浏览器或缓存等设置时重载一次插件。

普通群聊命令需要 AstrBot 前缀；私聊、@ 当前 Bot 或引用当前 Bot 的消息可以直接发命令正文。配置好的「赞我」裸词触发按其独立规则执行。

## 能做什么

| 用途 | 能力 |
| --- | --- |
| QQ 资料与互动 | 查头像、用户资料、群成员和群详情；名片点赞、戳一戳、自动换头像和管理员资料管理 |
| 消息与对话 | 群消息防撤回、当前群历史检索与自动回顾、引用图片来源标注、唤醒与防抖控制 |
| 查询资料 | 公开网页读取、X/Twitter 账号与推文、Steam 游戏、Anime1 更新 |
| 图片与语音 | 本地随机语音、壁纸抽图与存图、图库管理、收款码 |
| 当前环境 | 时间、节假日、农历、平台和可选的群内身份信息 |

各模块可单独关闭。支持模型调用的模块还可以单独关闭 LLM 工具，不影响手动命令。

## 常用命令

```text
/qq_avatar [QQ号或@用户]
/qq_profile [QQ号或@用户]
/随机语音
/steam <游戏名、AppID或商店链接>
/helper_x_search <关键词>
/戳 @用户 2
/卡比壁纸
/存图 卡比壁纸              # 随消息带图或引用图片
/删图                      # 引用本插件发出的壁纸
```

语音、Steam 和壁纸的命令名可以自行配置。群聊回顾、网页浏览等工具也可以用自然语言提出需求，例如「回顾一下昨晚群里聊了什么」。需要先开启对应模块，并按正常唤醒方式呼叫 Bot。

## 详细说明

- [命令与上手指南](docs/USAGE.md)：语音库、壁纸、点赞、戳一戳和管理员命令。
- [模块与配置](docs/CONFIGURATION.md)：常用配置、模型工具、网页与 X/Twitter 设置。
- [消息保存与恢复](docs/MESSAGES.md)：防撤回、群聊历史、引用图片及保留范围。
- [平台兼容](docs/PLATFORMS.md)：OneBot、QQ 官方机器人、Docker 和语音依赖。
- [故障排查](docs/TROUBLESHOOTING.md)：没有回复、语音发不出、漏图和查询失败。
- [开发与测试](docs/DEVELOPMENT.md)、[参考项目](docs/REFERENCES.md)、[更新日志](changelog.md)。

防撤回只能恢复插件收到或成功缓存的内容；图片链接失效、缓存过期或协议端缺少接口时，可能只有部分内容。群聊历史与防撤回分别保存数据，开启前可先在控制台设置群范围和保留时间。

B 站视频、专栏及引用分享卡片解析请使用独立插件 [astrbot_plugin_bilibili_card_parser](https://github.com/Whereis-Alice/astrbot_plugin_bilibili_card_parser)。

本项目采用 [MIT License](LICENSE)，第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
