# 免费代理订阅自动更新器

<p align="center">
  <strong>多来源采集 · 真实代理请求检测 · 自动生成订阅 · 定时发布</strong>
</p>

<p align="center">
  <a href="https://github.com/yizhidahaozi/dingyue/actions/workflows/update.yml"><img src="https://github.com/yizhidahaozi/dingyue/actions/workflows/update.yml/badge.svg?branch=main" alt="Update subscriptions"></a>
  <a href="https://github.com/yizhidahaozi/dingyue/actions"><img src="https://img.shields.io/badge/运行频率-每6小时-2563eb" alt="Every 6 hours"></a>
  <a href="https://github.com/yizhidahaozi/free-vpn-subscriptions"><img src="https://img.shields.io/badge/订阅产物-独立仓库-0f766e" alt="Subscription repository"></a>
  <img src="https://img.shields.io/badge/Python-3.12-3776ab?logo=python&logoColor=white" alt="Python 3.12">
</p>

这是一个基于 **GitHub Actions** 的公开代理节点采集、筛选和订阅生成项目。程序从多个公开渠道收集节点，执行格式解析、去重、连通性检查和真实 HTTPS 代理请求测试，再将通过检测的结果生成多种订阅文件，发布到独立仓库。

> **重要说明：** 本项目只提供自动化整理工具，不运营、不控制任何代理服务器。公开节点来自第三方，可能随时失效，也不应被默认视为可信或安全。

---

## 快速入口

| 项目 | 地址 |
|---|---|
| 自动化源码 | [yizhidahaozi/dingyue](https://github.com/yizhidahaozi/dingyue) |
| 订阅文件仓库 | [free-vpn-subscriptions](https://github.com/yizhidahaozi/free-vpn-subscriptions) |
| 自动更新记录 | [GitHub Actions](https://github.com/yizhidahaozi/dingyue/actions) |
| 全部订阅文件 | [output 目录](https://github.com/yizhidahaozi/free-vpn-subscriptions/tree/main/output) |

## 一键订阅

订阅文件由自动化工作流生成。复制对应 URL，在客户端中添加远程订阅并执行更新即可。

### v2rayNG / v2rayN

**优先使用 Base64 订阅：**

```text
https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/v2ray-base64.txt
```

原始 URI 列表：

```text
https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/all.txt
```

稳定节点订阅（有历史稳定性数据时生成）：

```text
https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/stable.txt
```

在 v2rayNG 中，通常进入「订阅设置」添加 URL，再更新订阅。不同版本菜单名称可能略有差异。

### 其他客户端

| 客户端 / 格式 | 文件 | 订阅 URL |
|---|---|---|
| Clash / Clash Verge / mihomo | `clash.yaml` | [打开订阅](https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/clash.yaml) |
| sing-box | `singbox.json` | [打开配置](https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/singbox.json) |

### 地区与延迟分组

工作流还会生成 V2Ray URI 分组文件，便于按地区或延迟筛选：

- [按国家/地区分组](https://github.com/yizhidahaozi/free-vpn-subscriptions/tree/main/output/by-country/v2ray)
- [按延迟分组](https://github.com/yizhidahaozi/free-vpn-subscriptions/tree/main/output/by-latency/v2ray)

分组文件以最近一次成功发布的实际产物为准；没有对应可用节点的分组不会生成有效订阅。

## 工作流程

```text
公开来源
   │
   ├── 网页采集
   ├── 订阅直连
   ├── Telegram 公开频道
   ├── 动态文件源
   └── 配置参考（仅记录，不转换）
          │
          ▼
   内容获取与 Base64 解码
          │
          ▼
   协议识别、URI 解析与去重
          │
          ▼
   TCP 端口连通性筛选
          │
          ▼
   sing-box + 本地 SOCKS5
   真实 HTTPS 代理请求测试
          │
          ▼
   通过检测的节点生成订阅
          │
          ▼
   结构检查与 Base64 完整性校验
          │
          ▼
   发布到独立订阅仓库
```

### 检测与去重口径

项目区分以下几个数字，不能将它们混为一谈：

1. **候选 URI（`fetched_uri_count`）：** 从来源提取到的链接总数，包含重复项及无法解析的内容。
2. **成功解析配置（`parsed_proxy_config_count`）：** 能识别协议、服务器和端口的配置数量。
3. **去重配置（`unique_proxy_config_count`）：** 按规范化后的完整解析配置去重；显示名称不参与身份判断，协议、服务器、端口、认证凭据及已解析的传输/TLS 等参数参与判断。
4. **重复配置（`duplicate_proxy_config_count`）：** 成功解析的配置中，被去重移除的数量。
5. **独立服务器端点（`unique_server_endpoint_count`）：** 不同的服务器地址与端口组合数。一个端点可以承载多种不同代理配置，因此该数字通常小于去重配置数。
6. **TCP 可达（`unique_tcp_reachable_count`）：** 去重配置中能够建立 TCP 连接的数量，不代表代理协议可用。
7. **实际代理测试与最终发布（`proxy_tested_count` / `proxy_usable_count`）：** 使用 sing-box 经本地 SOCKS5 入站发起 HTTPS 请求；只有通过测试的配置才进入本轮订阅。

去重身份基于解析后的配置字段自动规范化，不使用节点显示名称，也不会仅因服务器地址和端口相同就合并配置。尚未被解析器支持的协议参数不会被推断；新增协议参数时应同步扩展解析和 sing-box 映射。

每次工作流会轮换抽样测试，实际代理测试上限为 400 个 TCP 可达节点，以控制运行时间。因此，并非每个候选节点都会在每轮接受真实代理测试。

**兼容性边界：** sing-box 的 HTTPS 测试通过，不等于该节点在每一台设备、每个版本的 v2rayNG 中都一定可连接。网络环境、客户端内核、协议参数和节点状态均可能影响实际使用。

## 采集来源

来源按获取方式分类管理，便于独立维护和追踪：

| 来源类别 | 当前配置规模 | 采集方式 |
|---|---:|---|
| 订阅直连 | 4 个入口 | 直接读取公开订阅文本 |
| 网页采集 | 4 个入口 | 访问网页并发现公开订阅链接 |
| Telegram | 15 个公开频道 | 读取频道公开网页预览 |
| 动态文件 | 3 个来源域名 | 运行时发现日期变化的 TXT 文件 |
| 配置参考 | 1 个静态入口 | 记录 Clash YAML 等参考配置，不转换为 V2Ray URI |

来源清单位于 `scripts/sources/`。实际成功获取数量、候选数量和来源错误会随每次运行变化，详见发布仓库中的 [manifest.json](https://raw.githubusercontent.com/yizhidahaozi/free-vpn-subscriptions/main/output/manifest.json)。

来源是公开互联网第三方资源，可能变更、限流、失效或停止维护。某个来源失败时，程序会记录状态并继续尝试其他来源；全部来源失败或最终没有可发布节点时，工作流会拒绝发布，避免用空结果覆盖上一次成功订阅。

## 输出文件

以下文件位于发布仓库的 `output/` 目录：

| 文件 | 说明 |
|---|---|
| `v2ray-base64.txt` | 面向 v2rayNG / v2rayN 的 Base64 订阅 |
| `all.txt` | URI 订阅兼容文件，与 Base64 输出保持一致 |
| `stable.txt` | 基于历史记录筛选的稳定节点订阅（满足生成条件时提供） |
| `clash.yaml` | Clash / mihomo 配置 |
| `singbox.json` | sing-box 配置 |
| `manifest.json` | 本次运行时间、来源统计、候选及检测数量等摘要 |
| `status.json` | 最近一次成功发布的状态与统计信息 |
| `node-history.json` | 节点历史记录（存在时发布） |
| `by-country/v2ray/` | 按国家/地区划分的 URI 订阅 |
| `by-latency/v2ray/` | 按延迟区间划分的 URI 订阅 |

发布前会检查主要文件是否存在、Clash YAML 和 sing-box JSON 是否能正常解析，并对 V2Ray URI 的 Base64 解码结果进行严格完整性核对。校验失败时应终止发布，而不是发布不完整或损坏的订阅。

## 自动更新

- **定时执行：** 每 6 小时一次（UTC）。
- **手动执行：** 打开 [Actions](https://github.com/yizhidahaozi/dingyue/actions)，选择 **Update public VPN subscriptions**，点击 **Run workflow**。
- **源码变更：** `.github/workflows/` 或 `scripts/` 下的相关变更会触发工作流。
- **发布策略：** 只有采集、检测、产物校验均成功后才同步到订阅仓库。

查看最近一次执行是否真正成功，请以 [Actions 运行记录](https://github.com/yizhidahaozi/dingyue/actions) 和 [订阅仓库最新提交](https://github.com/yizhidahaozi/free-vpn-subscriptions/commits/main/) 为准。仅仅显示定时任务已配置，不代表订阅已经成功更新。

## 项目结构

```text
dingyue/
├── .github/
│   └── workflows/
│       └── update.yml          # 定时任务、依赖安装、验证与发布
├── scripts/
│   ├── update.py               # 主流程编排、解析、测试与导出
│   ├── source_registry.py      # 来源注册表兼容导出
│   ├── sources/                # 按采集方式组织的来源清单
│   │   ├── subscriptions.py
│   │   ├── websites.py
│   │   ├── telegram.py
│   │   ├── dynamic_files.py
│   │   └── configs.py
│   └── collectors/             # 独立采集器
│       ├── websites.py
│       ├── telegram.py
│       └── dynamic_files.py
└── README.md
```

自动化源码与工作流保留在本仓库；生成的订阅文件发布到独立仓库，避免把运行产物和采集代码混在一起。

## 自行部署

### 1. Fork 仓库

Fork 本仓库，并确认 GitHub Actions 在你的仓库中已启用。

### 2. 创建发布仓库 Token

创建 Fine-grained Personal Access Token：

- Repository access：仅选择你自己的订阅发布仓库。
- Repository permissions：将 **Contents** 设置为 **Read and write**。
- 不需要将 Token 写入源码或配置文件。

### 3. 配置 GitHub Actions Secret

在自动化仓库进入：

**Settings → Secrets and variables → Actions → New repository secret**

添加：

- Name：`OUTPUT_REPO_TOKEN`
- Secret：上一步创建的 Token。

请勿将 Token 提交到 Git、写入 README、公开 Issue 或发送给他人。

### 4. 调整发布目标

如果使用自己的发布仓库，需要同步修改工作流中的目标仓库地址及相关发布路径。完成配置后，在 Actions 页面手动运行一次，并检查输出仓库是否成功收到文件。

## 本地开发

需要 Python 3.12。安装基础依赖：

```bash
python -m pip install requests pyyaml maxminddb
```

工作流还会安装固定版本的 sing-box，并验证下载包 SHA-256。若要在本地执行完整节点测试，也需要准备相同版本的 sing-box 并确保它可从命令行调用。

在仓库根目录运行：

```bash
python scripts/update.py
```

程序会在运行目录生成 `output/`。本地运行不会自动发布到订阅仓库；发布动作由 GitHub Actions 工作流负责。

## 安全提醒

免费公开代理由第三方运营。代理运营者可能观察、记录或分析经过其服务器的网络流量。HTTPS 能保护客户端与目标网站之间的传输内容，但不意味着代理节点本身可信。

- 不要通过不可信节点登录银行、支付、邮箱或重要社交账户。
- 不要传输密码、身份信息、工作文件或其他敏感数据。
- 不要安装节点来源要求的未知证书、应用或可执行程序。
- 不要把“检测成功”理解为匿名、安全或隐私得到保证。
- 使用前请自行评估风险，并遵守所在地法律法规。

## 贡献与反馈

欢迎提交 [Issue](https://github.com/yizhidahaozi/dingyue/issues) 或 Pull Request，反馈采集来源失效、客户端兼容性问题和代码缺陷。

提交来源时，请优先提供公开可访问的来源页面，并说明格式及更新方式。请勿提交私人订阅、访问令牌或任何敏感配置。

## 免责声明

本项目仅用于公开信息整理与自动化技术研究，不提供代理服务，也不对第三方节点的可用性、速度、稳定性、安全性、隐私保护或合法性作任何保证。使用者应自行判断风险并对自己的行为负责。
