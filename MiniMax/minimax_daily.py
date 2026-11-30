#!/usr/bin/env python3
"""MiniMax Code QingLong entry; upstream OAuth client: FlapPearLabs/minimax-toolkit."""
import argparse
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys


def state_directory():
    configured = os.environ.get('MINIMAX_STATE_DIR', '').strip()
    if configured:
        return Path(configured).expanduser().resolve()
    if Path('/ql/data').is_dir():
        return Path('/ql/data/minimax-code')
    return Path.home() / '.local' / 'state' / 'qinglong-minimax-code'


def load_module(name, path):
    if not path.is_file():
        raise RuntimeError(f'缺少依赖文件 {path.name}，请修改订阅依赖后重新拉取')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_toolkit():
    # Isolate credentials from desktop clients and keep them outside the source checkout.
    os.environ['MINIMAX_HOME'] = str(state_directory())
    return load_module('_qinglong_minimax_toolkit', Path(__file__).with_name('_toolkit.py'))


def today_status(client, token, user_id=None):
    response = client.call_minimax_gateway('/minimax-cloud/api/v1/signin/status', token=token, user_id=user_id)
    if response.get('base_resp', {}).get('status_code') != 0:
        raise RuntimeError('签到状态接口业务失败')
    days = response.get('data', {}).get('days')
    if not isinstance(days, list):
        raise RuntimeError('签到状态响应缺少 days')
    today = [d for d in days if isinstance(d, dict) and d.get('is_today') is True]
    if len(today) != 1 or today[0].get('status') not in (1, 2, 3, 4):
        raise RuntimeError('今日签到状态无法确认，未发起领取')
    return today[0]


def run_account(client, alias, check=False):
    # Covers the status/claim/readback sequence as well as refresh; nested lock is reentrant.
    with client.SingleFlightFileLock(client.LOCK_FILE_PATH):
        auth = client.load_json(client.get_profile_path(alias))
        _, record = client.get_record_from_auth(auth)
        if not record:
            raise RuntimeError('账号凭据缺失，请重新运行登录任务')
        token, _ = client.refresh_token_if_needed(auth, alias=alias)
        _, record = client.get_record_from_auth(auth)
        uid = client.extract_account_meta(record).get('userId') or None
        today = today_status(client, token, uid)
        day = today.get('day_no', '?')
        status = today['status']
        if status == 3:
            return True, f'{alias}：今日已签到（周期第 {day} 天），本轮未重复领取'
        if check:
            return True, f'{alias}：状态自检通过，今日状态 {status}，周期第 {day} 天；未发起领取'
        if status != 2:
            return False, f'{alias}：今日暂不可领取（状态 {status}），未发起领取'
        response = client.call_minimax_gateway('/minimax-cloud/api/v1/signin/claim', method='POST', body={}, token=token, user_id=uid)
        if response.get('base_resp', {}).get('status_code') != 0:
            return False, f'{alias}：领取接口业务失败，未自动重试'
        data = response.get('data', {})
        result = data.get('claim_result')
        if result not in (1, 2):
            return False, f'{alias}：领取响应无法确认，未自动重试'
        after = today_status(client, token, uid)
        if after['status'] != 3:
            return False, f'{alias}：领取请求已受理，但回读未确认完成；下次任务先查询状态'
        if result == 2:
            return True, f'{alias}：服务端确认今日已领取，本轮未新增积分'
        points = data.get('points')
        if not isinstance(points, (int, float)) or isinstance(points, bool) or points < 0:
            return True, f'{alias}：签到完成并已回读确认（周期第 {day} 天），本次积分未返回'
        # points is the total; bonus_points must not be added again.
        return True, f'{alias}：签到完成 +{points} 积分（周期第 {day} 天，已回读确认）'


def main(argv=None):
    parser = argparse.ArgumentParser(description='MiniMax Code 国内版每日积分签到')
    parser.add_argument('--login', metavar='ALIAS', help='生成网页设备授权链接并等待授权，不执行签到')
    parser.add_argument('--force', action='store_true', help='与 --login 配合重新授权指定账号')
    parser.add_argument('--check', action='store_true', help='仅查询状态，可自动续期，不执行签到')
    parser.add_argument('--alias', help='仅运行指定账号；默认全部已授权账号')
    parser.add_argument('--no-notify', action='store_true', help='不发送通知')
    args = parser.parse_args(argv)
    try:
        client = load_toolkit()
        if args.login:
            login_args = [args.login, '--no-browser'] + (['--force'] if args.force else [])
            return client.cmd_login(login_args)
        aliases = [args.alias] if args.alias else client.list_profiles()
        if not aliases:
            print('尚未授权账号。先运行本脚本 --login main，在日志中打开 MiniMax 官方授权链接。')
            return 1
        reports, success = [], True
        for alias in aliases:
            # Do not print upstream exceptions/raw responses that could include credentials.
            try:
                if not client.ALIAS_PATTERN.fullmatch(alias):
                    raise ValueError('invalid alias')
                with contextlib.redirect_stdout(io.StringIO()):
                    ok, report = run_account(client, alias, args.check)
            except Exception as error:
                ok = False
                report = f'{alias}：执行失败（{type(error).__name__}）；检查登录状态或稍后查询，未自动重领'
            reports.append(report)
            success = success and ok
            print(report)
        if not args.no_notify and not args.check:
            notify = load_module('_qinglong_common_notify_minimax', Path(__file__).resolve().parents[1] / 'common/notify.py')
            if notify.configured():
                notify.send('MiniMax Code 签到报告', '\n'.join(reports), 'MiniMax Code')
            else:
                print('未配置 Bark，仅保留运行日志')
        return 0 if success else 1
    except Exception as error:
        print(f'MiniMax 任务失败（{type(error).__name__}）。请确认依赖已拉取、状态目录可写及账号已授权。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
