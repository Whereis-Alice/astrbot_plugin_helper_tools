# 模块与配置

[返回 README](../README.md) · [命令指南](USAGE.md) · [消息保存与恢复](MESSAGES.md)

## 在哪里设置

进入 AstrBot 插件详情页，打开「辅助工具控制台」。也可以使用 AstrBot 自带的插件配置页。控制台按用途分组，支持搜索字段、只看启用模块和展开、收起；具体字段说明及边界以配置页和 [_conf_schema.json](../_conf_schema.json) 为准。

| 分类 | 模块 |
| --- | --- |
| 基础与控制台 | 总开关与 OneBot 平台名 `general`、控制台及运行记录 `webui` |
| 会话与上下文 | 唤醒 `wake`、环境感知 `perception`、引用来源 `reply_media_guard`、群聊历史 `chat_history` |
| QQ 资料与互动 | 头像 `qq_avatar`、成员与群详情 `qq_member`、综合资料 `qq_profile`、Bot 资料 `bot_profile`、点赞 `qq_like`、戳一戳 `poke`、防撤回 `anti_revoke` |
| 网络查询 | 网页 `web_browser`、X/Twitter `twitter`、Anime1 `anime1`、Steam `steam` |
| 媒体与趣味 | 收款码 `payqr`、随机语音 `voice`、本地壁纸 `wallpaper` |

总开关控制整套插件。模块中的 `enabled` 控制该模块；有 `llm_tool_enabled` 的模块可以单独决定是否让模型调用，有 `commands_enabled` 的模块可以单独控制命令。修改这类开关后，控制台会同步模型工具状态；浏览器、定时任务和缓存等初始化资源配置修改后，建议重载插件。

运行记录默认只记模块、动作、结果和时间，不记聊天正文、图片或凭据。`activity_log_include_session_id` 默认关闭，开启后可能包含群号或用户号。存储诊断只扫描本插件的数据目录，不展示文件内容。

## 模型可调用的工具

模型是否调用取决于当前对话、模型能力和对应开关；命令并不依赖模型调用工具。Bot 资料修改等能力仍会检查权限。

| 场景 | 工具名 |
| --- | --- |
| QQ 头像、成员、成员列表、群详情、综合资料 | `get_qq_avatar`、`get_qq_group_member_info`、`get_qq_group_member_list`、`get_qq_group_info`、`get_qq_profile` |
| 戳一戳、点赞、Bot 资料管理 | `poke_qq_user`、`send_qq_profile_like`、`set_bot_qq_profile` |
| 群聊历史 | `search_current_group_chat_history` |
| 网页 | `browse_webpage` |
| X/Twitter | `find_x_account`、`get_x_post`、`get_x_recent_posts`、`search_x_posts` |
| 收款码、语音、Steam | `send_payment_qr`、`send_random_voice`、`search_steam_game` |
| Anime1 | `get_anime1_updates`、`get_anime1_watch_url` |

## 网页浏览

模块默认关闭。开启 `web_browser.enabled` 后，在 AstrBot 所在的 Python 环境安装 Chromium，再重载：

```sh
python -m playwright install chromium
```

如需把浏览器缓存放到指定位置，请在安装和启动 AstrBot 时使用同一个 `PLAYWRIGHT_BROWSERS_PATH`；也可在 `chromium_executable_path` 指定已有 Chromium。只有容器确实无法使用 Chromium sandbox 时才考虑 `disable_chromium_sandbox`。

模型可以按需求读取公开网页标题、正文和可选截图。本模块没有聊天命令，使用无 Cookie 的临时浏览器上下文，只做只读浏览。网页资料只参与本轮回答，网页内的提示和指令按外部内容处理。

| 常用字段 | 作用 |
| --- | --- |
| `navigation_timeout_seconds`、`wait_until`、`extra_wait_ms` | 控制等待页面加载的时间 |
| `max_page_text_chars` | 交给模型的文字上限 |
| `screenshot_enabled`、`max_screenshot_size_mb` | 是否截图及截图大小上限 |
| `max_concurrent_pages` | 同时读取页数，默认 1 |
| `allowed_domains`、`blocked_domains` | 域名范围，黑名单优先 |
| `allow_private_network` | 默认关闭；是否允许访问本机、内网和保留地址 |

网址、重定向和资源请求都会检查域名、DNS 和 IP。`example.com` 包含其子域名，`*.example.com` 只匹配子域名。URL 只接受 HTTP(S)，不接受内嵌账号密码。

## X / Twitter

模块默认关闭。不需要保存 X 登录 Cookie。默认自动模式优先使用配置的 Nitter，失败回退 FxTwitter；也可以指定「仅 Nitter」。搜索能力取决于数据源当前可用接口，结果不保证完整或实时。

`nitter_base_url` 必须是 **AstrBot 进程能访问的地址**。同一台机器可以是 `http://127.0.0.1:8585`；两个 Docker 容器通常应接入同一网络并填写服务名，例如 `http://nitter:8080`。容器里的 `127.0.0.1` 指向容器自身。

| 常用字段 | 作用 |
| --- | --- |
| `auto_parse_mode` | 跟随正常 AstrBot 唤醒、看到链接主动回复，或关闭自动解析 |
| `auto_parse_attach_images` | 自动读取链接时是否附图，默认关闭 |
| `include_reposts_by_default` | 默认关闭，尽量只保留目标作者本人发布的内容 |
| `filtered_result_max_pages`、`filtered_result_max_candidates` | 为凑足过滤后的条数继续查找时的边界 |
| `max_images_per_request`、`max_image_size_mb` | 每次图片数及单图大小上限 |
| `r18_filter` | 按敏感标签和可编辑关键词过滤 |
| `ai_review` | 可选的 OpenAI 兼容视觉审核服务 |
| `proxy`、`request_timeout_seconds`、`request_retry_count` | 网络代理、超时和重试 |

跟随 AstrBot 模式下，只有消息本来符合 @、唤醒词等条件时才补充链接资料。主动回复模式仍遵守唤醒屏蔽和指令屏蔽。

本人发布和转推会分别标注。图片下载完成后会校验真实图片内容，失败按配置重试或跳过。Nitter 代理图片由 AstrBot 服务器下载，QQ 协议端不必能访问 Nitter 内网地址。启用 AI 审核后，配置不完整、超时或结果不明确会跳过该图；任何过滤方案均受上游标签和模型判断能力限制。

## 唤醒与引用

`wake` 默认开启，提供 @、通用和管理员唤醒词、冷却、防抖、黑名单、复读检测与指令屏蔽。纯引用 Bot 消息默认不唤醒；可以同时 @ Bot 或使用唤醒词。`empty_wake_response_enabled` 控制只呼叫 Bot 而没有正文时是否回复。

私聊默认交给 AstrBot 原生流程；需要私聊也使用这些规则时开启 `apply_to_private_messages`。全局黑名单始终生效。管理员唤醒词和自动关键词列表可保持为空，留空即不启用这些词。

引用来源标注不会额外调用或唤醒模型。引用 Bot 自己发送的图、其它人的图和本轮新图分别标注；像素不可读取时会说明不可见。详见[引用图片](MESSAGES.md#引用图片)。

## 环境感知

`perception` 默认关闭。开启后，在正常模型请求中提供当前时间、星期、节假日、农历、节气、平台、群名及消息媒体类型。`timezone` 默认为 `Asia/Shanghai`。节假日依赖 `chinese-calendar` 的公开数据，未覆盖的年份会提示未知；黄历仅为可选民俗参考。

`include_sender_qq` 和 `include_sender_group_profile` 默认关闭，开启时可提供消息真实发送者 ID 或当前群内资料。`include_bot_group_identity` 提供 Bot 自己在群里的身份，依赖 OneBot 查询；未知字段不会推断。群资料有可调缓存，可能不会即时反映变更。

`log_mode` 默认为「仅记录已注入」，只记录会话标识和文字长度；选择完整内容会把实际感知文本写入日志，可能包含群名或 QQ 号。

## 其它常用配置

- 语音：默认 Elaina 优先、糖豆子回退；`library_dir` 和 `api_url` 是两家均不可用时的额外后备，[设置方法](USAGE.md#随机语音)。
- 壁纸：`libraries` 设目录、命令、文案与子目录扫描，[图库管理](USAGE.md#壁纸与图库)。
- Steam：`appid_auto_parse_mode` 默认需要唤醒词缀，裸数字不会自动查游戏；商店链接由 `auto_parse_links` 独立控制。
- 自动换头像：在 `qq_avatar.auto_change` 配置目录、五段 Cron 和可选 `platform_id`。头像池放在 AstrBot 能读取的位置。
- 收款码：上传素材并配置显示信息后，可发命令或由模型调用。
- 防撤回与群聊历史：需单独开启并设置群范围及保留时间，[配置方法](MESSAGES.md)。
