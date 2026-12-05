"""Current desktop workflows, shared workers and diagnostic logging."""
from datetime import datetime
import json
from pathlib import Path
import sys
import uuid
from PySide6 import QtCore, QtGui, QtWidgets as W
from . import VERSION
from . import jobs
from . import presets
from . import reloadguide
from .disclaimer import require_consent

DRIVER_HINT = ('\n드라이버 또는 연결이 성공하지 못했습니다. 먼저 "드라이버 설치" 페이지에서 "카메라 드라이버 제거 및 Windows 기본 연결 복원" 후 다시 설치해 보세요. '
               '그래도 안 되면 같은 페이지의 "Zadig로 드라이버 수동 설치(자동 실패 시)"를 눌러 안내에 따라 0E8A와 0336 두 ID에 각각 libusbK를 설치하세요.')
from . import connectionguide
from .paths import ROOT, data_root, load_settings, write_json
from .theme import WINDOW as STYLE, asset

NAVIGATION = (
    ('install','설치 마법사','firmware'),('drivers','드라이버 설치','driver'),
    ('trust','최초 신뢰','trust'),('firmware','펌웨어 생성','firmware'),
    ('looks','크리에이티브 룩','looks'),('sound','셔터음','sound'),
    ('recovery','원클릭 복구','restore'),('advanced','고급 설정','connection'),
)


class TransportChoice(W.QWidget):
    changed=QtCore.Signal()

    def __init__(self,key):
        super().__init__()
        self.setObjectName(key+'Transport')
        # Drawn as a two-segment control; the exclusive checkboxes stay as-is.
        self.setProperty('segmented',True);self.setAttribute(QtCore.Qt.WA_StyledBackground,True)
        row=W.QHBoxLayout(self);row.setContentsMargins(2,2,2,2);row.setSpacing(0)
        self.usb=W.QCheckBox('USB · 케이블');self.ssh=W.QCheckBox('SSH · Wi-Fi')
        self.usb.setObjectName(key+'Usb');self.ssh.setObjectName(key+'Ssh')
        self.group=W.QButtonGroup(self);self.group.setExclusive(True)
        for index,button in enumerate((self.usb,self.ssh)):
            self.group.addButton(button,index);row.addWidget(button)
        self.usb.setChecked(True)
        self.group.idToggled.connect(lambda index,checked:self.changed.emit() if checked else None)

    def value(self):return 'ssh' if self.ssh.isChecked() else 'usb'

    def select(self,value):
        if value not in ('usb','ssh'):raise ValueError('Unknown connection choice')
        (self.ssh if value=='ssh' else self.usb).setChecked(True)


class Window(W.QMainWindow):
    def __init__(self, *, demo=False):
        super().__init__()
        self.setWindowTitle('A7C II Tools · '+VERSION)
        self.setWindowIcon(QtGui.QIcon(asset('mark.png')))
        self.resize(1180, 860)
        self.setMinimumSize(960, 730)
        self.settings = load_settings()
        self.fields, self.buttons = {}, []
        self.current_job = None
        self.log_offset = 0
        self.process = None
        self.demo = demo
        self.camera_operation = False
        self.setStyleSheet(STYLE)
        central = W.QWidget()
        central.setObjectName('content')
        self.setCentralWidget(central)
        layout = W.QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar = W.QFrame()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(228)
        side = W.QVBoxLayout(sidebar)
        side.setContentsMargins(14, 22, 14, 16)
        side.setSpacing(0)
        brand = W.QHBoxLayout()
        brand.setSpacing(10)
        brand.setContentsMargins(6, 0, 0, 0)
        mark = W.QLabel()
        mark.setPixmap(QtGui.QIcon(asset('mark.png')).pixmap(QtCore.QSize(34, 34), self.devicePixelRatioF()))
        mark.setFixedSize(34, 34)
        brand.addWidget(mark, 0, QtCore.Qt.AlignTop)
        names = W.QVBoxLayout()
        names.setSpacing(1)
        brand_name = W.QLabel('A7C II Tools')
        brand_name.setObjectName('brandName')
        names.addWidget(brand_name)
        self.description = W.QLabel()
        self.description.setObjectName('brandDetail')
        self.description.setWordWrap(True)
        names.addWidget(self.description)
        brand.addLayout(names, 1)
        side.addLayout(brand)
        side.addSpacing(22)
        self.nav = W.QListWidget()
        self.nav.setObjectName('nav')
        self.nav.setIconSize(QtCore.QSize(18, 18))
        self.nav.setFocusPolicy(QtCore.Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.nav_items={}
        for key,title,icon in NAVIGATION:
            if key=='drivers'and sys.platform=='darwin':title='USB 연결'
            item=W.QListWidgetItem(QtGui.QIcon(asset('nav/'+icon+'.svg')),title)
            item.setData(QtCore.Qt.UserRole,key);item.setSizeHint(QtCore.QSize(0,36))
            self.nav.addItem(item);self.nav_items[key]=item
        side.addWidget(self.nav, 1)
        base = W.QHBoxLayout()
        base.setContentsMargins(8, 10, 2, 0)
        caption = W.QLabel('순정 기준 버전')
        caption.setObjectName('sidebarCaption')
        base.addWidget(caption)
        base.addStretch()
        self.firmware = W.QComboBox()
        self.firmware.addItems(['2.01'])
        base.addWidget(self.firmware)
        side.addLayout(base)
        layout.addWidget(sidebar)
        right = W.QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        layout.addLayout(right, 1)
        self.pages = W.QStackedWidget()
        right.addWidget(self.pages, 1)
        self.page_widgets={}
        builders=(('install',self.install_guide_page),('drivers',self.connection_page),
                  ('recovery',self.recovery_page),('looks',self.look_page),('sound',self.sound_page),
                  ('firmware',self.firmware_page),('trust',self.trust_page),('advanced',self.advanced_settings_page))
        for key,build in builders:
            build();self.page_widgets[key]=self.pages.widget(self.pages.count()-1)
        self.install_guide.bind()
        self.nav.currentItemChanged.connect(lambda item,previous:self.show_page(item.data(QtCore.Qt.UserRole))if item else None)
        self.description.setText('PC 제작 및 편집\nSSH / USB 업데이트 · ' + VERSION)
        self.select_page('install')
        self.polish_pages()
        footer = W.QFrame()
        footer.setObjectName('footer')
        activity = W.QVBoxLayout(footer)
        activity.setContentsMargins(0, 0, 0, 0)
        activity.setSpacing(0)
        self.progress = W.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        activity.addWidget(self.progress)
        bottom = W.QHBoxLayout()
        bottom.setContentsMargins(24, 9, 20, 10)
        bottom.setSpacing(8)
        self.status_dot = W.QLabel()
        self.status_dot.setObjectName('statusDot')
        bottom.addWidget(self.status_dot, 0, QtCore.Qt.AlignVCenter)
        bottom.addSpacing(2)
        self.status = W.QLabel('준비됨. 설치 마법사 순서대로 진행하세요. 앱을 실행할 때는 카메라에 접근하지 않습니다.')
        self.status.setObjectName('statusText')
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        bottom.addWidget(self.status, 1)
        self.log_toggle = W.QToolButton()
        self.log_toggle.setText('로그')
        self.log_toggle.setCheckable(True)
        self.log_toggle.setToolTip('전체 실행 로그 표시 또는 숨기기')
        bottom.addWidget(self.log_toggle)
        open_log = W.QPushButton('작업 폴더 열기')
        open_log.clicked.connect(self.open_job)
        bottom.addWidget(open_log)
        export = W.QPushButton('진단 패키지 내보내기')
        export.clicked.connect(self.export_logs)
        bottom.addWidget(export)
        self.stop = W.QPushButton('오프라인 작업 중지')
        self.stop.setEnabled(False)
        self.stop.clicked.connect(self.cancel_offline)
        bottom.addWidget(self.stop)
        activity.addLayout(bottom)
        self.log = W.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(150)
        self.log.setPlaceholderText('전체 실행 로그와 원본 오류 메시지가 여기에 표시됩니다.')
        self.log.setVisible(False)
        log_box = W.QHBoxLayout()
        log_box.setContentsMargins(20, 0, 20, 14)
        log_box.addWidget(self.log)
        activity.addLayout(log_box)
        self.log_toggle.toggled.connect(self.log.setVisible)
        right.addWidget(footer)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll_job)
        self.timer.start(250)

    def page(self, title, detail):
        wrapper = W.QScrollArea()
        wrapper.setWidgetResizable(True)
        wrapper.setFrameShape(W.QFrame.NoFrame)
        body = W.QWidget()
        body.setObjectName('pageBody')
        outer = W.QHBoxLayout(body)
        outer.setContentsMargins(44, 34, 36, 28)
        column = W.QWidget()
        column.setMaximumWidth(840)
        outer.addWidget(column, 1)
        outer.addStretch(0)
        layout = W.QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        label = W.QLabel(title)
        label.setProperty('pageTitle', True)
        layout.addWidget(label)
        hint = W.QLabel(detail)
        hint.setWordWrap(True)
        hint.setProperty('subtitle', True)
        layout.addWidget(hint)
        layout.addSpacing(8)
        wrapper.setWidget(body)
        self.pages.addWidget(wrapper)
        return layout

    def select_page(self,key):
        self.nav.setCurrentItem(self.nav_items[key])

    def show_page(self,key):
        self.install_guide.mount(key=='install')
        self.pages.setCurrentWidget(self.page_widgets[key])
        self.install_guide.refresh()

    def box(self, layout, title):
        group = W.QGroupBox(title)
        form = W.QFormLayout(group)
        form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        form.setLabelAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        layout.addWidget(group)
        return form

    def card(self, layout, title=None, *, stretch=0):
        """A grey tile with an optional heading; returns its vertical layout."""
        frame = W.QFrame()
        frame.setProperty('card', True)
        inner = W.QVBoxLayout(frame)
        inner.setContentsMargins(18, 16, 18, 16)
        inner.setSpacing(10)
        if title:
            heading = W.QLabel(title)
            heading.setProperty('section', True)
            inner.addWidget(heading)
        layout.addWidget(frame, stretch)
        return inner

    def advanced(self, layout, title):
        toggle = W.QToolButton()
        toggle.setText(title)
        toggle.setCheckable(True)
        toggle.setProperty('disclosure', True)
        toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        toggle.setIcon(QtGui.QIcon(asset('chevron-right.svg')))
        toggle.setIconSize(QtCore.QSize(14, 14))
        content = W.QWidget()
        content.setVisible(False)
        inner = W.QVBoxLayout(content)
        inner.setContentsMargins(0, 0, 0, 6)
        inner.setSpacing(10)
        toggle.toggled.connect(content.setVisible)
        toggle.toggled.connect(lambda open: toggle.setIcon(QtGui.QIcon(asset('chevron-open.svg' if open else 'chevron-right.svg'))))
        layout.addSpacing(4)
        layout.addWidget(toggle, 0, QtCore.Qt.AlignLeft)
        layout.addWidget(content)
        return inner

    def polish_pages(self):
        """Apply the layout conventions every page shares.

        Long explanatory labels become secondary notes, and stand-alone
        buttons keep their natural width instead of stretching across the
        page. Widgets, names and behaviour are untouched.
        """
        from .lookeditor import LookEditor
        skip = tuple(self.pages.widget(i).findChildren(LookEditor) for i in range(self.pages.count()))
        editors = {editor for group in skip for editor in group}

        def inside_editor(widget):
            parent = widget
            while parent is not None:
                if parent in editors:return True
                parent = parent.parentWidget()
            return False

        for index in range(self.pages.count()):
            page = self.pages.widget(index)
            for label in page.findChildren(W.QLabel):
                standalone = isinstance(label.parentWidget().layout(), W.QVBoxLayout) and len(label.text()) >= 24
                if ((label.wordWrap() or standalone) and not inside_editor(label) and not any(
                        label.property(name) for name in ('hint','subtitle','pageTitle','callout','section','warning'))):
                    label.setProperty('note', True)
                    label.setWordWrap(True)
            column = page.widget().layout().itemAt(0).widget()
            self._align_buttons(column.layout(), editors)

    def _align_buttons(self, layout, editors):
        if layout is None or layout.property('fill'):return
        items = [layout.itemAt(i) for i in range(layout.count())]
        if isinstance(layout, W.QVBoxLayout):
            for item in items:
                widget = item.widget()
                if isinstance(widget, W.QPushButton):layout.setAlignment(widget, QtCore.Qt.AlignLeft)
        elif isinstance(layout, W.QHBoxLayout):
            widgets = [item.widget() for item in items if item.widget() is not None]
            if (widgets and not any(item.spacerItem() for item in items)
                    and all(isinstance(w, (W.QPushButton, W.QComboBox)) for w in widgets)):
                layout.addStretch(1)
        for item in items:
            if item.layout() is not None:
                self._align_buttons(item.layout(), editors)
            widget = item.widget()
            if widget is not None and widget not in editors and not isinstance(widget, W.QGroupBox) and widget.layout() is not None:
                self._align_buttons(widget.layout(), editors)

    def direct_args(self, group, **values):
        work = self.work(group)
        return dict(self.common(), workspace=work, **{key: value for key, value in values.items() if key != 'mode'})


    def install_guide_page(self):
        from .installguide import InstallGuide
        layout=self.page('설치 마법사',f'아래 단계를 따라 {VERSION} 설치를 완료하세요. 드라이버가 이미 설치되었거나 신뢰 설정이 끝난 카메라는 바로 다음 단계로 넘어가도 됩니다.')
        layout.parentWidget().parentWidget().layout().setContentsMargins(28,22,28,20)
        self.install_guide=InstallGuide(self);layout.addWidget(self.install_guide,0,QtCore.Qt.AlignTop);layout.addStretch()


    def driver_step_failed(self,action):
        return action in ('usb_prepare','connect','driver_install')


    def show_reload_guide(self, *, mode=None):
        title='신뢰 기록 완료 · 플래싱 전 설정을 계속하세요'if mode=='trust_install'else'읽기와 쓰기 완료 · 전원을 완전히 껐다 켜세요'
        W.QMessageBox.information(self, title, reloadguide.text(mode=mode))


    def field(self, form, key, label, *, kind=None, filter='All files (*)', value=''):
        line = W.QLineEdit(str(self.settings.get(key, value)))
        line.setObjectName(key)
        self.fields[key] = line
        if kind:
            row = W.QHBoxLayout()
            row.addWidget(line, 1)
            button = W.QPushButton('선택…')
            button.clicked.connect(lambda: self.browse(line, kind, filter))
            row.addWidget(button)
            form.addRow(label, row)
        else:
            form.addRow(label, line)
        return line

    def browse(self, field, kind, filter):
        if kind in ('folder','directory'):
            path = W.QFileDialog.getExistingDirectory(self, '폴더 선택', field.text())
        elif kind == 'save':
            path = W.QFileDialog.getSaveFileName(self, '파일 저장', field.text(), filter)[0]
        else:
            path = W.QFileDialog.getOpenFileName(self, '파일 선택', field.text(), filter)[0]
        if path:
            field.setText(path)

    def button(self, layout, text, action, arguments=lambda: {}, *, primary=False):
        button = W.QPushButton(text)
        button.setObjectName('action_' + action)
        button.setProperty('primary', primary)
        button.clicked.connect(lambda: self.launch(action, arguments()))
        layout.addWidget(button)
        self.buttons.append(button)
        return button

    def text(self, key):
        return self.fields[key].text().strip()

    def common(self):
        return {'firmware': self.firmware.currentText()}

    def work(self, label):
        return str(data_root() / 'work' / (datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + label + '-' + uuid.uuid4().hex[:5]))

    def connection_page(self):
        layout = self.page('USB 연결' if sys.platform=='darwin' else '드라이버 설치 및 USB 연결', '카메라 전원을 켜고 "대용량 저장장치／Mass Storage"를 선택한 뒤, 데이터 전송용 USB 케이블을 사용하세요. 한 번에 카메라 한 대만 연결하세요.')
        form = self.box(layout, 'USB 연결')
        self.driver_identity = W.QComboBox()
        self.driver_identity.addItems(['일반 연결 · 054C:0E8A', '서비스 연결 · 054C:0336'])
        form.addRow('연결 ID' if sys.platform=='darwin' else '드라이버 대상', self.driver_identity)
        if sys.platform == 'darwin':
            self.field(form, 'mac_volume', 'macOS 카메라 저장 볼륨', kind='folder', value='/Volumes/')
        self.button(layout, '카메라 감지' if sys.platform=='darwin' else '카메라 및 드라이버 감지', 'driver_scan')
        if sys.platform == 'win32':
            # Manual Zadig installation sits beside the automatic one: many
            # computers where the automatic install fails succeed with it.
            drivers = W.QHBoxLayout()
            layout.addLayout(drivers)
            self.button(drivers, '2단계 드라이버 준비 및 연결 테스트(자동)', 'usb_prepare', primary=True)
            zadig = W.QPushButton('Zadig로 드라이버 수동 설치(자동 실패 시)')
            zadig.setObjectName('zadig_guide')
            zadig.setProperty('primary', True)
            zadig.clicked.connect(self.show_zadig_guide)
            drivers.addWidget(zadig)
            self.buttons.append(zadig)
        else:
            self.button(layout, 'USB 서비스 연결 준비', 'usb_prepare', primary=True)
        self.button(layout, '선택한 ID 드라이버 개별 설치(고급)' if sys.platform == 'win32'
                    else 'USB 접근 확인(macOS는 Zadig 불필요)', 'driver_install',
                    lambda: {'pid': ['0e8a', '0336'][self.driver_identity.currentIndex()]})
        if sys.platform == 'darwin':
            self.button(layout, '선택한 카메라 저장 볼륨 꺼내기', 'mac_unmount', lambda: {'volume': self.text('mac_volume')})
        self.button(layout, '서비스 연결 테스트(펌웨어 미기록)', 'connect')
        self.button(layout, 'USB 연결 안정성 검사(읽기 전용)', 'usb_stability')
        if sys.platform == 'win32':
            self.button(layout, '카메라 드라이버 제거 및 Windows 기본 연결 복원', 'driver_uninstall',
                        lambda: {'pids': ['0e8a', '0336']})
        hint = W.QLabel('연결이 끊어지면 먼저 전체 로그를 확인하세요. 오류가 발생해도 자동으로 다시 쓰거나 드라이버를 재설치하지 않습니다.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()

    def recovery_page(self):
        layout=self.page('원클릭 복구','먼저 버전을 2.00으로 설정한 뒤, 순정 내용 복구 패키지를 수동으로 카드 업데이트하세요.')
        self.recovery_transport=self.transport_controls(layout,'recovery')
        self.recovery_transport.usb.setText('USB · 버전 준비')
        self.recovery_usb_panel=W.QWidget();self.recovery_usb_panel.setObjectName('recoveryUsbPanel')
        usb=W.QVBoxLayout(self.recovery_usb_panel);usb.setContentsMargins(0,0,0,0);usb.setSpacing(10)
        self.recovery_usb_controls(usb);layout.addWidget(self.recovery_usb_panel)
        self.recovery_ssh_panel=W.QWidget();self.recovery_ssh_panel.setObjectName('recoverySshPanel')
        ssh=W.QVBoxLayout(self.recovery_ssh_panel);ssh.setContentsMargins(0,0,0,0);ssh.setSpacing(10)
        self.recovery_ssh_controls(ssh);layout.addWidget(self.recovery_ssh_panel)
        form=self.box(layout,'2. 순정 내용 복구 패키지 생성 · PC 오프라인 처리')
        self.field(form,'factory_voice_firmware','공식 2.01 BODYDATA.DAT',kind='file',filter='Sony firmware (*.DAT)')
        self.field(form,'factory_package_output','저장 위치',value=self.work('factory-firmware'),kind='directory')
        self.button(layout,'순정 내용 복구 패키지 생성','firmware_factory_build',
            lambda:dict(sony_firmware=self.text('factory_voice_firmware'),workspace=self.text('factory_package_output'),automatic_identity=True),primary=True)
        download=W.QPushButton('Sony 공식 2.01 펌웨어 다운로드 페이지 열기')
        from .screenreader import DOWNLOAD_URL
        download.clicked.connect(lambda:QtGui.QDesktopServices.openUrl(QtCore.QUrl(DOWNLOAD_URL)))
        layout.addWidget(download);self.buttons.append(download)
        note=W.QLabel('3. 버전 준비가 끝나고 안내에 따라 재시작한 뒤, 생성된 BODYDATA.DAT를 SD 카드 루트 폴더에 넣고 '
            '카메라 메뉴에서 수동으로 업데이트하세요. 완료 후 메뉴, 촬영 및 재생을 확인하세요.\n'
            '복구 패키지는 공식 2.01의 본체 프로그램·리소스·헤더 버전을 유지하며 현재 도구 키로 서명됩니다. '
            '버전 번호만 바꾸어서는 순정 신뢰가 복원되지 않습니다.')
        note.setWordWrap(True);layout.addWidget(note)
        layout.addStretch()
        self.recovery_transport.changed.connect(self.refresh_recovery_transport)
        self.refresh_recovery_transport();self.refresh_factory_controls()

    def refresh_recovery_transport(self):
        usb=self.recovery_transport.value()=='usb'
        self.recovery_usb_panel.setVisible(usb);self.recovery_ssh_panel.setVisible(not usb)

    def advanced_settings_page(self):
        layout=self.page('고급 설정','연결 설정, USB 버전 번호 변경 및 신뢰 복원. 일반 설치는 "설치 마법사"를 사용하세요.')
        self.connection_settings_controls(layout)
        self.advanced_trust_restore_button=self.trust_restore_control(layout)
        form=self.box(layout,'USB로 버전 번호 변경')
        self.field(form,'usb_version_target','대상 버전',value='2.00')
        self.button(layout,'USB로 버전 번호 변경','usb_set_version',
            lambda:dict(self.common(),workspace=self.work('usb-version'),target_version=self.text('usb_version_target')))
        note=W.QLabel('버전 정보만 수정하며 프로그램이나 기능은 바꾸지 않습니다. 형식 예: 2.00, 2.01, 3.10. 공식 2.01을 복구하기 전에 2.00으로 설정하세요.')
        note.setWordWrap(True);layout.addWidget(note);layout.addStretch()

    def recovery_ssh_controls(self,layout):
        form=self.box(layout,'1. 버전을 2.00으로 설정 · SSH')
        self.field(form,'factory_version_source','현재 버전',value=VERSION)
        form.addRow('대상 버전',W.QLabel('2.00'))
        self.button(layout,'SSH로 버전을 2.00으로 설정','ssh_restore_version',
            lambda:dict(self.ssh_update_args(),workspace=self.work('version-restore'),source_version=self.text('factory_version_source')),primary=True)
        settings=W.QPushButton('SSH 연결 설정…');settings.clicked.connect(lambda:self.select_page('advanced'))
        layout.addWidget(settings);self.buttons.append(settings)
        self.button(layout,'재시작 후 이번 SSH 버전 준비 확인(선택)','ssh_verify_update',
            lambda:dict(self.ssh_update_args(),workspace=self.settings.get('factory_version_work','')))

    def recovery_usb_controls(self,layout):
        note=W.QLabel('1. 카메라를 USB 대용량 저장장치로 연결해 업데이터 버전 정보를 2.00으로 설정합니다. '
            '이 단계는 2바이트 버전 정보만 수정하며, 본체 프로그램은 이후 카드 업데이트로 복구됩니다.')
        note.setWordWrap(True);layout.addWidget(note)
        self.factory_button=W.QPushButton('USB로 버전을 2.00으로 설정')
        self.factory_button.setObjectName('factoryPrimaryAction');self.factory_button.setProperty('primary',True)
        self.factory_button.clicked.connect(self.factory_action)
        layout.addWidget(self.factory_button);self.buttons.append(self.factory_button)
        self.factory_status=W.QLabel()
        self.factory_status.setWordWrap(True);layout.addWidget(self.factory_status)

    def factory_state(self):
        work=self.settings.get('factory_usb_version_work','')
        path=Path(work,'version-restore.private.json') if work else None
        try:state=json.loads(path.read_text(encoding='utf-8')) if path and path.is_file() else {}
        except (OSError,ValueError):state={}
        return state if isinstance(state,dict) else {}

    def factory_action(self):
        self.launch('usb_restore_version',dict(self.common(),workspace=self.work('card-recovery-version')))

    def refresh_factory_controls(self):
        state=self.factory_state()
        if state.get('phase')=='AWAITING_CARD_UPDATE':
            message='지난 버전 정보 2.00을 리드백했고 USB 읽기와 쓰기가 끝났습니다. 본체 프로그램은 아직 복구되지 않았으니 수동 카드 업데이트를 진행하세요.'
        elif state.get('phase')=='NEEDS_REVIEW_NO_AUTOMATIC_REPLAY':
            message='지난 버전 준비가 중단되었으며 기록은 보존되었습니다. 먼저 로그를 확인하고 결과가 불확실한 쓰기를 반복하지 마세요.'
        else:
            message='버전 준비를 마친 뒤 안내에 따라 전원을 완전히 껐다 켜고 복구 패키지를 수동으로 카드 업데이트하세요.'
        self.factory_status.setText(message)


    def firmware_args(self):
        from looktool import bundle
        use_custom=self.local_looks.isChecked() and self.local_custom_looks.isChecked()
        errors=self.firmware_look_editor.errors() if use_custom else []
        if errors:raise ValueError(' '.join(errors))
        custom=[{k:v for k,v in row.items() if k!='action'} for row in self.firmware_look_editor.values()] if use_custom else []
        if custom:bundle.documents(dict(looks=custom),allow_menu_icons=True)
        return dict(sony_firmware=self.text('firmware_source'),workspace=self.text('firmware_output'),
                    update_version=self.text('firmware_update_version'),
                    fl23=self.local_fl23.isChecked(),whitebalance=self.local_wb.isChecked(),
                    sound=self.local_sound.isChecked(),ssh=self.local_ssh.isChecked(),
                    custom_looks=self.local_looks.isChecked(),vertical=self.local_vertical.isChecked(),
                    precapture=False,voice_cleanup=True,
                    automatic_identity=True,
                    looks=custom,custom_sound=self.firmware_sound_args(),
                    preset_pack=presets.PACK if self.local_looks.isChecked() and self.local_presets.isChecked() else None)

    def firmware_sound_args(self):
        if not(self.local_sound.isChecked()and self.local_custom_sound.isChecked()):return None
        electronic=self.firmware_sound_electronic.isChecked()
        mechanical=self.firmware_sound_mechanical.isChecked()
        if not(electronic or mechanical):raise ValueError('커스텀 셔터음을 적용할 범위를 하나 이상 선택하세요.')
        return dict(source=self.text('firmware_sound_source'),start=self.firmware_sound_start.value(),
                    duration=self.firmware_sound_duration.value(),
                    selection='both'if electronic and mechanical else'electronic'if electronic else'mechanical')

    def firmware_page(self):
        layout=self.page('로컬 공식 펌웨어 수정',
            '펌웨어 저장 위치를 선택하세요. SD 카드 루트 폴더를 바로 지정할 수 있습니다. 생성 후 최초 신뢰와 플래싱 전 설정을 진행한 뒤 수동 카드 업데이트를 실행하세요.')
        form=self.box(layout,'원본 및 출력')
        self.field(form,'firmware_source','공식 A7C II 2.01 BODYDATA.DAT',kind='file',filter='Sony firmware (*.DAT);;All files (*)')
        self.field(form,'firmware_output','저장 위치(SD 카드 선택 가능)',value=self.work('local-firmware'),kind='directory')
        self.field(form,'firmware_update_version','업데이트 헤더 버전',value=VERSION).setText(VERSION)
        layout.setSizeConstraint(W.QLayout.SetMinimumSize)
        page_layout=layout
        layout=self.card(page_layout,'펌웨어 기능');layout.setSpacing(2)
        layout.setSizeConstraint(W.QLayout.SetMinimumSize)
        self.local_fl23=W.QCheckBox('FL2／FL3 포함');self.local_fl23.setChecked(True)
        self.local_wb=W.QCheckBox('자동 화이트 밸런스(AWB) 최적화 포함');self.local_wb.setChecked(True)
        self.local_sound=W.QCheckBox('셔터음 및 커스텀 사운드 지원 포함');self.local_sound.setChecked(True)
        self.local_looks=W.QCheckBox('커스텀 크리에이티브 룩 적용');self.local_looks.setChecked(True)
        self.local_vertical=W.QCheckBox('세로 표시 리소스 포함');self.local_vertical.setChecked(True)
        self.local_voice=W.QCheckBox('접근성 음성 오디오 제거 및 음성 가이드 비활성화(필수, 인덱스 유지)')
        self.local_voice.setChecked(True);self.local_voice.setEnabled(False)
        self.local_ssh=W.QCheckBox('Sony Imaging Cloud 내장 인터페이스(SSH/API) 포함');self.local_ssh.setChecked(True)
        self.local_ssh.setToolTip('커스텀 크리에이티브 룩 적용을 먼저 선택해야 합니다.')
        layout.addWidget(self.local_looks)
        self.local_looks_panel=W.QFrame();self.local_looks_panel.setProperty('subpanel',True)
        looks=W.QVBoxLayout(self.local_looks_panel);looks.setContentsMargins(16,12,16,14);looks.setSpacing(10)
        choices=W.QHBoxLayout();choices.setSpacing(22)
        self.local_presets=W.QRadioButton('기본 6종 사용')
        self.local_custom_looks=W.QRadioButton('룩 직접 선택')
        self.local_look_choices=W.QButtonGroup(self.local_looks_panel)
        for index,button in enumerate((self.local_presets,self.local_custom_looks)):
            self.local_look_choices.addButton(button,index);choices.addWidget(button)
        self.local_presets.setChecked(True);choices.addStretch();looks.addLayout(choices)
        self.local_default_looks=W.QWidget();default_box=W.QVBoxLayout(self.local_default_looks)
        default_box.setContentsMargins(0,0,0,0);default_box.setSpacing(6)
        self.local_preset_summary=W.QLabel('기본으로 다음 6종이 포함되며 슬롯 1–6에 순서대로 적용됩니다:')
        self.local_preset_summary.setProperty('note',True);default_box.addWidget(self.local_preset_summary)
        names=W.QGridLayout();names.setHorizontalSpacing(20);names.setVerticalSpacing(5)
        for index,name in enumerate(presets.NAMES):
            label=W.QLabel('%d · %s'%(index+1,name));label.setWordWrap(True)
            label.setObjectName('firmwareDefaultLookName%d'%(index+1))
            names.addWidget(label,index//2,index%2)
        names.setColumnStretch(0,1);names.setColumnStretch(1,1);default_box.addLayout(names)
        looks.addWidget(self.local_default_looks)
        self.local_custom_looks_panel=W.QWidget();custom_box=W.QVBoxLayout(self.local_custom_looks_panel)
        custom_box.setContentsMargins(0,0,0,0);custom_box.setSpacing(8)
        from .lookeditor import LookEditor
        self.firmware_look_editor=LookEditor(write_only=True,for_firmware=True);custom_box.addWidget(self.firmware_look_editor)
        custom_note=W.QLabel('룩 파일에 포함된 메뉴 아이콘도 함께 펌웨어에 추가되며, 선택하지 않은 슬롯은 기본 ST를 사용합니다.')
        custom_note.setWordWrap(True);custom_note.setProperty('note',True);custom_box.addWidget(custom_note)
        looks.addWidget(self.local_custom_looks_panel)
        panel_row=W.QHBoxLayout();panel_row.setContentsMargins(48,4,0,8);panel_row.addWidget(self.local_looks_panel)
        layout.addLayout(panel_row)
        def refresh_looks():
            on=self.local_looks.isChecked()
            self.local_looks_panel.setVisible(on);self.local_looks_panel.setEnabled(on)
            self.local_default_looks.setVisible(on and self.local_presets.isChecked())
            self.local_custom_looks_panel.setVisible(on and self.local_custom_looks.isChecked())
        def custom_changed(checked):
            self.local_ssh.setEnabled(checked)
            if not checked:self.local_ssh.setChecked(False)
            refresh_looks()
        self.local_looks.toggled.connect(custom_changed)
        self.local_look_choices.idToggled.connect(lambda _index,_checked:refresh_looks())
        refresh_looks()
        for item in (self.local_voice,self.local_fl23,self.local_wb,self.local_sound):layout.addWidget(item)
        sound_layout=layout
        self.local_sound_panel=W.QFrame();self.local_sound_panel.setProperty('subpanel',True)
        sounds=W.QVBoxLayout(self.local_sound_panel);sounds.setContentsMargins(16,12,16,14);sounds.setSpacing(10)
        sounds.setSizeConstraint(W.QLayout.SetMinimumSize)
        choices=W.QHBoxLayout();choices.setSpacing(22)
        self.local_default_sound=W.QRadioButton('기본 소리 사용')
        self.local_custom_sound=W.QRadioButton('커스텀 소리')
        self.local_sound_choices=W.QButtonGroup(self.local_sound_panel)
        for index,button in enumerate((self.local_default_sound,self.local_custom_sound)):
            self.local_sound_choices.addButton(button,index);choices.addWidget(button)
        self.local_default_sound.setChecked(True);choices.addStretch();sounds.addLayout(choices)
        self.firmware_default_sound=W.QLabel('내장된 기본 셔터음을 사용합니다.')
        self.firmware_default_sound.setProperty('note',True);sounds.addWidget(self.firmware_default_sound)
        self.firmware_sound_panel=W.QWidget();sound_form=W.QFormLayout(self.firmware_sound_panel)
        sound_form.setContentsMargins(0,0,0,0);sound_form.setHorizontalSpacing(18);sound_form.setVerticalSpacing(10)
        sound_form.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow)
        sound_form.setSizeConstraint(W.QLayout.SetMinimumSize)
        self.field(sound_form,'firmware_sound_source','오디오 파일',kind='file',
            filter='Audio / video (*.wav *.mp3 *.mp4 *.m4a *.flac *.ogg);;All files (*)')
        sound_form.itemAt(0,W.QFormLayout.FieldRole).layout().setSpacing(10)
        self.firmware_sound_start=W.QDoubleSpinBox();self.firmware_sound_start.setRange(0,86400)
        self.firmware_sound_start.setDecimals(3)
        self.firmware_sound_duration=W.QDoubleSpinBox();self.firmware_sound_duration.setRange(.01,2)
        self.firmware_sound_duration.setDecimals(3);self.firmware_sound_duration.setValue(.08)
        timing=W.QHBoxLayout();timing.setSpacing(10);timing.addWidget(W.QLabel('시작점'))
        timing.addWidget(self.firmware_sound_start);timing.addSpacing(14);timing.addWidget(W.QLabel('길이'))
        timing.addWidget(self.firmware_sound_duration);timing.addStretch()
        sound_form.addRow('구간(초)',timing)
        targets=W.QHBoxLayout();targets.setSpacing(24)
        self.firmware_sound_electronic=W.QCheckBox('전자 셔터');self.firmware_sound_electronic.setChecked(True)
        self.firmware_sound_mechanical=W.QCheckBox('기계식 셔터')
        targets.addWidget(self.firmware_sound_electronic);targets.addWidget(self.firmware_sound_mechanical);targets.addStretch()
        sound_form.addRow('적용 범위',targets)
        sound_note=W.QLabel('펌웨어 생성 시 선택한 구간을 자동으로 변환해 함께 포함합니다.');sound_note.setWordWrap(True)
        sound_form.addRow(sound_note)
        sounds.addWidget(self.firmware_sound_panel)
        panel_row=W.QHBoxLayout();panel_row.setContentsMargins(48,4,0,8);panel_row.addWidget(self.local_sound_panel)
        sound_layout.addLayout(panel_row)
        def refresh_sound():
            enabled=self.local_sound.isChecked()
            self.local_sound_panel.setVisible(enabled)
            self.firmware_default_sound.setVisible(enabled and self.local_default_sound.isChecked())
            self.firmware_sound_panel.setVisible(enabled and self.local_custom_sound.isChecked())
        self.local_sound.toggled.connect(refresh_sound)
        self.local_sound_choices.idToggled.connect(lambda _index,_checked:refresh_sound());refresh_sound()
        for item in (self.local_vertical,self.local_ssh):sound_layout.addWidget(item)
        layout=page_layout
        self.firmware_config_notice=W.QLabel(reloadguide.PREFLASH_SETTINGS+
            ' 이미 신뢰가 설정된 본체는 설정만 기록하면 되며, 카드 업데이트 패키지는 순정 설정 마이그레이션을 따르고 업데이트 끝에 별도 설정 스크립트를 실행하지 않습니다. '
            '세로 표시는 플래싱 전 설정으로 활성화되며 카메라 내부 스위치 메뉴는 추가되지 않습니다.')
        self.firmware_config_notice.setWordWrap(True);layout.addWidget(self.firmware_config_notice)
        layout.addSpacing(6)
        self.button(layout,'로컬 펌웨어 후보 생성(카메라 미접속)','firmware_build',self.firmware_args,primary=True)
        layout.addStretch()

    def trust_page(self):
        layout=self.page('최초 신뢰','먼저 펌웨어와 SD 카드를 준비하고, 마지막으로 USB를 통해 설정을 기록한 뒤 바로 수동 카드 업데이트를 진행하세요. 이미 신뢰 설정된 본체는 공개키를 다시 설치할 필요 없이 설정만 기록할 수 있습니다.')
        note=W.QLabel('처음 사용할 때 카메라 공개키를 설치하면 원본 백업이 자동으로 보존됩니다. 이미 신뢰가 설정된 카메라는 바로 플래싱 전 설정을 기록할 수 있습니다.')
        note.setWordWrap(True);layout.addWidget(note)
        self.trust_install_button=self.button(layout,'USB로 카메라 공개키 설치','firmware_trust_install',
            lambda:dict(workspace=self.work('trust-install')),primary=True)
        self.trust_restore_button=self.trust_restore_control(layout)
        self.config_group=W.QGroupBox('플래싱 전 설정 기록');config=W.QVBoxLayout(self.config_group)
        self.config_fl23=W.QCheckBox('FL2／FL3 활성화')
        self.config_vertical=W.QCheckBox('세로 표시 활성화(카메라 내 스위치 메뉴 없음)')
        self.config_voice=W.QCheckBox('음성 가이드 및 단축 실행 끄기')
        for widget in (self.config_fl23,self.config_vertical,self.config_voice):
            widget.setChecked(True);config.addWidget(widget)
            widget.toggled.connect(self.refresh_trust_controls)
        self.config_voice.setEnabled(False)
        for local,config_box in ((self.local_fl23,self.config_fl23),(self.local_vertical,self.config_vertical)):
            local.toggled.connect(config_box.setChecked)
            config_box.toggled.connect(local.setChecked)
        config_note=W.QLabel('선택 항목은 "펌웨어 생성" 페이지와 일치해야 합니다. 선택한 설정만 기록·저장하며 프로그램은 플래싱하지 않습니다. '
            f'공식 2.01 또는 기존 3.10／{VERSION}에서의 플래싱 전 준비를 지원합니다. '+reloadguide.PREFLASH_SETTINGS)
        config_note.setWordWrap(True);config.addWidget(config_note)
        self.config_install_button=self.button(config,'USB로 선택한 기능 설정 기록','firmware_settings_install',
            self.feature_settings_args,primary=True)
        layout.addWidget(self.config_group)
        self.trust_state=W.QLabel();self.trust_state.setWordWrap(True);layout.addWidget(self.trust_state)
        self.refresh_trust_controls();layout.addStretch()

    def trust_verify_source(self):
        return self.settings.get('trust_latest_work')or self.settings.get('trust_install_work','')

    def trust_restore_control(self,layout):
        button=W.QPushButton('신뢰 복원(순정 공개키 복원)')
        button.clicked.connect(self.restore_trust)
        layout.addWidget(button);self.buttons.append(button)
        return button

    def restore_trust(self):
        if self.process is not None:return
        from .trustinstall import STATE
        source=self.settings.get('trust_install_work','')
        if not source or not (Path(source)/STATE).is_file():
            path,_=W.QFileDialog.getOpenFileName(self,'최초 신뢰 기록 선택',source,
                '최초 신뢰 기록 ('+STATE+')')
            if not path:return
            source=str(Path(path).parent)
        self.launch('firmware_trust_restore',dict(workspace=self.work('trust-restore'),source_workspace=source))

    def remember_trust_install(self,result):
        from .trustinstall import STATE
        previous=self.settings.get('trust_install_work','')
        try:
            state=json.loads((Path(previous)/STATE).read_text(encoding='utf-8')) if previous else {}
        except (OSError,ValueError):state={}
        if not state.get('backup_verified') or state.get('identity')!=result.get('identity'):
            self.settings['trust_install_work']=result['workspace']

    def feature_settings_args(self):
        return dict(workspace=self.work('preflash-settings'),fl23=self.config_fl23.isChecked(),
            vertical=self.config_vertical.isChecked(),voice_cleanup=self.config_voice.isChecked())

    def refresh_trust_controls(self):
        original=self.settings.get('trust_install_work','');origin=Path(original)
        try:
            from .trustinstall import STATE
            state=json.loads((origin/STATE).read_text(encoding='utf-8')) if original else {}
            restorable=state.get('mode')=='trust_install' and state.get('backup_verified',False)
            latest=json.loads((Path(self.trust_verify_source())/STATE).read_text(encoding='utf-8')) if self.trust_verify_source() else {}
        except (OSError,ValueError):state={};latest={};restorable=False
        idle=self.process is None
        self.config_install_button.setEnabled(idle and any(widget.isChecked() for widget in
            (self.config_fl23,self.config_vertical,self.config_voice)))
        restored=latest.get('mode')=='trust_restore' and latest.get('phase')in ('AWAITING_RELOAD','LOADED')
        phase=latest.get('phase',state.get('phase'))
        unknown=latest.get('write_attempted',state.get('write_attempted',False)) and phase not in ('AWAITING_RELOAD','LOADED')
        self.trust_install_button.setEnabled(idle and not unknown)
        self.trust_restore_button.setEnabled(idle)
        if hasattr(self,'advanced_trust_restore_button'):self.advanced_trust_restore_button.setEnabled(idle)
        self.trust_state.setText('지난 신뢰 작업이 아직 완료 확인되지 않았습니다. 로그를 확인하고 반복 설치하지 마세요.' if unknown else
            '지난 작업이 순정 신뢰 복원이었습니다. 이 도구로 생성한 펌웨어를 설치하려면 다시 신뢰를 설정해야 합니다.' if restored else
            '신뢰 기록이 보존되어 있습니다. 필요할 때 공개키를 다시 설치할 수 있으며, 신뢰 복원을 실행하면 순정 공개키가 복원됩니다.' if restorable else '')
        if hasattr(self,'install_guide'):self.install_guide.refresh()


    def ssh_update_args(self,**values):
        baseline=self.settings.get('ssh_update_baseline','')
        public=Path(baseline).parent/'ssh/host-public.json' if baseline else None
        args=dict(self.common(),workspace=self.work('ssh-update'),
                    host_public=str(public) if public and public.is_file() else None,bind_ip=self.text('ssh_update_ip'),
                    client_private=None,previous_look_update=self.settings.get('look_ssh_work'))
        args.update(values)
        return args


    def connection_settings_controls(self,layout):
        form=self.box(layout,'SSH · Wi-Fi 연결')
        self.field(form,'ssh_update_ip','카메라 Wi-Fi IPv4')
        form.addRow('로그인 정보',W.QLabel('root / A7C2Tools · 포트 2222(자동 로그인)'))
        self.button(layout,'SSH 연결 테스트','ssh_connect',self.ssh_update_args,primary=True)
        note=W.QLabel('카메라 펌웨어에 Sony Imaging Cloud 내장 인터페이스(SSH/API)가 포함되어 있어야 합니다. 카메라 Wi-Fi를 켠 뒤 연결하며, Wi-Fi를 끄면 서비스가 자동 종료됩니다.')
        note.setWordWrap(True);layout.addWidget(note)
        usb=self.box(layout,'USB · 케이블 연결')
        usb.addRow(W.QLabel('카메라 전원을 켜고 USB 연결 모드에서 "대용량 저장장치"를 선택하세요.'))
        row=W.QHBoxLayout();usb.addRow(row)
        self.button(row,'카메라 및 드라이버 감지','driver_scan')
        driver=W.QPushButton('USB 연결 도구…' if sys.platform=='darwin' else 'USB 드라이버 설치 및 연결 도구…')
        driver.clicked.connect(lambda:self.select_page('drivers'));row.addWidget(driver);self.buttons.append(driver)

    def transport_controls(self,layout,key):
        row=W.QHBoxLayout();row.addWidget(W.QLabel('연결 방식'))
        choice=TransportChoice(key)
        row.addWidget(choice);row.addStretch()
        settings=W.QPushButton('연결 설정…');settings.clicked.connect(lambda:self.select_page('advanced'))
        row.addWidget(settings);self.buttons.append(settings);layout.addLayout(row)
        return choice


    def look_page(self):
        from .lookeditor import LookEditor
        layout=self.page('크리에이티브 룩','슬롯, 이름, A7Look 파일을 선택해 일괄 적용합니다. DCP／LUT 변환은 PC에서 수행합니다.')
        self.look_transport=self.transport_controls(layout,'look')
        self.look_pending=W.QLabel();self.look_pending.setWordWrap(True);self.look_pending.setProperty('callout',True);layout.addWidget(self.look_pending)
        self.look_editor=LookEditor();layout.addWidget(self.look_editor)
        self.look_button=W.QPushButton('작업 항목을 추가한 뒤 계속');self.look_button.setProperty('primary',True)
        self.look_button.setObjectName('action_direct_looks_import');self.look_button.clicked.connect(self.launch_look_changes)
        layout.addWidget(self.look_button);self.buttons.append(self.look_button)
        tools=W.QHBoxLayout();layout.addLayout(tools)
        library_title='내장 기본 6종 A7Look 열기' if sys.platform=='win32' else '내장 DCP／A7Look 페어 라이브러리 열기'
        for title,callback in [(library_title,self.open_profile_library),('DCP／LUT에서 A7Look＋DCP 생성…',self.compiler_dialog),('LrC 자동 인식 플러그인 설치…',self.plugin_dialog)]:
            button=W.QPushButton(title);button.clicked.connect(callback);tools.addWidget(button);self.buttons.append(button)
        formats=W.QPushButton('LUT 형식 안내: ST / sRGB, S-Log3 아님…')
        formats.clicked.connect(self.show_look_format_guide);layout.addWidget(formats);self.buttons.append(formats)
        layout.addWidget(W.QLabel('쓰기 페이지에서는 .a7look 파일을 선택하세요. .cube / .dcp는 먼저 위 도구로 변환해야 합니다. 목록에 있는 슬롯만 변경됩니다.'))
        self.look_help=W.QLabel();self.look_help.setWordWrap(True);layout.addWidget(self.look_help)
        self.look_verify_button=self.button(layout,'SSH · 재시작 후 지난 룩 업데이트 확인','ssh_verify_update',
                    lambda:dict(self.ssh_update_args(),workspace=self.settings.get('look_ssh_work','')))
        layout.addStretch()
        self._look_displayed_pending=None;self._look_refreshing=False
        self.look_editor.changed.connect(self.refresh_look_controls)
        self.look_transport.changed.connect(self.refresh_look_controls)
        self.refresh_look_controls()

    def open_profile_library(self):
        from .profilelibrary import location
        folder=location()
        if not (folder/'catalog.json').is_file():
            W.QMessageBox.warning(self,'룩 라이브러리 누락','내장 룩 라이브러리를 찾지 못했습니다. 전체 패키지 폴더 구조를 그대로 유지하세요.\n찾은 위치: '+str(folder));return
        if not QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder))):
            W.QMessageBox.warning(self,'페어 라이브러리 열기 실패','시스템에서 페어 라이브러리 폴더를 열지 못했습니다. 위치:\n'+str(folder))

    def look_pending_state(self):
        prior=self.settings.get('look_direct_work')
        if not prior:return None
        try:
            job=self.settings.get('look_job_dir')
            if job and Path(job,'status.private.json').is_file():
                status=json.loads(Path(job,'status.private.json').read_text(encoding='utf-8'))
                request=json.loads(Path(job,'request.private.json').read_text(encoding='utf-8'))
                matches=prior in (request.get('arguments',{}).get('workspace'),status.get('result',{}).get('workspace'))
                if matches and status.get('phase')=='SUCCEEDED':
                    prior=status['result']['workspace']
                elif matches and status.get('phase') in ('RUNNING','QUEUED') and self.process is None:
                    return prior,dict(phase='BACKGROUND_UNCONFIRMED',error='백그라운드 작업 종료가 아직 확인되지 않았습니다. 원래 결과를 기다리거나 로그를 확인하고 반복 쓰기하지 마세요.')
            if Path(prior,'command.private.json').is_file():return None
            if not Path(prior,'direct.private.json').is_file():
                prior=self.settings.get('look_resume_source')
                if not prior or not Path(prior,'direct.private.json').is_file():return None
            state=json.loads(Path(prior,'direct.private.json').read_text(encoding='utf-8'))
            nested=Path(prior,'program-install/direct.private.json')
            if state.get('phase')=='RESOURCE_RELOAD_VERIFIED' and nested.is_file():
                prior=str(nested.parent);state=json.loads(nested.read_text(encoding='utf-8'))
        except (ValueError,OSError,KeyError) as exc:return str(prior),dict(phase='UNREADABLE',error=str(exc))
        return None if state.get('phase') in ('AWAITING_RELOAD','LOADED','COMPLETE') else (prior,state)

    def refresh_look_controls(self):
        if self._look_refreshing:return
        self._look_refreshing=True
        try:
            pending=self.look_pending_state();busy=self.process is not None
            self.look_transport.setEnabled(not busy and not pending)
            if pending:self.look_transport.select('usb')
            ssh=self.look_transport.value()=='ssh'
            self.look_verify_button.setVisible(ssh)
            self.look_help.setText('카메라 핫스팟에 연결한 뒤 바로 적용합니다. 지원 기능과 상태를 자동으로 읽으므로 이전 빌드 기록이 필요 없습니다. 완료 후 안내에 따라 전원을 완전히 껐다 켜서 로드하세요.' if ssh else
                '한 번의 작업으로 현재 상태 검사, 쓰기, 전체 리드백을 자동으로 수행합니다. 끝나면 팝업 안내에 따라 전원을 완전히 껐다 켜서 로드하며, 별도 확인 버튼은 누를 필요가 없습니다.')
            if not pending and self.look_transport.value()=='ssh':
                rows=self.look_editor.values();busy=self.process is not None
                self.look_pending.hide();self.look_editor.setEnabled(not busy)
                self.look_button.setText('SSH로 이 %d개 변경 사항 적용'%len(rows) if rows else '작업 항목을 추가한 뒤 계속')
                self.look_button.setEnabled(bool(rows) and not self.look_editor.errors() and not busy)
                return
            if pending:
                prior,state=pending;phase=state.get('phase')
                token=(prior,phase)
                if self._look_displayed_pending!=token:
                    options=state.get('bundle_options',{});by_slot={r['slot']:r for r in options.get('looks',[])}
                    operations=options.get('slot_operations') or [dict(r,action='write') for r in by_slot.values()]+[dict(slot=n,action='restore') for n in options.get('reset_slots',[])]
                    if not operations and state.get('mode')=='slot_default':operations=[dict(slot=state['slot'],action='restore')]
                    if not operations and state.get('mode')=='look_import':operations=[dict(slot=state['slot'],action='write',path=str(Path(prior)/'reference.a7look'),name=state.get('name') or '')]
                    operations=[dict(r,**{k:v for k,v in by_slot.get(r['slot'],{}).items() if k!='slot'}) if r.get('action')=='write' else r for r in operations]
                    self.look_editor.set_operations(operations);self._look_displayed_pending=token
                self.look_editor.setEnabled(False);self.look_button.setEnabled(not busy)
                if phase in ('AWAITING_RESOURCE_RELOAD','RESOURCE_RELOAD_VERIFIED') or (phase=='NEEDS_REVIEW' and state.get('forward_name_build',{}).get('stream_install') and 'readonly=-16' in state.get('error','')):
                    text='지난 작업이 리소스 이어받기를 기다리고 있으며 저장된 목록을 그대로 사용합니다.'
                    self.look_button.setText('슬롯 변경 계속')
                else:
                    from .lookbatch import read_only_failure
                    if read_only_failure(state):
                        text='지난 작업이 쓰기 전에 중단되었으며 이전 기록은 보존되었습니다. 목록을 조정한 뒤 다시 시도할 수 있습니다.'
                        self.look_editor.setEnabled(not busy)
                        self.look_button.setText('이번 변경 재시도(지난번 미기록)')
                        self.look_button.setEnabled(not busy and bool(self.look_editor.values()) and not self.look_editor.errors())
                    else:
                        text='지난 작업이 아직 끝나지 않았습니다. 원본 작업 기록을 확인하고 자동으로 다시 쓰지 마세요.'
                        self.look_button.setText('미완료 작업 기록 보기')
                self.look_pending.setText(text);self.look_pending.show()
            else:
                if self._look_displayed_pending is not None:
                    self._look_displayed_pending=None;self.look_editor.set_operations([])
                self.look_pending.hide();self.look_editor.setEnabled(not busy)
                rows=self.look_editor.values()
                self.look_button.setText('이 %d개 변경 사항 확인 및 적용'%len(rows) if rows else '작업 항목을 추가한 뒤 계속')
                self.look_button.setEnabled(bool(rows) and not self.look_editor.errors() and not busy)
        finally:self._look_refreshing=False

    def look_batch_args(self):
        return self.direct_args('look',operations=self.look_editor.values())

    def launch_look_changes(self):
        if not self.look_pending_state() and self.look_transport.value()=='ssh':
            self.launch('ssh_save_looks',dict(self.ssh_update_args(),workspace=self.work('ssh-look'),operations=self.look_editor.values()))
            return
        pending=self.look_pending_state()
        if pending:
            prior,state=pending;phase=state.get('phase')
            if phase in ('AWAITING_RESOURCE_RELOAD','RESOURCE_RELOAD_VERIFIED') or (phase=='NEEDS_REVIEW' and state.get('forward_name_build',{}).get('stream_install') and 'readonly=-16' in state.get('error','')):
                self.launch('direct_resume_looks',dict(self.common(),workspace=self.work('look'),failed_workspace=prior));return
            from .lookbatch import read_only_failure
            if read_only_failure(state):
                self.launch('direct_looks_import',self.look_batch_args());return
            W.QMessageBox.warning(self,'지난 작업이 완료되지 않았습니다',state.get('error','원본 기록을 보존하고 불확실한 결과를 확인한 뒤 계속하세요.')+'\n작업 폴더: '+prior)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(prior));return
        self.launch('direct_looks_import',self.look_batch_args())


    def sound_page(self):
        layout = self.page('셔터음', 'PC에서 오디오를 가져와 미리 듣고 볼륨을 조절한 뒤 SSH 또는 USB로 카메라에 적용합니다.')
        self.sound_transport=self.transport_controls(layout,'sound')
        outer=layout;columns=W.QHBoxLayout();columns.setSpacing(14);outer.addLayout(columns)
        prepare=self.card(columns,'1 · PC에서 소리 준비',stretch=1);apply=self.card(columns,'2 · 커스텀 소리 적용',stretch=1)
        for column in (prepare,apply):column.setProperty('fill',True);column.setSpacing(12)
        layout=prepare
        args = lambda: dict(self.common(), workspace=self.text('sound_work'), backup=self.text('sound_backup'))
        media = W.QFormLayout();media.setHorizontalSpacing(14);media.setVerticalSpacing(10)
        media.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow);layout.addLayout(media)
        self.field(media, 'sound_source', '오디오 파일', kind='file', filter='Audio / video (*.wav *.mp3 *.mp4 *.m4a *.flac *.ogg);;All files (*)')
        media.itemAt(0,W.QFormLayout.FieldRole).layout().setSpacing(10)
        self.sound_start = W.QDoubleSpinBox()
        self.sound_start.setRange(0, 86400)
        self.sound_start.setDecimals(3)
        self.sound_duration = W.QDoubleSpinBox()
        self.sound_duration.setRange(.01, 2)
        self.sound_duration.setDecimals(3)
        self.sound_duration.setValue(.08)
        timing=W.QHBoxLayout();timing.setSpacing(10);timing.addWidget(W.QLabel('시작점'));timing.addWidget(self.sound_start)
        timing.addSpacing(14);timing.addWidget(W.QLabel('길이'));timing.addWidget(self.sound_duration)
        media.addRow('구간(초)',timing)
        row = W.QHBoxLayout();row.setSpacing(12)
        layout.addLayout(row)
        self.button(row, '선택한 구간 가져오기 및 변환', 'sound_import', lambda: dict(args(), source=self.text('sound_source'),
            start=self.sound_start.value(), duration=self.sound_duration.value(), peak=.4))
        volume = W.QHBoxLayout();volume.setSpacing(12)
        layout.addLayout(volume)
        self.button(volume, '볼륨 낮추기 −3 dB', 'sound_volume', lambda: dict(args(), decibels=-3))
        self.button(volume, '볼륨 높이기 +3 dB', 'sound_volume', lambda: dict(args(), decibels=3))
        self.button(layout, '변환 시 볼륨으로 복원', 'sound_volume', lambda: dict(args(), reset=True))
        preview=W.QHBoxLayout();preview.setSpacing(12);layout.addLayout(preview)
        play=W.QPushButton('PC에서 미리 듣기');play.clicked.connect(self.preview_sound)
        preview.addWidget(play);self.buttons.append(play)
        stop=W.QPushButton('미리 듣기 중지');stop.clicked.connect(self.stop_sound_preview)
        preview.addWidget(stop);self.buttons.append(stop)
        self.sound_preview_status=W.QLabel('가져온 뒤 미리 들을 수 있으며, 볼륨 조절은 PC에서만 처리됩니다.')
        self.sound_preview_status.setWordWrap(True);layout.addWidget(self.sound_preview_status)
        prepare.addStretch();layout=apply
        targets=W.QVBoxLayout();targets.setSpacing(8)
        self.sound_electronic=W.QCheckBox('전자 셔터음에 적용');self.sound_electronic.setChecked(True)
        self.sound_mechanical=W.QCheckBox('기계식 셔터음에 적용')
        targets.addWidget(self.sound_electronic);targets.addWidget(self.sound_mechanical);layout.addLayout(targets)
        save=W.QPushButton('선택한 셔터에 저장');save.setObjectName('saveSelectedSound');save.setProperty('primary',True)
        save.clicked.connect(self.save_sound);layout.addWidget(save);self.buttons.append(save)
        hint=W.QLabel('두 항목을 모두 선택하면 동시에 적용됩니다. 저장 시 현재 조절된 소리를 사용하며 선택한 효과음이 켜집니다. 완료 후 안내에 따라 전원을 완전히 껐다 켜세요.')
        hint.setWordWrap(True);layout.addWidget(hint)
        layout.addSpacing(6)
        heading=W.QLabel('독립 스위치 · 저장된 소리 유지');heading.setProperty('section',True);layout.addWidget(heading)
        switches=W.QFormLayout();switches.setHorizontalSpacing(14);switches.setVerticalSpacing(8)
        switches.setFieldGrowthPolicy(W.QFormLayout.AllNonFixedFieldsGrow);layout.addLayout(switches)
        for selection,label in (('electronic','전자'),('mechanical','기계식')):
            row=W.QHBoxLayout();row.setSpacing(12)
            for enabled,title in ((True,'켜기'),(False,'끄기')):
                button=W.QPushButton(title)
                button.setObjectName('switch_'+selection+'_'+('on' if enabled else 'off'))
                button.setToolTip(label+' 셔터음 '+title)
                button.clicked.connect(lambda checked=False,selection=selection,enabled=enabled:self.switch_sound(selection,enabled))
                row.addWidget(button);self.buttons.append(button)
            switches.addRow(label+' 셔터',row)
        note=W.QLabel('기계식 셔터 스위치는 스피커 효과음만 제어하며, 기계 구조 자체의 소리는 그대로 납니다.')
        note.setWordWrap(True);layout.addWidget(note)
        apply.addStretch();layout=outer
        optional=self.advanced(layout,'USB 고급 도구')
        optional.parentWidget().setObjectName('soundUsbTools')
        # Keep existing workspace paths internally; no manual record controls.
        for key,default in (('sound_work',data_root()/'sound'),('sound_backup',data_root()/'sound-backup')):
            field=W.QLineEdit(str(self.settings.get(key,default)),self)
            field.setObjectName(key);field.hide();self.fields[key]=field
        self.button(optional,'USB · 카메라 내 임시 미리 듣기','sound_audition',args)
        self.button(optional, 'USB · 순정 셔터음 복원', 'sound_restore_sound', args)
        layout.addStretch()

    def sound_selection(self):
        electronic,mechanical=self.sound_electronic.isChecked(),self.sound_mechanical.isChecked()
        if not (electronic or mechanical):raise ValueError('적용할 셔터음을 하나 이상 선택하세요.')
        return 'both' if electronic and mechanical else 'electronic' if electronic else 'mechanical'

    def save_sound(self):
        try:selection=self.sound_selection()
        except ValueError as exc:
            W.QMessageBox.information(self,'적용 범위 선택',str(exc));return
        if self.sound_transport.value()=='ssh':
            self.launch('ssh_sound_custom',dict(self.ssh_update_args(),workspace=self.work('ssh-sound'),
                sound_workspace=self.text('sound_work'),selection=selection))
        else:
            self.launch('sound_install',dict(self.common(),workspace=self.text('sound_work'),
                backup=self.text('sound_backup'),sound_target=selection))

    def switch_sound(self,selection,enabled):
        if self.sound_transport.value()=='ssh':
            self.launch('ssh_sound_switch',dict(self.ssh_update_args(),workspace=self.work('ssh-sound'),selection=selection,enabled=enabled))
        else:
            action=('sound_mechanical_' if selection=='mechanical' else 'sound_')+('on' if enabled else 'off')
            self.launch(action,dict(self.common(),workspace=self.text('sound_work')))


    def stop_sound_preview(self):
        if hasattr(self,'sound_player'):self.sound_player.stop()

    def preview_sound(self):
        from .actions.sound import converted_file
        try:path=converted_file(self.text('sound_work'),'preview.private.wav')
        except (ValueError,OSError,KeyError) as exc:
            W.QMessageBox.information(self,'먼저 소리를 준비하세요',str(exc));return
        from PySide6.QtMultimedia import QAudioOutput,QMediaPlayer
        if not hasattr(self,'sound_player'):
            self.sound_player=QMediaPlayer(self);self.sound_output=QAudioOutput(self)
            self.sound_output.setVolume(1);self.sound_player.setAudioOutput(self.sound_output)
            self.sound_player.errorOccurred.connect(lambda *args:self.sound_preview_status.setText('PC 미리 듣기 실패: '+self.sound_player.errorString()))
        self.sound_player.stop();self.sound_player.setSource(QtCore.QUrl.fromLocalFile(str(path)))
        self.sound_player.play();self.sound_preview_status.setText('PC에서 현재 소리를 재생하고 있습니다.')


    def show_zadig_guide(self):
        from .zadigguide import TITLE, TEXT, URL
        dialog = W.QDialog(self); dialog.setWindowTitle(TITLE); dialog.resize(820, 680)
        layout = W.QVBoxLayout(dialog)
        content = W.QTextBrowser(); content.setPlainText(TEXT); layout.addWidget(content)
        row = W.QHBoxLayout(); layout.addLayout(row)
        download = W.QPushButton('Zadig 다운로드 페이지 열기'); download.setProperty('primary', True)
        download.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(URL)))
        close = W.QPushButton('닫기'); close.clicked.connect(dialog.accept)
        row.addWidget(download); row.addWidget(close)
        dialog.exec()

    def show_look_format_guide(self):
        from .lookguide import TITLE,TEXT
        dialog=W.QDialog(self);dialog.setWindowTitle(TITLE);dialog.resize(800,650)
        layout=W.QVBoxLayout(dialog)
        content=W.QTextBrowser();content.setPlainText(TEXT);layout.addWidget(content)
        close=W.QPushButton('닫기');close.clicked.connect(dialog.accept);layout.addWidget(close)
        dialog.exec()

    def compiler_dialog(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle('A7Look ＋ DCP 생성')
        dialog.resize(820, 760)
        layout = W.QVBoxLayout(dialog)
        hint = W.QLabel('같은 이름의 A7Look과 DCP를 함께 출력합니다. CUBE는 주요 Log, 광색역 및 PQ／HLG 등 입력 커브／색역과 출력 인코딩을 선택할 수 있으며, DCP는 원본 참조 색상을 유지합니다.\n파일명 자동 인식은 제안일 뿐이므로 LUT 제작자 안내에 따라 확인하세요. M4 호환 항목은 근사 테이블을 사용하며, 최종 결과는 SDR 사진 룩용으로 카메라 영상 Log를 켜지 않습니다. 파일만 생성하며 카메라에는 쓰지 않습니다.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        help_button=W.QPushButton('지원 형식과 색공간 전체 안내 보기…')
        help_button.clicked.connect(self.show_look_format_guide);layout.addWidget(help_button)
        form = self.box(layout, '원본 파일 및 출력')
        self.field(form, 'compile_source', 'DCP / CUBE', kind='file', filter='Reference (*.dcp *.cube)')
        self.field(form, 'compile_name', '룩 이름')
        from looktool import lutspaces
        spaces=lutspaces.options()
        input_space=W.QComboBox();output_space=W.QComboBox()
        for row in spaces['inputs']:input_space.addItem(row['label'],row['key'])
        input_space.addItem('직접 준비한 ST → LUT 입력 bridge CUBE','custom')
        for row in spaces['outputs']:output_space.addItem(row['label'],row['key'])
        form.addRow('CUBE 입력 공간',input_space);form.addRow('CUBE 출력 공간',output_space)
        self.field(form,'compile_input_bridge','사용자 지정 bridge(고급)',kind='file',filter='CUBE (*.cube)')
        self.fields['compile_input_bridge'].setEnabled(False)
        input_space.currentIndexChanged.connect(lambda *_:self.fields['compile_input_bridge'].setEnabled(input_space.currentData()=='custom'))
        identify=W.QPushButton('파일명／TITLE에서 추천 읽기(직접 확인 필요)')
        def suggest_space():
            try:
                suggestion=lutspaces.suggest(Path(self.text('compile_source')))
                index=input_space.findData(suggestion['input_space'])
                if index>=0:input_space.setCurrentIndex(index)
                index=output_space.findData(suggestion['output_space'])
                if index>=0:output_space.setCurrentIndex(index)
            except (OSError,ValueError)as error:W.QMessageBox.information(dialog,'추천을 읽지 못했습니다',str(error))
        identify.clicked.connect(suggest_space);form.addRow('',identify)
        self.field(form, 'compile_icon', '메뉴 아이콘(선택)')
        self.fields['compile_icon'].setMaxLength(4)
        self.fields['compile_icon'].setPlaceholderText('자동 매칭 또는 1–4자 입력(예: F400, 5213, RN)')
        include_icon=W.QCheckBox('아이콘 포함(카메라 내 API／SSH／펌웨어 생성용)')
        include_icon.setChecked(True);form.addRow('',include_icon)
        include_icon.toggled.connect(self.fields['compile_icon'].setEnabled)
        compatibility=W.QLabel('전체 이름을 사용하며 알려진 룩은 자동으로 아이콘이 매칭됩니다. USB 직접 가져오기 시에는 "아이콘 포함"을 해제하세요.')
        compatibility.setWordWrap(True);form.addRow('',compatibility)
        from looktool.looklabels import lookup
        preview=W.QLabel();preview.setMinimumHeight(82);preview.setAlignment(QtCore.Qt.AlignCenter)
        form.addRow('아이콘 미리 보기',preview)
        def update_icon_preview(*_):
            if not include_icon.isChecked():preview.clear();preview.setText('전체 이름과 색상 데이터만 생성합니다');return
            text=self.text('compile_icon')
            if not text:preview.clear();preview.setText('사용자 지정 아이콘 약어를 입력하세요');return
            from looktool import iconfile
            try:pixels=iconfile.mask(iconfile.from_text(text))
            except (ValueError,OSError) as error:preview.clear();preview.setText(str(error));return
            image=QtGui.QImage(pixels,26,19,26,QtGui.QImage.Format_Grayscale8).copy()
            preview.setPixmap(QtGui.QPixmap.fromImage(image).scaled(104,76,QtCore.Qt.KeepAspectRatio,QtCore.Qt.FastTransformation))
        include_icon.toggled.connect(update_icon_preview)
        self.fields['compile_icon'].textChanged.connect(update_icon_preview)
        last_auto=dict(name='',icon='')
        def suggest_icon(*_):
            row=lookup(self.text('compile_name'));text=row['icon_text'] if row else 'LUT'
            if self.text('compile_icon') in ('',last_auto['icon']):self.fields['compile_icon'].setText(text)
            last_auto['icon']=text
        def suggest_name(*_):
            row=lookup(self.text('compile_source'))
            if row and self.text('compile_name') in ('',last_auto['name']):self.fields['compile_name'].setText(row['name'])
            last_auto['name']=row['name'] if row else ''
            suggest_icon()
        self.fields['compile_source'].textChanged.connect(suggest_name)
        self.fields['compile_name'].textChanged.connect(suggest_icon)
        suggest_name()
        update_icon_preview()
        self.field(form, 'compile_output', '출력 A7Look(같은 이름의 DCP 함께 생성)', kind='save', filter='A7Look (*.a7look)')
        self.field(form, 'compile_hybrid_response', 'C2 Hybrid 응답 파일', kind='file', filter='Response (*.json)',
                   value=str(ROOT / 'src/looks/looktool/r5fit/data/response.json'))
        run = W.QPushButton('생성 시작')
        run.clicked.connect(lambda: (dialog.accept(), self.launch('compile_look', {
            'source': self.text('compile_source'), 'name': self.text('compile_name'),
            'output': self.text('compile_output'), 'model': self.text('compile_hybrid_response'),
            'include_menu_icon':include_icon.isChecked(),'menu_icon_text':self.text('compile_icon'),
            'input_space': input_space.currentData(),'output_space':output_space.currentData(),
            'bridge':self.text('compile_input_bridge')if input_space.currentData()=='custom'else None, 'passes': 12})))
        layout.addWidget(run)
        dialog.exec()

    def plugin_dialog(self):
        self.launch('plugin_install', {})


    def launch(self, action, arguments):
        if self.process is not None:
            return
        if action in ('firmware_build','firmware_factory_build'):
            source=str(arguments.get('sony_firmware')or'').strip()
            if not source or not Path(source).is_file():
                W.QMessageBox.information(self,'로컬 펌웨어를 선택하세요','먼저 PC에 있는 공식 A7C II 2.01 BODYDATA.DAT를 선택한 뒤 펌웨어를 생성하세요.')
                return False
            arguments=dict(arguments,sony_firmware=source)
        if action=='firmware_build' and not (hasattr(self,'install_guide')and self.install_guide.pending=='firmware_build'):
            W.QMessageBox.information(self,'카드 업데이트 전에 설정을 먼저 기록하세요',
                '생성은 PC 파일만 처리합니다. '+reloadguide.PREFLASH_SETTINGS+
                ' 이미 신뢰가 설정된 본체는 공개키를 다시 설치할 필요가 없으며, 업데이트 끝에 별도 설정 스크립트를 실행하지 않습니다.')
        if action=='firmware_trust_prepare':
            from .firmwaretrust import validate
            try:validate(arguments)
            except (ValueError,OSError) as exc:
                W.QMessageBox.information(self,'오프라인 준비 원본을 확인하세요',str(exc));return
        if action in ('firmware_trust_install','firmware_trust_verify','firmware_trust_restore'):
            from .trustinstall import validate_request
            try:validate_request(action,arguments)
            except (ValueError,OSError,KeyError) as exc:
                W.QMessageBox.information(self,'설치 기록을 확인하세요',str(exc));return
        if action=='ssh_verify_update' and not any(Path(arguments.get('workspace',''),n).is_file()for n in ('update.private.json','command.private.json')):
            W.QMessageBox.information(self,'확인할 업데이트가 없습니다','먼저 이번 SSH 업데이트를 완료한 뒤 전원을 완전히 껐다 켜고 확인하세요.');return
        if action=='ssh_sound_custom':
            try:
                from .actions.sound import converted_file
                converted_file(arguments['sound_workspace'])
            except (ValueError,OSError,KeyError) as exc:
                W.QMessageBox.information(self,'먼저 소리를 준비하세요',str(exc));return
        if action == 'sound_audition':
            from .actions.sound import has_conversion
            try:
                ready = has_conversion(arguments['workspace'])
            except (ValueError, OSError, KeyError) as exc:
                W.QMessageBox.warning(self, '사운드 작업 폴더 확인 필요', str(exc));return
            if not ready:
                W.QMessageBox.information(self, '먼저 구간을 변환하세요', '변환된 소리가 아직 없습니다. 먼저 오디오 파일을 선택해 시작점과 길이를 설정하고 "선택한 구간 가져오기 및 변환"을 누른 뒤 성공하면 미리 듣기를 진행하세요.');return
        if action == 'driver_uninstall':
            answer = W.QMessageBox.question(self, '카메라 드라이버 제거',
                'Sony 054C:0E8A／0336의 서드파티 드라이버를 백업 후 제거해 Windows가 카메라를 다시 인식하도록 합니다.\n'
                '완료 후 USB를 뽑았다 다시 꽂고 대용량 저장장치 모드를 다시 선택해야 할 수 있습니다. 이 작업은 카메라 펌웨어를 수정하지 않습니다.\n지금 제거할까요?',
                W.QMessageBox.Yes | W.QMessageBox.Cancel, W.QMessageBox.Cancel)
            if answer != W.QMessageBox.Yes:
                return
        writing = action in jobs.POWER_ACTIONS
        if writing:
            target=arguments.get('look')or arguments.get('workspace')or''
            if action=='direct_looks_import':
                target='; '.join('커스텀 %s → %s'%(r['slot'],'ST 기본값 복원'if r['action']=='restore'else'쓰기 '+r['name'])for r in arguments.get('operations',[]))
            scope=('선택한 플래싱 전 설정만 기록·저장합니다. 이후 전원을 켠 상태로 바로 수동 카드 업데이트를 진행하세요.\n'if action=='firmware_settings_install'else
                   '본체 원본 백업을 저장하고 공개키를 설치합니다.\n'if action=='firmware_trust_install'else
                   '이 본체의 최초 신뢰 백업에서 순정 공개키를 복원해 본 도구 신뢰를 해제합니다.\n'if action=='firmware_trust_restore'else
                   '업데이터 버전만 2.00으로 설정하며 이후 수동으로 복구 패키지를 카드 업데이트합니다.\n'if action in ('usb_restore_version','ssh_restore_version')else
                   '버전 정보만 수정합니다.\n'if action=='usb_set_version'else
                   '선택한 범위의 룩 또는 셔터음을 저장하며 완료 후 안내에 따라 재시작합니다.\n')
            ssh_write=action in ('ssh_save_looks','ssh_sound_custom','ssh_sound_switch','ssh_apply_update','ssh_restore_version')
            connection='Wi-Fi / SSH' if ssh_write else 'USB'
            if ssh_write:
                target=('선택한 룩 슬롯 %d개'%len(arguments['operations']) if action=='ssh_save_looks' else
                    '버전 번호 '+arguments['source_version']+' → 2.00(버전 정보만 수정)' if action=='ssh_restore_version' else
                    {'electronic':'전자 셔터음','mechanical':'기계식 셔터음','both':'전자 및 기계식 셔터음'}.get(arguments.get('selection'),'이번 업데이트'))
            if action=='usb_restore_version':target='업데이터 버전 정보 → 2.00; 이후 수동 카드 업데이트'
            if action=='usb_set_version':target='업데이터 버전 정보 → '+arguments['target_version']
            firmware_label=(f'공식 2.01 또는 기존 3.10／{VERSION} 펌웨어' if action=='firmware_settings_install' else
                '공식 2.01 기반 연구 펌웨어' if action in ('usb_restore_version','ssh_restore_version') else '펌웨어 2.01')
            answer = W.QMessageBox.question(self, '카메라 쓰기 시작',
                scope + '대상: ' + str(target) + '\n기종이 ILCE-7CM2, '+firmware_label+'이며 배터리가 충분한지(50% 이상 권장) 확인하세요.\n'
                '작업과 리드백 중에는 전원 및 '+connection+' 연결을 유지하고 전원을 끄거나 연결을 끊지 마세요.\n전원이 충분함을 확인하고 시작할까요?',
                W.QMessageBox.Yes | W.QMessageBox.Cancel, W.QMessageBox.Cancel)
            if answer != W.QMessageBox.Yes:
                return
            arguments = dict(arguments, power_confirmed=True)
            arguments.pop('battery', None)
        if action=='ssh_save_looks':self.settings['look_ssh_work']=arguments['workspace']
        if action=='ssh_restore_version':self.settings['factory_version_work']=arguments['workspace']
        if action=='usb_restore_version':self.settings['factory_usb_version_work']=arguments['workspace']
        if action=='firmware_trust_install':
            if not self.settings.get('trust_install_work'):self.settings['trust_install_work']=arguments['workspace']
        if action in ('firmware_trust_install','firmware_trust_restore'):
            self.settings['trust_latest_work']=arguments['workspace']
        if action in ('sound_import','sound_generate','sound_volume'):self.stop_sound_preview()
        if action=='direct_looks_import':self.settings['look_direct_work']=arguments['workspace']
        for key, field in self.fields.items():
            self.settings[key] = field.text()
        write_json(data_root() / 'desktop.json', self.settings)
        self.current_job = jobs.new_job(action, arguments)
        if action=='direct_looks_import' or (action=='direct_verify' and arguments.get('workspace')==self.settings.get('look_direct_work')):
            self.settings['look_job_dir']=str(self.current_job)
            write_json(data_root()/'desktop.json',self.settings)
        self.log_offset = 0
        self.log.clear()
        self.log_toggle.setChecked(True)
        self.camera_operation = action in jobs.CAMERA_ACTIONS or action == 'driver_install'
        for button in self.buttons:
            button.setEnabled(False)
        self.look_editor.setEnabled(False)
        self.stop.setEnabled(not self.camera_operation)
        self.progress.setRange(0, 0)
        self.status.setText('실행 중: ' + action + '. 상세 로그가 계속 저장되고 있습니다.')
        self.process = QtCore.QProcess(self)
        self.process.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.insert('PYTHONUTF8', '1')
        env.insert('PYTHONIOENCODING', 'utf-8')
        self.process.setProcessEnvironment(env)
        command = jobs.worker_command(self.current_job / 'request.private.json')
        self.process.readyReadStandardOutput.connect(self.process_output)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.process.start(command[0], command[1:])
        if hasattr(self,'install_guide'):self.install_guide.refresh()
        return True

    def process_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode('utf-8', errors='replace')
        if text:
            with (self.current_job / 'process.log').open('a', encoding='utf-8') as stream:
                stream.write(text)
            self.log.appendPlainText(text.rstrip())

    def tail_log(self):
        if not self.current_job:
            return
        path = self.current_job / 'worker.log'
        if path.exists():
            with path.open('rb') as stream:
                stream.seek(self.log_offset)
                text = stream.read()
                self.log_offset = stream.tell()
            if text:
                self.log.appendPlainText(text.decode('utf-8', errors='replace').rstrip())

    def poll_job(self):
        self.tail_log()
        self.refresh_status_dot()
        if self.process is None and (self._look_displayed_pending is not None or self.look_pending_state()):self.refresh_look_controls()
        # The status file also recovers completion if Qt missed its signal.
        if self.process is not None and self.process.state() == QtCore.QProcess.NotRunning:
            self.finished(self.process.exitCode(), self.process.exitStatus())

    def refresh_status_dot(self):
        state=('running' if self.process is not None else 'error' if self.status.text().startswith('작업 중지') else
               'success' if self.progress.value()==100 else 'idle')
        if self.status_dot.property('state')!=state:
            self.status_dot.setProperty('state',state)
            self.status_dot.style().unpolish(self.status_dot);self.status_dot.style().polish(self.status_dot)

    def finished(self,code,exit_status):
        if self.process is None:return
        self.tail_log();path=self.current_job/'status.private.json'
        status=json.loads(path.read_text(encoding='utf-8'))if path.exists()else{}
        success=code==0 and status.get('phase')=='SUCCEEDED'
        action=status.get('action');result=status.get('result',{})
        if success and action in ('usb_prepare','connect'):self.settings['connection_verified']=True
        if success and action=='firmware_trust_verify':self.settings['trust_latest_work']=result['workspace']
        if success and action=='firmware_trust_install':self.remember_trust_install(result)
        if success and action in ('direct_looks_import','direct_verify')and result.get('mode')in ('install_all','look_import','slot_default'):
            self.settings['look_direct_work']=result['workspace'];self.settings.pop('look_resume_source',None)
        if success and result.get('next_baseline'):
            self.settings['ssh_update_baseline']=result['next_baseline']
        if success and action in ('firmware_build','firmware_factory_build')and result.get('baseline'):
            self.settings['ssh_update_baseline']=result['baseline']
        for key,field in self.fields.items():self.settings[key]=field.text()
        write_json(data_root()/'desktop.json',self.settings)
        waiting=success and reloadguide.required(action,result)
        sound_notice=reloadguide.sound_notice(action,result)if success else None
        message=result.get('message')or('읽기와 쓰기가 끝났습니다. 팝업 안내에 따라 카메라 전원을 완전히 껐다 켜세요.'if waiting else'작업이 완료되었습니다.')
        if not success:message='작업 중지: '+status.get('error','프로세스 비정상 종료(종료 코드 '+str(code)+')')+'. 진단 패키지를 내보내세요.'
        if not success and sys.platform=='win32'and self.driver_step_failed(action)and status.get('error_type')!='ServiceExitUnconfirmed':message+=DRIVER_HINT
        if sound_notice:message=sound_notice['status']
        if success and action in ('firmware_build','firmware_factory_build')and result.get('signed'):
            message='펌웨어가 생성되었습니다: '+result['candidate']+'. SD 카드에는 이 BODYDATA.DAT 파일만 있으면 됩니다.'
        self.status.setText(message)
        if success and action in ('sound_import','sound_volume'):
            self.sound_preview_status.setText('PC 사운드 준비 완료 · 볼륨 조절 %+.0f dB · 미리 듣기 또는 저장 가능'%result.get('volume_gain_db',0))
        self.progress.setRange(0,100);self.progress.setValue(100 if success else 0)
        for button in self.buttons:button.setEnabled(True)
        self.stop.setEnabled(False);self.process.deleteLater();self.process=None
        self.refresh_status_dot()
        if success and action in ('direct_looks_import','direct_verify')and result.get('mode')in ('install_all','look_import','slot_default')and result.get('phase')in ('COMPLETED','AWAITING_RELOAD','LOADED','COMPLETE'):
            self.look_editor.set_operations([])
        self.refresh_look_controls();self.refresh_factory_controls();self.refresh_trust_controls()
        self.install_guide.finished(status,success);self.install_guide.refresh()
        driver_notice=connectionguide.completion(action,result)if success else None
        if driver_notice:self.status.setText(driver_notice[0]);W.QMessageBox.information(self,*driver_notice)
        elif success and action=='firmware_settings_install':
            self.status.setText('플래싱 전 설정이 저장되었습니다. USB를 뽑고 전원을 켠 상태로 바로 수동 카드 업데이트를 진행하세요.')
            W.QMessageBox.information(self,'플래싱 전 설정 저장 완료',reloadguide.PREFLASH_SETTINGS)
        elif not success and status.get('error_type')=='ServiceExitUnconfirmed':
            W.QMessageBox.warning(self,'드라이버 단계 중지: 서비스 모드 종료 미확인',status.get('error','로그를 보존하세요.'))
        elif sound_notice:W.QMessageBox.information(self,sound_notice['title'],sound_notice['text'])
        elif action=='usb_stability':
            if success:W.QMessageBox.information(self,'USB 읽기 전용 검사 통과',result.get('note','읽기 전용 전송 검사를 완료했으며 카메라에는 쓰지 않았습니다.'))
            else:W.QMessageBox.warning(self,'USB 연결 검사 미완료',status.get('error','로그를 확인하고 케이블을 교체한 뒤 다시 테스트하세요.'))
        elif waiting:self.show_reload_guide(mode=action if action and action.startswith('sound_')else result.get('mode'))


    def process_error(self, error):
        if self.process and error == QtCore.QProcess.FailedToStart:
            self.log.appendPlainText(self.process.errorString())
            self.finished(-1, None)

    def open_job(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.current_job or data_root())))

    def export_logs(self):
        job=self.current_job
        if not job:
            request=W.QFileDialog.getOpenFileName(self,'기존 작업 기록 선택',
                str(data_root()/'runs'),'작업 기록 (request.private.json)')[0]
            if not request:return
            job=Path(request).parent
        path = W.QFileDialog.getSaveFileName(self, '진단 패키지 내보내기', 'a7c2-diagnostics.zip', 'ZIP (*.zip)')[0]
        if path:
            try:
                jobs.export_support(job, path)
            except Exception as exc:
                W.QMessageBox.warning(self, '내보내기 실패', str(exc))

    def cancel_offline(self):
        if self.process and not self.camera_operation:
            self.process.terminate()

    def closeEvent(self, event):
        if self.process:
            W.QMessageBox.information(self, '작업이 아직 실행 중입니다', '현재 작업이 끝난 뒤에 닫아 주세요. 카메라에 쓰는 동안에는 프로그램을 종료하거나 케이블을 뽑지 마세요.')
            event.ignore()
        else:
            event.accept()


def main():
    app = W.QApplication.instance() or W.QApplication(sys.argv)
    if '--smoke-test' in sys.argv and sys.platform == 'win32':
        # Qt's headless test platform does not enumerate Windows system fonts.
        import os
        for name in ('malgun.ttf', 'msyh.ttc'):
            font = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / name
            if font.is_file():
                QtGui.QFontDatabase.addApplicationFont(str(font))
    app.setWindowIcon(QtGui.QIcon(asset('mark.png')))
    app.setApplicationName('A7C2Tools')
    app.setOrganizationName('QAQLeonard')
    if '--smoke-test' not in sys.argv and not require_consent():
        return 0
    window = Window()
    window.show()
    if '--smoke-test'in sys.argv:
        for key in window.page_widgets:
            window.select_page(key);app.processEvents()
        window.select_page('install');QtCore.QTimer.singleShot(800,app.quit)
    return app.exec()
