# My OpenClash Rules

个人自用的 OpenClash 订阅转换模板与 Stash 远程覆写模板，仅按自己的需求维护，不提供对外使用支持。仓库保持公开是为了方便订阅转换服务与客户端直接读取。

## 模板地址

- **OpenClash 订阅转换模板**：

```text
https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Clash.ini
```

- **Stash 公开示例覆写模板**（家庭 Wi-Fi 使用占位名 `Home_WiFi`）：

```text
https://raw.githubusercontent.com/wangbo-ops/My_OpenClash_Rules/main/cfg/Custom_Stash.stoverride
```

## iPhone Stash 使用说明（Secret Gist 方案，不公开真实家庭 SSID）

由于 Stash 5.0.0 不允许在 `ssid-policy` 的键名中使用覆写参数引用（`${args.xxx}`），真实家庭 Wi-Fi SSID 通过 GitHub Actions Secrets 注入并自动同步到你的 **Secret Gist**：

1. 在 GitHub 创建一个 Secret Gist，包含文件 `Custom_Stash.stoverride`（初始任意占位文本即可），记录 Gist ID（URL 末尾 32 位十六进制字符串）。
2. 在本仓库 **Settings → Secrets and variables → Actions** 中添加 3 个 Repository secrets：
   - `STASH_HOME_SSIDS`：家庭 Wi-Fi 名称（多个用英文逗号分隔，如 `WiFi_2G,WiFi_5G`）
   - `GIST_ID`：第 1 步创建的 Secret Gist ID
   - `GIST_TOKEN`：拥有 Gists Read and write 权限的 GitHub Token
3. 在 iPhone Stash 中导入机场提供的**原生 Clash / Stash 订阅配置**（仅用于提供节点列表）。
4. 在「覆写」中添加你的 Secret Gist **无版本号永久 Raw 链接**（去掉 `/raw/` 后面的 commit SHA）：
   ```text
   https://gist.githubusercontent.com/wangbo-ops/<GIST_ID>/raw/Custom_Stash.stoverride
   ```
   并将其**拖动到覆写列表最顶部（第 1 位）**。
5. 各类去广告覆写脚本（MitM / HTTP Rewrite / Script / Reject 规则）全部放在它的**下方**，出站模式保持 **规则（Rule）**，即可在连接家庭 Wi-Fi 时自动切为 `DIRECT`（交给家里软路由 OpenClash 处理，DNS 错开为 `198.19.0.1/16` + `system`），且不影响去广告覆写。

## 自动更新

- 每天北京时间 **05:30** 检查上游并更新，通过校验后发布公开模板并自动同步更新你的 Secret Gist。
- 个人设置：[custom/settings.json](custom/settings.json)。
- 运行记录：[Actions](https://github.com/wangbo-ops/My_OpenClash_Rules/actions)。

基于 [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) 定制，沿用 CC BY-SA 4.0。来源及修改说明见 [NOTICE.md](NOTICE.md)，许可见 [LICENCE](LICENCE)。
