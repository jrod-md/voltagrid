import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
# El firmware usa imports planos (Wokwi web no admite carpetas): se agrega wokwi/ al path.
sys.path.insert(0, str(RAIZ / "wokwi"))
sys.path.insert(0, str(RAIZ))
