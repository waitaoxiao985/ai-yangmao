# wzyp 本机核验说明（涛涛在国内电脑跑）

## 为什么要在本机跑

wzyp.cn 有防火墙，云端一访问就被当机器人弹验证码，库存查不到。
你国内电脑直连能查。所以 wzyp 这 59 条的库存，靠你在本机跑一次脚本核验。
云端采集已经停收 wzyp 新增商品了，已有的保留、标「未核实」，不会再涨。

## 一条命令跑完（推荐）

先关掉代理 / VPN（开了代理出口可能在海外，照样被拦）。
打开终端，进仓库目录，跑这一条：

```powershell
cd E:\Auto_business
python scripts/wzyp_local_check.py --push
```

它会自动：拉最新代码 → 逐条查 wzyp 库存（每条间隔 1 秒，59 条约 1–2 分钟）
→ 写回数据 → 提交推送。站点几分钟内更新。

如果 `python` 命令找不到，用你 DSH 的 python：

```powershell
& "C:\Users\小外套\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" scripts/wzyp_local_check.py --push
```

脚本只用 Python 标准库，不用装任何东西。

## 其他用法

- 只核验不推送：`python scripts/wzyp_local_check.py`
- 先试跑 3 条：`python scripts/wzyp_local_check.py --limit 3`
- 只看清单不查：`python scripts/wzyp_local_check.py --dry-run`

## 跑的时候会看到什么

每条一行结果：`listed` = 在售，`out` = 已下架，`unknown` = 这次没确认
（保留原状态，不会误删）。最后汇总核实到几条。

如果连续 4 条都查不到、一条都没成功，脚本会自己停下、不写任何数据，
并提示检查代理。浏览器先打开 wzyp.cn 能正常看，再重跑。

## 多久跑一次

想让 wzyp 库存不过期，一周跑一次就够；跑完云端巡检照常管其他源。
wzyp 条目在两次本机核验之间显示上次核验结果，云端查不到不会把它改掉。
