"""Connection notice only; importing/showing it never accesses a camera."""

TITLE = '카메라를 연결하기 전에 먼저 확인하세요'


def completion(action,result):
    """Explain the camera restart after the explicit driver step has ended."""
    if action not in ('driver_install','usb_prepare','driver_uninstall'):return None
    if action=='driver_install' and not result.get('driver_changed'):return None
    if action=='driver_uninstall':
        return '드라이버 제거 단계가 끝났습니다',result.get('next_step','로그 안내에 따라 다시 연결하세요.')
    title='드라이버 준비 완료 · 카메라 전원을 완전히 껐다 켜세요'
    step=('1단계 0E8A 드라이버가 설치되었습니다. ' if action=='driver_install' and result.get('pid')=='0e8a' else
          '선택한 ID의 드라이버가 설치되었습니다. ' if action=='driver_install' else '2단계 드라이버와 서비스 연결 확인이 완료되었습니다. ')
    return title,(step+'이 단계에서는 카메라 펌웨어에 쓰지 않았습니다.\n\n'
        '1. 현재 작업이 끝났는지 확인한 뒤 USB와 외부 전원을 분리하세요.\n'
        '2. 카메라 전원을 끄고 화면과 액세스 램프가 완전히 꺼질 때까지 기다리세요.\n'
        '3. 배터리를 최소 1분 이상 분리했다가 다시 장착하고 전원을 켜세요.\n'
        '4. 대용량 저장장치 모드를 선택한 뒤 USB를 다시 연결하세요.\n\n'
        '0E8A만 설치했다면 다음으로 "2단계 드라이버 준비 및 연결 테스트(자동)"를 누르세요. 0336이 나타나면 프로그램이 자동으로 설치하므로 '
        'Zadig를 동시에 실행하거나 장치 관리자에서 서둘러 설치하지 마세요. 2단계 확인이 끝난 뒤 다음 기능을 진행하세요.')


TEXT = (
    '이 도구로 카메라를 연결하거나 드라이버를 전환할 때 카메라 화면에 "연결된 장치를 확인하십시오(Please check the connected device)"가 표시되는 것은 정상입니다.\n\n'
    '이때 컴퓨터에 카메라 드라이브 문자가 보이지 않을 수 있습니다. 카메라의 이 메시지만 보고 연결 실패로 판단하지 마시고, '
    '도구의 진행 상태와 전체 로그를 확인하세요. 성공 여부는 도구의 실제 결과를 기준으로 판단합니다.\n\n'
    'Windows의 "2단계 드라이버"는 먼저 관리자 권한과 설치기를 준비한 뒤 카메라 모드를 전환합니다. 0336이 나타나면 드라이버를 자동 처리하고 '
    '설치 후 인터페이스를 다시 기다리므로 장치 관리자에서 서둘러 업데이트할 필요가 없습니다.\n\n'
    'macOS에서 카메라 작업을 실행하면 「터미널」 창이 열리며 sudo로 USB를 제어합니다. 터미널에 Mac 로그인 암호를 입력하세요. 프로그램은 암호를 읽거나 저장하지 않으며, '
    '암호 입력 전에 창을 닫으면 카메라 작업이 시작되지 않습니다. 작업이 시작된 뒤에는 완료될 때까지 전원을 끄거나 케이블을 뽑지 마세요.\n\n'
    '대용량 저장장치(Mass Storage) 모드를 사용하고 USB와 전원을 안정적으로 유지하세요. '
    '작업 진행 중에 이 안내 때문에 케이블을 반복해 뽑거나 전원을 끄거나 드라이버를 재설치하지 마세요. '
    '프로그램이 재연결을 명확히 안내하고 모든 읽기와 쓰기가 끝난 뒤에만 안내대로 진행하세요.\n\n'
    '도구 자체가 오류를 보고하면 진단 패키지를 보존해 내보내세요. 이 정상 연결 안내는 다른 오류를 무시해도 된다는 뜻이 아닙니다.'
)
