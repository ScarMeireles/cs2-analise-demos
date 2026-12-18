# Junta os resultados de analisar.py e imprime os padrões das partidas somadas.
# Uso: python resumo.py <analise.json> [config.json]   (o config.json é opcional e traz as metas)
import sys, json, os
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8")  # o modo -I ignora PYTHONIOENCODING
d = json.load(open(sys.argv[1], encoding="utf-8"))
mortes = [m for p in d for m in p["mortes_detalhe"]]
R = sum(p["rounds"] for p in d)
K = sum(p["kills"] for p in d)
D = sum(p["mortes"] for p in d)
adr = sum(p["adr"] * p["rounds"] for p in d) / R
print(f"Partidas: {len(d)} | Rounds: {R} | K/D: {K}/{D} = {K/max(D, 1):.2f} | ADR: {adr:.1f} | KPR: {K/R:.2f}")

for lado in ("T", "CT"):
    r = sum(p["por_lado"][lado]["rounds"] for p in d)
    if not r:
        continue
    a = sum(p["por_lado"][lado]["adr"] * p["por_lado"][lado]["rounds"] for p in d) / r
    k = sum(p["por_lado"][lado]["kills"] for p in d)
    m = sum(p["por_lado"][lado]["mortes"] for p in d)
    print(f"  {lado}: rounds {r} | ADR {a:.1f} | K/D {k}/{m}")

ab_v = sum(p["abertura"]["venceu"] for p in d); ab_p = sum(p["abertura"]["perdeu"] for p in d)
print(f"Duelos de abertura: {ab_v} vencidos / {ab_p} perdidos")
print(f"Minhas mortes trocadas por aliado: {sum(p['mortes_trocadas'] for p in d)}/{D}")
print(f"Trades que eu fiz: {sum(p['trades_feitos'] for p in d)}")

isol = [m for m in mortes if m["aliado_mais_perto_u"] is None or m["aliado_mais_perto_u"] > 700]
print(f"Mortes sem aliado a menos de ~700 unidades (isolado/último vivo): {len(isol)}/{len(mortes)}")
correndo = [m for m in mortes if m["velocidade_ao_morrer"] == m["velocidade_ao_morrer"] and m["velocidade_ao_morrer"] > 100]
print(f"Mortes em movimento rápido (>100 u/s): {len(correndo)}/{len(mortes)}")
cedo = [m for m in mortes if m["seg_no_round"] < 30]
print(f"Mortes nos primeiros 30 s do round: {len(cedo)}/{len(mortes)}")
com_util = [m for m in mortes if m["valor_util"] >= 500]
print(f"Mortes com >= $500 de granada na mão: {len(com_util)}/{len(mortes)} | média ${sum(m['valor_util'] for m in mortes)/max(len(mortes), 1):.0f}")

hits = Counter()
for p in d:
    for k_, v in p["hitgroup_rifles"].items():
        hits[k_] += v
tot = sum(hits.values())
print("Onde os tiros de rifle acertam (média):", {k_: f"{v/tot*100:.0f}%" for k_, v in hits.most_common()})

cs = [p["counter_strafe"] for p in d]
print("1º tiro de rifle parado (<=40 u/s):", [c["rifle_1o_tiro_parado_pct"] for c in cs],
      "| correndo (>100 u/s):", [c["rifle_1o_tiro_rapido_pct"] for c in cs],
      "| tiros por rajada:", [c["rifle_tiros_por_rajada"] for c in cs])

u = [p["utilitaria"] for p in d]
fl = sum(x["flashes"] for x in u); ei = sum(x["inimigos_cegos"] for x in u); ea = sum(x["aliados_cegos"] for x in u)
he = sum(x["he"] for x in u); hd = sum(x["dano_he_inimigo"] for x in u); ha = sum(x["dano_he_aliado"] for x in u)
mo = sum(x["molotovs"] for x in u); md = sum(x["dano_fogo_inimigo"] for x in u)
print(f"Flashes {fl}: {ei} inimigos cegos ({ei/max(fl, 1):.2f}/flash), {ea} aliados cegos ({ea/max(fl, 1):.2f}/flash)")
print(f"HE {he}: {hd} dano em inimigos ({hd/max(he, 1):.1f}/HE), {ha} em aliados")
print(f"Molotov/incendiária {mo}: {md} dano em inimigos")

print("Locais onde mais morro:", Counter(f"{m['lado']} {m['local']}" for m in mortes).most_common(8))
print("Armas na minha mão ao morrer:", Counter(m["arma_minha"] for m in mortes).most_common(6))

# ---------- Metas (opcionais): vêm do config.json e só valem para o jogador dele ----------
config = {}
if len(sys.argv) > 2 and os.path.isfile(sys.argv[2]):
    config = json.load(open(sys.argv[2], encoding="utf-8-sig"))
metas = config.get("metas")
if metas and os.environ.get("CS2_STEAMID") == config.get("steamId"):
    c_rapido = [c["rifle_1o_tiro_rapido_pct"] for c in cs if c["rifle_1o_tiro_rapido_pct"] is not None]
    rounds_t = sum(p["por_lado"]["T"]["rounds"] for p in d)
    # chave no config.json: (nome, valor nas partidas analisadas, se o objetivo é um valor maior ou menor)
    medidas = {
        "mortes_trocadas_pct": ("Mortes trocadas (%)", sum(p["mortes_trocadas"] for p in d) / max(D, 1) * 100, "maior"),
        "mortes_isoladas_pct": ("Mortes isoladas (%)", len(isol) / max(len(mortes), 1) * 100, "menor"),
        "rajada_correndo_pct": ("Rajada de rifle começando correndo (%)", sum(c_rapido) / max(len(c_rapido), 1), "menor"),
        "rifle_cabeca_pct": ("Acertos de rifle na cabeça (%)", hits["head"] / tot * 100 if tot else 0, "maior"),
        "dano_por_he": ("Dano por HE", hd / max(he, 1), "maior"),
        "aliados_cegos_por_flash": ("Aliados cegos por flash", ea / max(fl, 1), "menor"),
        "mortes_com_granada_pct": ("Mortes com >= $500 de granada (%)", len(com_util) / max(len(mortes), 1) * 100, "menor"),
        "adr_lado_t": ("ADR no lado T", sum(p["por_lado"]["T"]["adr"] * p["por_lado"]["T"]["rounds"] for p in d) / max(rounds_t, 1), "maior"),
    }
    desconhecidas = set(metas) - set(medidas)
    if desconhecidas:
        sys.exit(f"Metas desconhecidas no config.json: {', '.join(sorted(desconhecidas))}")
    print("\nMETAS                                      inicial   agora    meta")
    for chave, (nome, agora, sentido) in medidas.items():
        if chave not in metas:
            continue
        meta, inicial = metas[chave]["meta"], metas[chave].get("inicial", "-")
        ok = agora >= meta if sentido == "maior" else agora <= meta
        print(f"  {'[OK]' if ok else '[  ]'} {nome:<40} {inicial:>6}  {agora:>6.1f}  {meta:>6}")

armas = Counter()
for p in d:
    armas.update(p["kills_por_arma"])
print("Kills por arma:", armas.most_common(8))
