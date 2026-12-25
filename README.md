# ai-yangmao · AI 订阅羊毛聚合站
无需注册的静态聚合站：每日自动采集 AI 订阅低价/免费渠道，分类+风险标注，跳转源站交易。
- 数据：data/*.json（唯一数据源）
- 采集：scripts/collect.py（本机每日 08:00 定时任务 + Actions 兜底）
- 生成：scripts/build.py → site/（gitignore）
- 发布：.github/workflows/deploy-pages.yml → https://waitaoxiao985.github.io/ai-yangmao/
- 每日操作手册：docs/RUNBOOK.md
本地预览：& $py scripts/build.py; & $py -m http.server 8710 -d site
- 界面：Bento 卡片风，右上角切换 浅色 / 深色 / 跟随系统；首屏只渲染 30 条，底部「查看更多」每次追加 30 条（不整页刷新）；支持「最近更新 / 价格从低到高 / 价格从高到低 / 免费优先」排序胶囊与网格/列表切换。
- 已看标记：点卡片内源站链接即在浏览器本地 `localStorage` 记录（key `aym_seen_v1`），原位虚线框 + 「已看过」印章，配「隐藏已看 / 清除已看」；纯前端无后端，换设备或清缓存会重置。
- 前端文件：`scripts/build.py`（SSR 首屏与卡片结构权威）与 `scripts/assets/{app.js,filter.js,style.css}`（卡片 HTML 模板须与 `card_html` 保持一致，E2E 会断言 outerHTML 逐字相同）。
- 测试：
  - `& $py -m unittest discover -s tests`
  - `node --test tests/test_filter.mjs`
  - `node tests/e2e_browser.mjs`（需先构建 `site/`，零 npm 依赖，用本机 Chrome/Edge 无头模式验证真实交互并输出截图到 `.superpowers/ui-shots/`）
