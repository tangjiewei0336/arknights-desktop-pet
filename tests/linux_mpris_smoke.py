"""Check media commands against two players on a private Linux session bus."""
from pathlib import Path
import subprocess
import sys


def fake_players():
    """启动用于媒体键冒烟测试的模拟 MPRIS 播放器。"""
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    player_interface = "org.mpris.MediaPlayer2.Player"

    class Player(dbus.service.Object):
        def __init__(self, name, status):
            """以给定名称和播放状态将模拟播放器注册到会话总线。"""
            self.name, self.status = name, status
            bus_name = dbus.service.BusName("org.mpris.MediaPlayer2." + name, dbus.SessionBus(private=True))
            super().__init__(bus_name, "/org/mpris/MediaPlayer2")

        @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="ss", out_signature="v")
        def Get(self, interface, key):
            """返回测试所需的播放状态或控制能力属性。"""
            assert interface == player_interface
            if key == "PlaybackStatus":
                return self.status
            return dbus.Boolean(key != "CanGoNext" or self.name == "alpha")

        @dbus.service.method(player_interface)
        def Previous(self):
            """记录模拟播放器收到的上一首指令。"""
            print(self.name, "Previous", flush=True)

        @dbus.service.method(player_interface)
        def PlayPause(self):
            """记录播放暂停指令，并切换模拟播放器的播放状态。"""
            self.status = "Paused" if self.status == "Playing" else "Playing"
            print(self.name, "PlayPause", flush=True)

        @dbus.service.method(player_interface)
        def Next(self):
            """记录模拟播放器收到的下一首指令。"""
            print(self.name, "Next", flush=True)

    players = [Player("alpha", "Paused"), Player("beta", "Playing")]
    print("ready", flush=True)
    GLib.MainLoop().run()


def check():
    """验证 D-Bus 媒体键能选择合适的播放器并派发三种操作。"""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from PySide6.QtCore import QCoreApplication
    from deskpet.desktop.media_controls import LinuxMediaControls, mpris_command

    app = QCoreApplication([])
    assert "MPRIS" in mpris_command(1)[1]
    service = subprocess.Popen(["/usr/bin/python3", __file__, "--players"], text=True, stdout=subprocess.PIPE)
    try:
        assert service.stdout.readline().strip() == "ready"
        dispatcher = LinuxMediaControls(app)
        for index in (0, 1, 1, 2):
            dispatcher.send(index)
        assert dispatcher.pool.waitForDone(8000)
        expected = ["beta Previous", "beta PlayPause", "beta PlayPause", "alpha Next"]
        assert [service.stdout.readline().strip() for _ in expected] == expected
    finally:
        service.terminate()
        service.wait(timeout=5)
    print("MPRIS Previous, PlayPause and Next passed on an isolated session bus.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--players"]:
        fake_players()
    elif sys.argv[1:] == ["--private-bus"]:
        check()
    else:
        subprocess.run(["dbus-run-session", "--", sys.executable, __file__, "--private-bus"], check=True, timeout=20)
