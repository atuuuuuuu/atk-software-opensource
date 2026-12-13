"""Open source configuration for ATK mice on the 8K dongle."""
from .dpi import SENSORS, DpiError, Sensor
from .mouse import Asleep, Info, Mouse, MouseError, NotFound, Settings

__all__ = ["Mouse", "Info", "Settings", "MouseError", "NotFound", "Asleep", "Sensor", "SENSORS", "DpiError"]
__version__ = "0.1.0"
