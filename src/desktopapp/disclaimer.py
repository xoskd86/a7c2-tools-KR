"""Explicit, per-launch GUI consent. No camera access or remembered acceptance."""
import re
from PySide6 import QtCore,QtWidgets as W
from .paths import ROOT
from .theme import WINDOW as STYLE

HEADING='## Risk notice and use statement'
SUMMARY=(
    '<p><b>이 도구는 학습과 기술 토론을 위한 비공식 독립 연구 도구이며, Sony와 제휴·허가·보증 관계가 없습니다.</b></p>'
    '<h3 style="font-size:21px;color:#a51524;">중요: 카메라가 벽돌이 될 수 있으며 복구가 보장되지 않습니다</h3>'
    '<p><b>카메라를 수정하면 부팅 실패, 반복 재시작, 촬영 또는 재생 중 충돌, 기능 오작동, 데이터 손실이 발생할 수 있으며, '
    '공식 업데이트·보증·수리에 영향을 주거나 유상 수리 또는 메인보드 교체가 필요할 수 있습니다.</b></p>'
    '<p><b>쓰기 성공, 전체 리드백 일치 및 오프라인 테스트 통과가 부팅 안전성이나 모든 모드의 안정성을 보장하지 않습니다. '
    '이름·아이콘 등 표시 리소스 수정 역시 위험이 따르며, 현재 버전의 신규 기능이 모두 실기 검증을 마친 것은 아닙니다.</b></p>'
    '<p><b>원클릭 복구는 전체 시스템 재설치가 아니므로 복구를 보장하지 않으며, 백업·카메라 초기화·공식 업데이트도 복구를 보장하지 않습니다. '
    '오류, 연결 끊김 또는 결과를 알 수 없는 상태가 발생하면 쓰기를 중단하고 진단 로그를 보존하며, 설치나 복구를 반복 실행하지 마세요.</b></p>'
    '<h3 style="font-size:21px;color:#a51524;">모든 상업적 이용 및 영리 행위 금지</h3>'
    '<p style="font-size:18px;color:#c62828;font-weight:700;"><b>모든 상업적 이용과 영리 행위를 금지합니다. 원작자는 유료 대리 플래싱, 유료 원격 설치, 도구 재판매 또는 유료 번들, '
    '유료 잠금 해제, 활성화 코드／동글 제작·판매, 하드웨어 끼워팔기 등 영리 행위에 명확히 반대합니다. 본 프로젝트는 무료로 제공되며, '
    '원작자는 유료 대리 작업을 제공하지 않고 누구에게도 원작자 명의로 이러한 유료 서비스를 제공하도록 허가하지 않았습니다.</b></p>'
    '<h3 style="font-size:19px;color:#a51524;">Sony 공식 또는 원작자 허가 사칭 엄금</h3>'
    '<p><b>원작자는 누구에게도 원작자나 Sony 공식 명의로 유료 서비스 제공, 홍보 또는 보증 약속을 허가한 적이 없습니다. '
    'Sony 공식, 원작자 본인 또는 공인 서비스 업체를 사칭하지 마세요. 제3자의 요금 청구는 원작자의 관여·승인·보증·책임을 의미하지 않습니다.</b></p>'
    '<p><b>본인이 합법적으로 소유하거나 소유자로부터 명확한 허가를 받은 기기에서만 작업하고, 중요한 데이터를 미리 백업하세요. '
    '기기 손상 및 수리 비용 위험을 감수할 수 없다면 종료하세요.</b></p>'
    '<p><b>이 배포본의 프로젝트 원본 코드는 표준 PolyForm Noncommercial License 1.0.0을 따릅니다. 제3자 및 구버전 라이선스는 각각 유지되며, '
    '본 고지는 법적으로 배제할 수 없는 책임을 배제하지 않습니다.</b></p>'
)


def terms_text():
    text=(ROOT/'docs/en/notices.md').read_text(encoding='utf-8')
    return text[text.index(HEADING):]


class TermsDialog(W.QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('위험 고지 및 사용 조건 · 전문(영문)')
        self.resize(760,680);self.setStyleSheet(STYLE)
        layout=W.QVBoxLayout(self)
        self.body=W.QTextBrowser()
        self.body.document().setBaseUrl(QtCore.QUrl.fromLocalFile(str(ROOT/'docs/en/notices.md')))
        # Qt's CommonMark parser needs boundaries around CJK bold spans.
        self.body.setMarkdown(re.sub(r'\*\*(.+?)\*\*',r' **\1** ',terms_text()))
        self.body.setOpenExternalLinks(True)
        layout.addWidget(self.body)
        close=W.QPushButton('전문 닫고 확인으로 돌아가기')
        close.clicked.connect(self.reject);layout.addWidget(close)


class ConsentDialog(W.QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('사용 전 필독 · A7C II Tools')
        self.resize(760,740);self.setMinimumWidth(640);self.setStyleSheet(STYLE)
        layout=W.QVBoxLayout(self);layout.setContentsMargins(26,22,26,22);layout.setSpacing(14)
        title=W.QLabel('사용 전에 위험 사항을 확인하세요')
        title.setStyleSheet('font-size:23px;font-weight:650;');layout.addWidget(title)
        subtitle=W.QLabel('비공식 카메라 연구 도구 · 실행할 때마다 본인 확인 필요')
        subtitle.setProperty('hint',True);layout.addWidget(subtitle)
        # Keep all warnings readable on small screens and at high display scaling.
        self.summary=W.QTextBrowser()
        self.summary.setHtml(SUMMARY)
        self.summary.setAccessibleName('사용 전 필독 · 위험 및 면책 고지')
        layout.addWidget(self.summary,1)
        row=W.QHBoxLayout();row.setSpacing(8)
        self.agreement=W.QCheckBox('읽고 동의합니다:')
        self.agreement.setObjectName('disclaimerAgreement')
        row.addWidget(self.agreement)
        self.terms_link=W.QLabel('<a href="terms">《위험 고지 및 사용 조건》(영문 전문)</a>')
        self.terms_link.setTextInteractionFlags(QtCore.Qt.TextBrowserInteraction)
        self.terms_link.linkActivated.connect(self.show_terms)
        row.addWidget(self.terms_link);row.addStretch();layout.addLayout(row)
        buttons=W.QHBoxLayout();buttons.addStretch()
        leave=W.QPushButton('동의하지 않음, 종료');leave.clicked.connect(self.reject)
        buttons.addWidget(leave)
        self.continue_button=W.QPushButton('동의하고 시작')
        self.continue_button.setProperty('primary',True)
        self.continue_button.setEnabled(False);self.continue_button.setDefault(True)
        self.agreement.toggled.connect(self.continue_button.setEnabled)
        self.continue_button.clicked.connect(self.accept)
        buttons.addWidget(self.continue_button);layout.addLayout(buttons)

    def show_terms(self,*args):
        TermsDialog(self).exec()

    def accept(self):
        if self.agreement.isChecked():super().accept()


def require_consent():
    return ConsentDialog().exec()==W.QDialog.Accepted
