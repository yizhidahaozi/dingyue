# 免费代理订阅自动更新器

本项目用于**自动收集公开分享的代理节点，进行基础筛选，并生成可导入代理客户端的订阅文件**。自动化程序运行在 GitHub Actions 中，定时执行后会把生成结果发布到独立的订阅仓库：

- 自动化源码仓库： https://github.com/yizhidahaozi/dingyue
- 订阅文件发布仓库： https://github.com/yizhidahaozi/free-vpn-subscriptions

> 本仓库负责采集、处理和发布流程；订阅文件保存在发布仓库的 `output/` 目录中。免费公开节点由第三方提供，本项目不运营这些代理服务器，也不保证节点持续可用或安全。

## ✨ 功能

- **定时更新**：GitHub Actions 每 6 小时自动运行一次。
- **手动运行**：可以在仓库的 Actions 页面手动触发更新。
- **多来源采集**：从多个公开订阅源读取 VMess、VLESS、Trojan 和 Shadowsocks URI。
- **订阅解码**：尝试识别并解码 Base64 格式的订阅文本。
- **去重**：按协议、服务器地址、端口和凭据等信息去除重复节点。
- **两阶段节点筛选**：先检测 TCP 端口，再通过 sing-box 建立本地 SOCKS5 入站并发起真实 HTTPS 请求，只有通过请求的节点才进入订阅。每次运行轮换测试最多 400 个 TCP 可连接节点，以控制 Actions 执行时间。
- **多格式导出**：生成 Clash YAML、sing-box JSON 和 Base64 编码的 URI 列表。
- **自动发布**：将生成的文件同步到订阅仓库的 `output/` 目录，并提交更新。

## 🚀 直接使用订阅

以下地址对应发布仓库中的生成文件。复制适合自己客户端的地址，在客户端中选择“从 URL 导入”“添加订阅”或类似功能，然后更新订阅。

| 客户端 / 格式 | 订阅文件 | 订阅地址 |
|---|---|---|
| Clash、Clash Verge、mihomo | `clash.yaml` | https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/clash.yaml |
| sing-box | `singbox.json` | https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/singbox.json |
| v2rayN、v2rayNG 等支持 URI/Base64 订阅的客户端 | `all.txt` | https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/all.txt |

也可以直接打开 [订阅发布仓库](https://github.com/yizhidahaozi/free-vpn-subscriptions/tree/main/output) 查看当前已发布的文件。

**提示：** `all.txt` 是 Base64 编码的节点 URI 列表，不是普通文本格式的 Clash 配置。请将它添加到客户端的订阅 URL，而不是当作本地配置文件导入。不同客户端支持的协议和订阅格式可能不同。

## 🔄 自动更新机制

工作流文件位于 `.github/workflows/update.yml`，主要流程如下：

1. GitHub Actions 启动任务（定时、手动触发，或相关源码变更触发）。
2. 安装 Python 运行环境及脚本依赖。
3. 从配置的公开来源获取订阅内容。
4. 识别支持的节点 URI，尝试解码订阅文本。
5. 解析节点信息并去重。
6. 对节点服务器地址和端口执行并发 TCP 连接测试。
7. 使用固定版本的 sing-box 为轮换抽样节点启动本地 SOCKS5 入站，并通过代理请求 HTTPS 测试地址。
8. 仅将 HTTPS 请求成功的节点导出为多种格式。
9. 使用 GitHub Secret 中的访问令牌，将 `output/` 发布到订阅仓库。
10. 如果生成内容有变化，则提交并推送更新。

### 更新频率

- 定时任务：每 6 小时一次（UTC）。
- 手动任务：在本仓库打开 **Actions → Update public VPN subscriptions → Run workflow**。
- 源码变更：工作流也配置了相关文件变更触发，便于修改后验证流程。

自动任务是否成功，以 [Actions 运行记录](https://github.com/yizhidahaozi/dingyue/actions) 中的运行结果为准。任务排队、失败或发布权限错误时，订阅文件不会因为“配置了定时任务”就自动变成最新版本。脚本在没有筛选出可用节点、或所有采集源均失败时会终止发布，避免用空订阅覆盖上一次结果。

## 📦 输出文件说明

所有生成文件先写入自动化仓库运行环境中的 `output/` 目录，再同步到订阅发布仓库。

| 文件 | 内容 | 用途 |
|---|---|---|
| `output/clash.yaml` | Clash YAML 配置，包含代理节点和基础选择策略 | Clash / Clash Verge / mihomo |
| `output/singbox.json` | sing-box JSON 配置，包含代理出站和选择器 | sing-box |
| `output/all.txt` | 通过 TCP 检查的节点 URI 的 Base64 编码 | 支持 Base64 订阅的客户端 |
| `output/v2ray-base64.txt` | 与 `all.txt` 内容一致的兼容旧文件名 | 兼容原有订阅地址 |
| `output/status.json` | 最近一次成功更新的状态、候选/TCP/真实代理测试数量和协议统计 | 查看订阅健康状态 |
| `output/manifest.json` | 本次检查时间、来源数量、候选数量、TCP 可连接数量及检测说明 | 查看更新概要 |

`manifest.json` 分别记录 TCP 可连接数量、实际代理测试数量和通过 HTTPS 请求的数量。真实代理测试比单纯 TCP 检测更严格，但免费节点仍可能随时失效。

## 🌐 当前采集来源

脚本目前配置了以下公开来源：

1. [peasoft/NoMoreWalls](https://github.com/peasoft/NoMoreWalls)
2. [Pawdroid/Free-servers](https://github.com/Pawdroid/Free-servers)
3. [mahdibland/V2RayAggregator](https://github.com/mahdibland/V2RayAggregator)

来源可能调整、删除或停止更新。某个来源访问失败时，脚本会记录错误并尝试继续处理其他来源；如果所有来源都无法获取内容，本次更新可能无法产生有效订阅。

## 🧪 节点检测范围与限制

当前版本先执行 TCP 端口连通性测试，再对每次运行轮换抽样的最多 400 个节点进行真实代理测试：为每个节点生成 sing-box 出站配置，启动本地 SOCKS5 入站，并通过该代理访问 HTTPS 测试地址。只有请求成功的节点才会进入本次输出。sing-box 固定使用 v1.14.11，并在工作流中校验下载文件的 SHA-256。

由于运行时间限制，每次只测试轮换池中的一部分节点；不是每个 TCP 可连接节点都会在每轮被测试。HTTPS 请求成功也不代表速度、稳定性、隐私或匿名性得到保证。当前版本尚未实现以下能力：

- 延迟、带宽、下载速度或稳定性排名；
- 节点出口 IP 的国家/地区识别；
- 按国家或地区拆分订阅；
- 对节点运营者、日志策略或隐私安全进行审计。

因此，订阅中可能仍包含无法连接、无法完成代理握手、速度很慢或已经失效的节点。节点也可能在检查完成后随时失效。

## ⚙️ 部署与配置

### 1. 仓库结构

```text
dingyue/
├── .github/
│   └── workflows/
│       └── update.yml       # GitHub Actions 自动更新工作流
├── scripts/
│   └── update.py            # 采集、解析、去重、检测和导出脚本
├── README.md
└── output/                  # 运行时生成的订阅文件
```

订阅产物会发布到另一个仓库的 `output/` 目录；采集源码和 Actions 工作流保留在本自动化仓库中。

### 2. 创建发布用 GitHub Token

自动化工作流需要写入 `yizhidahaozi/free-vpn-subscriptions`，因此需要配置一个 Fine-grained Personal Access Token：

1. 在 GitHub 创建 Fine-grained token。
2. Repository access 选择 **Only select repositories**。
3. 只选择 `yizhidahaozi/free-vpn-subscriptions`。
4. 在 Repository permissions 中将 **Contents** 设置为 **Read and write**。
5. 创建令牌后，将其保存到自动化仓库的 GitHub Actions Secrets。

不要将令牌写入代码、README、提交记录或公开 Issue，也不要把令牌发送到聊天或其他公开渠道。

### 3. 配置 Actions Secret

进入本仓库：

**Settings → Secrets and variables → Actions → New repository secret**

填写：

- Name：`OUTPUT_REPO_TOKEN`
- Secret：上一步创建的 Fine-grained token

Secret 只需配置一次。工作流通过环境变量读取它，不会把令牌写入订阅文件。

### 4. 手动执行

1. 打开本仓库的 [Actions 页面](https://github.com/yizhidahaozi/dingyue/actions)。
2. 选择 **Update public VPN subscriptions**。
3. 点击 **Run workflow**。
4. 等待任务完成，检查采集和发布步骤是否均成功。
5. 打开 [订阅仓库 output 目录](https://github.com/yizhidahaozi/free-vpn-subscriptions/tree/main/output)，确认文件已更新。

## 🔐 安全与隐私提醒

免费公开代理通常由不相关的第三方运营。代理运营者可能观察、记录或分析经过其服务器的网络流量。即使目标网站使用 HTTPS，也不应因此假设代理节点可信。

- 不要通过不可信免费节点登录银行、支付、邮箱、社交媒体或其他重要账户。
- 不要传输密码、个人身份信息、公司资料或其他敏感数据。
- 不要安装节点来源要求的未知证书、配置文件或可执行程序。
- 对节点来源和使用行为保持谨慎，并遵守所在地法律法规。
- 如需可靠的隐私保护和稳定连接，请使用自己管理的服务器或可信赖的服务提供商。

## 🛠️ 本地运行（开发者）

需要 Python 3.12 或兼容版本。安装依赖：

```bash
python -m pip install requests pyyaml
```

在仓库根目录运行：

```bash
python scripts/update.py
```

脚本会在当前目录生成 `output/`。本地运行只负责生成文件；自动发布由 GitHub Actions 工作流完成。

## 🤝 贡献与问题反馈

欢迎通过 GitHub Issues 报告脚本错误、来源失效或格式兼容问题，也欢迎提交 Pull Request 改进解析和检测逻辑。

提交新的公开来源时，请尽量说明来源地址、订阅格式及其公开可访问性。请勿提交私人订阅链接、访问令牌或他人的敏感配置。

## 📄 免责声明

本项目仅整理公开发布的代理配置，并提供自动化处理工具。项目维护者不运营这些代理服务器，不对节点的可用性、速度、稳定性、安全性或合法性作任何保证。使用者应自行判断风险，并对自己的使用行为负责。
