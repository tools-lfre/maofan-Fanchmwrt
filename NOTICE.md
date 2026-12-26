# NOTICE

## 上游致谢

- **luci-theme-maofan** — https://github.com/tools-lfre/luci-theme-maofan
  Apache-2.0，Powered by Alin·老张。`package/luci-theme-fanchm-maofan/files/` 内含从上游 Apache-2.0 主题外壳再分发的文件（保留原版权头），仅追加独立的 `fanchm.css` / `fanchm-login.css` 皮肤层与模板样式引用，不改动上游仪表盘核心实现。
- **OpenWrt / ImmortalWrt LuCI** — https://github.com/openwrt/luci
  保留 `luci-theme-bootstrap` 底层兼容样式与署名。
- **FanchmWrt** — https://github.com/fanchmwrt/fanchmwrt
  GPL-2.0，DPI/家长控制相关实现位于 `package/fcm/`。本项目的主题皮肤仅参考其公开配色与布局参数（企业蓝 `#275dc5`/`#3167d5`、深色 `#7eacff`、192px 中文侧栏等），未复制其 CSS/JS 源码。
- **OpenAppFilter (OAF)** — https://openappfilter.com/
  内核 `kmod-oaf` 与用户态 `oafd` 提供应用识别与 `/proc/net/af_*` 数据。

## 合规声明

本项目整合层代码基于 Apache-2.0 开源。但所整合的 FanchmWrt 家长控制功能源码在其官方 README 中明确限定：

> The source code for the parental control feature in this project is intended for personal use only. It may not be used on behalf of a company, nor may it be integrated into any commercial router products for sale. While you are permitted to sell it in a personal capacity, you must retain the FanchmWrt copyright information.

因此，本整合项目同样仅建议用于**个人学习与自用**；任何商业使用、公司名义使用或随路由器产品销售，请事先取得 FanchmWrt 权利人授权并保留其版权信息。
