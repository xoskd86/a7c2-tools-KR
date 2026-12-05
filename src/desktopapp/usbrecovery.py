"""Prepare a manual card recovery by changing only Sony's version metadata."""
from pathlib import Path

from .paths import write_json

VERSION_PATH = '/setting/updater/dat4'
TARGET = b'\x00\x02'


def run(args, job, *, factory=None):
    return _run(args,job,factory=factory,target_version='2.00',recovery=True)


def set_version(args, job, *, factory=None):
    return _run(args,job,factory=factory,target_version=args.get('target_version','2.00'),recovery=False)


def _run(args, job, *, factory, target_version, recovery):
    from .worker import setup_runtime
    setup_runtime()
    from looktool.devicesession import Camera, modules
    from looktool.power import require_power
    from .firmwarelocal import version_bytes
    major,minor=version_bytes(target_version)
    target=bytes((minor,major))
    require_power(confirmed=args.get('power_confirmed', False))
    root = Path(args['workspace'])
    root.mkdir(parents=True, exist_ok=False)
    state = dict(schema='a7c2-usb-card-recovery/1', phase='READING', journal=[],
        mode='card_recovery' if recovery else 'firmware_version', target_version=target_version, version_only=True,
        version_write_attempted=False, version_write_bytes=0,
        factory_restored=False, updater_trust_restored=False,
        program_writes=0, setting_writes=0, wbi_writes=0,
        reboot_performed=False, card_update_required=recovery)

    def save(phase):
        state['phase'] = phase
        write_json(root/'version-restore.private.json', state)

    save('READING')
    write_json(Path(job)/'backend-workspace.private.json', dict(workspace=str(root)))
    transport, _ = modules()
    transport.SERVICE_ATTEMPTS = 1
    try:
        with (factory or Camera)(args.get('expected_identity')) as camera:
            # Retain the existing normal USB model and structural program checks.
            # No factory-target comparison, patch inverse or firmware digest gate.
            if camera.identity_pending:
                raise ValueError('카메라 기종이 아직 확인되지 않았습니다. 일반 USB 대용량 저장장치 모드로 연결한 뒤 다시 실행하세요. 이번에는 버전 정보를 쓰지 않았습니다.')
            camera.byte_checks = True
            camera.pin_programs(camera.read('/usr/lib/appFw.so'), camera.read('/cp/cpapp-b.bin'))
            before = camera.read(VERSION_PATH)
            if len(before) != 2 or any((v & 15) > 9 or (v >> 4) > 9 for v in before):
                raise ValueError('카메라 버전 정보가 순정 2바이트 형식이 아니므로 이번에는 쓰지 않았습니다.')
            (root/'dat4-before.bin').write_bytes(before)
            state['version_before_hex'] = before.hex()
            save('PREFLIGHT_COMPLETE')
            if camera.read(VERSION_PATH) != before:
                raise ValueError('작업 직전에 카메라 버전 정보가 변경되어 이번에는 쓰지 않았습니다.')
            if before != target:
                print('업데이터 버전 정보만 '+target_version+'으로 설정하며 본체 프로그램이나 설정은 바꾸지 않습니다…', flush=True)
                camera.link.select('/tmp/jiritsu/../../setting/updater/dat4')
                state['version_write_attempted'] = True
                state['journal'].append(dict(event='version_write_intent', bytes=2))
                save('WRITING_VERSION')
                try:
                    camera.link.jiritsu(16, b'\0\xff\0' + target)
                except BaseException:
                    camera.mark_unknown()
                    raise
                state['version_write_bytes'] = 2
            try:
                actual = camera.read(VERSION_PATH)
            except BaseException:
                if state['version_write_attempted']:
                    camera.mark_unknown()
                raise
            (root/'dat4-after.bin').write_bytes(actual)
            state['version_after_hex'] = actual.hex()
            if actual != target:
                camera.mark_unknown()
                raise ValueError('버전 정보 리드백이 일치하지 않습니다. 기록을 보존하며 자동으로 다시 쓰지 않습니다.')
            state['journal'].append(dict(event='version_bytes_readback_verified', bytes=2))
            save('VERSION_READBACK_COMPLETE')
        state['normal_usb_returned'] = transport.wait_normal_return(15)
        if not state['normal_usb_returned']:
            raise ValueError('버전 정보는 리드백되었지만 일반 USB 복귀가 아직 확인되지 않았습니다. 반복 쓰기하지 마세요.')
        save('AWAITING_CARD_UPDATE' if recovery else 'VERSION_SET')
        print('버전 정보 '+target_version+' 리드백이 완료되었고 읽기와 쓰기가 끝났습니다.'+(' 다음 단계로 복구 패키지를 수동 카드 업데이트하세요.' if recovery else ''), flush=True)
        return dict(state, workspace=str(root), reload_required=True,
            message='버전 준비가 완료되었습니다. 본체 프로그램은 아직 복구되지 않았으므로 수동 카드 업데이트가 필요합니다.' if recovery else
                '버전 정보를 '+target_version+'으로 설정했습니다. 본체 프로그램과 기능은 변경되지 않았습니다.')
    except BaseException as error:
        state.update(failed_during=state['phase'], error_type=type(error).__name__, error=str(error))
        save('NEEDS_REVIEW_NO_AUTOMATIC_REPLAY')
        raise
