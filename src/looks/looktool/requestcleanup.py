"""Fresh-operation cleanup over current files, independent of old task records."""
import os
from pathlib import Path


def namespace():
    from .devicesession import TEMP_NAMES
    from .checkpointjob import TEMPS
    return sorted((TEMP_NAMES | TEMPS | {'a7c2-preview-staged.so'}) - {'libJit.so'})


def supersede_temporary(camera, folder, record):
    """Archive inert project work files before planning a fresh device operation.

    This does not infer success of, or replay, the former operation. The caller
    captures current programs/settings/resources AFTER cleanup and builds new
    byte-checked writes from the requested target. Never replace libJit.so.
    """
    names=namespace()
    if camera.temp_read('libJit.so',True) is not None:
        raise ValueError('카메라 실행 플러그인이 아직 남아 있어 실행 진입점이 비어 있는지 확인할 수 없습니다. 이번 작업은 시작하지 않았으니 현재 작업이 끝나기를 기다려 주세요')
    if camera.read('/etc/ld.so.preload',True):
        raise ValueError('카메라에 활성화된 preload가 있어 임시 작업 파일을 덮어쓰거나 쓰기를 시작하지 않았습니다')
    actual={name:camera.temp_read(name,True) for name in names}
    actual={name:raw for name,raw in actual.items() if raw is not None}
    if not actual:return 0
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    # Save every captured byte before removing anything on the camera. These
    # are tiny private worker/request/report files, not a body firmware backup.
    for name,raw in actual.items():
        path=folder/name
        with path.open('xb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        if path.read_bytes()!=raw:raise ValueError('Temporary archive readback differs: '+name)
    record('factory_temporary_archived',files={name:len(raw) for name,raw in actual.items()},
           old_operation_replayed=False,previous_outcome_inferred=False)
    # Check the whole namespace before deletion. A newly appearing report or
    # loader means it is changing, not merely leftover data.
    if camera.temp_read('libJit.so',True) is not None:
        raise ValueError('카메라 실행 플러그인이 나타나 진단을 저장했으며 작업 파일은 덮어쓰지 않았습니다')
    for name in names:
        if camera.temp_read(name,True)!=actual.get(name):
            raise ValueError('카메라 임시 상태가 아직 변하고 있어 진단을 저장했으며 작업 파일은 덮어쓰지 않았습니다: '+name)
    # Keep reports until last if the connection fails during cleanup.
    for name in sorted(actual,key=lambda value:value.endswith('.result')):
        if camera.temp_read(name,True)!=actual[name]:
            raise ValueError('Temporary state changed during factory cleanup: '+name)
        camera.temp_remove(name)
        if camera.temp_read(name,True) is not None:
            raise ValueError('Temporary cleanup incomplete: '+name)
    record('factory_temporary_superseded',files=list(actual),old_operation_replayed=False)
    print('이전 임시 작업 파일의 진단을 저장하고 정리했습니다. 카메라 현재 상태를 다시 읽어 이전 작업을 재실행하지 않고 이번 작업 계획을 바로 생성합니다.',flush=True)
    return len(actual)

