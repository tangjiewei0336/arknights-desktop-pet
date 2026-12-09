"""Desktop implementations of the actions supported by policy scripts."""
from deskpet.animation.actions.carry import Carry
from deskpet.animation.actions.drag import Drag
from deskpet.animation.actions.high_five import HighFive
from deskpet.animation.actions.nod import Nod
from deskpet.animation.actions.pickup import Pickup
from deskpet.animation.actions.wave import Wave


ACTION_HANDLERS = {action.action: action for action in (Nod, Wave, Drag, Carry, HighFive, Pickup)}
