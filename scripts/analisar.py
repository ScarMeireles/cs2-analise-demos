# Analisa as demos de CS2 do jogador e gera um resumo por partida (JSON + texto).
# Uso: python analisar.py <pasta ou .dem> [...] <arquivo_saida.json>
import sys, glob, os, json, math
import numpy as np
import pandas as pd
from demoparser2 import DemoParser

# Steam64 do jogador analisado (o analisar_novas.ps1 preenche esta variável de ambiente).
MEU_ID = os.environ.get("CS2_STEAMID")
if not MEU_ID:
    sys.exit("Defina a variável de ambiente CS2_STEAMID com o Steam64 do jogador.")
TICKRATE = 64
JANELA_TRADE = 5 * TICKRATE          # 5 s para considerar uma morte "trocada"
RIFLES = {"ak47", "m4a1", "m4a1_silencer", "m4a4", "galilar", "famas", "sg556", "aug"}
NADES_UTIL = {"flashbang", "hegrenade", "smokegrenade", "molotov", "incgrenade", "decoy"}
VALOR_UTIL = {"flashbang": 200, "hegrenade": 300, "smokegrenade": 300,
              "molotov": 400, "incgrenade": 500, "decoy": 50}


def s(x):
    return str(x) if x is not None else ""


def velocidades(p, ticks, steamid, passo=2):
    """Velocidade horizontal (unidades/s) do jogador em cada tick, pela diferença de posição."""
    ticks = sorted(set(int(t) for t in ticks))
    if not ticks:
        return {}
    todos = sorted(set(ticks) | {t - passo for t in ticks})
    pos = p.parse_ticks(["X", "Y"], ticks=todos)
    pos = pos[pos["steamid"].astype(str) == steamid].set_index("tick")
    vel = {}
    for t in ticks:
        if t in pos.index and (t - passo) in pos.index:
            a, b = pos.loc[t], pos.loc[t - passo]
            vel[t] = math.hypot(a["X"] - b["X"], a["Y"] - b["Y"]) * TICKRATE / passo
    return vel


def inicio_partida(p):
    """Tick em que a partida (sem aquecimento) começa."""
    try:
        ev = p.parse_event("round_announce_match_start")
        if len(ev):
            return int(ev["tick"].max())
    except Exception:
        pass
    return 0


def rendicao(p, t0):
    """(tick, lado vencedor) da rendição; (infinito, None) se a partida foi até o fim.
    A rendição gera um round_end sem round jogado e mata todos os jogadores logo depois."""
    re_ = p.parse_event("round_end")
    re_ = re_[(re_["tick"] >= t0) & re_["reason"].isin(["ct_surrender", "t_surrender"])]
    if not len(re_):
        return math.inf, None
    r = re_.sort_values("tick").iloc[0]
    return int(r["tick"]), r["winner"]


def rounds(p, t0):
    fe = p.parse_event("round_freeze_end")
    fe = fe[fe["tick"] >= t0].sort_values("tick")
    re_ = p.parse_event("round_end")
    re_ = re_[(re_["tick"] >= t0) & (re_["tick"] < rendicao(p, t0)[0])].sort_values("tick")
    inicios = fe["tick"].tolist()
    return inicios, re_


def round_de(tick, inicios):
    """Número do round (1..n) e segundos desde o fim do freeze time."""
    idx = np.searchsorted(inicios, tick, side="right") - 1
    if idx < 0:
        return 0, 0.0
    return idx + 1, (tick - inicios[idx]) / TICKRATE


def analisar(caminho):
    p = DemoParser(caminho)
    h = p.parse_header()
    t0 = inicio_partida(p)
    inicios, fim = rounds(p, t0)
    n_rounds = len(fim)
    t_fim, venceu_rendicao = rendicao(p, t0)   # nada depois da rendição conta

    mortes = p.parse_event("player_death", player=["last_place_name", "X", "Y", "Z", "team_num"],
                           other=["total_rounds_played"])
    mortes = mortes[(mortes["tick"] >= inicios[0]) & (mortes["tick"] < t_fim)].copy()
    for c in ["attacker_steamid", "user_steamid", "assister_steamid"]:
        mortes[c] = mortes[c].astype(str)
    mortes = mortes.sort_values("tick").reset_index(drop=True)

    hurt = p.parse_event("player_hurt", player=["team_num"])
    hurt = hurt[(hurt["tick"] >= inicios[0]) & (hurt["tick"] < t_fim)].copy()
    hurt["attacker_steamid"] = hurt["attacker_steamid"].astype(str)
    hurt["user_steamid"] = hurt["user_steamid"].astype(str)

    # Meu time em cada round (pelo team_num no início de cada round)
    tk = p.parse_ticks(["team_num", "X", "Y", "Z", "is_alive", "last_place_name", "health"],
                       ticks=[int(t) for t in inicios])
    tk["steamid"] = tk["steamid"].astype(str)
    meu_lado = {}
    for i, t in enumerate(inicios):
        linha = tk[(tk["tick"] == t) & (tk["steamid"] == MEU_ID)]
        if len(linha):
            meu_lado[i + 1] = "T" if int(linha["team_num"].iloc[0]) == 2 else "CT"
    if not meu_lado:
        sys.exit(f"O jogador {MEU_ID} não está na demo {os.path.basename(caminho)}. Confira o Steam64.")
    nomes = dict(zip(tk["steamid"], tk["name"]))
    time_de = {}  # time de cada jogador no round 1
    for _, r in tk[tk["tick"] == inicios[0]].iterrows():
        time_de[r["steamid"]] = int(r["team_num"])

    mortes["round"], mortes["seg"] = zip(*[round_de(t, inicios) for t in mortes["tick"]])
    hurt["round"], _ = zip(*[round_de(t, inicios) for t in hurt["tick"]])

    eu_mato = mortes[(mortes["attacker_steamid"] == MEU_ID) & (mortes["user_steamid"] != MEU_ID)]
    eu_morro = mortes[mortes["user_steamid"] == MEU_ID]
    # remove kills em aliados (team kill)
    eu_mato = eu_mato[eu_mato["attacker_team_num"] != eu_mato["user_team_num"]]

    # ---------- Dano real: cada acerto limitado à vida que a vítima tinha antes dele ----------
    hurt = hurt.sort_values("tick")
    vida_antes = []
    ultimo = {}
    for rnd, vit, vida_dep in zip(hurt["round"], hurt["user_steamid"], hurt["health"]):
        vida_antes.append(ultimo.get((rnd, vit), 100))
        ultimo[(rnd, vit)] = vida_dep
    hurt["dmg_health"] = np.minimum(hurt["dmg_health"].to_numpy(), np.array(vida_antes))

    # ---------- Dano (ADR) ----------
    meu_hurt = hurt[hurt["attacker_steamid"] == MEU_ID].copy()
    meu_hurt["inimigo"] = meu_hurt["attacker_team_num"] != meu_hurt["user_team_num"] if "attacker_team_num" in meu_hurt else True
    if "user_team_num" not in meu_hurt.columns:
        meu_hurt["inimigo"] = True
    dano_inim = meu_hurt[meu_hurt["inimigo"] == True]
    dano_cap = dano_inim.groupby(["round", "user_steamid"])["dmg_health"].sum().clip(upper=100).sum()
    adr = dano_cap / n_rounds

    # ADR por lado
    adr_lado = {}
    for lado in ("T", "CT"):
        rs = [r for r, l in meu_lado.items() if l == lado]
        d = dano_inim[dano_inim["round"].isin(rs)].groupby(["round", "user_steamid"])["dmg_health"].sum().clip(upper=100).sum()
        k = eu_mato[eu_mato["round"].isin(rs)]
        m = eu_morro[eu_morro["round"].isin(rs)]
        adr_lado[lado] = {"rounds": len(rs), "adr": round(d / max(len(rs), 1), 1),
                          "kills": int(len(k)), "mortes": int(len(m))}

    # ---------- Hitgroups (onde meus tiros acertam) com armas de fogo ----------
    tiros = dano_inim[~dano_inim["weapon"].isin(NADES_UTIL | {"inferno", "knife", "taser"})]
    hg = tiros["hitgroup"].value_counts(normalize=True).round(3).to_dict()
    rif = tiros[tiros["weapon"].isin(RIFLES)]
    hg_rifle = rif["hitgroup"].value_counts(normalize=True).round(3).to_dict()

    # ---------- Duelos de abertura ----------
    primeiras = mortes.groupby("round").head(1)
    abertura = {"venceu": int((primeiras["attacker_steamid"] == MEU_ID).sum()),
                "perdeu": int((primeiras["user_steamid"] == MEU_ID).sum())}

    # ---------- Trades ----------
    minhas_mortes = []
    for _, m in eu_morro.iterrows():
        assassino = m["attacker_steamid"]
        depois = mortes[(mortes["tick"] > m["tick"]) & (mortes["tick"] <= m["tick"] + JANELA_TRADE)]
        trocada = bool(((depois["user_steamid"] == assassino) &
                        (depois["attacker_team_num"] == m["user_team_num"])).any())
        minhas_mortes.append({**m.to_dict(), "trocada": trocada})

    # Eu troquei aliados?
    aliados_mortos = mortes[(mortes["user_team_num"] == mortes["user_team_num"]) &
                            (mortes["user_steamid"] != MEU_ID)]
    oport_trade = troquei = 0
    for _, m in mortes.iterrows():
        if m["user_steamid"] == MEU_ID or m["user_steamid"] == m["attacker_steamid"]:
            continue
        lado_round = meu_lado.get(m["round"])
        if lado_round is None:
            continue
        meu_num = 2 if lado_round == "T" else 3
        if m["user_team_num"] != meu_num:
            continue
        # eu estava vivo naquele momento?
        ja_morri = ((eu_morro["round"] == m["round"]) & (eu_morro["tick"] < m["tick"])).any()
        if ja_morri:
            continue
        oport_trade += 1
        depois = mortes[(mortes["tick"] > m["tick"]) & (mortes["tick"] <= m["tick"] + JANELA_TRADE)]
        if ((depois["attacker_steamid"] == MEU_ID) & (depois["user_steamid"] == m["attacker_steamid"])).any():
            troquei += 1

    # ---------- Distância do aliado vivo mais próximo quando morri + utilitária na mão ----------
    ticks_morte = [int(t) for t in eu_morro["tick"]]
    detalhes_morte = []
    if ticks_morte:
        pos = p.parse_ticks(["X", "Y", "Z", "team_num", "is_alive", "inventory", "active_weapon_name",
                             "balance"],
                            ticks=[t - 1 for t in ticks_morte])
        vel_morte = velocidades(p, [t - 1 for t in ticks_morte], MEU_ID)
        pos["steamid"] = pos["steamid"].astype(str)
        for mm in minhas_mortes:
            t = int(mm["tick"]) - 1
            fr = pos[pos["tick"] == t]
            eu = fr[fr["steamid"] == MEU_ID]
            if not len(eu):
                continue
            eu = eu.iloc[0]
            aliados = fr[(fr["team_num"] == eu["team_num"]) & (fr["steamid"] != MEU_ID) & (fr["is_alive"] == True)]
            dist = None
            if len(aliados):
                dist = float(np.min(np.sqrt((aliados["X"] - eu["X"]) ** 2 + (aliados["Y"] - eu["Y"]) ** 2)))
            inv = list(eu["inventory"]) if eu["inventory"] is not None else []
            util = [i for i in inv if i and any(k in i.lower() for k in ["flash", "grenade", "molotov", "incendiary", "decoy", "smoke"])]
            valor = 0
            for u in util:
                ul = u.lower()
                valor += 200 if "flash" in ul else 300 if ("high explosive" in ul or "he " in ul or ul.startswith("he")) else 300 if "smoke" in ul else 400 if "molotov" in ul else 500 if "incendiary" in ul else 50 if "decoy" in ul else 0
            vel = vel_morte.get(t, float("nan"))
            detalhes_morte.append({
                "round": int(mm["round"]), "lado": meu_lado.get(int(mm["round"])),
                "seg_no_round": round(float(mm["seg"]), 1), "local": mm.get("user_last_place_name"), "local_matador": mm.get("attacker_last_place_name"),
                "arma_minha": eu["active_weapon_name"], "arma_dele": mm["weapon"],
                "matador": nomes.get(mm["attacker_steamid"], mm["attacker_name"]),
                "hs_em_mim": bool(mm["headshot"]), "dist_inimigo": round(float(mm["distance"]), 1) if mm["distance"] is not None else None,
                "aliado_mais_perto_u": round(dist) if dist is not None else None,
                "aliados_vivos": int(len(aliados)),
                "trocada": mm["trocada"], "util_na_mao": util, "valor_util": valor,
                "velocidade_ao_morrer": round(vel), "estava_cego": False,
                "primeira_morte_round": bool(((primeiras["round"] == mm["round"]) & (primeiras["user_steamid"] == MEU_ID)).any()),
            })

    # ---------- Velocidade ao atirar (counter-strafe) ----------
    fire = p.parse_event("weapon_fire")
    fire = fire[(fire["tick"] >= inicios[0]) & (fire["tick"] < t_fim) & (fire["user_steamid"].astype(str) == MEU_ID)].copy()
    vf = velocidades(p, fire["tick"].tolist(), MEU_ID)
    fire["vel"] = [vf.get(int(t), np.nan) for t in fire["tick"]]
    fire["arma"] = fire["weapon"].str.replace("weapon_", "", regex=False)
    fr_rif = fire[fire["arma"].isin(RIFLES)]
    fr_awp = fire[fire["arma"].isin({"awp", "ssg08"})]
    # Primeiro tiro de cada rajada: tiro sem outro tiro da mesma arma nos 0,4 s anteriores
    fr_rif = fr_rif.sort_values("tick")
    primeiro = fr_rif[fr_rif["tick"].diff().fillna(9999) > 0.4 * TICKRATE]
    cs = {
        "rifle_tiros": int(len(fr_rif)),
        "rifle_1o_tiro_parado_pct": round(float((primeiro["vel"] <= 40).mean() * 100), 1) if len(primeiro) else None,
        "rifle_1o_tiro_rapido_pct": round(float((primeiro["vel"] > 100).mean() * 100), 1) if len(primeiro) else None,
        "rifle_tiros_por_rajada": round(len(fr_rif) / max(len(primeiro), 1), 1),
        "awp_tiros": int(len(fr_awp)),
        "awp_parado_pct": round(float((fr_awp["vel"] <= 40).mean() * 100), 1) if len(fr_awp) else None,
    }

    # ---------- Utilitária ----------
    blind = p.parse_event("player_blind")
    blind = blind[(blind["tick"] >= inicios[0]) & (blind["tick"] < t_fim) & (blind["attacker_steamid"].astype(str) == MEU_ID)].copy()
    blind["user_steamid"] = blind["user_steamid"].astype(str)
    blind["round"], _ = zip(*[round_de(t, inicios) for t in blind["tick"]]) if len(blind) else ([], [])
    def eh_inimigo(row):
        lado = meu_lado.get(row["round"])
        meu_num = 2 if lado == "T" else 3
        return time_de.get(row["user_steamid"], -1) != meu_num if row["round"] in meu_lado else None
    # time de cada jogador muda na troca de lado: compara com o team do jogador naquele round
    lados_jog = tk.set_index(["tick", "steamid"])["team_num"].to_dict()
    def time_no_round(sid, rnd):
        if rnd < 1 or rnd > len(inicios):
            return None
        return lados_jog.get((inicios[rnd - 1], sid))
    if len(blind):
        blind["vitima_time"] = [time_no_round(sid, r) for sid, r in zip(blind["user_steamid"], blind["round"])]
        blind["meu_time"] = [2 if meu_lado.get(r) == "T" else 3 for r in blind["round"]]
        bl_ok = blind[(blind["blind_duration"] >= 1.0) & (blind["user_steamid"] != MEU_ID)]
        inim = bl_ok[bl_ok["vitima_time"] != bl_ok["meu_time"]]
        alia = bl_ok[bl_ok["vitima_time"] == bl_ok["meu_time"]]
    else:
        inim = alia = blind
    det = p.parse_event("flashbang_detonate")
    n_flash = int(((det["user_steamid"].astype(str) == MEU_ID) & (det["tick"] < t_fim)).sum()) if len(det) else 0
    he_det = p.parse_event("hegrenade_detonate")
    n_he = int(((he_det["user_steamid"].astype(str) == MEU_ID) & (he_det["tick"] < t_fim)).sum()) if len(he_det) else 0
    smk = p.parse_event("smokegrenade_detonate")
    n_smoke = int(((smk["user_steamid"].astype(str) == MEU_ID) & (smk["tick"] < t_fim)).sum()) if len(smk) else 0
    mol = p.parse_event("inferno_startburn")
    n_molly = int(((mol["user_steamid"].astype(str) == MEU_ID) & (mol["tick"] < t_fim)).sum()) if len(mol) and "user_steamid" in mol else 0

    he_dano = meu_hurt[meu_hurt["weapon"] == "hegrenade"]
    he_inim = he_dano[he_dano["inimigo"] == True]["dmg_health"].sum()
    he_alia = he_dano[he_dano["inimigo"] == False]["dmg_health"].sum()
    fogo = meu_hurt[meu_hurt["weapon"].isin(["inferno", "molotov", "incgrenade"])]
    fogo_inim = fogo[fogo["inimigo"] == True]["dmg_health"].sum()

    util = {
        "flashes": n_flash, "inimigos_cegos": int(len(inim)), "aliados_cegos": int(len(alia)),
        "inim_por_flash": round(len(inim) / max(n_flash, 1), 2),
        "tempo_medio_cego_inim": round(float(inim["blind_duration"].mean()), 2) if len(inim) else 0,
        "he": n_he, "dano_he_inimigo": int(he_inim), "dano_he_aliado": int(he_alia),
        "dano_por_he": round(he_inim / max(n_he, 1), 1),
        "smokes": n_smoke, "molotovs": n_molly, "dano_fogo_inimigo": int(fogo_inim),
    }

    # ---------- Multi-kills e kills por round ----------
    kpr = eu_mato.groupby("round").size()
    multi = {f"{k}k": int((kpr == k).sum()) for k in (2, 3, 4, 5)}

    # ---------- Placar ----------
    placar_meu = 0
    for i, r in enumerate(fim.itertuples()):
        lado = meu_lado.get(i + 1)
        if lado and r.winner == lado:
            placar_meu += 1
    placar_dele = n_rounds - placar_meu
    if venceu_rendicao:   # a rendição vale um round no placar, mas não é um round jogado
        if venceu_rendicao == meu_lado.get(n_rounds):
            placar_meu += 1
        else:
            placar_dele += 1

    kills_por_arma = eu_mato["weapon"].value_counts().to_dict()
    return {
        "arquivo": os.path.basename(caminho), "mapa": h.get("map_name"),
        "rounds": n_rounds, "placar": f"{placar_meu}:{placar_dele}",
        "kills": int(len(eu_mato)), "mortes": int(len(eu_morro)),
        "hs_kills_pct": round(float(eu_mato["headshot"].mean() * 100), 1) if len(eu_mato) else 0,
        "adr": round(adr, 1), "por_lado": adr_lado,
        "abertura": abertura,
        "mortes_trocadas": sum(1 for m in minhas_mortes if m["trocada"]),
        "trades_feitos": troquei, "oportunidades_trade": oport_trade,
        "hitgroup_todas": hg, "hitgroup_rifles": hg_rifle,
        "counter_strafe": cs, "utilitaria": util, "multikills": multi,
        "kills_por_arma": kills_por_arma, "mortes_detalhe": detalhes_morte,
    }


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
    resultados = []
    for c in listar_demos(entradas):
        print("Analisando", os.path.basename(c), flush=True)
        resultados.append(analisar(c))
    with open(saida, "w", encoding="utf-8") as f:
        json.dump(resultados, f, ensure_ascii=False, indent=1, default=str)
    print("OK ->", saida)
