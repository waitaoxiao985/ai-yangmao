# ai-yangmao · AI 订阅羊毛聚合站
无需注册的静态聚合站：每日自动采集 AI 订阅低价/免费渠道，分类+风险标注，跳转源站交易。
- 数据：data/*.json（唯一数据源）
- 采集：scripts/collect.py（本机每日 08:00 定时任务 + Actions 兜底）
- 生成：scripts/build.py → site/（gitignore）
- 发布：.github/workflows/deploy-pages.yml → https://waitaoxiao985.github.io/ai-yangmao/
- 每日操作手册：docs/RUNBOOK.md
本地预览：& $py scripts/build.py; & $py -m http.server 8710 -d site
