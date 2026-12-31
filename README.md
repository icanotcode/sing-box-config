# sing-box（Clash 订阅转换 + TUN 部署）使用说明与问题记录

> ⚠️ 公开仓库说明：本仓库为脱敏后的公开版本，`config.json` 中的服务器域名、端口、密码、SNI、gRPC service 等已替换为占位符（如 `your-server.example.com`）。真实可用配置请用 `clash2singbox.py` 从自己的 Clash 订阅重新生成，切勿把真实订阅/凭据提交到这里。

本文件合并了使用说明与详细问题记录，随目录一起复制即可迁移到任意位置、任意用户名下使用（脚本不依赖固定路径）。

- 第一部分：使用说明（目录结构、依赖、用法、关键配置、自检、排障、迁移）
- 第二部分：问题记录（Chrome 无法安装扩展的根因、证据、修复与验证）
- 第三部分：脚本设计缘由与踩坑索引（为什么是这些固定值、为什么不用 auto_redirect、为什么统一到 deploy.sh）
- 第四部分：Windows 虚拟机（Omarchy `omarchy windows vm`）问题与踩坑记录
- 第五部分：实战演进教程——从踩坑时间线理解 sing-box 核心机制（桌面端 + 手机端 SFA/SFI）

---

# 第一部分：使用说明

## 目录结构

```
.
├── 00-tailscale.json         # Tailscale DNS drop-in（-C 目录合并，00- 排在 config.json 前）
├── 01-direct-allow.json      # 误杀域名直连白名单 drop-in（排在广告拦截规则前）
├── clash2singbox.py          # Clash YAML / sing-box JSON 自动识别与加固生成器（含 --mobile）
├── config.json               # 当前生效的桌面端配置快照
├── deploy.sh                 # 校验、安装到 /etc/sing-box、刷新手机与 macOS 配置、重启服务、处理 rp_filter
├── macos-profiles/           # macOS 专属输出目录（SFM 单文件配置）
│   └── sing-box-macos.json   # macOS SFM 单文件配置（deploy.sh 会自动同步刷新）
├── mobile-profiles/          # 手机端专属输出目录（SFA Android / SFI iOS 单文件配置）
│   └── sing-box-mobile.json  # 手机通用单文件配置（deploy.sh 会自动同步刷新）
└── README.md                 # 本文件（使用说明 + 问题记录）
```

## 环境依赖

- Linux + systemd，可 `sudo`
- `sing-box` >= 1.14（本次验证版本：1.14.7），需要 TUN（root / `CAP_NET_ADMIN`）
- `python3` + PyYAML（`python3 -c 'import yaml'` 能通过）
- 目标机已有的系统服务单元：`/usr/lib/systemd/system/sing-box.service`（见文末示例）
- `deploy.sh` 会写 `/etc/sing-box/config.json`（目录需已存在）、并处理 `/etc/ufw/sysctl.conf` 或 `/etc/sysctl.d/99-sing-box-tun.conf` 的 `rp_filter`

## 版本跟进与维护约定

- `sing-box` 版本迭代较快，常有配置项弃用/移除（如 1.13 移除 `block` 出站、1.14 移除旧 `fakeip`/弃用 `download_detour`、1.15 弃用 `tun.stack`）。
- 每次改动配置、转换脚本（`clash2singbox.py`）或部署脚本（`deploy.sh`）**之前**，应先核查 `sing-box.sagernet.org` 官方最新版本发布说明与 Migration Guide（同时覆盖 **Linux 桌面端** 与 **移动端 SFA Android / SFI iOS**），确认无过时字段与弃用告警后再迭代脚本并同步文档。

## 快速开始

```bash
cd <本目录>

# 1) 自动识别 Clash YAML 或原生 sing-box JSON（文件或订阅 URL），规范化/加固为本机 sing-box 1.14+ 配置并部署
sudo ./deploy.sh "https://example.com/subscription"
# 或本地文件（Clash YAML / 原生 sing-box JSON 均可）
sudo ./deploy.sh /path/to/clash.yaml
sudo ./deploy.sh /path/to/sing-box.json

# 2) 仅部署当前目录已有的 config.json（不重新生成）
sudo ./deploy.sh

# 3) 只生成、不部署
python3 clash2singbox.py <source> -o config.json

# 4) 只启用混合代理端口、不启用 TUN（不需要 root 路由）
python3 clash2singbox.py <source> --no-tun -o config.json

# 5) 单独生成手机端单文件配置（SFA Android / SFI iOS 通用），默认输出到 mobile-profiles/sing-box-mobile.json
python3 clash2singbox.py <source> --mobile

# 6) 单独生成 macOS 端单文件配置（SFM），默认输出到 macos-profiles/sing-box-macos.json
python3 clash2singbox.py <source> --macos
```

常用参数（`clash2singbox.py`）：

- `--mobile`：生成手机端（SFA Android / SFI iOS/iPadOS）通用单文件配置（默认输出到 `mobile-profiles/sing-box-mobile.json`）；自动合并 `01-direct-allow.json` 白名单、**不写已弃用的 `tun.stack`**（适配 sing-box 1.15+ 原生 `sing-tun` 协议栈，零过时告警）、**不写 `strict_route: true`**（避免 iOS/iPadOS NetworkExtension 触发 `dial en0: i/o timeout`）、`default_domain_resolver` 使用加密 `dns_direct`（`223.5.5.5` DoH）且 `dns_local` 使用 `type: "local"` 专管 `private_domain`、保留蜂窝网 IPv6（不丢弃国内 `AAAA`）、保留最小化 `clash_api: {"default_mode": "rule"}`（启用 SFA/SFI 原生模式切换且不监听端口、不下载 Zashboard 以适配 iOS 50MB 内存限制）；若订阅仅含裸节点无策略组，自动补建 `Proxies` 选择器
- `--macos`：生成 macOS（SFM）单文件配置（默认输出到 `macos-profiles/sing-box-macos.json`）；包含 `mixed-in`（`127.0.0.1:7890`）+ `tun-in`（启用 `platform.http_proxy` 联动系统代理、省略 Apple NetworkExtension 不支持的 `strict_route` 与 1.15 已弃用的 `tun.stack`、**不写 `route_exclude_address`**——避免 macOS `NEIPv4Settings.excludedRoutes` 把 `100.64.0.0/10` 强行指到物理网卡 `en0/en1` 网关导致主动访问 Tailscale 不通）、自动合并 `00-tailscale.json` 与 `01-direct-allow.json`、`default_domain_resolver` 使用加密 `dns_direct`（`223.5.5.5` DoH）、保留最小化 `clash_api: {"default_mode": "rule"}`
- `--tun-stack {none,gvisor,system,mixed}`：手动覆盖桌面端 TUN `stack`（默认自动检测本机 `sing-box` 版本：`>= 1.15` 自动省略 `stack` 用原生栈，`< 1.15` 如 1.14.7 保留 `gvisor` 规避 Linux 7.1+ 内核回归）
- `--port 7890`：覆盖 mixed 入站端口（默认取订阅里的 `mixed-port`，否则 7890）
- `--api 127.0.0.1:9090`：Clash API 监听地址
- `--no-tun`：不生成 TUN 入站，也不生成 `dns_fakeip`

## 必须保持的两处关键配置（踩过的坑）

### 1. fake-IP 的 IPv6 段不要在 `fc00::/7` 里

`clash2singbox.py` 中 `dns_fakeip` 的固定取值：

```json
{
  "tag": "dns_fakeip",
  "type": "fakeip",
  "inet4_range": "198.18.0.0/16",
  "inet6_range": "2001:2::/48"
}
```

- **`inet6_range` 必须是 Chrome 不视为「本地网络」的前缀**，这里用 `2001:2::/48`（IPv6 基准测试段）。
- Chrome 把 `fc00::/7` 判为本地地址（本地表还包含 `fe80::/10`、`::1/128`、`::`、`2001:db8::/32`、`3fff::/20`、`fec0::/10`）。**不要用 `fc00::/18`、`2001:db8::/32` 等作为 fake-IP 段。**
- 违反后果：在 TUN + fake-IP 模式下，Chrome 安装扩展时下载图标被 Local Network Access 拦截（`net_error -385` / `ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS`），表现为 `Download error` / `Image decode failed`；换代理节点无效。
- `inet4_range` 的 `198.18.0.0/15` 不在 Chrome 的本地表里，可以保留 `198.18.0.0/16`。
- 详细根因与证据见第二部分。

### 2. sing-box 1.14 里 `http_clients` / `clash_api` 的 `detour` 不能指向 `DIRECT`

sing-box 1.14 会报：`detour to an empty direct outbound makes no sense`。

- 脚本现在会在 `download_detour` 为 `DIRECT`（或空）时**省略** `http_clients[].detour` 和 `clash_api.external_ui_download_detour`，保持「直接下载」原意。
- 如果需要走代理下载 rule-set / UI，调用 `convert_clash_to_singbox(..., download_detour="<某个代理出站 tag>")`。
- 该问题只在需要**重新下载 rule-set** 时触发；`sing-box check` 不初始化 rule-set，查不出来。

## 修改 fake-IP 网段后的必要步骤

`config.json` 开启了 `cache_file.store_fakeip = true`，fake-IP 映射会持久化在 `/var/lib/sing-box/cache.db`：

1. 修改 `clash2singbox.py` 与 `config.json`（或直接用脚本重新生成 `config.json`）
2. 清掉旧缓存，否则已解析的域名可能继续命中旧的 fake-IP：
   ```bash
   sudo rm -f /var/lib/sing-box/cache.db
   ```
3. 部署并重启：
   ```bash
   sudo ./deploy.sh
   ```
4. 重启 Chrome（或等 DNS 缓存过期）后再验证

## 运行架构与默认值

| 项目 | 值 |
|---|---|
| 安装后的配置 | `/etc/sing-box/config.json` |
| 服务单元 | `sing-box.service`（`ExecStart=/usr/bin/sing-box -D /var/lib/sing-box -C /etc/sing-box run`） |
| 服务状态目录 | `/var/lib/sing-box`（含 `cache.db`、`ui/`） |
| TUN 地址 | `198.19.0.1/30`、`fdfe:dcba:9876::1/126`（gvisor 栈，auto_route） |
| TUN DNS | `198.19.0.1` |
| 混合代理 | `127.0.0.1:7890` |
| 原生 API / 官方仪表盘 | `http://127.0.0.1:9090/dashboard/`（`services` `type: "api"` + 官方 `SagerNet/sing-box-dashboard`） |
| fake-IP | `198.18.0.0/16`（A）、`2001:2::/48`（AAAA） |
| 上游 DNS | `dns_local`/`dns_direct`：223.5.5.5；`dns_remote`：DoH 1.1.1.1，经主选择器 |

其余路由规则、节点、选择器等均按订阅内容生成。

## 部署后自检清单

```bash
systemctl is-active sing-box                              # 期望 active
systemctl status sing-box --no-pager -n 20                # 无 FATAL/持续重启
ip -4 -br addr show tun0                                  # 有 tun0 地址
journalctl -u sing-box -n 80 --no-pager | grep -E 'FATAL|ERROR'
journalctl -u sing-box -n 200 --no-pager | grep 'exchanged AAAA' | tail   # 期望 2001:2::x，而不是 fc00::x
```

验证 fake-IP 正常（需要 `dig`，没有则看上面的 DNS 日志）：

```bash
dig +short @198.19.0.1 lh3.googleusercontent.com AAAA    # 期望 2001:2::x
dig +short @198.19.0.1 lh3.googleusercontent.com A       # 期望 198.18.x.x
```

Chrome 侧验证（可选）：

- 打开 Chrome 应用商店安装任意扩展，能弹出「添加扩展」确认框而不是立刻失败
- 或用 `--log-net-log` 抓取日志，确认图标请求没有 `net_error -385`

## 故障排查

| 现象 | 原因 / 处理 |
|---|---|
| 重启后立刻退出，日志 `FATAL ... detour to an empty direct outbound makes no sense` | `http_clients[].detour` 或 `clash_api.external_ui_download_detour` 指向了 `DIRECT`；删掉该字段（本目录脚本已处理） |
| 重启后 FATAL `initialize rule-set ... Get https://...` | rule-set 下载失败：检查订阅/网络，或是否误删了 `cache.db` 且代理不可用；确认下载器没有非法 detour |
| 改了 `inet6_range`，但 DNS 仍返回旧的 `fc00::x` | 没清 `/var/lib/sing-box/cache.db`，或 Chrome 自己缓存了旧记录（完全退出 Chrome 再开） |
| Chrome 装扩展报 `Download error` / `Image decode failed`，换节点无效 | 检查 fake-IP IPv6 是否为 `fc00::/7` 内；按上面「必须保持」第 1 条改段、清缓存、重部署 |
| 商店加载很慢、部分请求 `ERR_CONNECTION_CLOSED` / `-100` | 代理节点质量问题（连接被重置/超时），与 LNA 拦截是两个独立因素；在面板里换一个稳定节点或固定节点 |
| 订阅里出现新协议/新规则导致 `ValueError: Unsupported proxy type ...` | 脚本目前只实现了 `trojan / ss / vless / vmess / hysteria2`，内联规则只支持 `DOMAIN / DOMAIN-SUFFIX / DOMAIN-KEYWORD / IP-CIDR(6)`，rule-provider 的 URL 转换只匹配特定来源；需扩展脚本 |
| `ufw reload` 后网络整体超时、sing-box 日志大量 i/o timeout | `/etc/ufw/sysctl.conf` 的 `rp_filter=1` 被 UFW 重新应用；运行 `sudo ./deploy.sh` 或 `sysctl -w net.ipv4.conf.all.rp_filter=2` 与 `default` 均可恢复，脚本已持久化处理（见第三部分 3.5） |
| Windows VM 的 `127.0.0.1:8006` 打不开或登录反复弹窗 | 8006 是 dockur/windows 的 noVNC，不是 Proxmox；登录问题多半是用户名输错或容器未启动（`restart: "no"`），见第四部分 |
| Windows VM 下载卡在 0 字节 / 容器内访问外网全部 `connection refused` | 微软分流默认 DIRECT 或 Docker SNAT + TUN 回程冲突；见第四部分 4.2 |
| Tailscale `NoState` / 连不上协调服务器（`register request ... context deadline exceeded`） | sing-box fake-IP 劫持了 `controlplane.tailscale.com`；用独立 drop-in `00-tailscale.json` 把 `tailscale.com`/`tailscale.io` 走 `dns_tailscale`（真实解析），见第二部分「Tailscale 无法连接」 |

> 说明：`sing-box check` 只做语法校验，不下载 rule-set、不创建 TUN，不能替代一次实际的 `deploy.sh` 或启动验证。

## 迁移 / 备份

- 直接复制整个目录到新机器即可，`deploy.sh` 用自身所在目录定位文件，不依赖绝对路径。
- 目标机准备：
  1. 安装 `sing-box` >= 1.14
  2. 安装 `python3` + PyYAML
  3. 创建 `/etc/sing-box` 目录与 `sing-box` 系统用户/组，放置 `sing-box.service` 单元
  4. 用 `sudo ./deploy.sh "<订阅源>"` 重新生成配置（订阅里的节点和规则会变，不要指望旧的 `config.json` 长期有效）
- `config.json` 只是当前的一次快照；换订阅后应重新生成并检查 `inet6_range` 仍为 `2001:2::/48`。

### 参考 systemd 单元（`/usr/lib/systemd/system/sing-box.service`）

```ini
[Unit]
Description=sing-box service
Documentation=https://sing-box.sagernet.org
After=network.target nss-lookup.target network-online.target

[Service]
User=sing-box
StateDirectory=sing-box
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE CAP_SYS_PTRACE CAP_DAC_READ_SEARCH
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_RAW CAP_NET_BIND_SERVICE CAP_SYS_PTRACE CAP_DAC_READ_SEARCH
ExecStart=/usr/bin/sing-box -D /var/lib/sing-box -C /etc/sing-box run
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=10s
LimitNOFILE=infinity

[Install]
WantedBy=multi-user.target
```

---

# 第二部分：问题记录

## 问题记录：Chrome 无法安装扩展（Download error / Image decode failed）

- 日期：2026-12-18（凌晨，Asia/Shanghai）
- 环境：Linux（Omarchy / Arch 系）、Chrome `159.0.8154.58`、sing-box `1.14.7`（TUN + fake-IP）、代理规则由 Clash 订阅经 `clash2singbox.py` 生成
- 影响：Chrome 应用商店点击「Add to Chrome」安装任何扩展都失败，界面报 `Download error` / `Image decode failed`；换代理节点无效
- 状态：**已修复并验证**

### 1. 现象

1. 在 Chrome Web Store 打开扩展页面（如 Vimium C，ID `hfjbmagddngcpeloejdejnfgbamkjaeg`），点「Add to Chrome」后安装不成功。
2. 报错包含 `Download error` 与 `Image decode failed`。
3. 用户多次切换 sing-box 代理节点，现象不变。
4. 同时期 sing-box 日志里偶发 `connection reset by peer`，网页加载很慢，容易误判为「节点问题」。

### 2. 结论（根因）

**根因是 Chrome 的 Local Network Access（LNA，本地网络访问保护）拦截了扩展图标请求；触发原因是 sing-box fake-IP 的 IPv6 段 `fc00::/18` 落在 Chrome 认定的「本地网络」`fc00::/7` 内，与代理节点无关。**

链条：

1. sing-box 开启 TUN + fake-IP DNS：`dns_fakeip` 的 `inet4_range = 198.18.0.0/16`、`inet6_range = fc00::/18`。
2. Chrome 安装商店扩展时，浏览器进程先通过 `WebstoreInstallHelper` 下载 `info.iconUrl`（`https://lh3.googleusercontent.com/...`）。
3. Chrome 对 `lh3.googleusercontent.com` 发起 DNS 查询，sing-box 的 fake-IP 返回：
   - `AAAA fc00::45`
   - `A 198.18.0.101`
   Chrome 优先走 IPv6，连接 `[fc00::45]:443`。
4. Chrome 的地址空间表把 `fc00::/7`（IPv6 ULA）归类为 `kLocal`（本地网络）。这次图标请求由浏览器进程发起，其 `local_network_access_request_policy` 为 `kPermissionBlock`；`LocalNetworkAccessChecker::CheckAddressSpace()` 判定「公网 → 本地」且策略为必须阻止，返回 `ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS`（`net_error = -385`）。
5. 图标下载失败，`extensions/browser/webstore_install_helper.cc` 将其归一为 `kImageDecodeError = "Image decode failed"`，安装流程中止；商店页面/UI 显示为 `Download error` / `Image decode failed`。
6. 换任何代理节点都不会改变 Chrome 对 `fc00::45` 的地址空间判定（拦截发生在 Chrome 内部、发起连接阶段），所以「换节点无效」。

### 3. 关键证据

#### 3.1 排除策略与扩展本身

- `/etc/opt/chrome/policies/managed/` 下只有 `omarchy.json`、`omarchy-extensions.json`（force-install 3 个 Omarchy CRX）、`color.json`；**没有** `ExtensionInstallBlocklist`。
- 商店页面里 `chrome.webstorePrivate.getExtensionStatus('hfjbmagddngcpeloejdejnfgbamkjaeg')` 返回 `"installable"`，策略允许安装。
- 用隔离的临时 Chrome 配置（`--user-data-dir=/tmp/... --remote-debugging-port=9223`，不影响用户正在运行的 Chrome）复现；点击「Add to Chrome」时挂钩 `chrome.webstorePrivate.beginInstallWithManifest3`，回调返回：

```json
{"cbResult":"icon_error"}
```

#### 3.2 netlog（Chrome `--log-net-log`）——决定性证据

对图标 URL 的 `URLRequest`（source id 862/955 等）：

```
LOCAL_NETWORK_ACCESS_CHECK
URL_REQUEST_DELEGATE_CONNECTED  net_error = -385
URL_REQUEST_START_JOB           net_error = -385
REQUEST_ALIVE                   net_error = -385
```

同一请求的 DNS 结果：

```
HOST_RESOLVER_SYSTEM_TASK  address_list = ["[fc00::45]:0", "198.18.0.101:0"]
TCP_CONNECT  address_list = ["[fc00::45]:443"]
```

`-385` 即 `net::ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS`（见 Chromium `net/base/net_error_list.h`）。

对照：换用不同启动参数时，只要 LNA 真正放行、请求改为失败，错误是 `-100`（`ERR_CONNECTION_CLOSED`，节点重置），说明「LNA 拦截」与「节点不稳定」是两个独立因素。

#### 3.3 sing-box 日志

```
dns: exchanged AAAA lh3.googleusercontent.com. 1 IN AAAA fc00::45
dns: exchanged A lh3.googleusercontent.com. 1 IN A 198.18.0.101
inbound/tun[tun-in]: inbound connection to [fc00::45]:443
outbound/trojan[...]: outbound connection to lh3.googleusercontent.com:443
```

说明 DNS 确实下发了 `fc00::45`，且连接确实被送到代理节点（所以「网络是通的」，只是被 Chrome 在连接建立后按地址空间策略拒绝）。

#### 3.4 Chromium 源码依据（main 分支，2026-12）

- 地址空间表（`services/network/public/cpp/ip_address_space_util.cc`）：
  - IPv6 本地段包含 `fc00::/7`（`IPAddressSpace::kLocal`），另有 `fe80::/10`、`::1/128`、`::`/128、`2001:db8::/32`、`3fff::/20`、`fec0::/10`。
  - IPv4 本地段包含 `127/8`、`10/8`、`172.16/12`、`192.168/16`、`169.254/16`、`0.0.0.0/32`、`0/8`、`100.64/10`；**`198.18.0.0/15` 不在其中**（按 public 处理）。
- `TransportInfoToIPAddressSpace()`（同文件）对 `kDirect` / `kCached` 直接返回 `IPEndPointToIPAddressSpace(info.endpoint)`，**不应用** `--ip-address-space-overrides` 或策略 overrides（overrides 只对显式代理连接生效）。
- `LocalNetworkAccessChecker::CheckAddressSpace()`（`services/network/local_network_access_checker.cc`）：
  - 即使 `kLocalNetworkAccessChecks` 关闭，仍走旧逻辑 `IsLessPublicAddressSpace(resource, client)`，对「公网 → 本地」继续拦截；
  - 策略为 `kPermissionBlock` 时返回 `kLNAPermissionRequired`，没有权限即拒绝，网络错误 `-385`。
- 图标错误文案：`extensions/browser/webstore_install_helper.cc` 中 `constexpr char kImageDecodeError[] = "Image decode failed";`，在图标获取/解析失败时返回该错误。

#### 3.5 为什么 curl 能下、页面图片能显示

- `curl` 不执行 Chrome 的 LNA 检查，节点健康时直接访问图标 URL 能拿到合法 PNG（例如 24587 字节，128×128 RGBA）。
- 页面里的 `<img>` 等子资源由渲染进程发起，客户端安全策略与浏览器进程的扩展安装下载不同（允许/提示），所以页面能显示；只有「安装扩展下载图标」这条 `kPermissionBlock` 请求被拦。

### 4. 排查时间线（摘要）

1. 检查 Chrome managed policies、扩展商店状态 → 未发现封禁。
2. 隔离 Chrome + CDP 复现：`beginInstallWithManifest3` → `icon_error`。
3. curl 直取图标 URL：最初 5/5 失败（`TLS connect error ... unexpected eof`），sing-box 日志显示当时自动选择器落在故障节点 `🇸🇬 直連｜新加坡-02`，出现大量 `connection reset by peer`。
4. 通过 Clash API（`http://127.0.0.1:9090`）对各节点测图标 URL 延迟，`新加坡-02` 503、其余可用；随后自动切换回健康节点，curl 3/3 成功。**但用户重试安装仍报 `Download error / Image decode failed`**。
5. 重新抓 netlog：图标请求拿到 `fc00::45` 后被 `LOCAL_NETWORK_ACCESS_CHECK` 以 `-385` 拒绝 → 定位到 fake-IP IPv6 段与 LNA 的冲突。
6. 逐一验证无效的绕过方案（见下节）。
7. 实施修复：`inet6_range` 改为 `2001:2::/48`；按计划清 `cache.db` 后重启。
8. 清 `cache.db` 后启动失败，暴露第二个隐藏问题：rule-set 重新下载时 `detour: DIRECT` 触发 sing-box 1.14 FATAL（见第 6.2 节）。修复下载器 detour 后重新部署，启动成功。
9. 重新验证 DNS / curl / Chrome 安装流程，全部通过。

### 5. 验证过但无效（或不适用的「偏方」）

| 尝试 | 结果 | 原因 |
|---|---|---|
| 切换代理节点 / 固定健康节点 | 不能解决 `icon_error` | LNA 拦截发生在 Chrome 内部；节点只影响连接质量（-100、慢） |
| `--disable-features=LocalNetworkAccessChecks` | 不能解决 | 源码中 feature 关闭时仍走 `else` 分支 `IsLessPublicAddressSpace` 拦截「公网→本地」；实测日志里 `-385` 仍会出现 |
| `--ip-address-space-overrides=fc00::/18=public,198.18.0.0/16=public` | 无效 | `TransportInfoToIPAddressSpace` 对直连连接忽略 override，仍按 endpoint 的 `fc00::45` 判为 local；实测仍 `-385` |
| Chrome 策略 `LocalNetworkAccessIpAddressSpaceOverrides` | 未采用 | 同样只作用于 override 路径，`direct` 连接的 LNA 判定不走它（且需写 `/etc/opt/chrome/policies/managed`） |
| 修复 uBlock Origin | 不适用 | 该扩展已从商店下架/MV2 被 Chrome 159 硬禁用，属独立问题；替代为 uBlock Origin Lite |

### 6. 修复与验证

#### 6.1 修复一：fake-IP IPv6 段改为 `2001:2::/48`

`clash2singbox.py`（生成器）与 `config.json`（当前快照）中 `dns_fakeip`：

```diff
 "inet4_range": "198.18.0.0/16",
-"inet6_range": "fc00::/18",
+"inet6_range": "2001:2::/48",
```

`2001:2::/48` 是 IPv6 基准测试段，不在 Chrome 的本地地址表内，Chrome 会把它当作 public，LNA 不再拦截。

#### 6.2 修复二（清缓存后暴露）：sing-box 1.14 的 `detour: DIRECT` 问题

- `config.json` 开启了 `cache_file.store_fakeip = true`，fake-IP 映射持久化在 `/var/lib/sing-box/cache.db`；改 fake-IP 段时必须清掉旧缓存，否则会继续命中旧的 `fc00::45`。
- 清掉 `cache.db` 后，sing-box 启动需要重新下载所有 rule-set（来自 `gh-proxy.com`），此时 FATAL 退出：

```
start router: initialize rule-set[...]: Get "https://gh-proxy.com/...": detour to an empty direct outbound makes no sense
```

- 原因：生成器把 `http_clients[].detour` 和 `experimental.clash_api.external_ui_download_detour` 都写成了 `"DIRECT"`；sing-box 1.14 不允许 `detour` 指向内置 DIRECT 出站。之前能启动只是因为 rule-set 有缓存、从未真正走下载；`sing-box check` 也不会初始化 rule-set，查不出来。
- 修复：在 `clash2singbox.py` 中新增：

```python
# sing-box 1.14 rejects `detour` pointing at the built-in DIRECT outbound
rule_set_detour = None if download_detour in (None, "", "DIRECT") else download_detour
```

  并在 `http_clients` 与 `clash_api` 中仅当 `rule_set_detour` 非空时才写入 `detour` / `external_ui_download_detour`。`config.json` 同步删除这两处 `"detour": "DIRECT"`。
- 验证：用改后的真实配置去掉 TUN 入站、以非 root 在临时状态目录运行 `sing-box run` 100 秒，rule-set 全部下载成功、无 FATAL；脚本 TUN / `--no-tun` 两种模式用合成 Clash YAML 生成均通过 `sing-box check`。

#### 6.3 最终验证结果

- `systemctl is-active sing-box` → `active`；`/etc/sing-box/config.json` 与 Work 副本 `diff` 完全一致。
- DNS 日志：`dns: exchanged AAAA lh3.googleusercontent.com. 1 IN AAAA 2001:2::e`。
- `curl` 图标 URL：`http=200 size=24587 type=image/png ip=2001:2::e time=0.31s`，PNG 完整。
- 隔离 Chrome（无任何绕过参数）点「Add to Chrome」：
  - `beginInstallWithManifest3` 不再返回 `icon_error`，进入正常确认安装流程；
  - netlog 中图标请求得到 `HTTP/1.1 200`，**`net_error -385` 出现次数为 0**。
- 用户侧只需完全退出并重启 Chrome（清掉旧 DNS/连接缓存）后再次安装即可。

### 7. 经验与预防

1. **fake-IP 的 IPv6 段不要落在 `fc00::/7`**；也不要使用 `2001:db8::/32`、`3fff::/20`、`fe80::/10`、`fec0::/10` 等 Chrome 本地表里的前缀。推荐固定 `2001:2::/48`（或直接省略 `inet6_range`，只用 IPv4 fake-IP `198.18.0.0/16`）。
2. **清 `cache.db` 等于强制重新下载 rule-set**：清之前确认下载器配置（`http_clients` 的 detour）在目标 sing-box 版本合法；否则会陷入启动失败循环。
3. **`sing-box check` 不是启动验证**：它不下载 rule-set、不创建 TUN；排障时应以实际 `systemctl restart` 后的日志为准。
4. **两个问题要分开看**：LNA 拦截（`-385`，换节点无效）与节点连接重置（`-100`、慢，需要换/固定节点）是独立因素，不要混为一谈。
5. 若将来需要让浏览器侧彻底不依赖 fake-IP 地址空间，可考虑给特定域名配置真实 DNS 解析（不走 fake-IP），但当前 `2001:2::/48` 方案已验证且无需改动路由。

### 8. 附录：复现/验证用命令

```bash
# 以隔离配置启动一个不影响日常 Chrome 的调试实例（示例端口 9223）
google-chrome --user-data-dir=/tmp/cprof --remote-debugging-port=9223 \
  --no-first-run --no-default-browser-check about:blank

# 抓 netlog（含敏感信息，仅本地排查）
google-chrome --user-data-dir=/tmp/cprof --remote-debugging-port=9223 \
  --log-net-log=/tmp/netlog.json --net-log-capture-mode=IncludeSensitive about:blank

# 在 netlog 中查图标 URL 是否被 LNA 拦截
python3 - <<'PY'
import json
d=json.load(open('/tmp/netlog.json'))
c={v:k for k,v in d['constants']['logEventTypes'].items()}
for e in d['events']:
    p=e.get('params') or {}
    if isinstance(p,dict) and p.get('net_error')==-385:
        print('BLOCKED_BY_LNA', e.get('time'), c.get(e.get('type')))
PY

# 直接验证 fake-IP 与图标下载
journalctl -u sing-box -n 200 --no-pager | grep 'exchanged AAAA' | tail
curl -sS -m 20 -o /tmp/icon.png -w 'http=%{http_code} size=%{size_download} type=%{content_type} ip=%{remote_ip}\n' \
  'https://lh3.googleusercontent.com/ltcAxz3KXMOEZqvYboNltvWZB9iSe3kB756GmfcqFnHIIA-BP9InFsZjl_GTvJm3bAfBtKhQqQ7a-D0-2u0a3vAIdOo'
file /tmp/icon.png

# 查看 Clash API 当前节点（sing-box 内置 API，无 secret 时直接 GET）
curl -s 'http://127.0.0.1:9090/proxies' | jq -r 'to_entries[] | select(.value.now) | "\(.key) -> \(.value.now)"'
```

> 注：图标 URL 里的扩展图标路径会随扩展更新变化，复现时以商店页面实际 `iconUrl` 或当前扩展为准；上述 URL 为 Vimium C 当时的图标。

---

## 问题记录：国内网站偶发打不开（DNS 返回 IPv6 而本机无 IPv6）

- 日期：2026-12-18（晚，Asia/Shanghai）
- 环境：Linux（Omarchy / Arch 系）、sing-box `1.14.7`（TUN + fake-IP）、当前网络 `DNCY2#L` 无全局 IPv6
- 影响：百度/淘宝/哔哩哔哩/QQ 等国内站点**时通时不通**，失败时报 `TLS connect error ... unexpected eof`；Google 等走代理的国外站正常
- 状态：**已修复并验证**

### 1. 现象

1. sing-box TUN 运行时，国内站间歇性打不开：同一站点一会儿 200（IPv4）、一会儿失败（IPv6）。
2. 失败时客户端拿到的是真实 IPv6 地址（`2409:8c20:...` 等）。
3. 国外/代理站点正常（走 fake-IP `2001:2::x`）。

### 2. 结论（根因）

**根因：当前网络不提供全局 IPv6，但 sing-box 的 `dns_direct`（223.5.5.5 DoH）对国内域名返回了真实 AAAA（IPv6）记录；优先 IPv6 的客户端去连这些 IPv6，拨不通就失败。时好时坏是因为客户端在 IPv6/IPv4 之间随机选择（Happy Eyeballs）。**

链条：

1. 本机网络只有链路本地 IPv6（`fe80::`），无全局 IPv6、无默认 IPv6 路由。
2. sing-box DNS 规则里 `private_domain/cn_domain → dns_direct`，`dns_direct` 返回真实 A + AAAA。
3. 客户端对国内域名同时查 A/AAAA，Chrome/curl 常优先用 IPv6。
4. IPv6 连接进 TUN → 路由 `cn_ip → 🇨🇳 中国大陆(DIRECT)` → DIRECT 拨真实 IPv6 → `network is unreachable`。
5. 失败表现为 `TLS unexpected eof`，客户端不一定回退 IPv4，于是"时通时断"。

### 3. 关键证据

```text
# resolvectl query www.baidu.com（修复前，同时回了 IPv6 和 IPv4）
www.baidu.com: 2409:8c20:6:123c:...   （IPv6）
               2409:8c20:6:1794:...
               223.109.82.212          （IPv4）

# curl 抓到走 IPv6 的那次
curl: (35) TLS connect error: ... unexpected eof
www.baidu.com: 000 ip=2409:8c20:6:123c:...

# sing-box 日志
outbound/direct[DIRECT]: dial tcp [2409:8c20:...]:443 ... connect: network is unreachable

# 本机确实无 IPv6
ip -6 addr show wlp1s0   # 只有 fe80:: 链路本地
ip -6 route              # 无 default 路由
```

### 4. 修复与验证

**修复：加一条 DNS 规则，拒绝国内/私有域名的 AAAA 查询。**

`clash2singbox.py`（生成器）与 `config.json`（快照）中，在 `private_domain/cn_domain → dns_direct` 之前插入：

```json
{
  "query_type": ["AAAA"],
  "rule_set": ["private_domain", "cn_domain"],
  "action": "reject"
}
```

- `query_type` 是合法的 DNS 规则匹配字段（现有 fake-IP 默认规则就在用 `["A","AAAA"]`）。
- `action: reject` 对匹配到的查询返回 `REFUSED`（源码 `dns/router.go` 的 `dnsRefusedResponse`），只拦 AAAA 这一条，A 查询照常走 `dns_direct` 返回 IPv4。
- 国外/代理域名的 fake-IP IPv6（`2001:2::/48`）不受影响；Tailscale 的 `fd7a::` 也不受影响。

验证：`resolvectl query` 对国内域名只回 IPv4、不再回 AAAA；curl 连测 8 轮国内站全部 200（IPv4）。

### 5. 经验与预防

1. **`domain_strategy` 不是 DNS server 字段**：sing-box 1.14 的 DNS 解析策略在顶层 `dns.strategy`（`DNSClientOptions.Strategy`），DNS server 对象没有该字段；随手加的未知字段能过 `sing-box check`（被忽略）但不起作用。改字段名前先对照源码 `option/dns.go`。
2. **"时好时坏"不一定是节点/配置抖动**：客户端 IPv6/IPv4 选择是随机的，表现就是间歇性。先确认 DNS 是否同时回了 A 和 AAAA。
3. **精细化优于全局开关**：本方案只对国内域名收 IPv6；顶层 `dns.strategy: ipv4_only` 会把代理 fake-IP 的 IPv6 也一起关掉，更粗放、有回归风险。
4. 判断本机是否有 IPv6：`ip -6 addr` / `ip -6 route`；判断网络是否真没 IPv6 前缀：看 `ip -6 route` 里有没有 `proto ra` 的 `240x::/64` 路由。

---

## 问题记录：Tailscale 无法连接（sing-box fake-IP 劫持控制面）

- 日期：2026-12-19（Asia/Shanghai）
- 环境：Linux（Omarchy / Arch 系）、sing-box `1.14.7`（TUN + fake-IP）、独立 `tailscaled`（官方守护进程）
- 影响：`tailscale status` 报 `NoState`（未登录），健康检查报「无法连接协调服务器」+「登录失败：`register request ... context deadline exceeded`」，整个 Tailnet 不可用
- 状态：**已修复并验证**

### 1. 现象

1. `tailscale status` 显示 `NoState`，本机没有 Tailscale IP，也看不到任何 peer。
2. 健康检查两条报错：无法连接协调服务器；登录失败（`register request: Post "https://controlplane.tailscale.com/machine/register" ... context deadline exceeded`）。
3. `tailscaled` 服务本身 `active`（在运行），日志约每 30s 重试注册一次，每次都超时。
4. 同期 sing-box 代理与普通上网正常，看起来「只有 Tailscale 坏了」。

### 2. 结论（根因）

**根因：sing-box 以 TUN + fake-IP 模式运行，接管了整机 DNS 和流量。Tailscale 的协调服务器 `controlplane.tailscale.com` 被 fake-IP 解析成 `198.18.x.x`（假地址），其控制面流量被强行送进代理出站，这条路对 tailscaled 不通，注册请求反复超时，于是始终登录不上。**

链条：

1. sing-box 开启 `auto_route` + `dns_fakeip`（`198.18.0.0/16`），`hijack-dns` 接管所有 DNS。
2. `controlplane.tailscale.com` 是国外域名，不在 `private_domain` / `cn_domain` 直连规则内，命中兜底 fake-IP 规则，返回 `198.18.x.x`。
3. tailscaled 连 `198.18.x.x:443`，流量进 TUN 后被 sing-box 按域名送进兜底代理出站。
4. 代理这条路对 tailscaled 的控制面连接不通（tailscaled 先试 Noise/UDP 拨号失败，日志 `forcing port 443 dial due to recent noise dial`，退回 443 仍超时），注册请求 `context deadline exceeded`。
5. 本机 `route_exclude_address` 已经排除了 `100.64.0.0/10`（Tailscale 的 CGNAT 网段），但那只保护「节点间互访」，**不覆盖协调服务器（控制面）**，所以注册这一步过不去。

关键点：**不是 Tailscale 坏了，也不是网络坏了，是 sing-box 的 fake-IP 劫持把 Tailscale 的控制面流量送进了错误的路径。**（此前第三部分 3.2 的网段规划只考虑了 IP 层的 `100.64.0.0/10` 排除，这次漏的是**控制面域名**会被 fake-IP 劫持。）

### 3. 关键证据

1. `tailscale status --json`：`BackendState=NoState`、`Self.Online=false`、`Health` 两条报错。
2. `getent ahostsv4 controlplane.tailscale.com` 返回 `198.18.x.x`（sing-box fake-IP 网段），而不是真实公网 IP。
3. `ip rule` 显示 sing-box 的 TUN（`198.19.0.1/30`）用 `lookup 2022` 接管所有流量；`resolvectl status` 显示 tun0 以 `~.` 路由域接管 DNS。
4. `tailscaled` 日志反复出现 `control: controlhttp: forcing port 443 dial due to recent noise dial` + `register request ... context deadline exceeded`。
5. **决定性验证**：临时 `systemctl stop sing-box` 后 `tailscale up` 立即登录成功；重新启动 sing-box 又回到无法连接。坐实根因就是 sing-box 劫持。

### 4. 方案对比（为什么最终选「方案 1：DNS 排除」）

前提说明：这只影响「Tailscale 控制面（协调/注册/DERP 映射）」。节点间互访走 `100.64.0.0/10`，已被 `route_exclude_address` 排除，不受影响。

#### 方案 1：DNS + 路由「排除」（把 Tailscale 域名拉出 fake-IP，走直连）—— ✅ 采用

- 做法：DNS 规则里给 `tailscale.com` / `tailscale.io` 走 `dns_direct`（真实解析）；路由规则里给这两个域走 `DIRECT`。
- 优点：外科手术式，只动 Tailscale 相关域名，其余分流/翻墙完全不变；改动小、可回滚；完整保留独立 tailscaled 的能力（Serve/Funnel、Tailscale SSH、netcheck、官方 CLI 等）。
- 缺点：依赖「控制面在国内可直连」这一前提（本机已验证可直连）；域名级路由规则依赖 SNI 嗅探（Tailscale 的控制面 HTTPS / DERP 都带 SNI，可命中）。
- 结论：对「把 Tailscale 当系统级组网基础设施」的需求，这是代价最小、能力保留最完整的方案。

#### 方案 2：停用 fake-IP（全局改真实解析）

- 做法：去掉 `dns_fakeip`，DNS 全部改成真实解析（redir-host 风格）。
- 优点：从根上消灭「fake-IP 劫持」这一类问题，Tailscale 和所有直连域名都拿真实 IP。
- 缺点：改动大、影响面广；本仓库靠 fake-IP 做域名分流与防污染，去掉后需重新验证防污染/域名分流效果，风险高，还要同步改生成器。
- 结论：不采用——为修一个 Tailscale 动整个 DNS 架构不划算。

#### 方案 3：用 sing-box 内置 tailscale endpoint 替代独立 tailscaled

- 做法：sing-box 1.14 已内置 Tailscale 支持，可当一条出站/endpoint 使用，少一个系统服务、少一张 TUN 网卡。
- 缺点（结合本机环境，损失/退化严重）：
  1. **完全缺失**：Tailscale Serve & Funnel、Taildrive、Tailnet Lock、App Connectors、Shields Up / 主机防火墙联动、多账号快速切换（`tailscale switch`）、姿态检查与策略管理（Posture Checking / syspolicy）、官方 Web UI / 托盘 / LocalAPI（`tailscale` CLI 与依赖 `/run/tailscale/tailscaled.sock` 的桌面插件全部失效）。
  2. **能力打折**：sing-box 服务以受限用户运行（非 root），Tailscale SSH 无法提权切换登录用户；Taildrop 文件归属变成服务用户，使用习惯变差；改 `exit_node` / `advertise_routes` / `accept_routes` 都要改 `config.json` 并重载/重启 sing-box，会瞬断所有代理连接，失去独立热切换。
  3. **架构损失**：默认不建 `tailscale0` 网卡（程序无法 bind 到 Tailscale IP，`tcpdump -i tailscale0` / `ping` / `tailscale wait` 等系统级工具失效）；缺 `tailscale netcheck` / `dns status` / `whois` / `nc` / `metrics` / `debug` 等深度排错手段；**sing-box 与 Tailscale 生命周期绑定**——sing-box 崩了或配置写错一个逗号，Tailscale 一起断，失去「远程 SSH 救砖」通道。
- 结论：不采用——对「需要独立稳定、随时 SSH 救砖、用官方 CLI / Serve / netcheck」的用法是明显降级。只有当 Tailscale 只是当作 sing-box 的一条普通线路、且不在乎上述特性时才值得考虑。

**最终：方案 1。**

### 5. 修复与验证

#### 5.1 修复内容（最终形态：独立 drop-in `00-tailscale.json`，只修 DNS）

> 演进：最初直接在 `config.json` + 生成器 `clash2singbox.py` 里加了两条规则（DNS `dns_direct` + 路由 `DIRECT`）。实测发现**路由 `DIRECT` 是多余的**（tailscaled 自带 `fwmark 0x80000` 已绕过 tun0 直连），且改 `config.json`/生成器会与订阅更新耦合。最终收敛为**独立 drop-in 文件、只修 DNS、不动路由**。

**不要改 `config.json`**，而是新建 `/etc/sing-box/00-tailscale.json`（`sing-box check -C` 已实测合并合法）：

```json
{
  "dns": {
    "servers": [
      { "tag": "dns_tailscale", "type": "https", "server": "223.5.5.5", "path": "/dns-query" }
    ],
    "rules": [
      { "query_type": ["AAAA"], "domain_suffix": ["tailscale.com", "tailscale.io"], "action": "reject" },
      { "domain_suffix": ["tailscale.com", "tailscale.io"], "server": "dns_tailscale" }
    ]
  }
}
```

为什么这是方案 1 的最优解（均经 `sing-box merge` / `ip rule` / 实机解析验证）：

1. **零耦合、不被订阅/模板更新覆盖**：`-C /etc/sing-box` 按字典序合并目录下所有 JSON；以后重生成/覆盖 `config.json`，drop-in 纹丝不动。单独定义专属 tag `dns_tailscale`（阿里 DoH `223.5.5.5` 直连）——实测 `controlplane / login / derp16d / log` 四个 tailscale 域名均秒解且无污染（返回 `192.200.0.x`、`192.73.x.x`、`199.165.x.x` 等真实公网 IP，而非 `198.18.x.x` 假地址）；即便以后换模板把 `dns_direct` 改名或删掉，也不会报错。
2. **`00-` 前缀把规则顶到 `dns.rules` 最前**（`sing-box merge -C` 实测顺序：`0:tailscale AAAA拒绝 → 1:tailscale 走 dns_tailscale → 2:广告reject → 3/4:clash_mode → 5:cn/private AAAA拒绝 → … → 7:fakeip`），一举解决四个隐患：
   - 排在 `dns_fakeip` 之前：永远返回真实 IP，不再掉进 fake-IP 路由黑洞；
   - 排在广告规则（秋风广告规则 / anti_ad_domain）之前：防止 `log.tailscale.com` / `log.tailscale.io` 被误拦；
   - 排在 `clash_mode: global` 之前：即便切全局代理、甚至代理节点挂了，Tailscale 仍稳定直连解析，完全解耦于代理可用性；
   - **显式拒绝 tailscale 域名的 AAAA、只回 IPv4**：本机无全局 IPv6（见「国内站 IPv6」那条记录），浏览器/curl 等程序优先 IPv6 就会 `ERR_CONNECTION_CLOSED`；drop-in 用 `query_type: AAAA → reject` 先拦掉 IPv6，让客户端回退 IPv4。tailscaled 自己能感知无 IPv6 回退，浏览器不会，所以这条是给浏览器/控制台访问用的。
3. **不动 `route.rules`，动静分离最自然**：tailscaled 自带 `fwmark 0x80000`（`ip rule` 优先级 5210，先于 sing-box 的 9001）→ 绕过 tun0 走物理网卡直连，P2P 打洞完好、延迟最低、不耗代理流量；浏览器访问 `login.tailscale.com` 走 tun0 → `sniff` 识别 SNI → 走代理（实测 IPv4 正常 302）。主站 `tailscale.com`（托管 Vercel）经代理会被 reset，若需访问主站，见 5.2 第 4 条。
4. **现有路由排除已满足**：tun 入站已配 `route_exclude_address: ["100.64.0.0/10", "fd7a:115c:a1e0::/48", "172.16.0.0/12"]` + `strict_route: false`；Tailscale 的 table 52（优先级 5270）高于 sing-box 的 table 2022（9000），接收其他节点的子网路由也会自动优先走 tailscale0。

**仓库配套**：`00-tailscale.json` 已纳入仓库，`deploy.sh` 部署时会一并 `install` 到 `/etc/sing-box/`，换机/重建不丢。

> 注意：**不要**把 `ts.net` 加进 drop-in 的 `domain_suffix`。`.ts.net` 是 Tailscale 的 MagicDNS 专用命名空间，只有 Tailscale 自己的 `100.100.100.100` 能解析，公共 DNS 不认识；且 `100.100.100.100` 落在 `100.64.0.0/10`（已被 `route_exclude_address` 排除），本就不该（也无需）交给 sing-box 处理。

#### 5.2 运维注意点

1. **MagicDNS 共存前提**：Tailscale Admin Console → DNS 保持关闭「Override local DNS」，让 tailscale0 只接管 `~<tailnet>.ts.net`（Split DNS），不与 tun0 抢全局默认 DNS（`~.`）。
2. **生效后必须清缓存**（写入 drop-in 后按顺序执行）：
   ```bash
   sing-box check -C /etc/sing-box            # 校验合并后的配置
   sudo systemctl restart sing-box            # 新文件需 restart 才能被目录模式扫描到
   sudo resolvectl flush-caches               # 清掉 systemd-resolved 缓存的旧 fake-IP
   sudo systemctl restart tailscaled
   getent ahosts controlplane.tailscale.com   # 应返回 192.200.0.x 真实 IP，而非 198.18.x.x
   ```
   `cache.db` 不必清：fake-IP 缓存只对命中 `dns_fakeip` server 的查询生效，drop-in 已把 tailscale 域名路由到 `dns_tailscale`，根本碰不到。
3. **可选扩展**：以后新增自建 DERP / Headscale 域名，直接在 `00-tailscale.json` 的 `domain_suffix` 追加即可；若偶尔去到屏蔽 Tailscale 控制面的网络，临时给 tailscaled 加 `HTTPS_PROXY=http://127.0.0.1:7890`（平时不建议加）。
4. **主站 `tailscale.com` 经代理不通（可选处理）**：主站托管在 Vercel（`76.76.21.x`），本机经代理访问会被 reset（`ERR_CONNECTION_CLOSED`），但 `login.tailscale.com`（`192.200.0.x`）经代理 IPv4 正常。若需要访问主站，可在 `config.json` 的 `route.rules`（`sniff` 之后、`ip_is_private` 之后）加一条 `{"domain_suffix": ["tailscale.com", "tailscale.io"], "outbound": "DIRECT"}`，让浏览器直连；但这会与「动静分离」冲突、且需写进生成器 `clash2singbox.py` 才能持久，故默认未加，按需取舍。

#### 5.3 验证结果

- 修复前：`BackendState=NoState`、`Health` 两条报错、`Self.Online=false`、无 Tailscale IP。
- 修复后：`BackendState=Running`、`Health=[]`（空）、`Self.Online=true`、获得 Tailscale IP（IPv4 + IPv6 `fd7a::`）。
- `getent ahostsv4 controlplane.tailscale.com` 从 `198.18.x.x` 变成真实公网 IP。
- `tailscaled` 日志：`RegisterReq: got response; machineAuthorized=true`、`magicsock: derp-7 connected`、`netmap: got new dial plan from control`。
- 代理不受影响：`systemctl is-active sing-box` → active，普通翻网正常。
- 最终用 `deploy.sh` 部署（内含 `restart`，新 drop-in 文件需重启才能被目录模式扫描到）；`resolvectl flush-caches` + `restart tailscaled` 后验证通过。

### 6. 经验与预防

1. **fake-IP 劫持的边界**：`route_exclude_address` 排除 `100.64.0.0/10` 只保护「节点互访」，**不保护协调服务器（控制面）**。要让 Tailscale 与 TUN 代理共存，必须显式把 `tailscale.com` / `tailscale.io` 从 fake-IP 与代理路径里拉出来走直连。
2. **用独立 drop-in，别改 `config.json`/生成器**：规则放在 `00-tailscale.json` 里零耦合，任何订阅/模板更新都不覆盖；也不要重复在 `config.json` 或 `clash2singbox.py` 里再写一份（会冗余，且路由 `DIRECT` 本就多余）。
3. **`ts.net` 不要交给公共 DNS**：见 5.1。
4. **验证要「开着代理」做**：停掉 sing-box 能登录只能证明「直连这条路通」；最终要确认「开着 sing-box + drop-in」时 `tailscale down/up` 依然成功，才算彻底。
5. **新增 drop-in 文件后必须 `restart`**（目录模式下新文件不会被 HUP reload 扫描到）；只有改的是既有文件内容时才可 `reload`。若 `getent` 仍返回 `198.18.x.x`，说明没生效，`restart` + `resolvectl flush-caches` 重来。

### 7. 附录：复现 / 验证命令

```bash
tailscale status --json | jq '{BackendState, Health, Online: .Self.Online, IPs: .Self.TailscaleIPs}'
getent ahostsv4 controlplane.tailscale.com     # 修复前 198.18.x.x；修复后真实公网 IP
journalctl -u tailscaled -n 30 --no-pager      # 看 RegisterReq / derp / netmap
sudo tailscale down && sudo tailscale up       # 开着代理时强制重连验证
tailscale ping -c 3 <peer>                     # 期望 via <公网IP> 直连，而非 DERP
```

---

## 问题记录：抖音商家中心（business.douyin.com）白屏（广告规则误杀 byteadverts.com）

### 1. 现象

- 打开 `https://business.douyin.com/`（自动跳转至 `/site/brand`）后页面**完全白屏**，但主站 HTML 本身返回 `200 OK` 且走 `DIRECT` 直连。
- 用无头 Chrome 抓取 `--log-net-log` 发现，页面 8 个核心前端资源（`lib-vue`、`lib-router`、`lib-axios`、`index.js`、`index.css` 等）均托管在 `lf3-ad-platform.byteadverts.com`，全部报 `ERR_NAME_NOT_RESOLVED`。

### 2. 根因

1. **双广告规则误杀**：`config.json` 的 DNS 与路由规则同时启用了 `秋风广告规则` 和 `anti_ad_domain`（`action: reject`），`byteadverts.com` 因域名含 `adverts` 被直接拦截，而直连 `223.5.5.5` 可正常解析出国内 CDN IP。
2. **`direct` 模式被广告规则挡住**：原 `clash2singbox.py` 生成的 `dns.rules` 中，`ad_rule_sets` 排在 `clash_mode: direct` 之前，导致在 Zashboard 切换 `direct` 模式排错时仍被 DNS 拦截。

### 3. 修复方案

1. **新增直连白名单 drop-in `01-direct-allow.json`**（利用 `sing-box -C` 按字典序合并，排在 `config.json` 之前，更新订阅不被覆盖）：
   - `dns.rules`：对 `byteadverts.com` 丢弃 `AAAA`（本机无公网 IPv6），其余查询走 `dns_direct`。
   - `route.rules`：先 `sniff` + `hijack-dns`，再将 `byteadverts.com` 放行到 `DIRECT`（防止 TUN 连接嗅探 SNI 后仍被 `config.json` 里的广告路由规则 `reject`）。
2. **调整 `direct` 模式 DNS 优先级**：在 `clash2singbox.py` 与 `config.json` 中将 `{"clash_mode": "direct", "server": "dns_direct"}` 移到 `ad_rule_sets` 之前。
3. **更新 `deploy.sh`**：自动将 `01-direct-allow.json` 安装到 `/etc/sing-box/01-direct-allow.json` 并重启服务。

### 4. 验证结果

- `sing-box check -C` 校验通过，执行 `sudo ./deploy.sh` 生效。
- 无头 Chrome 重新渲染 `https://business.douyin.com/`，页面从白屏（文本长度 0）恢复为正常渲染“抖音商家中心”（文本长度 645）。

---

## 问题记录：切换新订阅（`anytls` + 内联规则 + `GEOIP,CN`）适配与踩坑

### 1. 现象与报错

1. **新协议报错**：执行 `sudo ./deploy.sh '<新订阅链接>'` 时直接失败：
   `ValueError: Unsupported proxy type 'anytls' for proxy '当前流量：0.00G / 500.00G'`
2. **转换后的 3 个隐蔽分流隐患**（新机场使用 4,099 条内联规则、无 `rule-providers`）：
   - **国内 IP 漏分流**：原脚本未处理 `GEOIP,CN`，未命中直连域名列表的国内流量直接掉进 `✈️Final`（走代理）。
   - **国内域名全走 Fake-IP + CIDR 冲突**：因没有 `cn_domain` `rule-providers`，DNS 规则退化为所有域名走 `dns_fakeip` 且不丢弃 `AAAA`；同时订阅内联规则包含 `IP-CIDR,198.18.0.0/15,🎯Direct`，正好覆盖了本机 Fake-IP 网段 `198.18.0.0/16`，导致未嗅探出域名的 Fake-IP 流量被劫持到直连。
   - **占位节点占首位**：`当前流量：0.00G / 500.00G`、`到期时间：2027-06-30` 排在 `Proxies` 策略组第 1、2 位，默认选中会导致代理不通。

### 2. 修复方案（固化进 `clash2singbox.py`）

1. **新增 `anytls` 节点转换**：支持 `sni`/`servername`、`skip-cert-verify`、`alpn`、`client-fingerprint`、`idle-session-check-interval`、`idle-session-timeout`、`min-idle-session`。注意 sing-box 1.14 的 `anytls` 出站**不支持** `network` 字段（写 `"network": "tcp"` 会触发 `json: unknown field "network"`）。
2. **支持 `GEOIP` / `GEOSITE` 并始终注入国内直连 DNS 规则集**：
   - `GEOIP,CN` → 自动挂载 MetaCubeX `cn_ip.srs`；`GEOIP,LAN/PRIVATE` → `ip_is_private: true`；`GEOSITE,CN/PRIVATE` → `cn_domain.srs` / `private_domain.srs`。
   - 即使订阅不含 `rule-providers`，也自动注入 `private_domain` 与 `cn_domain` 远程规则集，确保国内域名始终走 `dns_direct`（`223.5.5.5`）并丢弃 `AAAA`。
   - 合并连续同类型同目标的内联规则（不混拼不同匹配键，因 sing-box 单条规则内多键为 AND 关系），大幅压缩规则条数与体积。
3. **避开 Fake-IP CIDR 冲突**：TUN 模式下自动忽略内联规则中的 `198.18.0.0/15` 和 `198.18.0.0/16`。
4. **自动后置订阅信息占位节点**：将名称含 `流量/到期/过期/重置/官网/套餐/剩余/Traffic/Expire` 的代理节点移到 `selector` 列表末尾（保留 Zashboard 查看额度），并从 `urltest`/`fallback` 中剔除。

### 3. 验证结果

- 使用包含 `anytls`、信息占位节点、内联 `DOMAIN*`/`IP-CIDR`（含 `198.18.0.0/15`）及 `GEOIP,CN` 的测试订阅验证转换结果，并通过 `sing-box check -C`（合并 `00-tailscale.json`、`01-direct-allow.json`）校验。

---

# 第三部分：脚本设计缘由与踩坑索引

这一部分回答「脚本为什么这么写」：哪些值是踩坑后固化进生成器的、为什么选这些网段、为什么不开 `auto_redirect`、为什么必须有 `deploy.sh` 统一处理系统配置，以及每一处设计的代价。

## 3.1 总体目标与取舍

目标优先级：

1. **稳定、可重复生成**：从任意 Clash/Mihomo 订阅 YAML 重新生成配置，不会把已修好的坑覆盖掉；`config.json` 只是当前快照，真正的规则在 `clash2singbox.py`。
2. **宿主机 + Docker + Windows VM 的透明代理**：TUN 接管，无需逐个程序设置代理。
3. **Tailscale 保持 P2P 直连**：不使用会覆盖或干扰 Tailscale `fwmark` 的全局重定向方案。
4. **安全边界优先**：不为了 VM 下载去放宽 UFW 入站规则、不新增宿主机监听端口。
5. **可迁移**：目录可整体复制到任意路径/用户；脚本不硬编码用户名或 `/home/...`。

代价：保留 `gvisor` 栈、关闭 `auto_redirect`、不能使用更快的 nftables redirect 路径；`rp_filter` 需要保持宽松模式 `2`。

## 3.2 网段规划（为什么是这些数）

| 用途 | IPv4 | IPv6 | 说明 / 踩坑 |
|---|---|---|---|
| TUN 网卡 `tun0` | `198.19.0.1/30` | `fdfe:dcba:9876::1/126` | 只占 4 个 IPv4 地址；来自 RFC 2544 保留段，不与私网/Docker/Tailscale 冲突 |
| Fake-IP 池 | `198.18.0.0/16` | `2001:2::/48` | IPv4 不能再用 `198.18.0.0/15`，否则包含 `198.19.0.1`（与 tun0 自重叠）；IPv6 原 `fc00::/18` 被 Chrome LNA 拦截，详见第二部分 |
| Tailscale 排除 | `100.64.0.0/10` | `fd7a:115c:a1e0::/48` | 写进 `route_exclude_address`，避免 Tailscale 流量被策略路由送进 TUN；保持 P2P 直连 |
| Docker / Windows VM 排除 | `172.16.0.0/12` | — | 覆盖 `docker0`（通常 `172.17.0.0/16`）和 Docker Compose 自定义网桥（如 `172.18.0.0/16`）；不排除会让「回给 Docker 网段的包」又被送进 TUN，导致连接异常 |
| 物理局域网 | 由本机网络决定（如 `192.168.3.0/24`） | 运营商公网段 | 靠 `ip_is_private -> DIRECT` 和物理接口直连，不占用 TUN/fake-IP 段 |

历史演进（都是实际踩过的坑）：

- 早期配置是 `tun0 = 172.19.0.1/30`、`route_exclude_address = 172.16.0.0/12`，即 **tun0 地址落在被排除的 Docker 网段里**。靠更具体的 `/30` 路由暂时没炸，但不干净，Docker 以后新建 `172.19.0.0/16` 网络就会冲突。
- 曾考虑 `10.255.255.1/30`（当前零冲突）和 `192.0.2.1/30`（RFC 5737 文档保留）；最终选择把 RFC 2544 的 `198.18.0.0/15` 拆开：
  - `198.18.0.0/16` → Fake-IP
  - `198.19.0.1/30` → tun0
  - 既避开 `10.0.0.0/8` 私有空间将来连公司 VPN / 酒店网络 / 新建 Docker 网络的潜在冲突，也保证 Fake-IP、tun0、Docker、Tailscale、局域网五者互不重叠。
- 如果以后有人把 Fake-IP 改回 `198.18.0.0/15`，会立刻与 `198.19.0.1/30` 重叠；请保持 `198.18.0.0/16`。

> `route_exclude_address` 只排除「目标是 Docker 网段」的流量；**容器访问外网的流量仍然进入 TUN → sing-box**，所以 Windows 里的浏览器/下载依然走代理规则。

## 3.3 TUN / 路由 / 防火墙取舍

### 为什么固定 `stack: "gvisor"`、`auto_route: true`、`strict_route: false`

- 本机内核 `7.3.6-17-omarchy`。`sing-tun` 上游 issue #98：Linux 7.1+ 上 `mixed` / `system` 用户态/内核栈的 TCP 包不会正确重新注入 `tun0`（UDP 正常、`gvisor` 正常），截至本次记录 issue 仍 open、无明确修复版本。
- 所以脚本把 `gvisor` 写死；`auto_route` 默认开启（读取订阅 `tun.auto-route`，缺省 `true`），`strict_route` 默认关闭。
- **不要为了性能随手改成 `system` / `mixed`**。切换前先确认上游 issue 已修复，并分别验证：宿主机 TCP、Docker/Windows VM TCP、Tailscale 直连。切换后一旦异常，回到 `gvisor`。

### 为什么关闭 `auto_redirect`

`auto_redirect` 是 sing-box 官方 Linux 推荐方案之一（性能更好、原生兼容 Docker bridge），但在本机环境下有两个实际代价：

1. **Tailscale P2P 风险**：`auto_redirect` 依赖 nftables redirect + `fwmark` 标记；早期 sing-tun 的 nftables 规则会覆盖 Tailscale 的 `fwmark 0x80000`，使其退回 DERP。上游回复在 sing-box 1.14.5 修复了相关 mark 保留逻辑（本机 1.14.7 已包含），但 issue 仍待更多验证。开启时必须实测 `tailscale ping <peer>` 显示 `via <对端公网IP>` 直连；必要时在 `route.rules` **最前面（`sniff` 之前）** 加：
   ```json
   {"process_name": ["tailscale", "tailscaled"], "action": "bypass"}
   ```
2. **UFW 拦截 DNAT**：开启后 Docker/VM 流量会被 DNAT 到宿主机 `127.0.0.1` 的随机重定向端口，UFW 默认 `INPUT DROP` 会拦截（日志会出现 `SRC=172.18.0.2 DST=172.18.0.1 DPT=<随机端口>`）。必须改 UFW 放行，例如：
   ```text
   -A ufw-before-input -i br+ -m conntrack --ctstate DNAT -j ACCEPT
   -A ufw-before-input -i docker0 -m conntrack --ctstate DNAT -j ACCEPT
   ```
   这条规则很宽：放行所有 `br*` 网桥的 DNAT 入站流量，容器可借机访问宿主机被 DNAT 的服务，降低容器→宿主隔离。**本项目最终撤回了它**。更窄的写法是加 `-i br-+`、`--ctorigdst 198.18.0.0/16`（只放行原目标为 Fake-IP 的流量），但仍然是一条 UFW 入站放行，且会漏掉容器直连真实公网 IP 的流量——所以没有采用。

**最终选择**：保持 `auto_redirect` 关闭，不改 UFW 入站，不新增宿主机监听端口。容器流量直接路由进 `tun0`，由 sing-box 的 `gvisor` TUN 处理。安全性：当前方案 > 窄 UFW 规则 + `auto_redirect` > 宽 UFW 规则 + `auto_redirect`；性能则相反。

### `rp_filter` 的坑（最容易让整机断网）

- UFW 的 `/etc/ufw/sysctl.conf` 默认写的是：
  ```text
  net/ipv4/conf/default/rp_filter=1
  net/ipv4/conf/all/rp_filter=1
  ```
- 当 `auto_redirect` 关闭、只靠 `auto_route` 的策略路由表 2022 时，严格模式 `rp_filter=1` 会把从 Wi-Fi 返回的回包判为反向路径错误并丢弃，表现为**整机网络中断、sing-box 日志大量 `i/o timeout`**。
- 触发条件很隐蔽：文件里一直写着 `1`，但不一定立即生效；执行一次 `ufw reload` 会把 `1` 重新应用到内核，网络立刻断。之前 `auto_redirect` 开启期间该问题被掩盖，关闭 `auto_redirect` 后才暴露。
- 修复：`rp_filter=2`（宽松模式，也是 Arch 默认值）。仍然会丢弃源地址完全不可路由的伪造包，不放行任何端口、不改变 UFW 拒绝策略。
- `deploy.sh` 已统一持久化并立即生效：
  - 若存在 `/etc/ufw/sysctl.conf`：幂等把 `default` / `all` 两行改为 `=2`（保留文件权限、原子写入）；
  - 若目标机器没有 UFW：写入 `/etc/sysctl.d/99-sing-box-tun.conf`；
  - 无论哪种分支，都立即 `sysctl -w ...=2`。
  - 本机只使用 `/etc/ufw/sysctl.conf`；`/etc/sysctl.d/99-sing-box-tun.conf` 曾在早期同时存在，后经确认冗余并删除，脚本仅在**无 UFW** 的机器上才会生成它。

### Tailscale 回归检查

sing-box 每次升级、或以后重新开启 `auto_redirect` 后，执行：

```bash
tailscale ping -c 3 <peer>
```

应显示 `via <公网IP>:41641`（直连），而不是 `via DERP(...)`。本机最后一次验证为直连 `122.100.239.48:41641`，约 53–55 ms。

## 3.4 `clash2singbox.py` 设计要点

| 设计 | 原因 / 踩坑 |
|---|---|
| 输入支持本地文件或订阅 URL，**自动识别 Clash YAML 与原生 sing-box JSON**；UA 伪装为 `clash-verge/v2.0.0` | Clash YAML 走完整转换；原生 sing-box JSON 不原样覆盖，而是保留节点与分流、自动迁移旧版 1.11 语法（`block`/`dns` 出站→`reject`/`hijack-dns`、移除 `download_detour`）、补齐大写 `DIRECT` 出站供 drop-in 引用，并统一覆写本机 TUN/Fake-IP/国内直连 DNS/官方原生 Dashboard 模板 |
| 代理实现 `trojan / ss / vless / vmess / hysteria2 / anytls / tuic`，不支持的直接 `ValueError` | 宁可在生成阶段显式失败，也不静默丢节点；注意 sing-box 1.14 的 `anytls` 不支持 `network` 字段 |
| `selector` / `urltest` / `fallback` 映射为 sing-box 出站；`REJECT` 成员过滤；订阅信息占位节点（流量/到期等）自动移到 `selector` 末尾并从 `urltest/fallback` 剔除；`fallback` tolerance=5000、`url-test`=50 | 既保留面板查看流量/到期信息，又保证默认选中的是真实可用节点 |
| 以 `REJECT` 开头的广告组不生成出站，规则目标改写为 `action: reject`；合并连续同类型同目标规则（`RULE-SET` / `DOMAIN*` / `IP-CIDR*`） | sing-box 1.13+ 移除了 `block` 出站，必须用 rule action `reject`；合并连续同类规则可把数千条内联规则压缩为数十条 |
| 规则前缀固定：`sniff` → `hijack-dns`（protocol dns）→ `clash_mode direct/global` → `ip_is_private DIRECT` | 保证 DNS 劫持、模式切换、局域网直连先于订阅规则生效 |
| 内联规则支持 `DOMAIN / DOMAIN-SUFFIX / DOMAIN-KEYWORD / IP-CIDR(6) / GEOIP(CN,LAN,PRIVATE) / GEOSITE(cn,private)`；TUN 模式下跳过 `198.18.0.0/15`、`198.18.0.0/16`；`MATCH` 作为 `final`；遇到未识别规则打印 `WARNING` 汇总 | 兼容无 `rule-providers` 的内联规则订阅，防止 `198.18.0.0/15` 劫持 Fake-IP，且不再静默吞掉未知规则 |
| rule-provider URL 映射识别 MetaCubeX `/meta/ .mrs → /sing/ .srs`、AWAvenue-Ads-Rule、anti-ad、已是 `.srs`/`.json` 的地址；其余 `ValueError` | 订阅源锁定在常见规则库，避免猜错格式 |
| DNS 使用 sing-box 1.12+/1.14 的类型化 server：`dns_local` UDP 223.5.5.5、`dns_direct` DoH 223.5.5.5、`dns_remote` DoH 1.1.1.1（`detour` 主选择器） | 国内域名/私有域名走 `dns_direct`，其余 `dns_remote` 走代理解析，防止 DNS 泄漏与污染 |
| DNS 规则顺序：`clash_mode: direct` 优先于广告 `reject`；始终自动注入 `private_domain` / `cn_domain` 走 `dns_direct`（并丢弃 `AAAA`）；仅 TUN 模式添加 `dns_fakeip`（`rewrite_ttl: 1`） | 切 `direct` 排错时可绕过广告拦截；即使内联规则订阅无 `rule-providers`，国内域名也走直连解析且不发 IPv6 |
| `fakeip` 固定 `198.18.0.0/16` + `2001:2::/48`；`cache_file.store_fakeip = enable_tun` | 见 3.2 / 第二部分；fake-IP 持久化在 `/var/lib/sing-box/cache.db` |
| `http_clients: [{"tag": "rule-set-direct"}]` + `route.default_http_client: "rule-set-direct"` | 替代 sing-box 1.14 已弃用的 `rule-set.download_detour`（1.14 警告、1.16 移除） |
| `download_detour` 为 `DIRECT`/空时，**不写** `http_clients[].detour` 和 `clash_api.external_ui_download_detour` | 踩坑：写成 `"DIRECT"` 会触发 sing-box 1.14 `detour to an empty direct outbound makes no sense` FATAL；清 `cache.db` 后 rule-set 真正开始下载时才暴露，`sing-box check` 查不出来 |
| 桌面端使用 sing-box 1.14+ 原生 `services`（`type: "api"`、`127.0.0.1:9090`）托管官方 `SagerNet/sing-box-dashboard`（`http://127.0.0.1:9090/dashboard/`），`experimental.clash_api` 仅留最小化 `default_mode: "rule"`；mixed 入站 `127.0.0.1:7890`；`auto_detect_interface: true` | 彻底替换第三方 Zashboard，直接使用 sing-box 官方原生 gRPC 控制面与官方仪表盘，与 SFA/SFI/SFM 一致 |
| TUN/排除网段/gvisor/fake-IP 等**全部硬编码在生成器中** | 防止「只改 `config.json`，下次更新订阅被覆盖」反复踩坑；这是当前脚本最重要的约束 |

## 3.5 `deploy.sh` 设计要点

| 设计 | 原因 / 踩坑 |
|---|---|
| 必须以 root 运行（`sudo`/`pkexec`）；`DIR` 用 `readlink -f "${BASH_SOURCE[0]}"` 解析 | 脚本要写 `/etc/sing-box`、`/etc/ufw`、`sysctl`、重启 systemd；软链接/任意目录/任意用户可迁移 |
| `deploy.sh <订阅源>`：临时文件生成 → `sing-box check` → **回写 `Work/config.json`（保留原 owner/group/mode）** → 安装 `/etc/sing-box/config.json` | 踩坑：旧版只装 `/etc` 后删临时文件；之后一次不带参数的 `deploy.sh` 会用旧快照覆盖新订阅 |
| `deploy.sh`（无参数）：直接校验并部署当前 `config.json` | 用来部署手工修改/当前快照；与带参数行为不冲突 |
| 若存在 `00-tailscale.json`、`01-direct-allow.json`，一并 `install` 到 `/etc/sing-box/` | Tailscale DNS 与误杀白名单 drop-in（`-C` 目录合并，排在 `config.json` 前）；换机/更新订阅不丢 |
| 处理 `rp_filter=2`（UFW 文件优先，否则 sysctl.d drop-in），原子写入并保留权限，立即 `sysctl -w` 生效 | 见 3.3；`ufw reload` 会重置 `rp_filter`。原子写入用 `mkstemp` + `os.fdopen` + `flush` + `fsync` + `os.replace`，避免 short write/重复 close |
| 安装后 `systemctl enable --quiet sing-box`，再 `systemctl restart sing-box` | 旧版 `enable --now` 后紧跟 `restart` 会首次拉起两次；改为 enable 后单独 restart |
| 重启后等待 `tun0` 地址出现再输出摘要（tun 地址、`rp_filter`、代理/UI 地址） | `systemctl restart` 成功不代表 TUN 已就绪；同时让部署结果可一眼检查 |
| 删除了历史上的 `singbox-tun-no-masq` / Docker drop-in / 旧 UFW 规则清理死代码和重复的 `atomic_write` | 那些是调试 `auto_redirect` 的一次性残留，确认系统已干净后不应继续留在日常部署脚本里 |
| **不负责**清 `/var/lib/sing-box/cache.db` | 改 fake-IP 段必须手动清缓存（见第一部分）；脚本不自动清是为了避免每次部署都强制重新下载 36 个 rule-set，也避免掩盖下载器配置错误 |
| `sing-box check` 通过不等于能启动 | check 不初始化 rule-set、不创建 TUN；真实启动失败（下载 detour、网络问题）只能看 `systemctl restart` 后日志 |

## 3.6 设计相关踩坑速查

| 现象 | 根因 | 已固化处理 |
|---|---|---|
| 更新订阅后 fake-IP/TUN 配置被改回旧值 | 只改了 `config.json`，没改生成器 | 所有固定值写进 `clash2singbox.py` |
| 重生成配置后 tun0 与 Docker 网段/ Fake-IP 重叠 | 旧值 `172.19.0.1/30` 落在 `172.16.0.0/12`；`198.18.0.0/15` 包含 `198.19.0.1` | 改用 `198.19.0.1/30` + `198.18.0.0/16`，排除 `172.16.0.0/12` |
| `ufw reload` 后整机断网 | UFW 将 `rp_filter` 重置为 1，与 `auto_route` 策略路由冲突 | `deploy.sh` 持久化并立即设置 `rp_filter=2` |
| 清缓存后 sing-box 启动 FATAL `detour to an empty direct outbound makes no sense` | `http_clients[].detour` / `external_ui_download_detour` 指向 `DIRECT` | 直接下载时省略 detour 字段 |
| 更新订阅后再跑无参数 `deploy.sh` 订阅回退 | 旧 `deploy.sh` 不回写 `config.json` | 部署时同步回写快照并保留权限/属主 |
| 迁移到新用户/新机器失败 | 旧脚本/配置隐式依赖用户或没有 UFW | `readlink -f`、`stat` 获取属主、UFW 缺失时回退 `sysctl.d` |
| 宿主机/VM 的 TCP 在 Linux 7.3 上异常 | `mixed`/`system` 栈在 Linux 7.1+ 的 sing-tun 回归（1.14.x）；1.15.0 起 `tun.stack` 被弃用（1.17.0 移除），改用原生 `sing-tun` 栈 | `clash2singbox.py` 手机端始终省略 `stack`；桌面端按本机 `sing-box` 版本自动切换（`< 1.15` 写 `gvisor`，`>= 1.15` 自动省略） |
| 容器流量全部 `connection refused`（0ms） | Docker SNAT 成 TUN 网关 + gVisor 回程 RST | 关闭 `auto_redirect` 路线配合 `route_exclude_address`、`rp_filter=2`、不改 UFW（详见第四部分） |
| 抖音商家中心（`business.douyin.com`）白屏 | 广告规则误杀前端资源域名 `byteadverts.com` | `01-direct-allow.json` 放行 `byteadverts.com`，并将 `direct` 模式提到广告 DNS 规则前 |
| 切换内联规则 + `anytls` 订阅报错 / 国内漏分流 / 占位节点占首位 | 原脚本缺 `anytls`、`GEOIP,CN`、`cn_domain` 兜底，且 `198.18.0.0/15` 与 Fake-IP 冲突 | `clash2singbox.py` 补全 `anytls`/`GEOIP`/`cn_domain`、跳过 Fake-IP 冲突 CIDR、后置占位节点 |

---

# 第四部分：Windows 虚拟机（Omarchy `omarchy windows vm`）问题与踩坑记录

- 日期：2026-12-16 ~ 2026-12-17（Asia/Shanghai）
- 环境：Omarchy（Arch 系）、内核 `7.3.6-17-omarchy`、Docker、`dockurr/windows` 容器、sing-box `1.14.7`（TUN + fake-IP）
- 状态：**已定位并修复主要问题；VM 可运行、下载/联网正常；当前处于停止状态（数据保留）**

## 4.1 它是什么、怎么用

Omarchy 的 Windows VM 不是 Proxmox，也不是 libvirt/virsh，而是：

- 命令：`omarchy windows vm <install|launch|stop|status|remove>`（底层脚本 `/usr/bin/omarchy-windows-vm`）
- 运行时：Docker 容器 `omarchy-windows`，镜像 `dockurr/windows`，QEMU/KVM 运行 x86_64 Windows
- 访问方式：
  - Web 控制台 / noVNC：`http://127.0.0.1:8006`（`PROTECT: "Y"`，HTTP Basic Auth，realm `NoVNC`）
  - RDP：`127.0.0.1:3389`（TCP/UDP；`launch` 默认启动 VM 并通过 RDP 连接）
  - 端口只绑定 `127.0.0.1`，不监听局域网
- 凭据：
  - `~/.config/windows/credentials`（权限 `0600`，内容 `USERNAME=...` / `PASSWORD=...`）
  - 该用户名/密码同时用于 noVNC 的 Basic Auth 和 Windows 账号；**文档中不写明文密码**
- 数据位置：
  - `~/.windows/`：`data.img`（稀疏磁盘，最大 64G，当前实际占用约 8.8G）、`windows.{rom,vars,mac,base,ver,boot}` 等
  - `~/Windows/`：与 guest 共享的目录（dockur 的 `/shared`）
- 系统侧文件（root 所有，不要按旧教程移回 `$HOME`）：
  - `/var/lib/omarchy/windows/docker-compose.yml`（root:docker `0640`）：由特权动作 `write_compose` 写入
  - `/var/lib/omarchy/windows/mounts/users/<uid>/{storage,shared}`：root 管理的 bind-mount 锚点；脚本内注释明确说明「旧版放在 `~/.config/windows` 可能被用户替换后触发 root 启动特权 compose，构成提权路径，禁止移回 `$HOME`」
  - 由于普通用户不在 `docker` 组（该组等价 root），`launch`/`stop`/`status` 等通过 `pkexec` 弹出 polkit 授权；若启用了 sudoless Docker（`omarchy-setup-security-sudoless-docker`）才直接访问 Docker socket
- 常用命令：

  ```bash
  omarchy windows vm status          # 查看状态
  omarchy windows vm launch          # 启动（若需要）并经 RDP 连接，退出后默认自动停 VM
  omarchy windows vm launch -k       # 启动并保持 VM 运行（keep-alive）
  omarchy windows vm stop            # 停止
  omarchy windows vm remove          # 移除容器并可选删除数据（谨慎：数据在 ~/.windows）
  ```

- 关键 compose 行为：`restart: "no"`、`stop_grace_period: 2m`、挂载 `/dev/kvm`、`/dev/net/tun`、`cap_add: NET_ADMIN`，端口 `127.0.0.1:8006:8006`、`127.0.0.1:3389:3389/tcp|udp`。**`restart: "no"` 意味着 `stop` 或宿主重启后容器不会自启，必须重新 `launch`。**

## 4.2 踩过的坑（按现象）

### 坑 1：8006 反复弹登录框、输入密码永远不通过

- **不是 sing-box，也不是 Proxmox。** 这是 dockur/windows 的 noVNC 页面 Basic Auth（realm `NoVNC`）。
- 真正原因：**用户名输错**。凭据文件里的用户名是自定义的、含数字（例如容易把数字 `1` 看成字母 `l`、数字 `0` 看成字母 `o`）；按自己平时的用户名输入会一直 401 并重新弹窗。
- 处理：直接读 `~/.config/windows/credentials` 精确复制用户名/密码；不要靠记忆输入。忘记/修改时需按 `omarchy windows vm install` 的流程重新配置，不要手改 root 所有的 compose。
- `curl http://127.0.0.1:8006` 返回 `401`、`WWW-Authenticate: Basic realm="NoVNC"` 是**正常的**，说明服务活着。

### 坑 2：8006 打不开 / 没有监听

- 检查 `omarchy windows vm status` 与 `ss -tlnp | grep -E ':8006|:3389'`。
- 因为 compose 是 `restart: "no"`，`omarchy windows vm stop` 后、或宿主重启/容器退出后，8006 不会有任何监听，访问就是 `Connection refused`。
- 重新启动：`omarchy windows vm launch`（需要 RDP 界面就正常用；不想退出后自动停就 `-k`）。若 Docker daemon 没起来，先确认 `systemctl is-active docker`（普通用户可能需要 polkit 权限）。
- **当前机器状态（文档更新时）**：`docker` active，但 `ss` 无 8006/3389 监听，`omarchy windows vm status` 显示 `Windows VM container not found.`。数据仍完整保留在 `~/.windows`（`data.img` 稀疏 64G、实际约 8.8G），需要时用 `omarchy windows vm launch` 重新拉起即可，不是数据丢失。

### 坑 3：Windows 镜像下载一直 0 字节，aria2c 不断换镜像失败

- 现象：`~/.windows/tmp/` 下的 `win11x64.iso` / `catalog.*` 一直 0 字节；容器反复访问 `software-static.download.prss.microsoft.com` 等微软地址失败（`connection refused` / `connection reset`）。
- 根因：Clash 规则里的 `Ⓜ️ Microsoft` 选择器默认选中了 **`DIRECT`**，而本机对这些微软下载地址直连不通。代理节点本身是好的。
- 处理：
  1. 在 Clash 面板或 API 把 `Ⓜ️ Microsoft` 切到 `🚀 选择节点`（或具体可用节点）；
  2. 切完确认 `~/.windows/tmp/win11x64.iso.aria2` 在增长；
  3. **注意**：这是运行时选择，sing-box 重启后可能恢复默认 `DIRECT`，以后遇到更新/下载失败先检查这个选择器：

     ```bash
     curl -s 'http://127.0.0.1:9090/proxies' | jq -r 'to_entries[] | select(.value.now) | "\(.key) -> \(.value.now)"' | grep -i microsoft
     ```

### 坑 4：切了代理之后，容器下载仍然 0 字节，日志 0ms `connection refused`

这是这次 VM 问题里最深的坑，和节点无关：

- 根因链条：
  1. 容器 DNS 经 Docker → 宿主机 → sing-box `hijack-dns`，拿到 fake-IP（当时是 `198.18.x.x` / `fc00::x`）；
  2. 容器进程连接 fake-IP，包从 Docker 网桥（`172.18.0.2`）进入宿主机，被策略路由送进 `tun0`；
  3. 经过 Docker NAT 时被 **MASQUERADE（SNAT）成 `tun0` 自己的地址 `172.19.0.1`**（旧 tun0 地址）；
  4. sing-box `gvisor` TUN 处理连接并写回包，目标变成 `172.19.0.1`（宿主机自己），内核找不到对应 socket，直接回 **RST**；
  5. 所以容器每个连接都是 `0ms connection refused`，而宿主机上的 curl 访问同一地址完全正常。
- 处理过程与最终方案：
  - 曾尝试 **`auto_redirect: true` + `process_name: ["tailscale","tailscaled"] action: bypass` + UFW 放行 Docker DNAT**：VM 下载恢复正常、Tailscale 也保持直连，但需要放宽 UFW 入站（见 3.3 风险），且涉及全局 nftables/fwmark 接管；用户明确不接受放宽 UFW 后**已完整撤回**（包括 `before.rules` 自定义规则、bypass 规则、auto_redirect、临时 NAT/helper/drop-in 全部清理）。
  - 曾讨论「只对 Docker→tun0 跳过 MASQUERADE」的窄 NAT 例外方案：攻击面接近 0，但需要额外持久化 NAT 规则，最终也没有采用。
  - 也不推荐 `network_mode: host`：需改 root 管理的 compose，升/重建可能被覆盖，且端口绑定范围变化。
  - **最终落地方案**：保持 `auto_redirect` 关闭、`stack: gvisor`、UFW 入站规则不动；靠以下三项让容器直接走 TUN 正常联网：
    1. `route_exclude_address` 加入 `172.16.0.0/12`（避免回到 Docker 网段的回包再次进入 TUN）；
    2. tun0 IPv4 改为 `198.19.0.1/30`、Fake-IP 改为 `198.18.0.0/16`（消除与排除网段/自身 fake-IP 的重叠，详见 3.2）；
    3. `rp_filter=2` 持久化（见坑 5）。
  - 验证结果：宿主机访问百度 200、容器内访问百度 200、容器内访问 Google HTTP/2 200；Tailscale 直连；sing-box 日志出现来自 `198.19.0.1` 的正常 TUN 连接。

### 坑 5：操作 UFW 后整台机器网络中断（包括我自己的命令全部超时）

- 根因与修复见 3.3：`ufw reload` 把 `/etc/ufw/sysctl.conf` 里的 `rp_filter=1` 重新应用到内核；在关闭 `auto_redirect`、仅用 `auto_route` 时，严格反向路径校验丢弃 Wi-Fi 回包。
- 最终由 `deploy.sh` 统一维护 `/etc/ufw/sysctl.conf` 两行 `=2` 并立即 `sysctl -w`，所以以后重新部署/UFW reload 不会再触发。**如果手工改过 `/etc/ufw/sysctl.conf` 或升级 UFW 后再次出现整机超时，第一时间检查 `sysctl net.ipv4.conf.all.rp_filter` 是否为 2。**

### 坑 6：以为「自动选择最快节点」/换节点能修下载

- 换节点只影响连接质量（例如某个新加坡节点连接重置导致 `ERR_CONNECTION_CLOSED -100` / TLS eof），修不了：
  - 微软选择器默认 `DIRECT`；
  - Chrome LNA 对 fake-IP IPv6 的 `-385` 拦截（第二部分）；
  - Docker SNAT + TUN 的回包 RST。
- 排障时先把这三类错误分开看：`-100`（连接重置/节点质量）、`-385`（Chrome LNA）、`0ms connection refused`（Docker/TUN 回程）互不等价。

### 坑 7：安全边界需要知道的事

- 当前网络方案没有修改 UFW 入站规则、没有额外宿主机监听端口；`rp_filter=2` 只是宽松反向路径校验，不开放端口。
- 但 `omarchy-windows` 容器本身是**高权限容器**：root 运行、挂载 `/dev/kvm`、`/dev/net/tun`、`NET_ADMIN`。它本来就不应当被视为低权限沙箱；这是 dockur/windows 运行 KVM 所必需的。
- `~/.windows` 与 `~/Windows` 由脚本 chmod 为 700 私有目录（dockur 要求 shared 初始为空时其为 setgid 2777，脚本会处理私有性）；不要把它们改成全局可写。
- `~/.config/windows/credentials` 是明文凭据（0600）；不要提交到仓库或贴到公开文档。

## 4.3 排查 VM 的常用命令

```bash
# 状态与监听
omarchy windows vm status
ss -tlnp | grep -E ':8006|:3389' || echo "no listener"
curl -sS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8006   # 401 或 405 说明活着；000/Connection refused 说明没起

# 凭据（只在本机看，勿外传）
ls -l ~/.config/windows/credentials
cat ~/.config/windows/credentials

# VM 数据增长 / 下载进度
ls -lh ~/.windows/tmp/ ~/.windows/ 2>/dev/null
du -sh ~/.windows

# Docker / 容器日志（普通用户不在 docker 组时用 pkexec/sudo）
pkexec docker ps -a --filter name=omarchy-windows
pkexec docker logs --since "$(date -d '10 min ago' '+%Y-%m-%dT%H:%M:%S')" omarchy-windows 2>&1 | tail -50

# sing-box 分流与节点状态
curl -s 'http://127.0.0.1:9090/proxies' | jq -r 'to_entries[] | select(.value.now) | "\(.key) -> \(.value.now)"' | grep -i microsoft
tailscale ping -c 3 <peer>       # 期望 via <公网IP>:41641，而非 DERP
```

## 4.4 本次问题时间线（摘要）

1. 15:39 报告 `127.0.0.1:8006` 登录反复不通过 → 查实是 dockur/windows noVNC Basic Auth，用户名输错（数字 `1/0` vs 字母 `l/o`），且当时容器已退出。
2. 15:47 检查 Windows 镜像下载：`~/.windows` 仍 0 字节，微软下载域名全走 `DIRECT` 被拒。
3. 15:48 切换 `Ⓜ️ Microsoft` 到代理后仍 0 字节，日志显示容器流量被 SNAT 成 tun0 网关后 `0ms connection refused`。
4. 16:07 调研 sing-box/sing-tun 文档与 issue，尝试 `auto_redirect` + Tailscale bypass + UFW DNAT 放行 → 下载恢复、Tailscale 直连正常。
5. 17:00–22:25 用户质疑宽 UFW 规则安全性 → 讨论窄规则、无 UFW 的 MASQUERADE 例外、host network 等方案；决定撤回 UFW 修改并改方案 A；撤回过程中 `ufw reload` 把 `rp_filter` 重置为 1 导致整机断网，定位并改为 `rp_filter=2`。
6. 22:39 重新核对所有网段，确定 `tun0=198.19.0.1/30` + `fakeip=198.18.0.0/16` + 排除 `172.16.0.0/12` 的零重叠方案并落地。
7. 23:15 把系统级持久化（`rp_filter`）统一进 `deploy.sh`；移除 `/etc/sysctl.d/99-sing-box-tun.conf` 冗余；修复 `deploy.sh` 回写快照、清理死代码、避免重复启动。
8. 23:39 把弃用的 `download_detour` 迁移到 `http_clients`（当时仍误写成 `detour: DIRECT`，后在 12-18 清缓存时暴露并修复，见第二部分 6.2）。
9. 23:42 脚本去用户名/路径硬编码，支持任意目录与无 UFW 环境迁移。
10. 12-18 凌晨修复 Chrome LNA 的 fake-IP IPv6 段（第二部分）时，清 `cache.db` 触发 rule-set 下载，暴露并修复 `detour: DIRECT` 启动 FATAL；最终验证 sing-box、VM、Tailscale、Chrome 全部正常。

## 4.5 当前状态与再次使用

- 宿主 sing-box `active`，tun0 `198.19.0.1/30`，`rp_filter=2`，`/etc/ufw/sysctl.conf` 两行 `=2`，`/etc/ufw/before.rules` 无自定义 DNAT 规则，`/etc/sysctl.d/99-sing-box-tun.conf` 不存在。
- Docker active；Windows VM 容器当前不存在（停止后 `restart: "no"` 不会自启），8006/3389 无监听；`~/.windows` 数据保留（稀疏 64G，实际约 8.8G）。
- 需要再开 Windows VM 时：

  ```bash
  omarchy windows vm launch       # 或 -k 保持后台运行
  ```

  如果启动后发现 Windows 内/容器下载微软资源超时，先检查 `Ⓜ️ Microsoft` 是否又回到 `DIRECT`（sing-box 重启后会重置），切到代理即可；其余容器联网走 sing-box 的 TUN 规则，无需再改 UFW 或 `auto_redirect`。
- 如果以后再改 sing-box 的 Fake-IP 段、绕过通道或 `deploy.sh`，请回看第三部分的设计约束，并在改动后按第一部分自检清单 + 第四部分 4.3 验证宿主机、VM、Tailscale、Chrome 四者。

---

# 第五部分：实战演进教程——从踩坑时间线理解 sing-box 核心机制（桌面端 + 手机端 SFA/SFI）

> **为什么要读这一部分？**
> 网上随便抄一份 `sing-box` 配置通常也能跑起来，但只要一遇到**国内网站白屏、换新机场订阅、升级系统内核、或者把配置搬到手机端（SFA / SFI）**，就很容易彻底懵掉。
> 本章按真实排查与迭代的时间线，把「**发生了什么问题 → 底层为什么会这样 → 我们如何把解法固化进脚本**」串成一篇连贯教程。读完之后，你不仅能一键用好这套工具，还能真正看懂每一项配置存在的理由。

---

## 5.1 时间线总览

```
[1] 抖音商家中心白屏        ──▶ 学会排查 DNS 误杀、理解规则优先级与 drop-in 白名单
[2] 切换 anytls 内联订阅    ──▶ 理解 7 大代理协议、.srs 规则集演进、内联规则无损压缩
[3] 布局“任意订阅通吃”      ──▶ 理解为什么机场原生 sing-box JSON 不能原样覆盖，必须加固
[4] 扩展到手机端 SFA / SFI  ──▶ 理解桌面 vs 手机四大差异、type: local DNS、clash_api 真相
[5] 1.15 tun.stack 弃用告警 ──▶ 彻底搞懂 TUN 协议栈演进（system → gvisor → 1.15 原生栈）
```

---

## 5.2 阶段一：抖音商家中心白屏——理解规则优先级与 Drop-in 白名单

### 遇到了什么问题？
访问 `https://business.douyin.com/` 时，主站 HTML 本身走直连返回 `200 OK`，但浏览器里呈现**完全白屏**；甚至在面板里切到 `direct` 模式依然打不开。

### 底层发生了什么？
用 Chrome 抓取 `--log-net-log` 后真相大白：
1. 页面主程序（`lib-vue`、`index.js`、`index.css` 等 8 个核心资源）托管在 `lf3-ad-platform.byteadverts.com`。因为域名里带有 `adverts`，被代理层的双广告规则（`秋风广告规则` + `anti_ad_domain`）在 DNS 阶段直接 `reject`，全部报 `ERR_NAME_NOT_RESOLVED`。
2. 当时 `dns.rules` 里广告拦截排在 `clash_mode: direct` **之前**，所以切到直连模式也绕不过广告拦截。

### 你应该掌握的设计原则
- **DNS 级去广告是“按域名一刀切”**：遇到误杀时，不要去改主配置 `config.json`（下次更新订阅会被覆盖），而是利用 `sing-box -C` 按文件名字典序合并的特性，维护独立的 **`01-direct-allow.json`**（同时在 `dns.rules` 和 `route.rules` 最前面放行，防止 TUN 嗅探 SNI 后仍被路由层的广告规则拦下）。
- **`clash_mode: direct` 必须排在广告拦截之前**：这样以后怀疑某个网站被代理搞坏时，一键切 `direct` 就能立刻验证。

---

## 5.3 阶段二：切换新机场订阅——看懂代理协议、`.srs` 规则集与内联压缩

### 遇到了什么问题？
换了一个新机场订阅后，先是报错 `Unsupported proxy type 'anytls'`；适配协议后又发现新机场用的是 **4,099 条内联规则 + `GEOIP,CN`**（不含 `rule-providers`），暴露出三个隐蔽坑：国内 IP 漏进代理、国内域名全走 Fake-IP 且与内联规则 `198.18.0.0/15` 冲突、流量/到期占位节点排在策略组首位导致默认选到假节点。

### 借这个契机搞懂 3 个核心概念

#### 1）主流代理协议太多看不懂？按三大流派记就行
| 流派 | 代表协议 | 特点与适用场景 |
|---|---|---|
| 轻量老派 / 专线 | `ss`（Shadowsocks） | 结构简单、开销最低；现多配合 IPLC/IEPL 专线使用 |
| 伪装 HTTPS（走 TCP，最稳） | `vmess`、`trojan`、`vless`、`anytls` | 伪装成正常 HTTPS 流量，几乎不受运营商/公司网络限制；`anytls` 是新一代抗 TLS 指纹特征协议，连接复用效率高 |
| 暴力提速（走 UDP / QUIC） | `hysteria2`、`tuic` | 弱网/晚高峰抗丢包极强；`hysteria2` 偏暴力拉满带宽，`tuic` 偏低延迟；缺点是部分宽带/公司网会限速 UDP |

> 日常使用无需纠结协议名：`clash2singbox.py` 已覆盖以上全部 7 种协议，在面板里挑**延迟低、稳定**的地区节点即可。

#### 2）为什么大家都在用二进制 `.srs` 规则集，而不是传统 `GeoIP.dat`？
- 传统内核加载整个 `.dat`/`.db` 地理库会吃掉大量内存，在 **iOS 50MB 内存限制**下极易闪退。`sing-box` 率先推广按需加载的二进制 `.srs` 规则集（`rule_set`），内存占用极低、匹配极快，且在 `1.12+` 彻底移除了旧 `.db` 规则。
- **那为什么我们还要在脚本里处理 `GEOIP,CN`？** 并非开倒车去用 `.dat`，而是**“对外兼容机场旧写法，对内全部落地为 `.srs`”**——脚本看到 Clash 订阅里的 `GEOIP,CN` 时，自动翻译成 MetaCubeX 的二进制 `cn.srs`（`rule_set: ["cn_ip"]`），并自动补齐 `cn_domain.srs` 和 `private_domain.srs` 给国内直连 DNS 使用。

#### 3）把 4,099 条内联规则压缩成 170 条，会不会导致分流不精细或漏掉？
**完全不会，100% 语义等价。**
脚本只把**紧挨着的、同类型、同目标**的多条规则装进同一个数组（例如连续 200 条 `DOMAIN-SUFFIX,xxx,Scholar` 合并为 1 条 `{"domain_suffix": [...], "outbound": "Scholar"}`）。在 `sing-box` 中，同一数组内部是 **OR** 关系；只要目标或类型一变就立刻断开新起一条，**严格保留原有从上到下的匹配优先级**。唯一刻意剔除的是会劫持本机 Fake-IP（`198.18.0.0/16`）的冲突网段 `198.18.0.0/15`。

---

## 5.4 阶段三：为什么原生 sing-box 订阅不能直接“原样部署”？

很多人以为：既然我用的是 `sing-box`，那机场直接给的原生 sing-box JSON 链接直接放进 `/etc/sing-box/config.json` 不就行了？

**实操中这恰恰是大坑：**
- 机场给的原生 JSON 往往还停留在 `1.11/1.12` 旧语法（带已移除的 `block`/`dns` 出站、已弃用的 `download_detour`）；
- 网段和协议栈不贴合你的宿主机（比如 `172.19.0.1/30` 撞 Docker、`system` 栈撞 Linux 7.3 内核、缺国内 `AAAA` 处理、用小写 `direct` 导致 `01-direct-allow.json` 报错）。

**正确做法（已固化进 `clash2singbox.py`）**：自动识别输入格式（Clash YAML 或原生 sing-box JSON）——如果是原生 sing-box JSON，**只保留它的节点、策略组和分流规则**，自动迁移旧语法、补齐大写 `DIRECT` 出站、后置占位节点，并统一套用本机加固后的 TUN / DNS / Fake-IP 模板。

---

## 5.5 阶段四：从电脑走向手机（SFA Android / SFI iOS）——四大差异与 `clash_api` 真相

把同一份订阅搬到手机官方客户端 **SFA（Android）** 和 **SFI（iOS）** 时，不能直接照搬电脑配置，原因有四点：

| 维度 | Linux 桌面端 | 手机端（SFA / SFI，`--mobile`） | 原因 |
|---|---|---|---|
| 配置文件形态 | `-C` 目录合并多个 drop-in | 单个自包含 JSON（`mobile-profiles/sing-box-mobile.json`） | 手机 App 每个 Profile 是单文件，白名单必须自动内联合并 |
| 基础解析器 `dns_local` | UDP `223.5.5.5` | **`type: "local"`** | 手机走 `VpnService` / DHCP 原生解析，兼容酒店/校园认证 Wi-Fi、屏蔽 UDP 53 的公司网和纯 IPv6 5G NAT64 网络 |
| 国内 IPv6（`AAAA`） | 丢弃 `AAAA`（本机无公网 IPv6） | **保留 `AAAA`** | 手机 4G/5G 蜂窝网普遍具备原生 IPv6 |
| 仪表盘 / 控制面 | `services` 原生 `api`（`127.0.0.1:9090/dashboard/` 官方 `sing-box-dashboard`）+ 最小化 `clash_api` | 仅最小化 `clash_api: {"default_mode": "rule"}`（SFA/SFI 自带原生 App 界面） | 见下方说明 |

### 顺手澄清一个常见误区：`clash_api` 到底管什么？
- **「Groups（出站组）切节点」本身不依赖 `clash_api`**：SFA/SFI 通过 `libbox` 直接读取配置里的 `selector` / `urltest` 出站（连接启动后即可在 Groups 页面点选切换；如果订阅只有裸节点没有策略组，脚本会自动补建 `Proxies` 选择器）。
- **真正依赖 `clash_api` 的是「模式切换（Rule / Global / Direct）」**：因为我们的规则里写了 `clash_mode: "direct"` 和 `clash_mode: "global"`，保留最小化 `"clash_api": {"default_mode": "rule"}`（不写 `external_controller` 和 `external_ui`）即可在进程内开启模式切换，同时**不开监听端口、不下载网页前端**，完全贴合 iOS 50MB 内存上限。

---

## 5.6 阶段五：1.15 `tun.stack` 弃用告警——彻底搞懂 TUN 协议栈演进

### 发生了什么？
手机端（已升级至 `sing-box 1.15.0+`）导入配置后弹出提示：
> `'stack' option in TUN 已在 sing-box 1.15.0 中被弃用，且将在 1.17.0 中被移除`

### 沿着时间线看懂三代 TUN 协议栈的演进

1. **为什么 1.14 时代电脑被迫选 `gvisor`？**
   - `1.14` 里的 `system` / `mixed` 栈依赖“把 TCP 包改写后重新注入 Linux 内核 `tun0`，借道内核 TCP 栈”。但在 Linux `7.1+` 内核上触发了上游 `sing-tun` #98 回归，TCP 包无法正确重注入，导致宿主机和 VM 断流。
   - `gvisor` 是纯用户态 TCP/IP 协议栈，不把包注回内核，因此绕过了这个 Bug。
2. **那 1.15 放弃 `system` 栈、改用自研用户态栈，岂不是丢掉了“Linux 内核优势”？**
   - **没有丢！** 真正决定跨国网速的**外网出站**（`sing-box` 连向海外代理服务器）依然走 Linux 真实内核 Socket，内核的 TCP/BBR 拥塞控制与硬件加速全部照常生效。
   - TUN 协议栈只负责**本机 App ↔ 本机 `sing-box` 进程之间**这 0.1ms 的本地中转。旧的 `system` 栈反而要在内核与用户态之间来回穿越多次，还极易被操作系统内核更新搞炸。
3. **1.15 原生 `sing-tun` 栈到底砍掉了 `gvisor` 的哪些冗余？**
   - **砍掉无关 OS 网络层**：`gVisor` 是给容器沙箱造的通用迷你内核，带着完整的虚拟网卡、路由表、ARP/NDP、组播、iptables 钩子、Raw Socket、全套 ICMP；而 TUN 代理只需要把 IP 包拆成 TCP/UDP 流交给代理出站。
   - **砍掉重型包对象与 GC 压力**：`gVisor` 的 `PacketBuffer`/`View`/多层锁与定时器在 Go 里产生大量堆分配，容易把 iOS 50MB 内存撑爆；原生栈复用 `sing` 生态内存池（`buf.Buffer`），大幅降低内存、拷贝与耗电。
   - **简化公网重型 TCP 逻辑**：本机内存环回几乎零丢包、零乱序、RTT < 0.1ms，无需跑面向公网的复杂拥塞探测和重排树，精简状态机后 CPU 更低、吞吐更高。
   - **砍掉臃肿外部依赖与 Go 底层黑魔法**：不再默认编入 `with_gvisor`，体积大减，也摆脱了 Go 升级时 `badlinkname` 等底层符号兼容性牵制。

### 我们的平滑过渡策略（已自动化）
- **手机端（`--mobile`）**：始终省略 `tun.stack`，直接使用 1.15+ 原生栈，零告警。
- **电脑端（桌面）**：`clash2singbox.py` 自动检测本机 `sing-box` 版本——`< 1.15`（如当前 `1.14.7`）继续写 `gvisor` 规避 Linux 7.3 回归；将来系统升级到 `1.15.0+` 后再跑一次 `sudo ./deploy.sh`，自动省略 `stack` 无缝切到原生栈（同时保留 `--tun-stack` 应急参数）。

---

## 5.7 一页速查：从现象到原理再到自动化对策

| 常见现象 | 底层原因 | 本仓库已固化的对策 |
|---|---|---|
| 国内某商家后台/网页白屏，切 `direct` 也不通 | 广告规则误杀前端静态域名，且 `direct` 排在广告规则后 | `01-direct-allow.json` 放行 + DNS 中 `direct` 置顶 |
| 换新机场报 `Unsupported proxy type` 或国内漏分流 | 新协议未适配 / 纯内联规则缺少 `GEOIP,CN` 与 `cn_domain` | 支持 7 种主流协议 + 自动映射 `GEOIP,CN` 到 `.srs` + 始终注入国内直连 DNS |
| 面板默认选到“剩余流量/到期时间”假节点 | 机场把信息占位节点放列表第一位 | 自动移到 `selector` 末尾并从 `urltest` 剔除 |
| 手机连酒店/校园 Wi-Fi、家宽路由器污染或 5G 断流 | 写死 UDP 53 被拦；或 Apple `type: local` 走路由器/运营商 DNS 对机场域名返回 `empty result` | `--mobile` / `--macos` 的 `default_domain_resolver` 用加密纯 IP DoH `dns_direct`（`223.5.5.5`）解析节点域名，`dns_local`（`type: local`）专管 `private_domain` |
| 手机端看不到模式切换，或 iOS 闪退 | 缺 `clash_api` 或带了 Zashboard / `gvisor` 吃爆 50MB 内存 | `--mobile` 仅留 `clash_api: {default_mode: rule}`，省略 `tun.stack` |
| 升级 1.15 报 `tun.stack` 弃用告警 | 1.15 改用自研原生 `sing-tun` 栈（1.17 移除 `stack`） | 手机端/macOS 始终省略；Linux 桌面端按 `sing-box` 版本自动切换 |
| macOS 开 SFM 后主动 ping/SSH Tailscale 100% 丢包 | macOS `NEIPv4Settings.excludedRoutes` 会把 `route_exclude_address` 强行指到物理网卡 `en0/en1` 网关，抢走 Tailscale `utun` 路由 | `--macos` 移除 `route_exclude_address`，靠 macOS 最长前缀匹配让 Tailscale `/10` 路由自然优先于 SFM `/1` 路由 |

