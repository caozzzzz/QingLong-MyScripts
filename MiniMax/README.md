# MiniMax Code 国内版每日积分签到

OAuth 登录与续期、网关调用来自 [FlapPearLabs/minimax-toolkit](https://github.com/FlapPearLabs/minimax-toolkit)，保留作者和 MIT 许可证。上游 bin/minimax 同步到 _toolkit.py；本仓库 minimax_daily.py 负责青龙任务、领取前状态检查、领取后确认和公共 Bark 通知。

默认国内站 account.minimax.cn / agent.minimax.cn。此处不配置国际站；接口、账号活动与实际奖励以服务端为准。没有账号的真实签到测试尚未执行。

## 1. 青龙订阅

在原订阅的白名单追加 MiniMax/minimax_daily，完整示例：

    Quark/|WorkBuddy/workbuddy_daily|ChinaMobile/|MiniMax/minimax_daily

依赖文件改为（注意单个反斜杠）：

    (^|/)(common/notify|workbuddy_login|log|get_env|_toolkit)\.py$

文件后缀 py，自动添加/自动删除任务保持关闭。运行订阅，确认有 MiniMax/minimax_daily.py、MiniMax/_toolkit.py、common/notify.py。无新增 pip 依赖；公共通知继续使用已安装的 requests 和 BARK。

## 2. 设置持久化目录

在环境变量新建 MINIMAX_STATE_DIR，值填：

    /ql/data/minimax-code

脚本会创建所需目录，须处于青龙的持久化数据卷且可写。凭据包含会轮换的 refresh token，不要放在订阅代码目录，不要上传到 GitHub。

## 3. 一次性授权（无需抓 Cookie）

新建一个临时登录任务，命令：

    task caozzzzz_QingLong-MyScripts_main/MiniMax/minimax_daily.py --login main

定时可暂填 0 0 1 1 *，保存后手动运行，不要设置每天自动登录。日志会显示 MiniMax 官方授权链接和用户验证码；在自己浏览器中打开链接，登录自己的 MiniMax Code 账号并确认授权。任务最长等待几分钟，授权链接和验证码不要分享。

看到账号绑定成功后禁用临时登录任务。凭据只保存于服务器 MINIMAX_STATE_DIR；后续运行自动续期，不需每小时换 Token。重新授权用 --login main --force；第二个账号可用 --login second。

## 4. 状态自检

新建正式任务，先用命令：

    task caozzzzz_QingLong-MyScripts_main/MiniMax/minimax_daily.py --check

仅查询签到状态，不领取、不发通知；必要时会续期并保存 Token。若需要多账号只检查一个，可加 --alias main。

## 5. 每日运行

自检正常后，将正式任务命令去掉 --check：

    task caozzzzz_QingLong-MyScripts_main/MiniMax/minimax_daily.py

推荐北京时间定时：17 9 * * *（面板 Asia/Shanghai）。默认依次运行所有已授权账号，汇总为一份“MiniMax Code”分组的 Bark 报告，调用公共 common/notify.py，要求保存历史。

今日已领则不重复领取；只有服务端明确标为今日可领才提交。领取后查询状态确认，points 已含 bonus_points，不重复加总。POST/刷新不会自动重试；超时后下轮先查询状态再决定，避免反复领取。

上游程序的账号切换、系统定时安装和客户端覆写功能在此入口不使用。不要额外运行 _toolkit.py 的 cron install；由青龙定时管理即可。登录失效或撤销授权时，手动重新授权。
