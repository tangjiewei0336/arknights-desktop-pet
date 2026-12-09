import getpass
import random
import sys
import time
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtGui import QCursor, QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QLineEdit, QMenu, QMessageBox, QPushButton, QSystemTrayIcon, QToolTip

from deskpet import ROOT
from deskpet.animation.actions import ACTION_HANDLERS
from deskpet.animation.duet import Duet
from deskpet.animation.policy import ActionReceipt, GESTURES, MAX_POLICY_BYTES, PAIR_ACTIONS, PolicyRunner, validate_policy
from deskpet.animation.policy_source import load_policy_source
from deskpet.animation.roster import ROSTER
from deskpet.desktop.displays import display_distance, display_neighbor
from deskpet.network.file_courier import FileCourier
from deskpet.network.lan import Roaming, clean_name


class RecallButton(QPushButton):
    def __init__(self, icon, recall):
        super().__init__("召回我的桌宠")
        self.recall = recall
        self.setWindowTitle("明日方舟桌宠 · 正在串门")
        self.setWindowIcon(icon)
        self.setMinimumSize(180, 54)
        self.clicked.connect(lambda: self.recall())

    def closeEvent(self, event):
        self.recall()
        super().closeEvent(event)


class RoamingDesktop:
    def __init__(self, home, *, identity_directory=None):
        self.home = home
        self.settings = home.settings
        try:
            account = clean_name(getpass.getuser())
        except (KeyError, OSError, ImportError):
            account = ""
        name = clean_name(self.settings.value("lan/name", "")) or account or "桌宠主人"
        if identity_directory is None:
            data = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
            identity_directory = Path(data) / "ArknightsDesktopPet"
        self.net = Roaming(name, home, identity_directory=identity_directory)
        self.net.role = home.rig.name
        self.guests = {}
        self.local_guests = {}
        self.net.local_visitor_count = lambda: len(self.local_guests)
        self.local_visit_timer = QTimer(home)
        self.local_visit_timer.setInterval(1000)
        self.local_visit_timer.timeout.connect(self.local_visit_tick)
        self.next_local_visit = 0.
        self.duet = None
        self.duet_traveller = None
        self.pair_contact = None
        self.gesture_action = None
        self.policy_runner = None
        self.policy_status = "idle"
        self.policy_timer = QTimer(home)
        self.policy_timer.setInterval(16)
        self.policy_timer.timeout.connect(self.advance_policy)
        self.net.awayChanged.connect(self.away_changed)
        self.net.courierReturning.connect(self.courier_returning)
        self.net.visitorArrived.connect(self.arrive)
        self.net.visitorLeft.connect(self.depart)
        self.net.visitorRenamed.connect(self.rename_guest)
        home.wallHit.connect(lambda direction: self.net.wall(direction, home.rig.name, home.size_percent,
                                                              **self.walk_pose(home, direction))
                             if not home.rig.carrying and not self.files.sender_busy() else None)
        self.leaving = set()
        home.interactionStarted.connect(self.cancel_departure)
        home.interactionStarted.connect(lambda: self.drop_duet(home))
        home.interactionStarted.connect(lambda: self.interrupt_actions(home))
        home.desktop = self
        self.files = FileCourier(self)
        if self.settings.value("localVisitsEnabled", False, type=bool):
            self.local_visit_timer.start()
        self.outbound_delivery = ""
        self.courier_wait = QTimer(home)
        self.courier_wait.setSingleShot(True)
        self.courier_wait.setInterval(6000)
        self.courier_wait.timeout.connect(self.net.recall)
        home.walkedOut.connect(self.courier_exited)
        icon = QIcon(str(ROOT / "packaging" / "Amiya.ico"))
        self.tray = QSystemTrayIcon(icon, home)
        self.tray_menu = QMenu()
        self.tray_recall = self.add_recall_action(self.tray_menu)
        self.tray_settings = self.tray_menu.addMenu("设置")
        self.tray_menu.addAction("退出桌宠", QApplication.quit)
        self.tray_menu.aboutToShow.connect(self.tray_actions)
        self.tray_actions()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.setToolTip("明日方舟桌宠")
        self.tray.show()
        self.recall_button = None
        self.tray_watch = None
        if sys.platform.startswith("linux"):
            self.recall_button = RecallButton(icon, self.recall_home)
            self.tray_watch = QTimer(home)
            self.tray_watch.setInterval(1500)
            self.tray_watch.timeout.connect(self.sync_recall_button)
        if self.settings.value("lan/enabled", False, type=bool):
            self.set_enabled(True)

    def add_network_settings(self, menu, *, settings_menu=None):
        toggle = menu.addAction("开启局域网穿屏")
        toggle.setCheckable(True)
        toggle.setChecked(bool(self.net.identity))
        toggle.triggered.connect(self.set_enabled)
        rename = menu.addAction("修改我的名字…")
        rename.triggered.connect(self.edit_name)
        if self.net.identity:
            menu.addAction(f"已发现 {len(self.net.destinations())} 台电脑").setEnabled(False)
        self.files.add_trust_menu(settings_menu if settings_menu is not None else menu)

    def add_recall_action(self, menu):
        recall = menu.addAction("召回我的桌宠")
        recall.triggered.connect(self.recall_home)
        return recall

    def recall_home(self):
        self.interrupt_actions(self.home)
        if self.net.active:
            self.net.recall()
            return
        self.net.recall()  # Cancel any pending departure before repositioning.
        self.drop_duet(self.home)
        self.home.enter_screen(0)

    def tray_actions(self):
        self.tray_settings.clear()
        self.add_network_settings(self.tray_settings)
        self.add_local_visits_action(self.tray_settings)
        self.home.add_window_seating_action(self.tray_settings)
        self.home.add_autostart_action(self.tray_settings)

    @property
    def visitor_pets(self):
        return (*self.guests.values(), *self.local_guests)

    def add_local_visits_action(self, menu):
        action = menu.addAction("单机随机串门")
        action.setCheckable(True)
        action.setChecked(self.local_visit_timer.isActive())
        action.toggled.connect(self.set_local_visits)

    def set_local_visits(self, enabled):
        self.settings.setValue("localVisitsEnabled", enabled)
        if enabled:
            self.next_local_visit = 0.
            self.local_visit_timer.start()
        else:
            self.local_visit_timer.stop()
            for guest in tuple(self.local_guests):
                self.end_local_visit(guest)

    def local_visit_tick(self):
        if not self.local_visit_timer.isActive():
            return
        now = time.monotonic()
        for guest, deadline in tuple(self.local_guests.items()):
            if (now >= deadline and guest.mode in ("walk", "hover")
                    and not (guest.menu_open or guest.file_drag_over or guest.file_press is not None)
                    and not any(item.pet is guest for item in self.files.parcels)):
                self.end_local_visit(guest)
        if (now < self.next_local_visit or not self.home.isVisible() or self.home.menu_open
                or self.home.portal or self.home.mode in ("enter", "exit", "cross") or not self.net.has_visitor_room()):
            return
        self.next_local_visit = now + random.uniform(45., 90.)
        present = {self.home.rig.name, *(pet.rig.name for pet in self.visitor_pets)}
        choices = [name for name in ROSTER if name not in present]
        if not choices:
            return
        role = random.choice(choices)
        try:
            guest = type(self.home)(role=role, size=self.home.size_percent, owner=role)
        except (RuntimeError, OSError) as error:
            print(f"无法创建单机访客 {role}：{error}", file=sys.stderr)
            return
        guest.local_guest = True
        guest.desktop = self
        self.local_guests[guest] = now + random.uniform(90., 180.)
        guest.sendHome.connect(lambda: self.end_local_visit(guest))
        guest.interactionStarted.connect(lambda: self.drop_duet(guest))
        guest.interactionStarted.connect(lambda: self.interrupt_actions(guest))
        guest.enter_screen(random.choice((-1, 1)), screen=self.home.display)

    def end_local_visit(self, guest):
        if guest not in self.local_guests or guest.mode == "exit" or guest.exit_after_rise is not None:
            return
        self.interrupt_actions(guest)
        self.drop_duet(guest)
        guest.setAcceptDrops(False)
        self.files.guest_left(guest)

        def finished():
            if self.local_guests.pop(guest, None) is not None:
                self.dispose_pet(guest)

        if guest.isHidden():
            finished()
        else:
            guest.walkedOut.connect(finished)
            center = guest.display.availableGeometry().center().x()
            guest.start_exit(1 if guest.root.x() >= center else -1)

    def set_enabled(self, enabled):
        if enabled:
            try:
                self.net.start()
            except OSError as err:
                QMessageBox.warning(self.home, "无法开启局域网穿屏", str(err))
                return
        else:
            self.drop_duet(self.home)
            self.net.stop()
        self.settings.setValue("lan/enabled", bool(enabled))

    def edit_name(self):
        value, ok = QInputDialog.getText(None, "修改我的名字", "访客头顶显示的名字（最多 32 个字符）",
                                         QLineEdit.Normal, self.net.name)
        if ok and clean_name(value):
            name = clean_name(value)
            self.net.rename(name)
            self.settings.setValue("lan/name", name)

    def cancel_departure(self):
        if self.net.pending and not self.net.active:
            self.net.pending.close()

    @staticmethod
    def walk_pose(pet, direction):
        area = pet.display.availableGeometry()
        edge = area.right()+1 if direction > 0 else area.left()
        return dict(phase=pet.rig.walk_phase(), distance=min(240., max(0., direction*(edge-pet.root.x()))))

    def waiting_at_wall(self, pet):
        if pet is self.home:
            return self.net.pending is not None
        if pet.local_guest:
            return False
        return pet.visit_link.wait_for_handoff or time.monotonic() < getattr(pet, "wall_deadline", 0.)

    def drop_duet(self, pet):
        if self.duet and pet in (self.home, self.duet.guest):
            self.duet = None
        if pet in (self.home, self.duet_traveller):
            self.duet_traveller = None

    def contact_available(self, pet):
        return (self.available_for_duet(pet, modes=("walk", "hover"))
                and pet.portal is None and pet.file_press is None and pet.window_seat is None)

    def nearby_contact_partner(self, actor, passenger=None):
        if self.pair_contact is not None or not self.contact_available(actor):
            return None
        def distance(pet):
            return abs(pet.root.x()-actor.root.x())
        return min((pet for pet in (self.home, *self.visitor_pets)
                    if (passenger is None or pet is passenger) and pet is not actor
                    and pet.display == actor.display and self.contact_available(pet)
                    and distance(pet) < 2.6*max(actor.rig.standing_height, pet.rig.standing_height)),
                   key=distance, default=None)

    def start_pair_contact(self, actor, action, passenger=None):
        pair = self._prepare_pair_contact(actor, action, passenger)
        if pair is None:
            return False
        self._begin_pair_contact(pair)
        return True

    def _prepare_pair_contact(self, actor, action, passenger):
        passenger = self.nearby_contact_partner(actor, passenger)
        if passenger is None or action not in PAIR_ACTIONS:
            return None
        pair = ACTION_HANDLERS[action](actor, passenger)
        return pair if pair.can_start else None

    def _begin_pair_contact(self, pair):
        for pet in (pair.actor, pair.passenger):
            self.drop_duet(pet)
            pet.cancel_pointer_interaction()
            pet.mode = "pair"
            pet.rig.walk(False)
        self.cancel_departure()
        self.pair_contact = pair
        return ActionReceipt(pair)

    def end_pair_contact(self, pet=None, *, interrupted=True, preserve_pose=False):
        pair = self.pair_contact
        if pair and (pet is None or pet in (pair.actor, pair.passenger)):
            self.pair_contact = None
            pair.release(pet if preserve_pose else None, interrupted=interrupted)
            self.finish_policy_action(pair, interrupted)

    def advance_pair_contact(self, pet, dt):
        pair = self.pair_contact
        if pair is None:
            return
        if not pair.still_available():
            self.end_pair_contact()
        elif pet is pair.actor and not pair.advance(dt):
            self.end_pair_contact(interrupted=False)

    def gesture_available(self, actor, action, target=None):
        packet = self.files.fallen_packets.get(actor)
        return (action in GESTURES and self.gesture_action is None and not (packet and packet.reach_time > 0.)
                and ACTION_HANDLERS[action].can_start(actor, target))

    def _begin_gesture(self, gesture_type, actor, duration, intensity, target):
        gesture = gesture_type(actor, duration=duration, intensity=intensity, target=target)
        self.drop_duet(actor)
        actor.mode = "gesture"
        self.gesture_action = gesture
        return ActionReceipt(gesture)

    def end_gesture(self, pet=None, *, interrupted=True, preserve_pose=False):
        gesture = self.gesture_action
        if gesture is not None and (pet is None or pet in (gesture.actor, gesture.target)):
            self.gesture_action = None
            gesture.release(interrupted=interrupted, preserve_pose=preserve_pose and pet is gesture.actor)
            self.finish_policy_action(gesture, interrupted)

    def advance_gesture(self, pet, dt):
        gesture = self.gesture_action
        if gesture is not None and pet is gesture.actor:
            if not gesture.still_available():
                self.end_gesture(pet)
            elif not gesture.advance(dt):
                self.end_gesture(pet, interrupted=False)

    def interrupt_actions(self, pet, *, preserve_pose=False):
        self.end_pair_contact(pet, preserve_pose=preserve_pose)
        self.end_gesture(pet, preserve_pose=preserve_pose)
        if self.policy_controls(pet):
            receipt = self.policy_runner.receipt
            if receipt is not None:
                if receipt.action is self.pair_contact:
                    self.end_pair_contact()
                if receipt.action is self.gesture_action:
                    self.end_gesture()
            self.policy_status = "interrupted"
            self.policy_runner = None
            self.policy_timer.stop()

    def policy_controls(self, pet):
        return self.policy_runner is not None and pet in self.policy_runner.participants

    def run_policy(self, program, actor, partner=None):
        """Run policy source or an internal action tree from the desktop thread."""
        tree = load_policy_source(program) if isinstance(program, (str, bytes)) else validate_policy(program)
        if self.policy_runner is not None or not actor.isVisible():
            return False
        if partner is None:
            partner = self.nearby_contact_partner(actor)
        roles = {"self": actor, "home": self.home, "partner": partner}
        self.policy_runner = PolicyRunner(tree, roles, self.launch_policy_action, self.check_policy_condition)
        for pet in self.policy_runner.participants:
            self.drop_duet(pet)
        self.policy_status = "running"
        self.policy_clock = time.monotonic()
        self.advance_policy()
        if self.policy_runner is None:
            return self.policy_status == "completed"
        self.policy_timer.start()
        return True

    def open_policy(self, actor, partner):
        path, _ = QFileDialog.getOpenFileName(actor, "执行动作策略", "", "动作策略 (*.policy)")
        if not path:
            return
        try:
            with open(path, "rb") as file:
                source = file.read(MAX_POLICY_BYTES+1)
            if not self.run_policy(source, actor, partner):
                raise ValueError("当前角色无法开始该动作策略")
        except (OSError, ValueError, RecursionError) as error:
            QToolTip.showText(QCursor.pos(), str(error), actor)

    def check_policy_condition(self, node, roles):
        if node["op"] == "can_start":
            return self._prepare_policy_action(node["action"], roles) is not None
        actor = roles[node["actor"]]
        return actor is not None and actor.isVisible() and actor in self.files.fallen_packets

    def _prepare_policy_action(self, node, roles):
        """Resolve a valid action without changing either pet's state."""
        actor = roles[node["actor"]]
        target = roles.get(node.get("target"))
        if actor is None or not actor.isVisible() or ("target" in node and target is None):
            return None
        return ACTION_HANDLERS[node["op"]].prepare(self, node, actor, target)

    def launch_policy_action(self, node, roles):
        prepared = self._prepare_policy_action(node, roles)
        return prepared() if prepared is not None else None

    def finish_policy_action(self, action, interrupted):
        receipt = self.policy_runner.receipt if self.policy_runner is not None else None
        if receipt is not None and receipt.action is action:
            receipt.status = "interrupted" if interrupted else "completed"

    def advance_policy(self):
        runner = self.policy_runner
        if runner is None:
            return
        now = time.monotonic()
        dt, self.policy_clock = now-self.policy_clock, now
        runner.advance(dt)
        if runner.status != "running":
            self.policy_status = runner.status
            self.policy_runner = None
            self.policy_timer.stop()

    @staticmethod
    def available_for_duet(pet, modes=("walk", "dance")):
        link = getattr(pet, "visit_link", None)
        return (pet.mode in modes and not pet.rig.carrying and not pet.file_drag_over
                and not (pet.desktop and pet in pet.desktop.files.fallen_packets)
                and not (link and (link.wait_for_handoff or link.closed))
                and not pet.isHidden() and not pet.menu_open)

    def duet_tick(self, pet, dt, now, area):
        home = self.home
        source = home.music
        if not self.visitor_pets or not source or source.stop_event.is_set():
            self.drop_duet(home)
            return False
        state = source.state
        if (now-state.audible >= .85 or self.net.active or self.net.pending or self.policy_controls(home)
                or not self.available_for_duet(home)):
            self.drop_duet(home)
            return False

        if self.duet:
            guest = self.duet.guest
            if (self.policy_controls(guest) or not self.available_for_duet(guest)
                    or display_distance(guest.display, home.display) != 0
                    or home.display != self.duet.screen or home.display.availableGeometry().getRect() != self.duet.area
                    or self.duet.sizes != (home.size_percent, guest.size_percent)):
                self.drop_duet(guest)
        if not self.duet:
            if self.select_duet_partner(pet, dt, area):
                return True
        floor = area.bottom()-6
        if self.duet and pet in (home, self.duet.guest):
            self.duet.advance(pet, dt, now, floor, state)
            return True
        if pet.local_guest and pet.display == home.display and self.available_for_duet(pet):
            if self.duet and self.duet.move is not None:
                return pet.dance_tick(dt, now, floor, state=state, beat=self.duet.beat, choice=self.duet.move)
            if not self.duet and home.mode == "dance":
                return pet.dance_tick(dt, now, floor, state=state, choice=home.dance_choice)
        return False

    def select_duet_partner(self, pet, dt, area):
        home = self.home
        candidates = []
        for guest in self.visitor_pets:
            if self.policy_controls(guest):
                continue
            link = getattr(guest, "visit_link", None)
            if link and (link.wait_for_handoff or link.closed):
                continue
            en_route = guest is self.duet_traveller and guest.mode == "cross"
            if not en_route and not self.available_for_duet(guest):
                continue
            hops = display_distance(guest.display, home.display)
            if hops is not None:
                # Prefer an available guest on this screen; retain an existing
                # traveller rather than redirecting several passing visitors.
                rank = (hops != 0, guest is not self.duet_traveller if hops else False, abs(hops),
                        abs(guest.root.x()-home.root.x()))
                candidates.append((rank, hops, guest))
        self.duet_traveller = None
        for _, hops, guest in sorted(candidates, key=lambda candidate: candidate[0]):
            if not hops:
                if guest.mode == "cross":
                    continue
                pair = Duet(home, guest, home.display.availableGeometry())
                if pair.targets:
                    self.duet = pair
                    break
            else:
                self.duet_traveller = guest
                if pet is not guest or guest.mode == "cross":
                    break
                direction = 1 if hops > 0 else -1
                edge = area.right()+1 if direction > 0 else area.left()
                guest.approach_dance(edge, dt, area.bottom()-6)
                if (guest.mode == "walk" and direction*(edge-guest.root.x()) < guest.edge_span()
                        and display_neighbor(guest.display, direction) is not None):
                    guest.facing = direction
                    guest.walk_across_displays(area, 0.)
                return True
        return False

    def sync_recall_button(self):
        needed = bool(self.net.active) and not QSystemTrayIcon.isSystemTrayAvailable()
        if needed and self.recall_button.isHidden():
            self.recall_button.showNormal()
        elif not needed:
            self.recall_button.hide()

    def away_changed(self, away):
        self.courier_wait.stop()
        if self.tray_watch:
            if away:
                self.tray_watch.start()
            else:
                self.tray_watch.stop()
            self.sync_recall_button()
        if away:
            self.interrupt_actions(self.home)
            self.drop_duet(self.home)
            self.home.stop_music()
            offer = self.net.active.offer
            self.outbound_delivery = offer.get("delivery", "")
            if self.home.isVisible() and (self.outbound_delivery or self.home.mode != "exit"):
                direction = offer["direction"]
                offer.update(self.walk_pose(self.home, direction))
                if self.outbound_delivery:
                    self.home.start_portal_exit(direction)
                else:
                    self.home.start_exit(direction)
            elif self.outbound_delivery and self.home.isHidden():
                # A suspended window perch has no visible departure animation.
                self.home.timer.stop()
                self.courier_exited()
            self.tray.setToolTip("明日方舟桌宠 · 正在串门，右键可召回")
        else:
            delivery, self.outbound_delivery = self.outbound_delivery, ""
            if delivery:
                self.files.sender_left(delivery)
            if self.net.return_portal:
                # An early pickup can begin the home animation before the
                # visitor disconnects. Finish the visit with a visible sender
                # even if its window was hidden again in between.
                if self.home.isHidden() or self.home.mode in ("exit", "portal-exit"):
                    self.home.start_portal_entry(self.net.return_portal, self.home.rig.walk_phase())
                elif self.home.mode in ("portal-enter", "walk", "hover"):
                    if not self.home.timer.isActive():
                        self.home.last_time = time.monotonic()
                        self.home.timer.start(16)
                    self.home.reveal_on_desktop()
            elif delivery and self.home.return_portal_x is not None and self.home.isHidden():
                self.home.start_portal_entry(-self.home.facing, self.home.rig.walk_phase())
            else:
                self.home.enter_screen(self.net.return_direction, **self.net.return_pose)
            self.tray.setToolTip("明日方舟桌宠")

    def courier_exited(self):
        if self.outbound_delivery:
            self.files.sender_left(self.outbound_delivery)
            if self.net.active and not self.net.return_portal:
                self.courier_wait.start()

    def courier_returning(self, direction, phase):
        self.courier_wait.stop()
        self.courier_exited()
        self.home.start_portal_entry(direction, phase)

    def return_courier(self, guest, link):
        direction = guest.portal_direction()
        phase = guest.rig.walk_phase()
        guest.walkedOut.connect(lambda: link.sock.disconnectFromHost() if not link.closed else None)
        guest.start_portal_exit(direction)
        # Socket errors can synchronously end the visit and dispose the guest.
        link.send("courier-return", delivery=link.offer["delivery"], direction=direction, phase=phase)

    def arrive(self, link, data):
        try:
            guest = type(self.home)(role=data["role"], size=data["size"], owner=data["name"])
        except (RuntimeError, OSError):
            link.close()
            return
        guest.visit_link = link
        guest.desktop = self
        self.guests[link] = guest
        def visit_wall(direction):
            if guest.rig.carrying:
                return
            guest.wall_deadline = time.monotonic()+.35
            self.net.guest_wall(link, direction, **self.walk_pose(guest, direction))
        guest.wallHit.connect(visit_wall)
        guest.sendHome.connect(link.close)
        guest.interactionStarted.connect(lambda: self.drop_duet(guest))
        guest.interactionStarted.connect(lambda: self.interrupt_actions(guest))
        screen = self.files.arrival(data["delivery"], link, guest) if data.get("delivery") else None
        if screen is not None:
            guest.start_portal_entry(data["direction"], phase=data.get("phase", 0.), screen=screen,
                                     door=screen.availableGeometry().center().x())
        else:
            guest.enter_screen(data["direction"], **self.net.pose(data))

    def benches_on(self, screen):
        benches = []
        for other in (self.home, *self.visitor_pets):
            if other.bench is None or other.bench in benches or other.isHidden():
                continue
            if other.display == screen or other.display.availableGeometry() == screen.availableGeometry():
                benches.append(other.bench)
        return benches

    def nearest_seat(self, pet, area):
        best = None
        nearest = float("inf")
        for bench in self.benches_on(pet.display):
            if bench is pet.bench:
                continue
            side = bench.vacancy()
            if side is None or not area.contains(bench.rect.center().toPoint()):
                continue
            distance = abs(bench.seat_x(side)-pet.root.x())
            if distance < nearest:
                best, nearest = (bench, side), distance
        return best

    def rename_guest(self, link, name):
        if link in self.guests:
            self.guests[link].owner = name
            self.guests[link].redraw()

    def depart(self, link):
        guest = self.guests.pop(link, None)
        if guest:
            self.interrupt_actions(guest)
            self.files.guest_left(guest)
            self.drop_duet(guest)
            portal_exit = link.offer and link.offer.get("delivery") and guest.mode in ("walk", "hover")
            wall_exit = guest.mode == "walk" and guest.wall_attempt == guest.facing
            replaced = any(other.live and other.peer == link.peer for other in self.net.incoming)
            if self.net.identity and not replaced and (portal_exit or wall_exit):
                self.leaving.add(guest)
                self.net.departing.add(link)
                def finished():
                    self.leaving.discard(guest)
                    self.net.departing.discard(link)
                    self.dispose_pet(guest)
                guest.walkedOut.connect(finished)
                if portal_exit:
                    guest.start_portal_exit()
                else:
                    guest.start_exit(guest.facing)
            else:
                self.dispose_pet(guest)

    @staticmethod
    def dispose_pet(pet):
        pet.timer.stop()
        pet.setEnabled(False)
        pet.cancel_pointer_interaction()
        pet.clear_crossing()
        pet.leave_bench()
        for menu in pet.findChildren(QMenu):
            menu.close()
        pet.hide()
        # Native input and menu callbacks may still be unwinding on this widget.
        rig = pet.rig
        pet.destroyed.connect(lambda: rig.close())
        pet.deleteLater()

    def close(self):
        self.local_visit_timer.stop()
        self.policy_timer.stop()
        self.policy_runner = None
        self.end_pair_contact(interrupted=False)
        self.end_gesture(interrupted=False)
        if self.tray_watch:
            self.tray_watch.stop()
            self.recall_button.hide()
        self.drop_duet(self.home)
        self.home.stop_music()
        self.files.close()
        self.net.stop()
        for guest in self.local_guests:
            self.dispose_pet(guest)
        self.local_guests.clear()
        for guest in self.leaving:
            self.dispose_pet(guest)
        self.leaving.clear()
        self.net.departing.clear()
        self.tray.hide()
        self.dispose_pet(self.home)
