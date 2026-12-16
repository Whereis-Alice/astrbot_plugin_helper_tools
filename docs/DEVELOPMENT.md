# 开发与测试

[返回 README](../README.md) · [配置结构](../_conf_schema.json) · [更新日志](../changelog.md)

## 代码职责

| 文件或模块 | 职责 |
| --- | --- |
| `main.py` | AstrBot 插件入口、生命周期、事件和命令调度 |
| `tools/qq.py` | QQ 查询、点赞、戳一戳和 Bot 资料管理的 LLM 工具类 |
| `tools/media.py` | 收款码、Anime1、随机语音和 Steam 的 LLM 工具类 |
| `tools/web.py` | 网页浏览及 X/Twitter 查询的 LLM 工具类 |
| `tools/history.py` | 当前群聊天历史检索的 LLM 工具类 |
| `tools/__init__.py` | 汇总各功能的工具类，供入口注册 |
| `tool_definitions.py` | LLM 工具共享常量、事件与配置辅助方法、结果转换和临时上下文标记；不再定义工具类 |
| `anti_revoke_message.py` | OneBot 原始载荷、CQ 字符串与图文消息段的纯解析和规范化 |
| `*_service.py` | 各功能的配置、业务逻辑和资源管理 |
| `onebot_compat.py`、`platform_support.py` | OneBot 兼容调用与平台边界 |
| `command_routing.py`、`helper_utils.py` | 寻址、配置读取、网络及通用辅助函数 |
| `reply_media_*.py` | 图片发送回执、引用来源记录与请求关联 |
| `chat_history_*.py` | 历史存储、时间解析、自动回顾及卡片 |
| `webui_*.py`、`pages/helper-tools/` | Dashboard API、运行记录与管理界面 |
| `_conf_schema.json`、`metadata.yaml` | 可视配置与插件元数据 |
| `tests/` | 单元测试与回归场景 |

业务逻辑尽量放服务层，按功能分组的工具类负责 LLM 参数校验与服务调用，入口负责编排及注册。公开方法保持类型注解；消息回调用异步方法，阻塞文件操作与长计算避免占用事件循环。新增资源应配套初始化和卸载清理，监听包装必须可撤销，不能影响其它插件。

普通群命令沿用统一寻址函数。需要给模型补充的历史、网页或内部动作结果应标记为本轮资料，不能把外部文本伪装成新用户指令。平台判断应区分 OneBot 数字 QQ 与官方 OpenID，不要仅凭 ID 为数字就调用 OneBot。

持久文件放 AstrBot 提供的插件数据目录；用户配置的外部图库和音频目录只按其用途读取。配置键变化需要兼顾已有配置，界面说明与实际默认值保持一致。

## 本地检查

在独立 Python 环境安装 AstrBot SDK 与项目依赖。将插件放在父目录下、目录名保持为 `astrbot_plugin_helper_tools`，然后从父目录运行：

```sh
python -m pip install astrbot
python -m pip install -r astrbot_plugin_helper_tools/requirements.txt
python -m compileall -q astrbot_plugin_helper_tools
python -m unittest discover -s astrbot_plugin_helper_tools/tests -t .
```

单元测试通过模拟事件和接口检查命令寻址、平台边界、上下文、缓存与协议差异，不能代替真实 QQ 或官方平台发送。修改媒体处理时应覆盖空内容、损坏媒体、超时、撤回与下载并发、重载和降级发送；修改配置时核对 schema、默认值、控制台保存与工具状态。

真实部署回归可按需要检查：安装和重载、模块关闭、权限拒绝、图文撤回、语音发送、群范围、外部源失败和插件卸载。不要在测试日志或提交中保存账号凭据、用户消息原文和临时媒体签名。

## 文档与资源

README 只保留安装、入门与文档导航，详细行为写入对应主题文档。用户可见变更写入 `changelog.md`；运行所需版本保留在元数据。插件管理卡片使用根目录 `logo.png`，更换图片时同时检查缩小后的可读性和体积。
