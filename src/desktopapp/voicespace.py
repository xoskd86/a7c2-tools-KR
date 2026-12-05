"""Required voice-space cleanup for new one-click installations."""
from contextlib import contextmanager
from pathlib import Path


def run(action,args,job,*,factory=None):
    from looktool.direct import DirectJob
    from looktool.checkpointjob import CheckpointCamera
    from looktool.resourceworker import Resources
    from looktool import checkpoint,voicelock
    from looktool.power import require_power
    require_power(confirmed=args.get('power_confirmed',False))
    if args['firmware']!='2.01':raise ValueError('Voice space supports ILCE-7CM2 2.01 only')
    if action!='voice_cleanup':raise ValueError('음성 복구는 원클릭 복구를 사용하세요')
    root=Path(args['workspace'])
    with (factory or CheckpointCamera)() as camera:
        @contextmanager
        def reuse(expected=None):
            if expected:checkpoint.same_body(expected,camera.identity)
            yield camera
        owner=DirectJob(root/'disable',factory=reuse)
        result=owner.run_direct('voice_disable',version=args['firmware'],power_confirmed=args.get('power_confirmed',False))
        if result['phase']=='AWAITING_RELOAD':
            return dict(workspace=str(owner.root),mode='voice_disable',phase='AWAITING_RELOAD',
                message='음성 가이드 끄기 잠금 및 메뉴 비활성화 상태가 기록되었습니다. 안내에 따라 전원을 완전히 껐다 켠 뒤 같은 작업을 다시 실행하세요. 이 단계에서는 오디오를 아직 삭제하지 않았습니다.')
        try:
            for memory in (True,False):
                records=camera.records(camera.snapshot(memory))
                if records[0][voicelock.SETTING].data!=b'\1' or records[0][voicelock.TRIGGER].data!=b'\0':
                    raise ValueError('음성 가이드가 아직 꺼지지 않아 리소스 작업을 시작하지 않았습니다')
            Resources(camera,owner,'voice').delete()
        except BaseException as error:
            owner.save('NEEDS_REVIEW',error=str(error));raise
        owner.save('COMPLETE')
        return dict(workspace=str(owner.root),phase='COMPLETED',mode='voice_cleanup',voice_audio_removed=True,
            voice_setting_locked_off=True,voice_menu_flags_verified=True,
            message='음성 오디오가 제거되었으며, 카메라 내 음성 가이드 관련 옵션은 비활성화되고 끄기 잠금이 유지됩니다. 음성 인덱스, 초점음, 셔터 오디오는 삭제되지 않았습니다.')
