import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu

from deskpet.animation.roster import ROSTER
from pet import Amiya


class LoginMenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """创建菜单、角色选择器和设置测试共用的 Qt 应用。"""
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        """将桌宠配置替换为独立的临时设置文件。"""
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.settings = QSettings(str(Path(temp) / "profile.ini"), QSettings.IniFormat)
        self.enterContext(patch("pet.QSettings", return_value=self.settings))

    def pet(self, **options):
        """创建桌宠测试角色，停止其自动计时并登记清理。"""
        pet = Amiya(**options)
        pet.timer.stop()
        self.addCleanup(lambda: pet.rig.close())
        self.addCleanup(pet.close)
        return pet

    def with_menu(self, pet, select):
        """在模拟右键菜单里执行测试选项回调。"""
        class Menu(QMenu):
            def exec(self, pos):
                """将菜单项按文本索引后交给测试回调处理。"""
                select({action.text(): action for action in self.actions()})
        with patch("pet.QMenu", Menu):
            pet.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Mouse, QPoint(), QPoint()))

    @staticmethod
    def items(action):
        """按显示文本建立子菜单的菜单项映射。"""
        return {item.text(): item for item in action.menu().actions()}

    def test_wanqing_from_menu_is_restored_for_owner_only(self):
        """验证本机角色切到万顷后可以恢复，远端访客沿用自己的角色。"""
        self.settings.setValue("role", "已经移除的干员")
        home = self.pet()
        self.assertEqual(home.rig.name, "阿米娅")
        def choose(actions):
            """从设置子菜单打开角色选择窗口。"""
            settings = self.items(actions["设置"])
            settings["切换干员…"].trigger()
        self.with_menu(home, choose)
        picker = home.role_picker
        self.addCleanup(lambda: home.role_picker and home.role_picker.close())
        self.assertTrue(home.menu_open)
        self.app.processEvents()
        roles = picker.roles
        self.assertEqual(roles.count(), len(ROSTER))
        self.assertEqual(roles.currentItem().text(), "阿米娅")
        for row in range(roles.count()):
            item = roles.item(row)
            self.assertFalse(item.data(Qt.DecorationRole).isNull(), item.text())
        choice = roles.findItems("万顷", Qt.MatchExactly)[0]
        roles.scrollToItem(choice)
        QTest.mouseClick(roles.viewport(), Qt.LeftButton, pos=roles.visualItemRect(choice).center())
        self.assertIsNone(home.role_picker)
        self.assertFalse(home.menu_open)
        self.assertEqual(home.windowTitle(), "万顷")
        self.assertEqual(self.pet().rig.name, "万顷")
        visitor = self.pet(role="塞雷娅", owner="访客")
        self.assertEqual(visitor.rig.name, "塞雷娅")
        def check_guest(actions):
            """检查访客菜单只有允许的动作且不出现设置子菜单。"""
            self.assertEqual(set(actions), {"坐下休息", "后空翻", "送回主人身边"})
            self.assertFalse(any(action.menu() for action in actions.values()))
        self.with_menu(visitor, check_guest)
        self.assertEqual(self.settings.value("role"), "万顷")

    def test_dance_choice_can_be_set_before_playback(self):
        """验证尚未开启系统音频采集时也能选择固定舞步。"""
        home = self.pet()
        def choose(actions):
            """检查当前舞步选择，并在菜单中切换到背身踏拍。"""
            settings = self.items(actions["设置"])
            moves = self.items(settings["舞步"])
            self.assertTrue(moves["自动编舞"].isChecked())
            moves["背身踏拍"].trigger()
            self.assertFalse(moves["自动编舞"].isChecked())
        self.with_menu(home, choose)
        self.assertEqual(home.dance_choice, "背身踏拍")
        self.assertIsNone(home.music)

    def test_role_picker_cancel_and_confirm_with_keyboard(self):
        """验证用键盘取消或确认角色选择时得到相应结果。"""
        home = self.pet(role="阿米娅")
        self.addCleanup(lambda: home.role_picker and home.role_picker.close())
        home.show_role_picker()
        self.app.processEvents()
        QTest.keyClick(home.role_picker.roles, Qt.Key_Escape)
        self.assertIsNone(home.role_picker)
        self.assertEqual(home.rig.name, "阿米娅")

        home.show_role_picker()
        self.app.processEvents()
        roles = home.role_picker.roles
        QTest.keyClick(roles, Qt.Key_Right)
        name = roles.currentItem().text()
        self.assertNotEqual(name, "阿米娅")
        QTest.keyClick(roles, Qt.Key_Return)
        self.assertIsNone(home.role_picker)
        self.assertEqual(home.rig.name, name)

    def test_each_menu_reads_registration_and_toggles_it(self):
        """验证每次打开菜单都会读取真实注册状态，切换时提交相反的值。"""
        home = self.pet()
        for enabled in (False, True):
            with (self.subTest(enabled=enabled),
                  patch("pet.autostart.is_enabled", return_value=enabled),
                  patch("pet.autostart.set_enabled") as update):
                def toggle(actions):
                    """核对开机启动菜单的勾选状态，再触发切换。"""
                    action = self.items(actions["设置"])["开机启动"]
                    self.assertEqual(action.isChecked(), enabled)
                    action.trigger()
                self.with_menu(home, toggle)
                update.assert_called_once_with(not enabled)

    def test_window_seating_switch_is_shared_and_survives_restart(self):
        """验证窗沿开关由本机和访客共享，重新创建角色后仍能恢复。"""
        home = self.pet()
        visitor = self.pet(owner="访客")
        host = SimpleNamespace(home=home, visitor_pets=(visitor,))
        visitor.desktop = host
        self.assertTrue(home.window_seating_enabled)
        def toggle(actions):
            """核对动作菜单和设置子菜单的结构，并关闭窗沿入座。"""
            self.assertEqual({label for label, action in actions.items() if action.menu()}, {"设置"})
            settings = self.items(actions["设置"])
            self.assertNotIn("允许坐上窗沿", actions)
            self.assertTrue({"坐下休息", "后空翻", "随音乐起舞", "退出桌宠"} <= actions.keys())
            action = settings["允许坐上窗沿"]
            self.assertTrue(action.isChecked())
            action.trigger()
        home.desktop = host
        host.add_recall_action = host.add_network_settings = host.add_local_visits_action = Mock()
        host.nearby_contact_partner = Mock(return_value=None)
        host.gesture_available = Mock(return_value=False)
        visitor.mode = "perch"
        with (patch.object(home, "clear_window_highlight") as home_clear,
              patch.object(visitor, "clear_window_highlight") as guest_clear,
              patch.object(visitor, "start_window_descent") as descend):
            self.with_menu(home, toggle)
            home_clear.assert_called_once()
            guest_clear.assert_called_once()
            descend.assert_called_once()
        self.assertFalse(home.window_seating_enabled)
        self.assertFalse(visitor.window_seating_enabled)
        restarted = self.pet()
        self.assertFalse(restarted.window_seating_enabled)
        self.with_menu(restarted, lambda actions: self.items(actions["设置"])["允许坐上窗沿"].trigger())
        self.assertTrue(self.pet().window_seating_enabled)
