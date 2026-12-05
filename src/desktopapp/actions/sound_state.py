"""Inspect currently loaded sound code without an installation-job prerequisite."""
from pathlib import Path
import sys
import uuid
from ..paths import ROOT,write_json


def verify(args,job):
    sys.path.insert(0,str(ROOT/'src/shutter_sound'))
    import boot_sound,boot_trial,candidate,trial
    from replacement import CurrentRequest
    from looktool.devicesession import invoke
    root=Path(args['workspace'])/('inspect-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True)
    state=dict(schema='a7c2-current-sound-check/1',history=[],pending=None,journal=[])
    files_removed=False
    def record(event,**fields):
        state['journal'].append(dict(event=event,**fields))
        write_json(root/'inspection.private.json',state)
    with CurrentRequest(root,state,'verify'):
        with trial.factory() as camera:
            ap=camera.read('/usr/lib/appFw.so');cp=camera.read('/cp/cpapp-b.bin')
            enabled=candidate.is_enabled(cp);candidate.guard(ap,cp,installed=enabled)
            custom=boot_sound.installed(ap)
            probe=boot_trial.current_probe(ap,root/'probe')
            camera.programs_pinned=True
            loaded=invoke(camera,Path(probe).read_bytes(),stage='lut-runtime-staged.so',request=None,
                result='shutter.probe.result',contents=None,mode=0,decode=candidate.parse_probe,
                record=record,save_raw=lambda raw:(root/'report.private.bin').write_bytes(raw),extras=('a7c2.probe.result',))
            candidate.require_registry(loaded)
            size=0
            if custom:
                import targeted_sound
                rows=targeted_sound.decode(camera.read(boot_trial.PATHS[1],True))
                if not rows:raise ValueError('현재 커스텀 사운드 설정이 없습니다. 다시 저장하거나 순정 효과음을 복원하세요.')
                for kind,value in rows.items():
                    raw=camera.read(targeted_sound.ROOT+value['name'])
                    size=max(size,value['size'])
                    descriptor=loaded['entries'][kind-1]
                    if (len(raw)<value['size']+value['offset'] or descriptor['kind']!=kind or
                            descriptor['length']!=value['size'] or
                            descriptor.get('offset')!=value['offset'] or
                            descriptor.get('filename')!=targeted_sound.ROOT+value['name'] or
                            descriptor['filename_prefix']!='/usr' or not descriptor['native_handle']&0x8000):
                        raise ValueError('현재 소리가 디스크 설정대로 아직 로드되지 않았습니다. 쓰기 후 안내에 따라 전원을 완전히 껐다 켜세요.')
                    if kind==2 and any(raw[value['offset']:value['offset']+value['size']]):
                        raise ValueError('기계식 셔터 종료 구간이 무음 데이터가 아닙니다. 진단 패키지를 보존하세요.')
            elif candidate.sound_state(cp) in ('muted','mechanical_only'):
                # Finish a current-state sound reset after the original AP loader
                # has reloaded. No old sound job or audition evidence is required.
                from looktool.direct import DirectJob
                owner=DirectJob(root);owner.state=state;owner.state_path=root/'inspection.private.json'
                owner.cleanup_sound_resources(camera);files_removed=True
    return dict(phase='owner_confirmed_working' if args.get('accepted') else 'loaded_owner_confirmation_pending',
        workspace=str(root),camera_io=True,camera_firmware_written=False,camera_settings_written=False,
        sound_support_enabled_on_disk=enabled,custom_sound_on_disk=custom,audio_bytes=size,
        loaded_code_and_current_descriptor_verified=True,private_sound_files_removed=files_removed)
