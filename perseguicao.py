import time
import threading
from dataclasses import dataclass

import cv2
import numpy as np
import mss
import pydirectinput
import keyboard

import batalha
from detector_nivel import (
    capturar_regiao,
    capturar_tela_inteira,
    detectar_em_batalha,
    detectar_niveis,
    detectar_transicao_preta,
    selecionar_exclusoes,
    selecionar_regiao,
    selecionar_zona_indicador_batalha,
)

pydirectinput.PAUSE = 0  # sem delay automatico entre inputs do pydirectinput

TECLA_PARAR = "f12"


def registrar_botao_parar(evento_parar: threading.Event, tecla: str = TECLA_PARAR) -> None:
    """
    Registra um hotkey GLOBAL: funciona mesmo com o jogo em foco, sem
    precisar voltar pro terminal/VSCode pra dar Ctrl+C. Ao apertar a tecla,
    ativa o evento de parada, que o loop principal checa a cada iteracao.
    """
    keyboard.add_hotkey(tecla, evento_parar.set)
    print(f"Aperte '{tecla.upper()}' a qualquer momento pra encerrar o programa com seguranca.")


@dataclass
class Alvo:
    bbox: tuple[int, int, int, int]
    ultimo_visto: float

    @property
    def centro(self) -> tuple[int, int]:
        x, y, w, h = self.bbox
        return (x + w // 2, y + h // 2)


def selecionar_zona_alvo(frame: np.ndarray) -> tuple[int, int, int, int]:
    """
    Marca a 'zona doce': se o alvo estiver dentro dela, a mira esta boa e
    podemos andar pra frente. Marque perto do centro mas DESLOCADA (ex: pra
    direita), fora da zona de exclusao do nome do personagem.
    """
    print("Marque a zona-alvo: perto do centro, mas deslocada pra fora da area do Samirr.")
    nome = "Selecionar zona-alvo"
    cv2.namedWindow(nome, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(nome, cv2.WND_PROP_TOPMOST, 1)
    cv2.waitKey(1)
    x, y, w, h = cv2.selectROI(nome, frame, showCrosshair=True)
    cv2.destroyWindow(nome)
    return (x, y, w, h)


def _centro(bbox: tuple[int, int, int, int]) -> tuple[int, int]:
    x, y, w, h = bbox
    return (x + w // 2, y + h // 2)


def _dist(p1: tuple[int, int], p2: tuple[int, int]) -> float:
    return ((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2) ** 0.5


def escolher_candidato(
    candidatos: list[tuple[int, int, int, int]],
    alvo_atual: Alvo | None,
    zona_alvo_centro: tuple[int, int],
    dist_max_rastreio: int = 120,
) -> tuple[int, int, int, int] | None:
    """
    Mantem a IDENTIDADE do alvo entre frames: se ja existe um alvo travado,
    prioriza o candidato mais proximo dele (evita trocar de Pokemon do nada
    quando ha varios na tela). So aceita a troca se o mais proximo estiver
    dentro de dist_max_rastreio - senao considera que o alvo antigo sumiu.

    Sem alvo travado, escolhe o candidato mais proximo da zona-alvo.
    """
    if not candidatos:
        return None

    if alvo_atual is not None:
        c_atual = alvo_atual.centro
        melhor = min(candidatos, key=lambda b: _dist(_centro(b), c_atual))
        if _dist(_centro(melhor), c_atual) <= dist_max_rastreio:
            return melhor

    return min(candidatos, key=lambda b: _dist(_centro(b), zona_alvo_centro))


def girar_camera(tecla: str, duracao: float) -> None:
    """Segura a setinha por 'duracao' segundos - controla o erro angular."""
    pydirectinput.keyDown(tecla)
    time.sleep(duracao)
    pydirectinput.keyUp(tecla)


def parar_movimento() -> None:
    pydirectinput.keyUp("w")


def andar_frente() -> None:
    pydirectinput.keyDown("w")


# --- Parametros de controle (ajuste na pratica observando o debug) ---
TOLERANCIA_PX = 25       # erro horizontal aceitavel dentro da zona-alvo
GANHO_GIRO = 0.0006      # segundos de tecla segurada por pixel de erro
GIRO_MIN = 0.02
GIRO_MAX = 0.12
TIMEOUT_PERDIDO = 1.5    # segundos sem ver o alvo antes de voltar pra busca completa
TIMEOUT_PERSEGUICAO = 30.0  # 1 minuto perseguindo sem entrar em batalha -> descarta alvo atual


def aguardar_estabilizacao(
    capturar_frame,
    zona_indicador: tuple[int, int, int, int],
    quer_em_batalha: bool,
    evento_parar: threading.Event,
    atualizar_gui=None,
    timeout: float = 3.0,
) -> bool:
    """
    Espera ate a tela sair da transicao preta E o indicador de batalha
    bater com o estado esperado (True = estabilizou DENTRO da batalha,
    False = estabilizou DE VOLTA na exploracao).

    Sem isso, a CAUDA da transicao preta (que ainda esta visivel por uma
    fracao de segundo depois de resolver_batalha() confirmar a saida) pode
    disparar uma deteccao de ENTRADA falsa assim que o loop principal volta
    a checar - foi exatamente o bug do redisparo logo apos o primeiro
    descarte.

    Se atualizar_gui for passado, redesenha a janela de debug com o frame
    ATUAL a cada checagem (mantem a visualizacao realmente viva, nao so
    "nao travada"). Senao, cai pra um waitKey(1) simples.

    Retorna True se estabilizou dentro do timeout, False se estourou.
    """
    inicio = time.time()
    while time.time() - inicio < timeout:
        if evento_parar.is_set():
            return False
        frame = capturar_frame()
        preto = detectar_transicao_preta(frame)
        em_batalha_agora = detectar_em_batalha(frame, zona_indicador)
        if atualizar_gui is not None:
            atualizar_gui(frame)
        else:
            cv2.waitKey(1)
        if not preto and em_batalha_agora == quer_em_batalha:
            return True
        time.sleep(0.05)
    return False


def main() -> None:
    evento_parar = threading.Event()
    registrar_botao_parar(evento_parar)

    with mss.MSS() as sct:
        monitor_index = 1
        frame_inicial = capturar_tela_inteira(sct, monitor_index)
        monitor_info = sct.monitors[monitor_index]
        regiao = selecionar_regiao(frame_inicial, monitor_info["left"], monitor_info["top"])

        frame_regiao = capturar_regiao(sct, regiao)
        zonas_excluidas = selecionar_exclusoes(frame_regiao)
        zona_alvo = selecionar_zona_alvo(frame_regiao)
        zona_alvo_centro = _centro(zona_alvo)

        input(
            "Configuracao de exploracao pronta.\n"
            "Agora ENTRE NUMA BATALHA MANUALMENTE (ande ate um Pokemon) e, "
            "com a interface de batalha na tela, volte aqui e aperte ENTER..."
        )
        print("Aguardando 3s pra voce trocar de janela...")
        time.sleep(3)
        frame_em_batalha = capturar_regiao(sct, regiao)
        zona_indicador = selecionar_zona_indicador_batalha(frame_em_batalha)

        input(
            "Agora clique no pixel VERMELHO da opcao de abandonar a batalha.\n"
            "(continue naquela mesma batalha manual ate a opcao vermelha aparecer, "
            "depois aperte ENTER aqui pra abrir a selecao)..."
        )
        print("Aguardando 3s pra voce trocar de janela...")
        time.sleep(3)
        frame_com_opcao = capturar_regiao(sct, regiao)
        ponto_opcao = batalha.selecionar_ponto(frame_com_opcao, "Selecionar pixel vermelho (abandonar batalha)")

        print("Calibracao completa. Pode sair dessa batalha manual - o bot assume a partir daqui.")

        alvo_travado: Alvo | None = None
        ultima_direcao = "right"  # memoria de curto prazo pra retomar busca
        em_batalha = False
        tempo_inicio_perseguicao = time.time()  # protecao contra soft lock (item 3)

        nome_debug = f"Debug - Perseguicao (janela nao precisa de foco, {TECLA_PARAR.upper()} encerra)"
        cv2.namedWindow(nome_debug, cv2.WINDOW_NORMAL)
        cv2.moveWindow(nome_debug, 0, 0)
        cv2.resizeWindow(nome_debug, 480, 320)

        def mostrar_debug(frame: np.ndarray, status: str | None = None) -> None:
            """
            Desenha as zonas + status e atualiza a janela. Usada tanto no
            loop normal quanto injetada como callback dentro da batalha,
            pra manter a visualizacao VIVA (nao so "nao travada") durante
            todo o ciclo, incluindo os varios segundos de resolver_batalha().
            """
            vis = frame.copy()
            zx0, zy0, zw, zh = zona_alvo
            cv2.rectangle(vis, (zx0, zy0), (zx0 + zw, zy0 + zh), (255, 128, 0), 2)
            ix, iy, iw, ih = zona_indicador
            cv2.rectangle(vis, (ix, iy), (ix + iw, iy + ih), (255, 0, 255), 2)
            for (ex, ey, ew, eh) in zonas_excluidas:
                cv2.rectangle(vis, (ex, ey), (ex + ew, ey + eh), (0, 0, 255), 2)
            if status:
                cv2.putText(vis, status, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            cv2.imshow(nome_debug, vis)
            cv2.waitKey(1)

        try:
            while not evento_parar.is_set():
                frame = capturar_regiao(sct, regiao)
                agora = time.time()
                candidatos: list[tuple[int, int, int, int]] = []

                if not em_batalha:
                    # Checa a cada frame, "em paralelo" com a perseguicao normal -
                    # o flash preto para o movimento na hora; a zona indicadora
                    # confirma de forma persistente (cobre o caso do flash ter
                    # sido perdido entre um girar_camera() e outro).
                    if detectar_transicao_preta(frame) or detectar_em_batalha(frame, zona_indicador):
                        em_batalha = True
                        parar_movimento()
                        tempo_inicio_perseguicao = time.time()  # a perseguicao "funcionou", reseta o cronometro
                        print(f"[{time.strftime('%H:%M:%S')}] Possivel batalha, aguardando estabilizar...")

                        capturar_atual = lambda: capturar_regiao(sct, regiao)

                        # So confia na deteccao depois que a transicao preta
                        # some de vez E o indicador branco confirma - evita
                        # comecar a atacar ainda no meio da animacao de entrada.
                        aguardar_estabilizacao(
                            capturar_atual, zona_indicador, True, evento_parar,
                            atualizar_gui=lambda f: mostrar_debug(f, "AGUARDANDO BATALHA"),
                        )

                        if evento_parar.is_set():
                            break

                        print(f"[{time.strftime('%H:%M:%S')}] Batalha confirmada! Resolvendo...")
                        resolvido = batalha.resolver_batalha(
                            capturar_frame=capturar_atual,
                            ponto_opcao=ponto_opcao,
                            evento_parar=evento_parar,
                            atualizar_gui=lambda f: mostrar_debug(f, "EM BATALHA"),
                        )

                        if evento_parar.is_set():
                            break

                        if resolvido:
                            # Mesma logica na saida: espera a cauda da transicao
                            # preta sumir de vez antes de voltar a checar entrada -
                            # esse era o bug do redisparo logo apos o descarte.
                            aguardar_estabilizacao(
                                capturar_atual, zona_indicador, False, evento_parar,
                                atualizar_gui=lambda f: mostrar_debug(f, "SAINDO DA BATALHA"),
                            )
                        else:
                            # resolver_batalha() identificou FALSO POSITIVO (ficou
                            # tempo demais atacando sem o pixel mudar) - nao teve
                            # batalha de verdade pra sair, entao pula a espera.
                            print(f"[{time.strftime('%H:%M:%S')}] Falso positivo de batalha - voltando direto.")

                        em_batalha = False
                        alvo_travado = None  # evita perseguir um alvo que ja nao existe mais
                        print(f"[{time.strftime('%H:%M:%S')}] Retomando perseguicao.")
                    else:
                        # Protecao contra soft lock: 1 minuto perseguindo sem
                        # nunca entrar em batalha (detector grudado em algo
                        # errado, angulo de camera ruim, etc.) -> descarta o
                        # alvo atual pra forcar escolher outro candidato.
                        if agora - tempo_inicio_perseguicao > TIMEOUT_PERSEGUICAO:
                            print(
                                f"[{time.strftime('%H:%M:%S')}] Mais de {TIMEOUT_PERSEGUICAO:.0f}s "
                                "perseguindo sem sucesso - descartando alvo atual."
                            )
                            alvo_travado = None
                            tempo_inicio_perseguicao = time.time()

                        candidatos = detectar_niveis(frame, zonas_excluidas=zonas_excluidas)
                        escolhido = escolher_candidato(candidatos, alvo_travado, zona_alvo_centro)

                        if escolhido is not None:
                            alvo_travado = Alvo(bbox=escolhido, ultimo_visto=agora)
                            cx, cy = alvo_travado.centro
                            zx, zy = zona_alvo_centro
                            erro_x = cx - zx

                            if abs(erro_x) > TOLERANCIA_PX:
                                parar_movimento()  # ajusta mira antes de andar
                                tecla = "right" if erro_x > 0 else "left"
                                ultima_direcao = tecla
                                duracao = min(GIRO_MAX, max(GIRO_MIN, abs(erro_x) * GANHO_GIRO))
                                girar_camera(tecla, duracao)
                            else:
                                andar_frente()

                        else:
                            parar_movimento()
                            if alvo_travado is not None and (agora - alvo_travado.ultimo_visto) < TIMEOUT_PERDIDO:
                                girar_camera(ultima_direcao, GIRO_MIN)
                            else:
                                alvo_travado = None
                                girar_camera(ultima_direcao, GIRO_MIN * 1.5)

                # --- debug visual ---
                vis = frame.copy()
                zx0, zy0, zw, zh = zona_alvo
                cv2.rectangle(vis, (zx0, zy0), (zx0 + zw, zy0 + zh), (255, 128, 0), 2)
                ix, iy, iw, ih = zona_indicador
                cv2.rectangle(vis, (ix, iy), (ix + iw, iy + ih), (255, 0, 255), 2)
                for (ex, ey, ew, eh) in zonas_excluidas:
                    cv2.rectangle(vis, (ex, ey), (ex + ew, ey + eh), (0, 0, 255), 2)
                for (x, y, w, h) in candidatos:
                    cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 1)
                if alvo_travado is not None and not em_batalha:
                    x, y, w, h = alvo_travado.bbox
                    cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 165, 255), 3)

                cv2.imshow(nome_debug, vis)
                cv2.waitKey(1)  # so processa eventos da janela, nao usamos mais pra sair
        finally:
            parar_movimento()
            keyboard.remove_hotkey(TECLA_PARAR)

    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()