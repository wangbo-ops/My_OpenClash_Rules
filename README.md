# My OpenClash Rules

个人自用的 OpenClash 订阅转换模板与 Stash 远程覆写模板，基于 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 定制。

## 模板地址

- **OpenClash**：`https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Clash.ini`
- **Stash（公开示例，占位 SSID）**：`https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Stash.stoverride`

## Stash 要点

- 真实家庭 SSID 通过 Actions Secrets（`STASH_HOME_SSIDS` / `GIST_ID` / `GIST_TOKEN`）自动注入并同步至 Secret Gist。
- 在 Stash「覆写」列表中**置于所有去广告覆写下方**（Stash 5.0 自底向上应用覆写，本模板使用 `rules: #!replace` 兜底）；出站模式选**规则（Rule）**。
- 家庭 Wi-Fi 下常规策略组自动 `DIRECT`（交由家里软路由 OpenClash）；`📲 苹果推送`（`fallback`）在所有 Wi-Fi 与 5G 下均优先走海外地区组，全部不可用时自动回落 `DIRECT`。

## 自动更新与许可

- 每天北京时间 05:30 自动同步上游并运行校验（[custom/settings.json](custom/settings.json) · [Actions](https://github.com/wangbo-ops/My_OpenClash_Rules/actions)）。
- 沿用 CC BY-SA 4.0，来源与修改说明见 [NOTICE.md](NOTICE.md)，许可文本见 [LICENCE](LICENCE)。
