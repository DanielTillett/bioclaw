# BioClaw 中文指南

BioClaw 通过聊天应用接收请求，在容器中运行 Claude，并通过模型上下文协议（MCP）查询你配置的数据库。两个镜像都包含 FDA 服务器。其余 40 个服务器需要单独配置。完整配置提供 189 个工具和 491 项操作。另有 189 项代理技能，与 MCP 工具分开管理。

[English](README.md) · [服务器目录](docs/servers.md) · 有关安装技能、容器内的技能和 MCP 工具之间的区别，请参阅[技能说明](docs/skills.md)。

[测试指南](docs/testing.md) · [故障排查](docs/DEBUG_CHECKLIST.md)

## 安装和验证

在 macOS 或 Linux 上安装 Node.js 26 或更高版本、Docker 和 Claude Code。启动 Docker，然后运行以下命令。

```sh
git clone https://github.com/DanielTillett/bioclaw.git
cd bioclaw
claude
```

1. 在 Claude Code 中运行 `/setup`，配置模型凭据和消息渠道。
2. 选择一个私人会话作为主群组。主群组可以管理其他群组和定时任务。添加成员前，请先阅读[权限说明](docs/SECURITY.md)。
3. 在仓库根目录运行 `npm run setup -- --step verify`。如果验证失败，请查看 `logs/setup.log`。

BioClaw 已包含 WhatsApp 支持。即使你已登录 WhatsApp 桌面版，也需要单独关联 BioClaw。其他渠道可以通过 `/add-telegram`、`/add-slack`、`/add-discord` 或 `/add-gmail` 添加。

## 首次查询

在已注册的会话中发送“@Andy 请查询阿司匹林的 FDA 批准记录并列出来源”。如果你修改了 `ASSISTANT_NAME`，请在 `@` 后使用新名称。主群组无需使用触发词。实际查询可能消耗模型额度，并将检索词发送给外部服务。请使用公开信息进行测试。

## 添加数据库

在[服务器目录](docs/servers.md)中选择项目。按项目说明构建服务器，在 BioClaw 的 `.env` 文件中填写仓库的绝对路径。标准镜像在运行时挂载服务器。要将配置好的服务器放入镜像，请运行 `./container/build-mcp-bundled.sh`，并设置 `CONTAINER_IMAGE=nanoclaw-agent-mcp:latest`。重启服务后再验证配置。

有关安装技能、容器内的技能和 MCP 工具之间的区别，请参阅[技能说明](docs/skills.md)。

[测试指南](docs/testing.md)区分了真实请求和离线模拟。模拟测试通过并不代表你有权访问对应的数据源。DrugBank 需要单独授权的数据文件。

## 项目和许可

BioClaw 源自 [NanoClaw](https://github.com/qwibitai/nanoclaw)。部分服务名和路径保留了 `nanoclaw`。请参阅[架构](docs/SPEC.md)、[贡献指南](CONTRIBUTING.md)和 [MIT 许可证](LICENSE)。
