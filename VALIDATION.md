# 验证结果

- 上游提交：b8830332b30441ef012909f70901382723dbe384
- 从该提交读取原始标准版，同步生成 OpenClash 模板（[cfg/Custom_Clash.ini](cfg/Custom_Clash.ini)）与 Stash 远程覆写模板（[cfg/Custom_Stash.stoverride](cfg/Custom_Stash.stoverride)），均包含 36 个代理组。
- 30 项本地单元测试通过：覆盖地区组转手动选择、28 个策略组默认候选项置顶、PayPal 规则与分组插入位置、Stash 覆写结构、`ssid-policy`（家庭 Wi-Fi 自动 `DIRECT` + 外出默认地区，无任何键名参数引用）、多 SSID 注入校验、`🎯 全球直连` 测速 URL 保留、日本正则 RE2 兼容改写、去广告零冲突字段检查、Secret Gist 幂等推送、上游快照全量构建、失败保护与幂等生成。
- PayPal 规则位于国外媒体和国外电商之间；PayPal 组位于微软服务和游戏平台之间。
- 上游快照、个人设置、OpenClash 模板与 Stash 覆写的 SHA-256 与版本记录一致。
- GitHub Actions 配置：每天 UTC 21:30（北京时间次日 05:30），可手动运行；提交公开模板的同时，通过 Actions Secrets 自动同步私有 Stash 覆写到 Secret Gist。
