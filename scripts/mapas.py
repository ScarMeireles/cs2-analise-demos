# Gera mapas de calor (posição, mortes, kills) e mapas de granadas por mapa e lado,
# além de uma tabela de posicionamento por round.
# Uso: python mapas.py <pasta ou .dem> [...] <pasta_saida>
import sys, os, glob, json
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import gaussian_kde
from demoparser2 import DemoParser
from analisar import MEU_ID, TICKRATE, inicio_partida, rendicao, round_de

CORES_NADE = {"flashbang": "#f5d000", "hegrenade": "#e53935", "smokegrenade": "#9e9e9e", "molotov": "#ff7f0e"}
NOME_NADE = {"flashbang": "Flash", "hegrenade": "HE", "smokegrenade": "Smoke", "molotov": "Molotov/Incend."}


def coletar(caminho):
    p = DemoParser(caminho)
    mapa = p.parse_header()["map_name"]
    t0 = inicio_partida(p)
    t_fim, _ = rendicao(p, t0)   # nada depois da rendição conta
    fe = p.parse_event("round_freeze_end")
    inicios = sorted(fe[fe["tick"] >= t0]["tick"].tolist())
    re_ = p.parse_event("round_end")
    fins = sorted(re_[(re_["tick"] >= t0) & (re_["tick"] < t_fim)]["tick"].tolist())
    fins = fins[:len(inicios)]
    inicios = inicios[:len(fins)]

    # Amostra de todos os jogadores (silhueta do mapa) e minha posição durante rounds ao vivo
    amostra = []
    for a, b in zip(inicios, fins):
        amostra += list(range(int(a), int(b), 16))
    tk = p.parse_ticks(["X", "Y", "team_num", "is_alive", "last_place_name"], ticks=amostra)
    tk["steamid"] = tk["steamid"].astype(str)
    tk = tk[tk["is_alive"] == True]
    tk["round"], tk["seg"] = zip(*[round_de(t, inicios) for t in tk["tick"]])
    eu = tk[tk["steamid"] == MEU_ID].copy()
    eu["lado"] = np.where(eu["team_num"] == 2, "T", "CT")
    lado_round = eu.groupby("round")["lado"].first().to_dict()

    mortes = p.parse_event("player_death", player=["X", "Y", "last_place_name", "team_num"])
    mortes = mortes[(mortes["tick"] >= inicios[0]) & (mortes["tick"] < t_fim)].copy()
    for c in ("attacker_steamid", "user_steamid"):
        mortes[c] = mortes[c].astype(str)
    mortes["round"], mortes["seg"] = zip(*[round_de(t, inicios) for t in mortes["tick"]])
    mortes = mortes.sort_values("tick")
    minhas_mortes = mortes[mortes["user_steamid"] == MEU_ID].copy()
    meus_kills = mortes[(mortes["attacker_steamid"] == MEU_ID) & (mortes["user_steamid"] != MEU_ID) &
                        (mortes["attacker_team_num"] != mortes["user_team_num"])].copy()

    # Trade das minhas mortes
    def trocada(m):
        dep = mortes[(mortes["tick"] > m["tick"]) & (mortes["tick"] <= m["tick"] + 5 * TICKRATE)]
        return bool((dep["user_steamid"] == m["attacker_steamid"]).any())
    minhas_mortes["trocada"] = [trocada(m) for _, m in minhas_mortes.iterrows()]

    # Granadas: posição onde detonaram + onde eu estava quando lancei
    nades = []
    for ev, tipo in (("flashbang_detonate", "flashbang"), ("hegrenade_detonate", "hegrenade"),
                     ("smokegrenade_detonate", "smokegrenade"), ("inferno_startburn", "molotov")):
        try:
            e = p.parse_event(ev)
        except Exception:
            continue
        if not len(e) or "user_steamid" not in e:
            continue
        e = e[(e["user_steamid"].astype(str) == MEU_ID) & (e["tick"] >= inicios[0]) & (e["tick"] < t_fim)]
        for _, r in e.iterrows():
            rnd, seg = round_de(r["tick"], inicios)
            nades.append({"tipo": tipo, "x": r["x"], "y": r["y"], "tick": int(r["tick"]),
                          "round": rnd, "seg": round(seg, 1), "lado": lado_round.get(rnd)})
    nades = pd.DataFrame(nades)

    # Inimigos e aliados cegos por flash (blind até 3 ticks depois da detonação)
    blind = p.parse_event("player_blind")
    blind = blind[(blind["attacker_steamid"].astype(str) == MEU_ID) & (blind["blind_duration"] >= 1.0)].copy()
    blind["user_steamid"] = blind["user_steamid"].astype(str)
    times = tk.groupby(["round", "steamid"])["team_num"].first().to_dict()
    if len(nades):
        inim, alia = [], []
        for _, n in nades.iterrows():
            if n["tipo"] != "flashbang":
                inim.append(None); alia.append(None); continue
            b = blind[(blind["tick"] >= n["tick"]) & (blind["tick"] <= n["tick"] + 3) & (blind["user_steamid"] != MEU_ID)]
            meu = 2 if n["lado"] == "T" else 3
            ts = [times.get((n["round"], s)) for s in b["user_steamid"]]
            inim.append(sum(1 for t in ts if t is not None and t != meu))
            alia.append(sum(1 for t in ts if t == meu))
        nades["inimigos_cegos"] = inim
        nades["aliados_cegos"] = alia

    # Dano de HE por granada (player_hurt com hegrenade logo após a detonação)
    hurt = p.parse_event("player_hurt")
    hurt = hurt[(hurt["attacker_steamid"].astype(str) == MEU_ID) & (hurt["weapon"] == "hegrenade")]
    if len(nades):
        nades["dano_he"] = [int(hurt[(hurt["tick"] >= n["tick"]) & (hurt["tick"] <= n["tick"] + 3)]["dmg_health"].clip(upper=100).sum())
                            if n["tipo"] == "hegrenade" else None for _, n in nades.iterrows()]

    # Posicionamento: onde eu estava aos 20 s de cada round e o que aconteceu
    pos_round = []
    for rnd in sorted(lado_round):
        e = eu[eu["round"] == rnd]
        aos20 = e.iloc[(e["seg"] - 20).abs().argsort()[:1]] if len(e) else None
        local20 = aos20["last_place_name"].iloc[0] if aos20 is not None and len(aos20) and abs(aos20["seg"].iloc[0] - 20) < 1 else "(morto)"
        mm = minhas_mortes[minhas_mortes["round"] == rnd]
        kk = meus_kills[meus_kills["round"] == rnd]
        pos_round.append({
            "round": int(rnd), "lado": lado_round[rnd], "local_20s": local20,
            "kills": int(len(kk)), "morreu": bool(len(mm)),
            "morte_seg": round(float(mm["seg"].iloc[0]), 1) if len(mm) else None,
            "morte_local": mm["user_last_place_name"].iloc[0] if len(mm) else None,
            "matador_local": mm["attacker_last_place_name"].iloc[0] if len(mm) else None,
            "trocada": bool(mm["trocada"].iloc[0]) if len(mm) else None,
        })

    # Centro de cada "callout" para escrever o nome no mapa
    callouts = tk.groupby("last_place_name")[["X", "Y"]].median()
    callouts = callouts[tk.groupby("last_place_name").size() > 80]

    return {"mapa": mapa, "fundo": tk[["X", "Y"]].sample(min(len(tk), 60000), random_state=1),
            "eu": eu, "mortes": minhas_mortes, "kills": meus_kills, "nades": nades,
            "pos_round": pos_round, "callouts": callouts, "arquivo": os.path.basename(caminho)}


import matplotlib.patheffects as pe
from matplotlib.lines import Line2D
from matplotlib.colors import PowerNorm

HALO = [pe.withStroke(linewidth=2.5, foreground="#0d1014")]


def base(ax, dados, titulo):
    f = pd.concat([d["fundo"] for d in dados])
    ax.scatter(f["X"], f["Y"], s=2.5, c="#4a5160", alpha=0.35, linewidths=0, zorder=1)
    cal = pd.concat([d["callouts"] for d in dados]).groupby(level=0).median()
    for nome, r in cal.iterrows():
        ax.text(r["X"], r["Y"], nome, fontsize=7, color="#e6edf3", ha="center", va="center",
                alpha=0.9, zorder=7, path_effects=HALO)
    ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
    ax.set_facecolor("#14171c"); ax.set_title(titulo, color="white", fontsize=13)


def rotulos_sem_sobrepor(ax, pontos, cor):
    """Escreve rótulos deslocando para cima os que ficariam em cima de outro."""
    usados = []
    for x, y, txt in sorted(pontos, key=lambda p: (p[0], p[1])):
        ty = y + 90
        while any(abs(x - ux) < 260 and abs(ty - uy) < 75 for ux, uy in usados):
            ty += 80
        usados.append((x, ty))
        if ty - y > 100:
            ax.plot([x, x], [y + 30, ty - 20], color=cor, lw=0.5, alpha=0.7, zorder=6)
        ax.text(x, ty, txt, color=cor, fontsize=7.5, ha="center", zorder=8, path_effects=HALO, fontweight="bold")


def fig_posicoes(dados, lado, saida):
    fig, ax = plt.subplots(figsize=(11, 12), facecolor="#0d1014")
    n_rounds = sum(len([r for r in d["pos_round"] if r["lado"] == lado]) for d in dados)
    base(ax, dados, f"{dados[0]['mapa']} — lado {lado} — {len(dados)} partida(s), {n_rounds} rounds")
    eu = pd.concat([d["eu"][d["eu"]["lado"] == lado] for d in dados])
    mesh = None
    if len(eu) > 50:
        xy = np.vstack([eu["X"], eu["Y"]])
        kde = gaussian_kde(xy, bw_method=0.06)
        xmin, xmax = ax.get_xlim(); ymin, ymax = ax.get_ylim()
        gx, gy = np.mgrid[xmin:xmax:250j, ymin:ymax:250j]
        z = kde(np.vstack([gx.ravel(), gy.ravel()])).reshape(gx.shape)
        z = z / z.max()
        z = np.ma.masked_less(z, 0.03)
        mesh = ax.pcolormesh(gx, gy, z, cmap="inferno", norm=PowerNorm(0.5, vmin=0, vmax=1),
                             alpha=0.7, shading="auto", zorder=2)
    rot_morte = []
    for d in dados:
        rl = {r["round"]: r["lado"] for r in d["pos_round"]}
        m = d["mortes"][d["mortes"]["round"].map(rl) == lado]
        k = d["kills"][d["kills"]["round"].map(rl) == lado]
        for _, r in k.iterrows():
            ax.plot([r["attacker_X"], r["user_X"]], [r["attacker_Y"], r["user_Y"]], color="#4caf50", lw=0.5, alpha=0.3, zorder=3)
        ax.scatter(k["attacker_X"], k["attacker_Y"], marker="^", s=45, c="#4caf50", edgecolors="black", linewidths=0.5, zorder=4)
        for _, r in m.iterrows():
            ax.plot([r["user_X"], r["attacker_X"]], [r["user_Y"], r["attacker_Y"]], color="#ff5252", lw=0.8, ls="--", alpha=0.55, zorder=3)
            rot_morte.append((r["user_X"], r["user_Y"], f"R{int(r['round'])} {r['seg']:.0f}s"))
        cores = ["#ffd54f" if t else "#ff1744" for t in m["trocada"]]
        ax.scatter(m["user_X"], m["user_Y"], marker="X", s=120, c=cores, edgecolors="black", linewidths=0.7, zorder=5)
        ax.scatter(m["attacker_X"], m["attacker_Y"], marker="o", s=24, facecolors="none", edgecolors="#ff5252", zorder=5)
    rotulos_sem_sobrepor(ax, rot_morte, "#ff8a80")
    leg = [Line2D([], [], marker="X", ls="", color="#ff1744", label="Minha morte não trocada (R = round, s = segundos)"),
           Line2D([], [], marker="X", ls="", color="#ffd54f", label="Minha morte trocada"),
           Line2D([], [], marker="o", ls="--", mfc="none", color="#ff5252", label="Quem me matou"),
           Line2D([], [], marker="^", ls="-", color="#4caf50", label="Onde eu estava ao matar (linha até a vítima)")]
    ax.legend(handles=leg, loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=2, fontsize=9,
              facecolor="#1e232b", labelcolor="white", framealpha=0.9)
    if mesh is not None:
        cb = fig.colorbar(mesh, ax=ax, fraction=0.03, pad=0.01)
        cb.set_label("tempo que passei ali (pouco → muito)", color="white")
        cb.set_ticks([]); cb.outline.set_edgecolor("#555")
    fig.savefig(saida, dpi=110, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def fig_granadas(dados, saida):
    com_granada = [d["nades"] for d in dados if len(d["nades"])]
    if not com_granada:
        print("Nenhuma granada do jogador em", dados[0]["mapa"], "- mapa de granadas não gerado")
        return
    fig, axes = plt.subplots(1, 2, figsize=(20, 9.5), facecolor="#0d1014")
    todas = pd.concat(com_granada)
    for ax, lado in zip(axes, ("T", "CT")):
        base(ax, dados, f"{dados[0]['mapa']} — granadas no lado {lado}")
        for tipo, cor in CORES_NADE.items():
            n = todas[(todas["lado"] == lado) & (todas["tipo"] == tipo)]
            if not len(n):
                continue
            if tipo == "flashbang":
                tam = 40 + 45 * n["inimigos_cegos"].fillna(0)
                borda = ["#ff1744" if a else "black" for a in n["aliados_cegos"].fillna(0)]
                lab = f"Flash ({len(n)}) — maior = mais inimigos cegos; borda vermelha = cegou aliado"
                ax.scatter(n["x"], n["y"], s=tam, c=cor, edgecolors=borda, linewidths=1.6, alpha=0.85, label=lab, zorder=4)
            elif tipo == "hegrenade":
                dano = n["dano_he"].fillna(0)
                tam = 40 + 2.2 * dano
                ax.scatter(n["x"], n["y"], s=tam, c=cor, marker="D", edgecolors=["white" if v > 0 else "black" for v in dano],
                           linewidths=1.0, alpha=0.85, label=f"HE ({len(n)}) — maior = mais dano; borda branca = acertou", zorder=4)
            else:
                ax.scatter(n["x"], n["y"], s=55, c=cor, edgecolors="black", linewidths=0.5, alpha=0.8,
                           label=f"{NOME_NADE[tipo]} ({len(n)})", zorder=3)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=1, fontsize=8.5,
                  facecolor="#1e232b", labelcolor="white")
    fig.savefig(saida, dpi=100, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def listar_demos(entradas):
    """Aceita pastas (pega todas as .dem dentro) e arquivos .dem avulsos."""
    demos = []
    for e in entradas:
        if os.path.isdir(e):
            demos += sorted(glob.glob(os.path.join(e, "*.dem")))
        elif e.lower().endswith(".dem") and os.path.isfile(e):
            demos.append(e)
        else:
            sys.exit(f"Demo ou pasta não encontrada: {e}")
    return demos


if __name__ == "__main__":
    # Uso: script.py <pasta ou .dem> [<pasta ou .dem> ...] <saída>
    *entradas, saida = sys.argv[1:]
    os.makedirs(saida, exist_ok=True)
    por_mapa = defaultdict(list)
    for c in listar_demos(entradas):
        print("Lendo", os.path.basename(c), flush=True)
        d = coletar(c)
        por_mapa[d["mapa"]].append(d)
    tabela = {}
    for mapa, dados in por_mapa.items():
        for lado in ("T", "CT"):
            fig_posicoes(dados, lado, os.path.join(saida, f"{mapa}_{lado}_posicoes.png"))
        fig_granadas(dados, os.path.join(saida, f"{mapa}_granadas.png"))
        tabela[mapa] = {
            "partidas": [{"arquivo": d["arquivo"], "rounds": d["pos_round"],
                          "granadas": d["nades"].to_dict("records") if len(d["nades"]) else []} for d in dados]}
    with open(os.path.join(saida, "posicionamento.json"), "w", encoding="utf-8") as f:
        json.dump(tabela, f, ensure_ascii=False, indent=1, default=str)
    print("OK ->", saida)
