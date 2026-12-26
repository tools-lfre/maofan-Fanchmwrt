# iKuai_Openwrt

> 仓库：`https://github.com/tools-lfre/iKuai_Openwrt`（原 `maofan-Fanchmwrt`，项目原名 **maofan&Fanchmwrt**；已改名，安装包与界面品牌保持不变）

将 [luci-theme-maofan](https://github.com/tools-lfre/luci-theme-maofan) 的现代极简主题与家庭网络仪表盘，同 [FanchmWrt](https://github.com/fanchmwrt/fanchmwrt) / [OpenAppFilter (OAF)](https://openappfilter.com/) 的 DPI 应用识别、访问 URL 与上网行为记录整合。

设计原则：**零侵入上游、最小改动、可独立升级/卸载、无 OAF 时优雅降级**。

界面提供两套可切换首页，均使用真实遥测、零编造数据：

- **主页（爱快 4.0 风格，`maofan/ikuai`）**：顶部状态条 + 系统概况 / 接口状态 / WAN 信息三卡 + WAN 实时流量 / 链路质量 + 在线终端状态 / WLAN 健康度 + 累计流量（24小时/7天切换）/ 备份管理 + 终端流量排行 / 应用协议排行 + **频繁访问域名 / 应用（TOP 20）**。
- **应用与上网行为（FanchmWrt 官网 dashboard.png 同款，`maofan/appfilter`）**：5 项 KPI、实时流量曲线、**频繁访问域名 / 应用与频繁访问应用**、正在访问应用行、APP 分类分布、用户流量 Top8、设备流量 Top8、系统/运行状态/网络/端口/磁盘/活跃 URL 侧栏。

主题外壳基于 Apache-2.0 的 `luci-theme-maofan` 叠加独立皮肤层，无需刷 FanchmWrt 固件即可使用。

---

## 一键安装（在线一行命令）

在**任意一台** OpenWrt / ImmortalWrt 路由器的 SSH 中执行下面这一行命令，自动检测版本、校验 SHA256、补齐 MaoFan 基础三件套、安装 FanchmWrt 官网同款仪表盘、开启 dnsmasq 域名查询日志（用于应用识别），并切换默认主题（兼容 `opkg` 24.10 与 `apk` 25.12+）。其它路由器同样使用这一条命令，无需改代码、无需刷固件：

```sh
sh -c 'for u in "https://raw.githubusercontent.com/tools-lfre/iKuai_Openwrt/main/install.sh?v=1.0-wave" "https://gh-proxy.com/https://raw.githubusercontent.com/tools-lfre/iKuai_Openwrt/main/install.sh?v=1.0-wave" "https://cdn.jsdelivr.net/gh/tools-lfre/iKuai_Openwrt@main/install.sh"; do s=$(curl -fsSL -m 10 "$u") || continue; case "$s" in *DEFAULT_VER=\"1.0\"*) printf "%s\n" "$s"; exit 0;; esac; done; echo "echo Download failed; exit 1"' | sh
```

> 仓库：`https://github.com/tools-lfre/iKuai_Openwrt`。命令刻意控制在 446 字符内（BusyBox 交互式 ash 单行输入超过约 512 字符会被截断并进入 `>` 续行状态）；依次尝试 GitHub 直连 / `gh-proxy.com` / jsDelivr，并校验脚本内 `DEFAULT_VER` 与当前版本一致，避免 CDN 缓存旧安装脚本导致「看似升级成功仍是旧版」，每个源 10 秒超时；安装器内部还会继续多源回退 + SHA256 校验。
> 若路由器完全无法访问外网，可先下载 `dist/*.ipk` 放到本地 HTTP 服务，再用 `curl -fsSL <install.sh 地址> | sh -s -- --base-url http://<你的静态服务>/dist` 安装；也可用 `REPO=owner/repo` 指定仓库。

常用参数：

```sh
# 仅安装，不自动切换当前主题
curl -fsSL <install.sh 地址> | sh -s -- --no-enable

# 指定版本 / 自定义镜像 / 跳过 MaoFan 基础检测
curl -fsSL <install.sh 地址> | sh -s -- --version 1.0 --mirror https://ghfast.top/
curl -fsSL <install.sh 地址> | sh -s -- --skip-base --base-url http://192.168.1.10:8000/dist

# 一键卸载（自动切回 MaoFan / Argon / Bootstrap，不改动网络配置）
curl -fsSL <install.sh 地址> | sh -s -- --uninstall
```

发布产物在 `dist/`：`luci-theme-fanchm-maofan_1.0_all.ipk`、`luci-app-maofan-appfilter_1.0_all.ipk`、`SHA256SUMS.txt`、`latest.json`。重新构建：

```sh
python3 scripts/build-ipk.py
```

---

## 资源占用与最低要求（安装前必读）

> 以下为 ImmortalWrt SNAPSHOT / x86_64 / 512 MB RAM 实机实测值与保守估算；不同固件、平台与终端数量会有差异。

| 资源 | 本项目占用（实测 / 估算） | 说明 |
|---|---|---|
| 下载体积 | **约 82 KB** | `luci-theme-fanchm-maofan_1.0_all.ipk` 40,803 B + `luci-app-maofan-appfilter_1.0_all.ipk` 42,689 B |
| 安装后文件 | **约 315 KB**（27 个文件，磁盘块占用约 380 KB） | 应用图标按访问域名实时拉取彩色真实 favicon（仅发送主机名至 favicon 解析服务，失败留空、无内置标识或首字母兜底） |
| 可能补装的依赖 | **约 175 KiB** | `ucode` 71 KiB + `ucode-mod-fs` 36 KiB + `ucode-mod-ubus` 44 KiB + `ucode-mod-uci` 24 KiB；`luci-base`（≈752 KiB）/ `rpcd`（≈57 KiB）通常固件已自带 |
| 运行时内存 | **约 1–1.5 MB** | `/tmp` 状态文件：DNS 历史（24h / 3000 条上限）实测 85 KB、最坏约 0.5 MB，加流量/每日/验证码状态 < 0.2 MB；`log_size=512` KB 的 syslog 环形缓冲。**无独立常驻守护进程** |
| CPU / 网络 | **每 3 秒一次** ubus `dashboard` 调用，单次约 30 KB JSON；x86 实机约 10–30 ms | rpcd 内按需执行 ucode，解析 `logread`、`/proc/net/nf_conntrack`、IPv4/IPv6 邻居表；低端 CPU 会明显放大 |
| 磁盘写入 | 低频 | 仅少量 UCI 配置写入 flash，状态文件都在 tmpfs 内存盘，不反复擦写 flash |

### 建议的基本资源要求

- **固件**：OpenWrt / ImmortalWrt 23.05+ 且使用 **ucode LuCI**（旧版 Lua LuCI 不支持）；`opkg` 24.10 与 `apk` 25.12+ 均已适配。
- **可用 flash / overlay 空间**：建议 **≥ 8 MB 可用**（安装器内置 1300 KB 硬门槛只是防止写满的绝对下限，不是推荐值）。
- **内存**：建议 **≥ 128 MB RAM**，用于容纳 512 KB syslog 缓冲、tmpfs 状态文件、LuCI 与浏览器端轮询开销。
- **CPU**：建议现代 ARMv7 / ARM64 / x86 且主频 ≥ 500 MHz；老式单核 MIPS 24K/74K 上，3 秒轮询会让 LuCI 明显变慢。

### ⚠️ 谨慎提示：低于基本资源要求可能导致路由器无法使用、需要重新刷机

**请务必确认设备满足上述要求后再安装。低于要求时，可能出现设备不可用，严重时需要重新刷机才能恢复：**

- **4 / 8 MB flash、32 / 64 MB RAM** 的老旧设备：开启 dnsmasq 域名查询日志 + `log_size=512` 的 syslog 缓冲 + 每 3 秒的采集轮询，容易触发 **OOM（内存耗尽）**，导致 LuCI、SSH 甚至网络转发进程被内核杀掉；
- overlay 空间接近写满时，安装过程可能写入失败并破坏 UCI 配置或包数据库，出现**配置丢失、管理页面打不开**；
- 若设备没有 USB / 串口 / failsafe 恢复模式、也没有配置备份，恢复途径通常只有**重新刷机**；
- 建议：安装前执行 `sysupgrade -b /tmp/backup.tar.gz` 备份配置，确认能进入恢复模式，先在闲置设备上验证再用于生产主路由。异常时可执行 `curl -fsSL <install.sh 地址> | sh -s -- --uninstall` 卸载（卸载不会改动网络配置）。

> 功能限制（与资源无关）：客户端启用 DoH / 安全 DNS 或自行指定外部 DNS 时，查询不经过本路由 dnsmasq，应用与域名识别会失效。

---

## 1. 整合结论（基于实机验证）

测试环境：`172.16.20.89`，ImmortalWrt SNAPSHOT r42542 / 内核 6.18.55 / x86_64，旁路由模式（仅 `br-lan` 172.16.20.89，网关 172.16.20.1）。

| 项目 | 实测结果 |
|---|---|
| MaoFan 主题 | 已安装启用（`luci.main.mediaurlbase=/luci-static/maofan`），`maofan-collector` 运行中，登录页与主页正常 |
| OAF 组件 | 已安装 `appfilter 2026.04.20`、`kmod-oaf 5.3.3`、`luci-app-appfilter 6.1.4`，`oafd` 正常 |
| 冲突检查 | 两者共存无冲突；但上游 MaoFan 的 `dashboard.js` / `snapshot.uc` 中不含任何 `appfilter` / `oaf` / `dpi` 引用，即**原本未打通** |
| OAF 记录模式 | `appfilter.global.enable` 由 `0` 改为 `1`（无拦截规则），约 5 秒后 `/proc/sys/oaf/enable=1`、`get_oaf_status` 返回 `enable:1 / engine_status:1` |
| DPI 数据链路 | 临时 veth 客户端 `172.16.20.99` 触发流量后，`/proc/net/af_client` 捕获实时速率，`/proc/net/af_visit` 捕获 `Mac/Appid/Url` 记录，`ubus appfilter.dev_list` 可见设备 |
| 已知限制 | 标准 OAF 的明文 v2.0 特征库未成功下发内核（`/proc/sys/oaf/feature_init` 初始为 0），导致 `app_id=0 / Url=none`；关闭 flow offload 对照无效。FanchmWrt 使用加密特征库 + 增强 `fwxd`，不受此限制 |

**关键区分**：测试机不是 FanchmWrt 固件。FanchmWrt 官网展示的「当前应用、访问 URL、上网记录、每日流量」来自其源码 `package/fcm/` 自研的 `fwxd` + `fwx_urlfilter` + `urlfilterd`（含 SQLite `app_visit_record` 表、加密特征库），并非标准 OAF 自带。

### 1.1 免刷机达到官网 dashboard 效果（本项目实现）

标准 OAF 的明文特征库无法下发内核（`/proc/sys/oaf/feature_init=0`），但 `/proc/net/af_visit` 与 OAF ubus 接口仍能采集终端与连接。本项目不改内核、不动网络转发规则，通过**用户态域名→应用识别**补齐官网所需数据：

| 官网 dashboard 卡片 | 数据来源（均为真实遥测） |
|---|---|
| 联网状态 / 连接数 / 今日流量 / 实时流量曲线 / 活跃用户 | `ubus maofan snapshot`（`wan`、`connections`、`traffic_stats`、`latest_rate`、`clients`） |
| 系统信息 / CPU·内存环 / 网络 / 端口 / 磁盘 | `ubus maofan snapshot`（`board`、`cpu_percent`、`memory`、`ports`、`storage`、`uptime`） |
| 正在访问 / APP 使用时长分布 / 活跃 URL / 最近APP·最近URL | dnsmasq `log-queries=extra` + `/etc/appfilter/feature.cfg` 的 252 条域名→应用/分类规则 + OAF `af_visit`（有加密特征库时自动合并） |
| 用户流量 Top8 / 设备流量 Top8 | `snapshot.clients` + `accounting.today`（按 MAC 汇总上下行） |

**启用条件**：终端的 DNS 需指向本路由（或修改网关为本路由，让 DNS 查询经过 dnsmasq）；安装器已自动配置 `dhcp.@dnsmasq[0].logqueries=1` 并取消 `/etc/dnsmasq.conf` 的 `log-facility=/dev/null`。若设备已刷 FanchmWrt / 装了增强 `fwxd`，面板会自动合并其 `app_id` 与 `url` 记录。

**边界**：域名级识别可准确覆盖微博、支付宝、淘宝、B站、京东、抖音、QQ、百度、工商银行等常见站点；对纯 IP/私协议或 QUIC 加密流量无法识别具体应用，`active_apps` 会显示域名或留空，不会编造数据。

**左上角品牌名**：统一以 `maofan.main.brand_title` 为唯一数据源（即左下角齿轮「自定义品牌标题」），左上角与登录页实时同步；不再读取独立的 `fanchm_maofan` 配置。

---

## 2. 数据架构

```
LAN 终端流量 (br-lan)
   ├── fwxd / kmod-oaf          DPI 应用识别 · SQLite app_visit_record
   └── urlfilterd / fwx_urlfilter URL 审计 · 浏览记录
          │
          ▼
ubus: appfilter.*  (get_all_users flag=3 / dev_visit_list / app_class_visit_time / ...)
   + /proc/net/af_client, af_conn, af_visit, /proc/sys/oaf/enable
          │
          ▼
/usr/libexec/rpcd/maofan-appfilter  →  /usr/share/maofan/appfilter.uc
          │  ubus: maofan-appfilter.{snapshot,status,visit_list,class_list}
          ▼
rpcd ACL: luci-app-maofan-appfilter.json
          │
          ▼
LuCI 视图: maofan/appfilter.js (MaoFan --mf-* 主题变量，浅色/深色自适应)
```

### 特性与字段映射

| 用户可见特性 | FanchmWrt 数据源 | 标准 OAF 降级 |
|---|---|---|
| 终端当前应用 + 访问 URL | `get_all_users(flag=3)` → `app` / `app_id` / `url` | `/proc/net/af_visit` 原始 `Mac/Appid/Url` |
| 活跃应用记录 | `get_active_app_records` / `dev_visit_list` | `dev_visit_list`（若为空则使用 proc 记录） |
| 历史应用访问记录 | SQLite `app_visit_record` + `get_app_history_records` | 由 `af_visit` 与 `dev_visit_list` 合并 |
| 应用分类访问时长 | `app_class_visit_time` | `dev_visit_time` / 活跃记录聚合 |
| 每日流量 / 活跃时长 | `today_up_bytes` / `today_down_bytes` / `today_active_minutes` | `af_client` 实时速率 |
| 应用过滤规则 | `get_app_filter*` / `set_app_filter*` | 保留在原生 `服务 → App Filter` 页面管理 |

---

## 3. 部署方式

### 方式 A：集成到 FanchmWrt 源码树编译（完整特性）

```bash
# 1. 准备上游 MaoFan 三件套（Apache-2.0）
git clone https://github.com/tools-lfre/luci-theme-maofan.git /tmp/luci-theme-maofan

# 2. 在 FanchmWrt 源码根目录执行本项目的集成脚本
./scripts/integrate-fanchmwrt.sh /path/to/fanchmwrt /tmp/luci-theme-maofan

# 3. 编译配置
make menuconfig
# 勾选：
#   LuCI → Themes → luci-theme-maofan
#   LuCI → Applications → luci-app-maofan
#   Base system → maofan-data
#   LuCI → Applications → luci-app-maofan-appfilter
#   LuCI → Themes → 取消 luci-theme-fanchmwrt（或保留供切换）

make -j$(nproc)
```

### 方式 B：在已运行设备上在线一键安装（推荐，不改固件）

见文首「一键安装」：一条命令完成主题切换与 DPI 面板安装，支持升级与卸载。

本地开发/离线调试也可使用：

```bash
sh ./scripts/install-on-device.sh root@172.16.20.89
sh ./scripts/install-on-device.sh --extension-only root@172.16.20.89
```

启用 OAF 记录模式（无拦截规则）：

```sh
uci set appfilter.global.enable=1
uci commit appfilter
/etc/init.d/appfilter restart
```

### 可选：嵌入主页仪表盘

默认安装为独立菜单 `网络 → 应用与上网行为`，不修改上游任何文件。若希望在主页仪表盘内展示，可按 `patches/0001-overview-embed-appfilter.patch` 手工或在集成脚本中加 `--embed-home` 应用增量补丁。

---

## 4. 界面规格

- 菜单：`admin/dashboard`（主页，爱快 4.0 风格 `maofan/ikuai`）与 `admin/network/maofan_appfilter`（FanchmWrt 官网同款 `maofan/appfilter`），均依赖 ACL `luci-app-maofan-appfilter`。
- 视觉：根节点 `.mf-dashboard.maf-appfilter`，继承新主题 `fanchm.css` 映射后的 FanchmWrt 配色变量（浅色 `#edf2fa` / 深色 `#0d0e10`，主色 `#3167d5` / `#7eacff`，浅色 / 深色 / 跟随系统），响应式单列/双列切换。
- 主题包：`luci-theme-fanchm-maofan` 注册 LuCI 主题 `iKuai_Openwrt`（`/luci-static/fanchm-maofan`），皮肤层 `fanchm.css` / `fanchm-login.css` 独立叠加于 MaoFan 上游 CSS 之后，不改动上游样式文件。
- 区块：
  1. 顶部状态（DPI 引擎版本、启用状态胶囊）
  2. KPI 卡：在线终端 / 活跃应用 / URL 与访问记录 / 应用分类
  3. 终端当前应用：设备名、当前应用与分类、访问 URL、实时上下行速率
  4. 应用分类时长：横向比例条
  5. 上网行为与 URL 记录：按终端筛选、分页、时间与持续时长
- 刷新：`poll.add` 每 8 秒自动刷新；无组件 / 未启用时显示明确提示与修复命令，不报错白屏。

---

## 5. 验证与测试

```bash
# 设备端自检
sh ./scripts/verify.sh

# 本地自动化验证（含边界/压力用例）
python3 ./tests/verify.py --host 172.16.20.89 --user root --password password
```

覆盖场景：无 OAF 模块、OAF 关闭、空数据、`/proc/net/af_*` 表头-only、超长 URL、特殊字符 URL、MAC 大小写、非法分页参数、大页码、高并发 ubus 调用。

---

## 6. 许可与合规

- 本项目整合层代码采用 **Apache-2.0**（见 `LICENSE`）。
- 上游 `luci-theme-maofan` 为 Apache-2.0；`luci-theme-bootstrap` 兼容样式署名见上游 `NOTICE`。
- **FanchmWrt 许可限制**：其 README 明确声明家长控制功能源码仅供个人使用，不得用于公司名义或集成进任何商用路由器产品销售；个人转售需保留 FanchmWrt 版权信息。整合前请自行评估用途合规性。

详见 `NOTICE.md`。
