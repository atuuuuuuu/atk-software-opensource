"""Mouse models behind the ATK 8K dongle, keyed by (CID, MID).

The dongle answers command 0x10 with the paired mouse's CID and MID. This
table, taken from the ATK HUB web driver (v3.2.35), maps them to a model
name and sensor.
"""
from .dpi import SENSORS, Sensor

_SENSOR_CODES = ["PAW3311", "PAW3315", "PAW3395", "PAW3395SE", "PAW3395Ultra",
                 "PAW3950", "PAW3950DM", "PAW3950Ultra", "PAW3955MASTER", "CORE26K"]

# cid,mid:sensor code:name
_TABLE = """
2,63:0:VXE R1S+;2,72:0:VXE V3 NK;2,88:0:ATK A9 SE NK;2,92:0:ATK U2 SE NK;2,98:0:ATK Y9 SE NK;
2,95:0:DRAGONFLY F1 V2 SE NK;2,117:0:VXE R1 S NK;2,121:1:VXE X3;2,1:2:ATK Dragonfly F1 PRO;
2,2:2:ATK Dragonfly F1 PRO;2,104:2:ATK Dragonfly F1 PRO;2,3:2:ATK Dragonfly F1 PRO MAX;
2,4:2:ATK Dragonfly F1 PRO MAX;2,105:2:ATK Dragonfly F1 PRO MAX;2,5:2:ATK Dragonfly F1 MOBA;
2,6:2:ATK Dragonfly F1 MOBA;2,33:2:ATK Dragonfly F1 MOBA;2,106:2:ATK Dragonfly F1 MOBA;
2,48:2:ATK Dragonfly F1 PRO MAX Elden;2,52:2:ATK Dragonfly F1 PRO MAX JOJO;2,19:2:ATK Dragonfly F1S;
2,20:2:ATK Dragonfly F1S;2,7:2:VXE R1 PRO;2,8:2:VXE R1 PRO;2,27:2:VXE R1 PRO MAX;
2,28:2:VXE R1 PRO MAX;2,34:2:VXE R1 PRO MAX;2,11:2:VXE R1;2,12:2:VXE R1;2,49:2:MAD R;2,54:2:MAD R +;
2,89:2:ATK X1 Lite;2,76:2:ATK X1 S NK;2,83:2:ATK A9 Plus NK;2,78:2:ATK U2 Plus NK;2,96:2:ATK Y9 Plus NK;
2,93:2:DRAGONFLY F1 V2 Plus NK;2,114:2:VXE R1 Ultra;2,130:3:VXE R1SE+ Silent;2,29:3:VXE R1SE;
2,30:3:VXE R1SE;2,31:3:VXE R1SE+;2,32:3:VXE R1SE+;2,116:3:VXE R1SE+;2,84:3:ATK A9 NK;2,90:3:ATK X1E;
2,99:3:ATK A9;2,109:3:ATK U2;2,77:3:ATK X1 SE NK;2,57:3:VXE R1 NK;2,67:3:VXE R1 NK;2,73:3:VXE V3 PRO NK;
2,79:3:ATK U2 NK;2,97:3:ATK Y9 NK;2,94:3:DRAGONFLY F1 V2 NK;2,107:3:ATK A9 X;2,122:3:VXE X3 Pro;
2,123:3:VXE X3 Turbo;2,120:3:ATK A9 NB;2,85:4:ATK A9 Pro Max;2,100:4:ATK U2 Pro Max;
2,110:4:DRAGONFLY F1 V2 PRO MAX;1,6:4:ATK A9 Ultra Max 2.0;1,15:4:ATK A9 Ultra Max 2.0 Tri-Mode;
1,12:4:ATK F1 Ultra Max 2.0;1,11:4:ATK X1 Ultra Max 2.0;1,18:4:ATK U2 Ultra Max 2.0;1,20:4:VXE R1 Ultra;
2,36:5:ATK F1 PRO;2,37:5:ATK F1 PRO MAX;2,38:5:ATK X1 PRO;2,39:5:ATK X1 PRO MAX;2,40:5:ATK Z1 PRO;
2,41:5:ATK Z1 PRO MAX;2,64:5:ATK U2 MINI;2,66:5:ATK U2 Ultra;2,108:5:ATK Y9 PRO MAX;2,47:5:MAD R MAJOR;
2,55:5:MAD R MAJOR+;1,87:6:ATK X1 Ultra Max 2.0;2,42:7:ATK F1 Ultimate;2,43:7:ATK X1 Ultra;
2,44:7:ATK FIERCE X;2,45:7:ATK F1 Ultra;2,46:7:ATK X1 Ultimate;2,50:7:ATK F1 EXTREME;2,53:7:ATK Z1 Ultra;
2,56:7:ATK F1 LEVIATAN;2,65:7:ATK U2 Ultimate;2,70:7:ATK X1 EXTREME;2,87:7:ATK A9 Ultra;
2,115:7:ATK A9 NB ULTRA;1,3:7:ATK A9 Ultimate;1,21:7:ATK A9 Air;1,5:7:ATK Y9 Ultimate;
1,8:7:ATK F1 Ultimate 2.0;1,10:7:ATK X1 Ultimate 2.0;1,2:7:ATK Duckbill Ultra;1,25:7:ATK Duckbill EXTREME;
1,4:7:ATK ZERO EX;1,9:7:ATK X1 EXTREME 2.0;1,22:7:ATK X1 EXTREME GT;1,7:7:ATK F1 EXTREME 2.0;
1,13:7:ATK F1 LEVIATAN 2.0;1,17:7:ATK U2 Mini 2.0;1,19:7:ATK Z1 Ultimate 2.0;1,16:7:ATK U2 Ultimate 2.0;
1,23:7:ATK Ghost EXTREME;1,24:7:ATK Ghost Ultimate;1,26:7:ATK ZERO;1,27:7:ATK A9 Mini;
1,32:7:ATK X1 Ultra Max 2.0;1,33:7:ATK F1 Ultra Max 2.0;1,37:7:ATK A9 Ultra Max 2.0 Tri-Mode;
1,38:7:ATK A9 Ultra Max 2.0;2,124:7:ATK U2 Plus NK;2,127:7:VXE R1;2,125:7:VXE R1 PRO;2,126:7:VXE R1 PRO MAX;
1,28:7:ATK A9 Mini;2,128:7:ATK U2 Pro Max;2,131:7:Flow 7;1,85:7:ATK F1 V3 ULTIMATE;2,133:7:MAD R+;
2,132:7:ATK X1 S NK;1,31:8:ATK A9 Mini +;1,52:8:ATK A9 Mini +;1,47:8:ATK ZERO EX +;
1,46:8:ATK X1 Ultimate 2.0 +;1,58:8:ATK F1 V3 EXTREME +;1,60:8:ATK F1 V3 LEVIATAN +;1,54:8:ATK A9 Air +;
1,53:8:ATK A9 Ultimate +;1,51:8:ATK U2 Mini 2.0 +;1,50:8:ATK U2 Ultimate 2.0 +;1,55:8:ATK PHANTOM ULTIMATE;
1,45:8:ATK X1 EXTREME 2.0 +;1,61:8:ATK X1 Air +;1,49:8:ATK Ghost Ultimate +;1,48:8:ATK Ghost EXTREME +;
1,59:8:ATK F1 Ultimate 2.0 +;1,42:8:ATK X1 Air +;1,62:8:ATK F1 V3 ULTIMATE +;2,129:8:ATK A9 NB ULTRA +;
1,66:8:ATK Y9 Ultimate +;1,67:8:ATK Z1 Ultimate 2.0 +;1,40:8:ATK A9 Air +;1,39:8:ATK A9 Ultimate +;
1,63:8:ATK F1 V3 ULTIMATE +;1,64:8:ATK F1 V3 ULTIMATE +;1,71:8:ATK A9 Wireless Charging;
1,76:8:ATK X1 Ultimate 2.0 Silent;1,75:8:ATK A9 Ultimate Silent;2,134:8:ATK A9 MAG;2,135:8:ATK X1 MAG;
1,90:8:ATK F1 V3 PIKACHU Edition;1,86:8:Mouse;1,91:8:ATK A9 Mini SPRIGATITO Edition;1,88:8:Mouse;
1,84:8:Mouse;1,80:8:Mouse;1,92:8:Mouse;1,30:8:ATK PHANTOM EXTREME;2,136:9:VXE R1SE+;2,137:9:VXE R1SE+ Silent
"""


def _parse(text: str) -> dict[tuple[int, int], tuple[str, Sensor]]:
    out = {}
    for row in filter(None, (r.strip() for r in text.replace("\n", "").split(";"))):
        ids, code, name = row.split(":", 2)
        cid, mid = map(int, ids.split(","))
        out[cid, mid] = (name, SENSORS[_SENSOR_CODES[int(code)]])
    return out


MODELS = _parse(_TABLE)


def lookup(cid: int, mid: int) -> tuple[str, Sensor] | None:
    return MODELS.get((cid, mid))
