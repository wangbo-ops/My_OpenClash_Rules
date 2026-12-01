# 来源与修改说明

- **上游项目**：[Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules)（作者：Aethersailor，源文件：`cfg/Custom_Clash.ini`）
- **上游版本与校验**：见 [upstream-version.json](upstream-version.json)
- **许可协议**：CC BY-SA 4.0（见 [LICENCE](LICENCE)），本仓库衍生模板、脚本与说明沿用相同许可。

## 主要改动

- `vendor/Custom_Clash.ini` 为上游快照；`cfg/Custom_Clash.ini` 与 `cfg/Custom_Stash.stoverride` 为衍生版本。
- 新增 `💳 PayPal` 分组与规则、指定地区组转为 `select` 并按习惯置顶默认项。
- 为 Stash 5.0+ 生成远程覆写：家庭 Wi-Fi `ssid-policy` 自动直连、双层 Fake-IP DNS 隔离，以及 `📲 苹果推送`（APNs）`fallback` 分组与规则。

本仓库为个人独立定制，不代表上游作者背书或提供支持。
