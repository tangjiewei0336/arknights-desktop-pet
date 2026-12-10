"""Desktop implementations of the actions supported by policy scripts."""
from deskpet.animation.actions.carry import Carry
from deskpet.animation.actions.broom_ride import BroomRide
from deskpet.animation.actions.drag import Drag
from deskpet.animation.actions.high_five import HighFive
from deskpet.animation.actions.hand_run import HandRun
from deskpet.animation.actions.nod import Nod
from deskpet.animation.actions.pickup import Pickup
from deskpet.animation.actions.tickle import Tickle
from deskpet.animation.actions.wave import Wave


ACTION_HANDLERS = {action.action: action for action in (Nod, Wave, Tickle, Drag, Carry, HighFive, HandRun, BroomRide, Pickup)}
