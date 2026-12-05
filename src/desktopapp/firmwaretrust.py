"""Prepare the existing C2 public-key policy offline; no installer or device I/O."""
import importlib.util
from pathlib import Path
from .paths import ROOT,write_json
from .identity import signing_paths


def validate_source(value):
    if value is None or not str(value).strip():
        raise ValueError('먼저 업데이터 언팩 폴더를 선택하세요. usr/lib 아래에 4개의 업데이터 라이브러리가 들어 있어야 합니다. 이 도구는 PC 파일만 준비하며 카메라 공개키는 쓰지 않습니다.')
    source=Path(value).expanduser().resolve()
    if not source.is_dir():raise ValueError('업데이터 언팩 폴더가 없거나 선택한 경로가 폴더가 아닙니다: '+str(source))
    spec=importlib.util.spec_from_file_location('c2_trust_policy',ROOT/'dev/firmware/trust_image.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    missing=[name for name in module.LIBRARIES if not (source/'usr/lib'/name).is_file()]
    if missing:
        raise ValueError('선택한 폴더가 완전한 C2 업데이터 언팩 루트 폴더가 아닙니다. usr/lib 아래에 없는 파일: '+
            ', '.join(missing)+'. 일반 펌웨어 빌드 결과물만으로는 부족합니다.')
    return source,module


def validate(args):
    source,module=validate_source(args.get('updater_root'))
    value=args.get('workspace')
    if value is None or not str(value).strip():raise ValueError('새 출력 폴더를 선택하세요.')
    out=Path(value).expanduser().resolve()
    if out.exists():raise ValueError('출력 폴더가 이미 존재합니다. 기존 파일을 보존하고 새 폴더를 선택하세요: '+str(out))
    return source,module,out


def prepare(args,job):
    source,module,out=validate(args)
    originals={name:(source/'usr/lib'/name).read_bytes() for name in module.LIBRARIES}
    _,public=signing_paths();public_bytes=public.read_bytes()
    prepared={name:module.pin_library(raw,public_bytes) for name,raw in originals.items()}
    out.mkdir(parents=True,exist_ok=False)
    for name,(data,_) in prepared.items():
        path=out/'usr/lib'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    path=out/'etc/VerificationKey.pem';path.parent.mkdir(parents=True);path.write_bytes(public_bytes)
    report=dict(phase='OFFLINE_TRUST_POLICY',workspace=str(out),camera_io=False,device_ready=False,
        private_key_in_camera_files=False,installation_performed=False,installer_available=True,
        libraries={name:row for name,(_,row) in prepared.items()},
        note='Offline policy files only. Use the separate USB installer for first body installation.')
    write_json(out/'trust-policy.private.json',report)
    write_json(Path(job)/'backend-workspace.private.json',dict(workspace=str(out)))
    return report
