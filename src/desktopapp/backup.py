"""Optional current-state backup. Reads the camera without staging workers."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from .paths import write_json


def voice_archive(camera, destination, identity):
    from .screenreader import NAMES, CAMERA_ROOT
    destination = Path(destination)
    temporary = destination.with_suffix('.pending.zip')
    files = {}
    with ZipFile(temporary, 'x', compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for index, name in enumerate(NAMES, 1):
            raw = camera.read(CAMERA_ROOT + name, True)
            if raw is None or not 0 < len(raw) <= 40 * 1024 * 1024:
                raise ValueError('음성 팩 백업이 완료되지 않았습니다(읽기 불가 또는 길이 불일치): '+name+'. 이미 완료된 프로젝트 백업은 보존됩니다.')
            archive.writestr(name, raw)
            files[name] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
            print('음성 파일 백업: %d/%d'%(index,len(NAMES)),flush=True)
        archive.writestr('manifest.json', json.dumps(dict(schema='a7c2-voice-backup/1',
            model='ILCE-7CM2',version='2.01',identity=identity,files=files),ensure_ascii=False))
    with ZipFile(temporary) as archive:
        if archive.testzip() or set(archive.namelist()) != set(NAMES)|{'manifest.json'}:
            raise ValueError('음성 팩 백업 로컬 검증에 실패했습니다')
    temporary.rename(destination)
    return dict(path=str(destination), files=len(files), bytes=sum(r['bytes'] for r in files.values()))


def run(arguments, job, *, factory=None):
    from looktool import checkpoint
    from looktool.checkpointjob import CheckpointCamera, Rollback
    if arguments['firmware'] != '2.01':
        raise ValueError('현재 상태 백업은 ILCE-7CM2 2.01만 지원합니다')
    folder = Path(arguments['workspace']).expanduser().resolve()
    if folder.exists():
        raise ValueError('새 백업 폴더를 선택하세요. 기존 백업은 덮어쓰지 않습니다')
    folder.mkdir(parents=True)
    report = dict(schema='a7c2-current-backup/1',phase='READING',workspace=str(folder),
                  created_at=datetime.now().isoformat(timespec='seconds'),
                  state='current-not-factory',include_voice=bool(arguments.get('include_voice')),
                  camera_firmware_written=False,camera_settings_written=False)
    state_path=folder/'backup.private.json'
    write_json(state_path,report)
    try:
        with (factory or CheckpointCamera)() as camera:
            checkpoint.same_body(camera.identity,camera.identity)
            # Reuse the current programs/settings/name capture and existing rollback format.
            values=Rollback(folder).capture(camera)
            target=folder/'checkpoint.private.zip'
            checkpoint.write(target,values,camera.identity,
                provenance=dict(type='current-project-backup',captured_at=report['created_at']),
                limitations=['생성 시점의 현재 프로젝트 상태를 백업한 것이며 이미 수정되었을 수 있으므로 순정 기준이나 전체 카메라 이미지가 아닙니다.',
                             '전체 파일 시스템을 포함하지 않으며, 커스텀 사운드 파일과 기타 미포함 리소스는 프로젝트 체크포인트에 들어 있지 않습니다.'])
            del values
            report.update(project_backup=str(target),project_backup_complete=True,phase='PROJECT_SAVED')
            write_json(state_path,report)
            if report['include_voice']:
                report['voice_backup']=voice_archive(camera,folder/'voice-resources.private.zip',camera.identity)
        report.update(phase='COMPLETE',camera_io=True)
        write_json(state_path,report)
        print('현재 상태 백업을 완료하고 로컬 검증을 통과했습니다(카메라에 쓰지 않음).',flush=True)
        return report
    except BaseException as exc:
        report.update(phase='FAILED',error=str(exc))
        write_json(state_path,report)
        raise
