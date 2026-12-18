"""Lista as demos mais recentes de uma pasta com data, mapa e servidor (para escolher quais analisar).
Uso: listar_demos.py <pasta> [quantidade]"""
import sys, os, glob
from datetime import datetime
from demoparser2 import DemoParser

pasta = sys.argv[1]
qtd = int(sys.argv[2]) if len(sys.argv) > 2 else 10
demos = sorted(glob.glob(os.path.join(pasta, "*.dem")), key=os.path.getmtime, reverse=True)[:qtd]
for i, c in enumerate(demos, 1):
    data = datetime.fromtimestamp(os.path.getmtime(c)).strftime("%d/%m %H:%M")
    try:
        p = DemoParser(c)
        mapa = p.parse_header().get("map_name", "?")
        jogadores = len(p.parse_player_info())
        modo = "wingman" if jogadores <= 4 else f"{jogadores} jog."
    except Exception as e:  # demo corrompida ou incompleta
        mapa, modo = f"(erro ao ler: {e})", ""
    print(f"{i:2d}. {data}  {mapa:<12} {modo:<8} {os.path.getsize(c) / 2**20:5.0f} MB  {os.path.basename(c)}")
