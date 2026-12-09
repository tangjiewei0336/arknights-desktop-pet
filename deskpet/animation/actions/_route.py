"""Keep a pair in one continuous coordinate space as it moves between screens."""
from PySide6.QtCore import QPointF

from deskpet.desktop.displays import ordered_displays


class PairRoute:
    def __init__(self, screen, direction, staging, front, rear):
        displays = ordered_displays(screen.virtualSiblings())
        index = next(i for i, display in enumerate(displays) if display.geometry() == screen.geometry())
        path = [screen, *(displays[index+1:] if direction > 0 else reversed(displays[:index]))]
        self.segments = []
        limit = .5*sum(display.geometry().width() for display in displays)
        edge = None
        for display in path:
            area = display.availableGeometry()
            left = area.left() if edge is None else edge if direction > 0 else edge-area.width()
            right = left+area.width()
            self.segments.append((display, area, left, right))
            edge = right if direction > 0 else left
        self.distance = 0.
        for _, _, left, right in self.segments:
            entry, exit = (left, right) if direction > 0 else (right, left)
            earliest = direction*(entry-staging)+rear
            latest = min(limit, direction*(exit-staging)-front)
            if max(0., earliest) <= latest:
                self.distance = max(self.distance, latest)

    def valid(self, displays):
        return all(screen in displays and screen.availableGeometry() == area
                   for screen, area, _, _ in self.segments)

    def viewport(self, pet, segment):
        screen, area, left, _ = segment
        base = self.segments[0][1]
        return screen, area, pet.root+QPointF(area.left()-left, area.bottom()-base.bottom())

    def draw(self, pet):
        x = pet.root.x()
        primary = min(self.segments, key=lambda s: max(s[2]-x, x-s[3], 0.))
        nearby = [s for s in self.segments if s is not primary
                  and max(s[2]-x, x-s[3]) < pet.rig.standing_height*1.16]
        if primary is self.segments[0] and not nearby:
            pet.clear_crossing()
            pet.redraw()
            return
        preview = min(nearby, key=lambda s: max(s[2]-x, x-s[3])) if nearby else None
        pet.draw_pair_viewports(self.viewport(pet, primary), self.viewport(pet, preview) if preview else None)

    def restore(self, pet, displays):
        pet.clear_crossing()
        if not pet.isVisible():
            return
        x = pet.root.x()
        live = [s for s in self.segments if s[0] in displays]
        if live:
            position = min(live, key=lambda s: max(s[2]-x, x-s[3], 0.))
            pet.display, area, pet.root = self.viewport(pet, position)
            margin = min(pet.rig.standing_height*.27, area.width()/2.)
            pet.root.setX(max(area.left()+margin, min(area.right()-margin, pet.root.x())))
