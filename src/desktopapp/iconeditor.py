"""Edit embedded artwork in a new .a7look; never change fitted coefficients."""
from pathlib import Path
from PySide6 import QtCore,QtGui,QtWidgets as W


class MenuIconDialog(W.QDialog):
    def __init__(self,source,parent=None):
        super().__init__(parent)
        from looktool import lookfile
        self.source=Path(source);self.output=None
        from looktool import looklabels
        document=lookfile.read(source)
        row=looklabels.lookup(document['name'])
        self.full_name=looklabels.full_name(document['name'])
        self.icon=document.get('menu_icon')
        if self.icon is None and row:
            from looktool import iconfile
            try:self.icon=iconfile.from_text(row['icon_text'])
            except (ValueError,OSError):pass
        self.setWindowTitle('A7Look 메뉴 아이콘');self.resize(540,350)
        box=W.QVBoxLayout(self)
        intro=W.QLabel('아이콘은 .a7look 파일과 함께 저장되며 원본 파일과 색상 파라미터는 유지됩니다.\n카메라 내 API／SSH 또는 펌웨어 생성에 사용할 수 있으며 가로／세로 메뉴에 함께 적용됩니다.')
        intro.setWordWrap(True);box.addWidget(intro)
        form=W.QHBoxLayout();box.addLayout(form)
        self.text=W.QLineEdit();self.text.setMaxLength(4);self.text.setPlaceholderText('약어: 영문·숫자·한글 1–4자')
        self.text.setText(self.icon.get('label','') if self.icon else row['icon_text'] if row else '')
        form.addWidget(self.text)
        generate=W.QPushButton('약어 아이콘 생성');generate.clicked.connect(self.generate);form.addWidget(generate)
        self.preview=W.QLabel();self.preview.setAlignment(QtCore.Qt.AlignCenter);self.preview.setMinimumHeight(95);box.addWidget(self.preview)
        note=W.QLabel('리소스 미리 보기(기본 테두리와 슬롯 번호 제외). PNG는 26×19 픽셀 투명 또는 흑백 이미지를 사용하세요.\n크기, 선택 상태 및 가로·세로 리소스는 적용 시 자동 생성되며 실제 뷰파인더／재생은 별도 확인이 필요합니다.')
        note.setWordWrap(True);box.addWidget(note)
        actions=W.QHBoxLayout();box.addLayout(actions)
        png=W.QPushButton('PNG 가져오기…');png.clicked.connect(self.choose_png);actions.addWidget(png)
        remove=W.QPushButton('내장 아이콘 제거');remove.clicked.connect(self.remove_icon);actions.addWidget(remove);actions.addStretch()
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Save|W.QDialogButtonBox.Cancel)
        buttons.button(W.QDialogButtonBox.Save).setText('A7Look 다른 이름으로 저장…')
        buttons.accepted.connect(self.save);buttons.rejected.connect(self.reject);box.addWidget(buttons)
        self.show_icon()

    def show_icon(self):
        from looktool import iconfile
        if self.icon is None:self.preview.clear();self.preview.setText('아이콘 미포함');return
        pixels=iconfile.mask(self.icon)
        image=QtGui.QImage(pixels,26,19,26,QtGui.QImage.Format_Grayscale8).copy()
        self.preview.setPixmap(QtGui.QPixmap.fromImage(image).scaled(104,76,QtCore.Qt.KeepAspectRatio,QtCore.Qt.FastTransformation))

    def generate(self):
        from looktool import iconfile
        try:self.icon=iconfile.from_text(self.text.text().strip());self.show_icon()
        except (OSError,ValueError) as exc:W.QMessageBox.warning(self,'아이콘을 생성할 수 없습니다',str(exc))

    def choose_png(self):
        from looktool import iconfile
        path=W.QFileDialog.getOpenFileName(self,'26×19 PNG 이미지 선택',str(self.source.parent),'PNG (*.png)')[0]
        if not path:return
        try:self.icon=iconfile.from_png(path);self.show_icon()
        except (OSError,ValueError) as exc:W.QMessageBox.warning(self,'아이콘을 가져올 수 없습니다',str(exc))

    def remove_icon(self):self.icon=None;self.show_icon()

    def save(self):
        from looktool import iconfile
        suggested=self.source.with_name(self.source.stem+'-menu.a7look')
        path=W.QFileDialog.getSaveFileName(self,'아이콘이 포함된 A7Look 저장',str(suggested),'A7Look (*.a7look)')[0]
        if not path:return
        if Path(path).suffix.lower()!='.a7look':path+='.a7look'
        try:iconfile.save_copy(self.source,path,self.icon,name=self.full_name)
        except (OSError,ValueError) as exc:W.QMessageBox.warning(self,'파일을 저장하지 못했습니다',str(exc));return
        self.output=path;self.accept()
