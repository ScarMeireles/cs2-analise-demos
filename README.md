# CS2 Análise de Demos

Ferramenta para Windows que lê as demos (`.dem`) das suas partidas de Counter-Strike 2 e mostra onde você está errando: posicionamento, trades, primeiro tiro do rifle e uso de granadas. Tudo roda no seu computador; nada é enviado para a internet.

## O que ela gera

Cada análise cria uma pasta `relatorios\analise_<data>\` com:

| Arquivo | Conteúdo |
|---|---|
| `resumo.txt` | K/D, ADR por lado, duelos de abertura, trades, mortes isoladas, counter-strafe, granadas e metas |
| `<mapa>_T_posicoes.png` e `<mapa>_CT_posicoes.png` | Mapa de calor de onde você ficou, com as suas mortes e kills |
| `<mapa>_granadas.png` | Onde suas granadas estouraram, quantos cegaram e quanto dano deram |
| `analise.json` e `posicionamento.json` | Dados brutos de cada partida e round |

## Instalação

1. Instale o [Python 3.12](https://www.python.org/downloads/).
2. Baixe este repositório (**Code → Download ZIP** ou `git clone`) e abra o PowerShell dentro da pasta.
3. Crie o ambiente Python e instale as bibliotecas:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. Crie a sua configuração:

   ```powershell
   Copy-Item config.exemplo.json config.json
   ```

   Abra o `config.json` e preencha:
   - `steamId`: o seu Steam64, um número de 17 dígitos. Na Steam, ele aparece em **Detalhes da conta**, como "ID Steam".
   - `replays`: a pasta `replays` do seu CS2. No JSON, cada barra é dupla (`\\`).
   - `metas`: opcional. Ajuste os valores, inclua `"inicial"` para registrar de onde você partiu ou apague o que não quiser acompanhar.

Se o PowerShell bloquear o script, rode uma vez:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Como usar

Baixe as demos no CS2 em **Assistir → Suas partidas** e depois:

```powershell
# Lista as 10 demos mais recentes, sem analisar
.\analisar_novas.ps1

# Analisa as 3 mais recentes
.\analisar_novas.ps1 -Ultimas 3

# Analisa só as demos escolhidas
.\analisar_novas.ps1 -Demos match730_xxx.dem,match730_yyy.dem
```

Para analisar outro jogador, informe o Steam64 dele e, se quiser, outras pastas:

```powershell
.\analisar_novas.ps1 -Todas -SteamId <Steam64> -Replays .\Amigo\replays -Destino .\Amigo\relatorios
```

As metas só aparecem quando o jogador analisado é o do `config.json`.

## Como ler as métricas

| Métrica | Significado |
|---|---|
| Morte trocada | Um aliado matou quem matou você em até 5 segundos |
| Morte isolada | Nenhum aliado vivo a menos de cerca de 700 unidades |
| 1º tiro parado | Primeiro tiro da rajada de rifle a até 40 unidades/s |
| Inimigo ou aliado cego | Cegueira de pelo menos 1 segundo |

## Configs de treino

Copie `configs\treino.cfg` e `configs\padrao.cfg` para a pasta `game\csgo\cfg` do CS2. Em uma partida de treino offline, digite no console:

- `exec treino`: munição infinita, trajetória das granadas, impactos dos tiros e velocidade na tela.
- `exec padrao`: desfaz tudo e volta aos valores normais.

## Licença

[MIT](LICENSE). Projeto independente, sem vínculo com a Valve. A leitura das demos usa a biblioteca [demoparser2](https://github.com/LaihoE/demoparser).
