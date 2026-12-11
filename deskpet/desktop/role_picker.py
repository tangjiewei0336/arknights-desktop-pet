"""Choose a desktop pet from a scrollable portrait grid."""
from threading import Event

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QThreadPool, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout,
)

from deskpet import SUPPORT_GROUP
from deskpet.animation.portraits import portrait
from deskpet.animation.role_assets import (
    PackError, copied_archive, download_role_pack, pack_directory, prepare_role, role_available,
)
from deskpet.animation.roster import ROSTER


CARD = QSize(120, 145)
ACCENT = QColor("#83e8d6")
TEXT = QColor("#e9f2f6")
PACK_ACTION = Qt.UserRole + 1


class RolePackTask(QObject):
    """在工作线程依次安装所需的角色包。"""

    role_started = Signal(int, str)
    progress = Signal(int)
    finished = Signal(str, str)

    def __init__(self, roles, *, selected, from_disk):
        super().__init__()
        self.roles = roles
        self.selected = selected
        self.from_disk = from_disk
        self.cancelled = Event()
        self.percent = -1

    def report(self, received, total):
        percent = min(100, 100 * received // total) if total else -1
        if percent != self.percent:
            self.percent = percent
            self.progress.emit(percent)

    def run(self):
        for number, role in enumerate(self.roles, 1):
            if self.cancelled.is_set():
                return
            self.percent = -1
            self.role_started.emit(number, role)
            try:
                if self.from_disk:
                    if not prepare_role(role, cancelled=self.cancelled.is_set):
                        raise PackError("未找到已复制的资源包")
                elif not role_available(role):
                    download_role_pack(role, progress=self.report, cancelled=self.cancelled.is_set)
                if not role_available(role):
                    raise PackError("资源包未安装成功")
            except (OSError, PackError) as error:
                if not self.cancelled.is_set():
                    self.finished.emit(role, str(error) or "无法安装资源包")
                return
        if not self.cancelled.is_set():
            self.finished.emit("", "")


class RoleTile(QStyledItemDelegate):
    def sizeHint(self, option, index):
        """返回头像卡片在角色选择网格中的尺寸。"""
        return CARD

    def paint(self, painter, option, index):
        """绘制卡片的角色头像、名称以及悬浮或选中的状态。"""
        painter.save()
        painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        card = QRectF(option.rect).adjusted(4, 4, -4, -4)
        active = bool(index.data(Qt.UserRole))
        focused = bool(option.state & QStyle.State_Selected)
        hovered = bool(option.state & QStyle.State_MouseOver)
        painter.setPen(QPen(ACCENT if active or focused else QColor("#3e5664"), 1.5))
        painter.setBrush(QColor("#284655" if focused or hovered else "#1e303b"))
        painter.drawRoundedRect(card, 12, 12)

        avatar = QRectF(card.center().x() - 34, card.top() + 7, 68, 68)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#314e5e" if active else "#273e4c"))
        painter.drawRoundedRect(avatar, 17, 17)
        image = index.data(Qt.DecorationRole)
        name = index.data(Qt.DisplayRole)
        if image and not image.isNull():
            painter.drawPixmap(avatar.toRect().adjusted(2, 2, -2, -2), image)
        else:
            painter.setPen(TEXT)
            painter.drawText(avatar, Qt.AlignCenter, name[:1])
        if active:
            badge = QRectF(card.right() - 23, card.top() + 7, 15, 15)
            painter.setPen(Qt.NoPen)
            painter.setBrush(ACCENT)
            painter.drawEllipse(badge)
            painter.setPen(QColor("#142f36"))
            painter.drawText(badge, Qt.AlignCenter, "✓")

        painter.setPen(ACCENT if active else TEXT)
        painter.setFont(option.font)
        caption = QRectF(card.left() + 4, avatar.bottom() + 4, card.width() - 8, 38)
        if painter.fontMetrics().horizontalAdvance(name) > caption.width():
            name = name.replace("（", "\n（", 1)
        painter.drawText(caption, Qt.AlignCenter | Qt.TextWordWrap, name)
        action = index.data(PACK_ACTION)
        if action:
            painter.setPen(ACCENT)
            action_font = QFont(option.font)
            action_font.setPixelSize(12)
            painter.setFont(action_font)
            status = QRectF(card.left() + 4, caption.bottom(), card.width() - 8, 19)
            painter.drawText(status, Qt.AlignCenter, action)
        painter.restore()


class RolePicker(QDialog):
    def __init__(self, current, screen_area, parent=None):
        """在目标显示屏上建立角色选择对话框，并预选当前角色。"""
        super().__init__(parent)
        self.role = None
        self.current = current
        self.task = None
        self.retry_role = None
        self.setWindowTitle("明日方舟桌宠")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog {background: #14242e;}
            QLabel, QListWidget {color: #e9f2f6;}
            QListWidget {background: transparent; border: none; outline: none;}
            QPushButton {background: #253d4b; color: #e9f2f6; border: 1px solid #527380;
                         border-radius: 5px; padding: 5px 9px;}
            QPushButton:hover {background: #355766;}
            QPushButton:disabled {color: #7e9aa8;}
            QScrollBar:vertical {background: transparent; width: 8px;}
            QScrollBar::handle:vertical {background: #527380; border-radius: 4px; min-height: 24px;}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height: 0;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        title = QLabel("切换干员")
        font = title.font()
        font.setPixelSize(21)
        font.setBold(True)
        title.setFont(font)
        self.download_all = QPushButton("一键下载全部")
        self.download_all.setAutoDefault(False)
        self.download_all.clicked.connect(lambda: self.start_task())
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.download_all)
        layout.addLayout(header)

        self.roles = QListWidget()
        self.roles.setAccessibleName("可切换的干员")
        self.roles.setViewMode(QListView.IconMode)
        self.roles.setMovement(QListView.Static)
        self.roles.setResizeMode(QListView.Adjust)
        self.roles.setGridSize(CARD)
        self.roles.setUniformItemSizes(True)
        self.roles.setMouseTracking(True)
        self.roles.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.roles.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.roles.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.roles.setItemDelegate(RoleTile(self.roles))
        for name in ROSTER:
            item = QListWidgetItem(name, self.roles)
            item.setData(Qt.UserRole, name == current)
            if name == current:
                self.roles.setCurrentItem(item)
        self.roles.itemClicked.connect(self.choose)
        self.roles.itemActivated.connect(self.choose)
        for key in (Qt.Key_Return, Qt.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda: self.choose(self.roles.currentItem()))
        layout.addWidget(self.roles, 1)

        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.message.setWordWrap(True)
        self.message.hide()
        layout.addWidget(self.message)

        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName("角色资源下载进度")
        self.progress_bar.hide()
        layout.addWidget(self.progress_bar)

        actions = QHBoxLayout()
        self.folder = QPushButton("打开资源文件夹")
        self.folder.clicked.connect(self.open_pack_directory)
        self.refresh = QPushButton("刷新资源")
        self.refresh.clicked.connect(self.refresh_packs)
        self.retry = QPushButton("从 GitHub 下载")
        self.retry.clicked.connect(self.retry_online)
        self.retry.hide()
        for button in (self.folder, self.refresh, self.retry):
            button.setAutoDefault(False)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.finished.connect(self.stop_task)
        QApplication.instance().aboutToQuit.connect(self.stop_task)

        self.refresh_packs()
        self.roles.setFocus()

        columns = min(6, max(1, (screen_area.width() - 60) // CARD.width()))
        rows = (len(ROSTER) + columns - 1) // columns
        self.resize(columns * CARD.width() + 40,
                    min(rows * CARD.height() + 98, screen_area.height() - 70))
        self.move(screen_area.center() - self.rect().center())

    def showEvent(self, event):
        """打开角色列表后将当前选中的头像滚动到可见区域。"""
        super().showEvent(event)
        self.roles.scrollToItem(self.roles.currentItem(), QAbstractItemView.EnsureVisible)

    def choose(self, item):
        """立即切换到已安装角色，为其余角色准备资源包。"""
        if item is None or self.role is not None or self.task is not None:
            return
        name = item.text()
        if role_available(name):
            self.role = name
            self.accept()
        else:
            self.start_task(name, from_disk=copied_archive(name) is not None)

    @Slot()
    def refresh_packs(self):
        """刷新已安装角色和用户手动复制的资源包。"""
        missing = False
        for row in range(self.roles.count()):
            item = self.roles.item(row)
            role = item.text()
            installed = role_available(role)
            action = ""
            if not installed:
                missing = True
                action = "导入资源" if copied_archive(role) else "下载资源"
            item.setData(PACK_ACTION, action)
            item.setData(Qt.DecorationRole, portrait(role))
            item.setData(Qt.AccessibleDescriptionRole, "当前干员" if role == self.current else action or "已安装")
        self.download_all.setEnabled(missing and self.task is None)

    @Slot()
    def open_pack_directory(self):
        """打开用户可以放入已打包 ZIP 的目录。"""
        directory = pack_directory()
        try:
            directory.mkdir(parents=True, exist_ok=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory))):
                self.show_message("将角色资源包 ZIP 复制到此文件夹，然后点击「刷新资源」。")
                return
        except OSError:
            pass
        self.show_message(f"无法打开资源文件夹。可手动打开：{directory}")

    def show_message(self, message):
        self.message.setText(message)
        self.message.setVisible(bool(message))

    def start_task(self, role=None, *, from_disk=False):
        """安装指定干员或在后台依次下载全部缺少的干员。"""
        if self.task is not None or self.role is not None:
            return
        roles = (role,) if role is not None else tuple(name for name in ROSTER if not role_available(name))
        if not roles:
            self.refresh_packs()
            self.show_message("全部干员资源已安装。")
            return
        self.retry_role = None
        self.retry.hide()
        self.task = RolePackTask(roles, selected=role, from_disk=from_disk)
        self.task.role_started.connect(self.show_task_role, Qt.QueuedConnection)
        self.task.progress.connect(self.update_progress, Qt.QueuedConnection)
        self.task.finished.connect(self.finish_task, Qt.QueuedConnection)
        self.roles.setEnabled(False)
        self.refresh.setEnabled(False)
        self.folder.setEnabled(False)
        self.download_all.setEnabled(False)
        self.show_message("正在准备资源包…")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.show()
        QThreadPool.globalInstance().start(self.task.run)

    @Slot(int, str)
    def show_task_role(self, number, role):
        if self.task is None:
            return
        action = "导入" if self.task.from_disk else "下载"
        progress = f"（{number}/{len(self.task.roles)}）" if self.task.selected is None else ""
        self.show_message(f"正在{action} {role} 的资源包{progress}…")
        self.progress_bar.setRange(0, 0)

    @Slot(int)
    def update_progress(self, percent):
        if self.task is not None:
            self.progress_bar.setRange(0, 0 if percent < 0 else 100)
            if percent >= 0:
                self.progress_bar.setValue(percent)

    @Slot(str, str)
    def finish_task(self, failed_role, error):
        task, self.task = self.task, None
        if task is None:
            return
        if not error and task.selected is not None:
            self.role = task.selected
            self.accept()
            return
        self.progress_bar.hide()
        self.roles.setEnabled(True)
        self.refresh.setEnabled(True)
        self.folder.setEnabled(True)
        self.refresh_packs()
        self.roles.setFocus()
        if not error:
            self.show_message("全部干员资源已安装。")
        elif task.from_disk:
            self.show_message(f"{failed_role} 资源包导入失败。{error}。可点击干员重试。")
            self.retry_role = failed_role
            self.retry.show()
        else:
            self.show_message(f"{failed_role} 资源包下载失败。{error}。"
                              f"请检查 VPN 连接，或前往 QQ 群 {SUPPORT_GROUP} 下载。")

    @Slot()
    def retry_online(self):
        if self.retry_role is not None and self.task is None:
            self.start_task(self.retry_role, from_disk=False)

    @Slot()
    def stop_task(self):
        if self.task is not None:
            self.task.cancelled.set()
            self.task = None
