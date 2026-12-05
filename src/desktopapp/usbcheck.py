"""Read-only USB soak test over the camera's program files; never stages native workers.

The two program files are the same large reads a real write performs during its
full readback. Every round re-reads both and must match the first round byte for
byte. The clock starts once the service connection is ready, so connection and
authentication time never counts towards the minimum duration. A completed read
slower than MIN_MB_PER_SECOND indicates a degraded link (USB 1.1, hub or poor
cable); a read that hangs is stopped by the transport's own timeout and fails.
"""
import time
from pathlib import Path
from .paths import write_json

PATHS=('/usr/lib/appFw.so','/cp/cpapp-b.bin')
MIN_SECONDS=120
MIN_ROUNDS=5
MAX_ROUNDS=60
MIN_MB_PER_SECOND=2.0
MIN_BYTES,MAX_BYTES=1024*1024,256*1024*1024
NOTE='통과는 이 시간 동안 연속 읽기 전용 전송이 안정적이었음을 뜻할 뿐이며, 쓰기 중 연결이 절대 끊기지 않는다거나 케이블 인증을 보장하지는 않습니다.'


class Incomplete(RuntimeError):
    """The round cap was reached before the minimum duration; not a pass."""


def run(job,*,factory=None,clock=time.monotonic,min_seconds=MIN_SECONDS,min_rounds=MIN_ROUNDS,
        max_rounds=MAX_ROUNDS,min_rate=MIN_MB_PER_SECOND):
    if factory is None:
        from looktool.devicesession import Camera
        factory=Camera
    job=Path(job);job.mkdir(parents=True,exist_ok=True)
    report=dict(schema='a7c2-usb-stability/3',phase='CONNECTING',paths=list(PATHS),rounds=[],
                minimum_seconds=min_seconds,minimum_rounds=min_rounds,maximum_rounds=max_rounds,
                minimum_mb_per_second=min_rate,camera_firmware_written=False,camera_settings_written=False,
                native_worker_executed=False,note=NOTE)
    def save():write_json(job/'usb-stability.private.json',report)
    save();connect_begin=clock();start=None;number=0;reading_path=None
    def elapsed():return 0.0 if start is None else clock()-start
    try:
        with factory() as camera:
            start=clock();report.update(phase='READING',connect_seconds=round(start-connect_begin,3));save()
            baseline={}
            while number<min_rounds or elapsed()<min_seconds:
                if number>=max_rounds:
                    raise Incomplete('%d회 읽어 횟수 상한에 도달했지만 연속 읽기 시간이 %.0f초로 %d초에 미달해 통과로 판정하지 않습니다'%
                                     (number,elapsed(),min_seconds))
                number+=1
                print('USB 안정성 검사: %d회차 프로그램 파일 읽기 전용 검사 중(최소 %d회, 연속 %d초, 펌웨어·설정 미기록).'%
                      (number,min_rounds,min_seconds),flush=True)
                reads=[]
                for path in PATHS:
                    reading_path=path
                    begin=clock()
                    try:
                        raw=camera.read(path)
                        seconds=clock()-begin
                        if raw is None or not MIN_BYTES<=len(raw)<=MAX_BYTES:
                            raise ValueError('프로그램 파일을 끝까지 읽지 못했습니다: '+path)
                        if path in baseline and raw!=baseline[path]:
                            raise ValueError('반복 리드백 바이트가 일치하지 않습니다: '+path)
                        rate=len(raw)/1048576/seconds if seconds>0 else None
                        if rate is not None and rate<min_rate:
                            raise ValueError('%s 읽기 속도가 %.2f MB/s로 %.1f MB/s 미만입니다. USB 1.1, 허브 또는 저품질 케이블일 수 있습니다'%
                                             (path,rate,min_rate))
                    except BaseException as exc:
                        # A decoded negative reply accounts for this read;
                        # transport timeouts/disconnects still have unknown outcomes.
                        if getattr(exc,'jiritsu_status',None) is None:
                            mark=getattr(camera,'mark_unknown',None)
                            if mark:mark()
                        raise
                    baseline.setdefault(path,raw)
                    reads.append(dict(path=path,bytes=len(raw),seconds=round(seconds,3),
                                      mb_per_second=round(rate,2) if rate is not None else None))
                report['rounds'].append(dict(round=number,bytes=sum(r['bytes'] for r in reads),reads=reads,passed=True))
                save()
            seconds=elapsed()
        speeds=[r['mb_per_second'] for row in report['rounds'] for r in row['reads'] if r['mb_per_second']]
        report.update(phase='PASSED',total_bytes=sum(r['bytes'] for r in report['rounds']),
                      seconds=round(seconds,3),camera_io_ended=True,
                      slowest_mb_per_second=min(speeds) if speeds else None,
                      fastest_mb_per_second=max(speeds) if speeds else None)
        save()
        print('%d회 읽기 전용 전송을 모두 완료했습니다(총 %.1f MB, 연속 %.0f초, 매 회차 바이트 일치). %s'%
              (len(report['rounds']),report['total_bytes']/1048576,report['seconds'],NOTE),flush=True)
        return report
    except BaseException as exc:
        incomplete=isinstance(exc,Incomplete)
        connected=start is not None
        report.update(phase='INCOMPLETE' if incomplete else 'FAILED',
                      failed_stage='reading' if connected else 'connecting',
                      failed_round=number if connected and not incomplete else None,
                      failed_path=reading_path,
                      error_type=type(exc).__name__,error=str(exc),camera_io_ended=True,seconds=round(elapsed(),3))
        status=getattr(exc,'jiritsu_status',None)
        if status is not None:
            command=exc.command
            mode=exc.request_mode
            report.update(failure_kind='camera-file-command',jiritsu_status=hex(status),
                          jiritsu_command=command,jiritsu_mode=mode)
            if command==17 and mode==0 and status==0x10000004:
                report['failure_kind']='camera-staging-mount'
                advice='카메라 측 /tmp/jiritsu 임시 폴더 마운트 준비에 실패해 대상 파일을 아직 읽지 않았습니다. 본체 측 마운트 환경을 확인해야 하며 이것만으로 케이블 불량이라 단정할 수 없습니다. '
            else:
                advice='카메라 측 파일 명령이 실패를 반환했습니다. 진단 기록을 보존해 상태 코드로 파일 접근 문제를 확인해야 하며 이것만으로 케이블 불량이라 단정할 수 없습니다. '
        else:
            advice='케이블을 바꾸거나 PC USB 포트에 직접 연결해 다시 테스트하세요. '
        save()
        if incomplete:
            raise RuntimeError('USB 안정성 검사 미완료: %s. 이번에는 펌웨어나 설정에 쓰지 않았습니다.'%str(exc)) from exc
        raise RuntimeError('USB 안정성 검사 실패(%s): %s. %s이번에는 펌웨어나 설정에 쓰지 않았습니다.'%
                           ('%d회차'%number if connected else '연결 단계',str(exc),advice)) from exc
