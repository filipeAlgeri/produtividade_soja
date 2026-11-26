# Testes do pipeline e do build de dados do site. Rodar da raiz do repositório:
#   .venv-dev/bin/python -m pytest pipeline/testes
# Põe pipeline/ e site/ no sys.path -- os scripts se importam pelo nome
# (ex.: "import projecao_clima", "import build_dados"), como quando rodados
# de dentro das próprias pastas.
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for pasta in (RAIZ / "pipeline", RAIZ / "site"):
    if str(pasta) not in sys.path:
        sys.path.insert(0, str(pasta))
