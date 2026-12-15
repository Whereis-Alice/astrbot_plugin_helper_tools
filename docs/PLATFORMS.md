# 平台兼容

[返回 README](../README.md) · [命令指南](USAGE.md) · [故障排查](TROUBLESHOOTING.md)

需要 AstrBot `>=4.16,<5`。插件使用 AstrBot 的消息组件和接口，但 QQ 专属能力仍受平台和协议端支持范围影响。

## OneBot 与 QQ 官方机器人

| 能力 | OneBot v11 | QQ 官方机器人 |
| --- | --- | --- |
| 环境时间、节假日、农历 | 支持 | 支持 |
| Steam、Anime1、X/Twitter、网页查询 | 支持；受网络与上游服务影响 | 可用；发图仍受官方权限和消息窗口限制 |
| 收款码、随机语音、随机壁纸 | 支持；语音可能需要协议端转换 | 受官方媒体格式、权限和消息窗口限制 |
| 唤醒与命令寻址 | 支持 | 兼容官方 @ 标记，只能处理平台实际推送的消息 |
| 当前群历史 | 本地缓存，可选协议端回填 | 仅本地收到的群或频道消息，不做 OneBot 回填 |
| 引用图片 | 本地记录与协议端回查 | 只能使用平台实际提供的可读组件，历史补取有限 |
| QQ 资料、成员、群详情、名片点赞 | 依赖协议端动作 | 不支持等价 OneBot 能力 |
| 戳一戳、Bot QQ 资料、自动换头像 | 依赖协议端动作 | 不支持等价 OneBot 能力 |
| QQ 防撤回 | 依赖消息、撤回通知及原文缓存 | 不支持 |

官方 `OpenID` 和频道用户 ID 不能当作真实 QQ 号。插件不会用这些 ID 查询 OneBot 资料或推断群内身份，官方会话中会隐藏不可执行的 OneBot 工具。公开 QQ 头像可在显式提供真实 QQ 号时查询。官方平台可能只推送 @ Bot 等部分消息，因此「没有历史结果」不表示群里没人说过。

## 协议端差异

NapCat、LLOneBot / LuckyLilliaBot、Lagrange、go-cqhttp 等实现提供的动作和扩展字段不同。插件会尝试常见等价接口：

- 个别资料查询缺少扩展接口时，保留已知结果，额外字段显示未知。
- 用户状态依赖 `nc_get_user_status`；不支持时不能由最后发言时间推断在线状态。
- 群荣誉与 @全体配额是可选动作，不支持时不会影响基础群资料。
- 不支持裸 `poke` 时尝试 `send_poke` 等对应能力；频率和权限仍由 QQ 限制。
- Bot 签名、状态和头像修改可能受协议端与 QQ 当前策略限制。

`retcode=1404` 或「API 不存在」通常表示没有该动作；`retcode=1400` 通常表示参数被拒绝。应核对协议端日志和当前接口文档，不能只看 AstrBot 插件名称判断兼容。

默认识别 `aiocqhttp`、`onebot`、`onebot_v11`、`llonebot`、`llbot`、`luckylilliabot`、`napcat`、`lagrange`、`gocqhttp`、`go-cqhttp`、`shamrock`。适配器使用自定义平台名时，补到 `general.onebot_platform_names` 后重载。此设置仅用于真实 OneBot v11 适配器，不会把其它平台变成 OneBot。

## 分机与 Docker 部署

所有本地素材目录都应填写 **AstrBot 进程能读取的路径**。容器部署请挂载素材目录，并在配置里填容器内路径。Nitter 的地址也从 AstrBot 网络环境出发判断，两个容器之间通常使用同一 Docker 网络的服务名。

协议端返回的本地路径未必能被 AstrBot 读取。防撤回会尝试下载图片并用 Base64 发送，Bot 头像修改也有 Base64 回退；协议端没有可访问素材且 AstrBot 未缓存时，不能凭路径找回文件。壁纸引用补取和删图还需要可用引用信息及本插件发送记录。

## 运行依赖

`requirements.txt` 列出 Python 依赖，通常由 AstrBot 安装：`aiohttp`、`beautifulsoup4`、`chinese-calendar`、`lunar-python`、`Pillow` 和 `playwright`。

网页模块还需要安装 Chromium：

```sh
python -m playwright install chromium
```

语音转换通常发生在 OneBot 协议端，LLOneBot 等需要其进程可用的 ffmpeg。只在 AstrBot 容器里装 ffmpeg，并不能解决另一个协议端容器缺少转换器的问题。
