# 验证结果

- 上游提交：eac052b492471d662cffbc82f2f11a5dda1010ca
- 从该提交读取原始标准版，同步生成 OpenClash 模板（[cfg/Custom_Clash.ini](cfg/Custom_Clash.ini)）与 Stash 5.0+ 远程覆写模板（[cfg/Custom_Stash.stoverride](cfg/Custom_Stash.stoverride)），均包含 36 个代理组。
- 28 项本地单元测试通过：覆盖地区组转手动选择、28 个策略组默认候选项置顶、PayPal 规则与分组插入位置、Stash 覆写结构与 `arguments-version: 1` 参数声明、`ssid-policy`（家庭 Wi-Fi 自动 `DIRECT` + 外出默认地区）、`🎯 全球直连` 测速 URL 保留、日本正则 RE2 兼容改写、去广告零冲突字段检查、上游快照全量构建、失败保护与幂等生成。
- PayPal 规则位于国外媒体和国外电商之间；PayPal 组位于微软服务和游戏平台之间。
- 上游快照、个人设置、OpenClash 模板与 Stash 覆写的 SHA-256 与版本记录一致。
- GitHub Actions 配置：每天 UTC 21:30（北京时间次日 05:30），可手动运行；仅提交通过校验的四个生成/版本文件。
