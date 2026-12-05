"""Desktop adapter for the existing temporary SSH implementation."""
import importlib.util
from pathlib import Path

from ..paths import ROOT, write_json


def engine():
    source = ROOT / 'dev/ssh/session.py'
    spec = importlib.util.spec_from_file_location('a7c2_temporary_ssh', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(action, args, job):
    if args.get('firmware') != '2.01':
        raise ValueError('Temporary SSH supports ILCE-7CM2 2.01 only')
    module = engine()
    folder = Path(args['workspace']).resolve()
    if action == 'ssh_prepare':
        if not args.get('client_key'):
            raise ValueError('PC 측 Ed25519 공개키(.pub)를 선택하세요')
        result = module.prepare(args.get('artifacts') or ROOT / 'desktop-assets/ssh', None,
                                args['client_key'], args['bind_ip'], folder,
                                listen_all=bool(args.get('listen_all')))
    elif action == 'ssh_verify_login':
        if not args.get('client_private'):
            raise ValueError('준비 시 사용한 공개키와 짝을 이루는 PC 측 SSH 개인키를 선택하세요. 개인키는 PC에만 남습니다')
        result = module.verify_login(folder, args['client_private'])
    elif action in ('ssh_start', 'ssh_status', 'ssh_stop'):
        result = module.run_device(folder, action.removeprefix('ssh_'))
    else:
        raise ValueError('Unknown temporary SSH action: ' + action)
    write_json(Path(job) / 'backend-workspace.private.json',
               dict(action=action, workspace=str(folder)))
    response = dict(workspace=str(folder), phase=result['phase'],
                    camera_io=action in ('ssh_start', 'ssh_status', 'ssh_stop'),
                    firmware_written=False, settings_written=False,
                    persistent_startup=False, ssh_login_verified=result.get('ssh_login_verified', False),
                    camera_ip=result['camera_ip'], port=2222)
    response['message'] = {
        'ssh_prepare': '임시 SSH가 오프라인으로 준비되었습니다. USB를 다시 연결한 뒤 임시 SSH를 시작하세요(이 단계에서는 카메라에 접근하지 않음).',
        'ssh_start': '임시 SSH 리스닝이 확인되었습니다. 카메라 전원을 켠 상태로 USB를 뽑고 Wi-Fi에 연결한 뒤 SSH 로그인을 확인하세요.',
        'ssh_status': 'USB 조회가 완료되었습니다. 리스닝 상태는 로그를 확인하세요(이 단계에서는 SSH를 중복 시작하지 않음).',
        'ssh_stop': '중지 결과는 로그를 확인하세요. STOPPED가 표시된 경우에만 리스닝 종료가 확인된 것입니다.',
        'ssh_verify_login': 'SSH 공개키 로그인, root 권한 및 동일 부팅 ID 확인이 완료되었습니다.',
    }[action]
    print(response['message'], flush=True)
    return response
