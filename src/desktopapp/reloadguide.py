"""User-visible cold reload steps, shared by the log and completion dialog."""

PREFLASH_SETTINGS = (
    '먼저 해당 펌웨어를 생성해 BODYDATA.DAT를 SD 카드에 넣은 뒤, USB로 선택한 기능 설정을 기록하세요. '
    '설정 읽기와 쓰기가 끝나면 USB를 뽑고, 배터리가 장착된 채 전원을 켠 상태로 카메라 메뉴에서 바로 카드 업데이트를 시작하세요. '
    '카드 업데이트 전에 전원을 끄거나 배터리를 빼지 마세요. 도중에 전원을 끄거나 재시작하거나 배터리를 뺐다면 '
    '설정을 다시 기록한 뒤 즉시 카드 업데이트를 실행하세요. 그렇지 않으면 FL2／FL3 등 플래싱 전 설정이 기존 프로그램에 의해 되돌아갈 수 있습니다.'
)

STEPS = (
    '프로그램에 "읽기와 쓰기가 끝났습니다"가 명확히 표시된 뒤에만 진행하세요.\n\n'
    '1. 카메라의 USB 데이터 케이블과 다른 외부 전원을 모두 분리하세요.\n'
    '2. 카메라 액세스 램프 깜빡임이 멈출 때까지 기다리세요. 램프가 깜빡이는 동안 배터리를 빼지 마세요.\n'
    '3. 카메라 전원을 OFF로 돌리고 화면과 액세스 램프가 완전히 꺼질 때까지 기다리세요.\n'
    '4. 배터리를 분리해 배터리·USB·외부 전원이 모두 차단된 상태로 최소 1분 이상 기다리세요.\n'
    '5. 배터리를 다시 장착하고 전원을 켜세요.'
)

WAITING_PHASES = {'WAIT_RELOAD', 'AWAITING_RELOAD', 'RESTORED_AWAITING_RELOAD',
                  'installed_pending_cold_start','WAIT_RESOURCE_RELOAD','AWAITING_RESOURCE_RELOAD','WAIT_VOICE_RELOAD'}
SOUND_PHASES = {
    'sound_on': {'written'}, 'sound_off': {'restored'},
    'sound_install': {'installed_cold_test_pending'},
    'sound_restore_sound': {'restored_cold_test_pending'},
}


def required(action, result):
    """Use completed backend outcomes, never guess from a write button name."""
    phase = result.get('phase')
    if result.get('reload_required') is True:
        return True
    if phase in WAITING_PHASES:
        return True
    return (phase in SOUND_PHASES.get(action, set())
            and not result.get('adopted_existing_enabled'))


def sound_notice(action,result):
    """Temporary audition needs guidance while the current power stays on."""
    phase=result.get('phase')
    if action=='sound_audition' and phase=='temporary_pcm_registered_cold_reload_required_after_test':
        return dict(title='임시 미리 듣기 준비 완료',
            status='임시 미리 듣기 준비 완료. 배터리를 분리했다가 다시 켜면 임시 소리는 사라집니다.',
            text='현재 효과음은 메모리에서만 임시로 재생되며 영구 저장되지 않았습니다.\n\n'
                 'USB를 뽑고 카메라 전원을 켠 상태로 전자 셔터로 시험 촬영해 들어 보세요.\n\n'
                 '임시 미리 듣기 해제: 정상적으로 전원을 끄고 액세스 램프가 완전히 꺼질 때까지 기다린 뒤, USB와 외부 전원을 분리하고 '
                 '배터리를 최소 1분 이상 뺐다가 다시 켜세요. 임시 효과음이 사라지고 이전 소리로 돌아옵니다.\n\n'
                 '영구 적용하려면 USB를 다시 연결한 뒤 "선택한 셔터에 저장"을 누르세요.')
    if action!='sound_install':return None
    if phase=='sound_conversion_required':
        return dict(title='저장을 시작하지 못했습니다. 먼저 구간을 변환하세요',status='작업 대기: 오디오 파일을 선택해 변환하면 바로 저장할 수 있습니다.',
                    text='저장할 변환 구간이 없어 이번에는 카메라에 쓰지 않았습니다.\n\n오디오나 동영상 파일을 고르고 시작점과 길이를 설정한 뒤 '
                    '"선택한 구간 가져오기 및 변환"을 누르세요. 변환이 끝나면 바로 "선택한 셔터에 저장"을 누르면 됩니다. 미리 듣기는 선택 사항입니다.')
    return None


def text(*,mode=None):
    if mode=='card_recovery':
        return ('버전 정보가 2.00으로 설정되었고 USB 읽기와 쓰기가 끝났습니다.\n\n'
                '이제 2.01 순정 내용 복구 패키지 BODYDATA.DAT를 사용하세요. '
                '파일을 SD 카드 루트에 넣고 USB를 분리한 뒤, 카메라 메뉴에서 수동으로 2.01 카드 업데이트를 실행하세요.')
    if mode=='factory_version':
        return ('버전 정보가 2.00으로 설정되었고 USB 읽기와 쓰기가 끝났습니다.\n\n'+STEPS+
                '\n\n그다음 BODYDATA.DAT를 SD 카드 루트에 넣고 2.01 순정 내용 복구 패키지를 수동으로 카드 업데이트하세요.')
    if mode=='trust_install':
        return '공개키 기록과 리드백이 끝났으며 원본 백업이 보존되었습니다.\n\n'+PREFLASH_SETTINGS
    if mode=='trust_restore':
        return '업데이터 순정 신뢰 복원 기록이 끝났습니다.\n\n'+STEPS
    if mode and mode.startswith('sound_'):
        return STEPS+'\n\n배터리를 분리했다가 다시 켜야 새로 저장한 소리가 로드됩니다. 임시 미리 듣기 효과음은 사라지고 저장 전 소리로 돌아옵니다.'
    return STEPS+'\n\n다시 켠 뒤 카메라에서 룩, 촬영 및 재생을 확인하세요. 프로그램에서 별도로 완료를 기록할 필요는 없습니다.'
