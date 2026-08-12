import time
from typing import Callable

import cv2
import numpy as np
import pydirectinput

from detector_nivel import detectar_transicao_preta  # reaproveita a deteccao de flash preto

# --- Configuracao simples (troque aqui quando a logica de captura existir) ---
MODO_CAPTURA = False  # False = sempre descarta. True = tentaria capturar (ainda nao implementado).

TECLA_ATAQUE = "1"
TECLA_DESCARTE = "c"
INTERVALO_SPAM = 0.4            # segundos entre apertos de ataque
DELAY_ANTES_DESCARTE = 0.6      # pequeno delay depois do pixel mudar, antes da 1a tentativa
DELAY_ANTES_TENTATIVA = 1.5     # delay antes de CADA tentativa de apertar C (incluindo repeticoes)
TIMEOUT_TRANSICAO_PRETA = 5.0   # segundos max esperando o preto por tentativa
MAX_TENTATIVAS_DESCARTE = 4     # quantas vezes tenta apertar C antes de desistir
TIMEOUT_BATALHA_ATAQUE = 30.0  # 2 min atacando sem o pixel mudar -> provavel falso positivo
TIMEOUT_ESTABILIZAR_VERMELHO = 3.0  # segundos esperando o pixel FICAR vermelho antes de comecar a atacar
SENSIBILIDADE_VERMELHO = 40     # quanto R precisa exceder G e B pra contar como "vermelho"


def _pump(atualizar_gui, frame: np.ndarray) -> None:
    """
    Mantem a janela de debug REALMENTE viva durante esperas longas: se um
    callback de atualizacao foi passado, redesenha com o frame atual (nao
    so processa eventos as cegas). Sem isso a imagem fica estatica por
    varios segundos durante a batalha, o que parece (e as vezes vira de
    fato) uma janela travada.
    """
    if atualizar_gui is not None:
        atualizar_gui(frame)
    else:
        cv2.waitKey(1)


def _aguardar_pixel_mudar(
    capturar_frame: Callable[[], np.ndarray],
    ponto_opcao: tuple[int, int],
    duracao: float,
    atualizar_gui,
    passo: float = 0.05,
) -> bool:
    """
    Checa o pixel a cada 'passo' segundos (bem mais frequente que o
    intervalo entre ataques), retornando True assim que ele deixar de ser
    vermelho - sem precisar esperar o restante de 'duracao'. Isso reduz a
    latencia de deteccao de ~INTERVALO_SPAM inteiro pra ~passo.
    """
    fim = time.time() + duracao
    while time.time() < fim:
        frame = capturar_frame()
        _pump(atualizar_gui, frame)
        if not eh_vermelho(cor_pixel(frame, ponto_opcao)):
            return True
        time.sleep(min(passo, max(0, fim - time.time())))
    return False


def _esperar_pump(duracao: float, capturar_frame: Callable[[], np.ndarray], atualizar_gui, passo: float = 0.05) -> None:
    """Espera 'duracao' segundos, atualizando a janela de debug a cada passo."""
    fim = time.time() + duracao
    while time.time() < fim:
        _pump(atualizar_gui, capturar_frame())
        time.sleep(min(passo, max(0, fim - time.time())))


def selecionar_ponto(frame: np.ndarray, titulo: str = "Selecionar pixel") -> tuple[int, int]:
    """
    Clique num ponto especifico da imagem (ex: a opcao de abandonar a
    batalha, que fica vermelha) e aperte qualquer tecla pra confirmar.
    Mais preciso que selectROI pra marcar UM pixel especifico.
    """
    estado: dict = {}

    def _clique(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN:
            estado["xy"] = (x, y)

    cv2.namedWindow(titulo, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(titulo, cv2.WND_PROP_TOPMOST, 1)
    cv2.setMouseCallback(titulo, _clique)
    print(f"[{titulo}] Clique no pixel desejado e aperte qualquer tecla pra confirmar.")

    while True:
        vis = frame.copy()
        if "xy" in estado:
            cv2.circle(vis, estado["xy"], 4, (0, 255, 0), -1)
        cv2.imshow(titulo, vis)
        tecla = cv2.waitKey(20) & 0xFF
        if "xy" in estado and tecla != 255:
            break

    cv2.destroyWindow(titulo)
    return estado["xy"]


def cor_pixel(frame: np.ndarray, ponto: tuple[int, int]) -> np.ndarray:
    x, y = ponto
    return frame[y, x].astype(np.int16)  # BGR


def eh_vermelho(cor_bgr: np.ndarray, sensibilidade: float = SENSIBILIDADE_VERMELHO) -> bool:
    """
    Verifica se uma cor (BGR) e um tom de vermelho: canal R bem mais alto
    que G e B. Mais robusto que comparar distancia pra uma cor de
    referencia fixa, porque tolera pequenas variacoes de iluminacao entre
    a calibracao e o uso real - o que importa e a RELACAO entre os canais,
    nao o valor exato.
    """
    b, g, r = int(cor_bgr[0]), int(cor_bgr[1]), int(cor_bgr[2])
    return r > 120 and (r - g) > sensibilidade and (r - b) > sensibilidade


def _aguardar_pixel_ficar_vermelho(
    capturar_frame: Callable[[], np.ndarray],
    ponto_opcao: tuple[int, int],
    timeout: float,
    atualizar_gui,
    evento_parar=None,
    passo: float = 0.05,
) -> bool:
    """
    Espera ate 'timeout' segundos o pixel da opcao de abandonar FICAR
    vermelho antes de comecar a atacar. A UI de batalha renderiza em
    camadas - o fundo branco (zona indicadora, checado la fora em
    aguardar_estabilizacao) pode aparecer um pouco ANTES da opcao vermelha
    especifica, entao mesmo depois da entrada na batalha ser confirmada,
    esse pixel pode ainda nao ter desenhado. Retorna True se ficou
    vermelho dentro do timeout, False se estourou (nesse caso ainda
    seguimos em frente - o timeout de TIMEOUT_BATALHA_ATAQUE la na Fase 1
    continua protegendo contra um falso positivo de verdade).
    """
    fim = time.time() + timeout
    while time.time() < fim:
        if evento_parar is not None and evento_parar.is_set():
            return False
        frame = capturar_frame()
        _pump(atualizar_gui, frame)
        if eh_vermelho(cor_pixel(frame, ponto_opcao)):
            return True
        time.sleep(min(passo, max(0, fim - time.time())))
    return False


def resolver_batalha(
    capturar_frame: Callable[[], np.ndarray],
    ponto_opcao: tuple[int, int],
    evento_parar=None,
    atualizar_gui: Callable[[np.ndarray], None] | None = None,
) -> bool:
    """
    Roda o ciclo de uma batalha ja em andamento:
      1. Enquanto o pixel da opcao de abandonar estiver VERMELHO, ataca
         (a opcao some quando o oponente e derrotado). Checagem rapida
         (~50ms), nao presa ao intervalo entre ataques. Se passar de
         TIMEOUT_BATALHA_ATAQUE sem o pixel mudar, assume FALSO POSITIVO
         (nao era uma batalha de verdade) e retorna sem tentar descartar.
      2. Quando parar de ser vermelho -> pequeno delay -> aperta descarte.
         Se a transicao preta nao for confirmada, tenta de novo (delay
         antes de cada tentativa) ate MAX_TENTATIVAS_DESCARTE vezes, antes
         de desistir e seguir em frente.

    capturar_frame: funcao sem argumentos que retorna o frame atual (o
    chamador injeta isso, ja fechado sobre sct/regiao - mantem esse modulo
    desacoplado do mss).
    evento_parar: threading.Event opcional - se for setado durante a
    batalha, a funcao para o que estiver fazendo e retorna na hora.
    atualizar_gui: callback opcional Callable[[frame], None] - se passado,
    eh chamado com o frame atual em vez de um waitKey as cegas, mantendo a
    janela de debug realmente atualizada (nao so "nao travada") durante
    toda a batalha.

    Retorna True se uma batalha de verdade foi resolvida (derrotado e
    descartado, com ou sem sucesso na confirmacao final). Retorna False
    se foi identificado como FALSO POSITIVO (ficou preso atacando por mais
    de TIMEOUT_BATALHA_ATAQUE sem nenhuma mudanca) - nesse caso o chamador
    deve so retomar a perseguicao, sem tratar como saida de batalha real.
    """

    def _deve_parar() -> bool:
        return evento_parar is not None and evento_parar.is_set()

    #time.sleep(1)  # da tempo da UI de batalha assentar antes de capturar o pixel inicial
    frame_inicial = capturar_frame()
    cor_inicial = cor_pixel(frame_inicial, ponto_opcao)
    if not eh_vermelho(cor_inicial):
        print(
            "Aviso: o pixel marcado nao parece vermelho no inicio da batalha "
            "- confira se a calibracao (selecionar_ponto) marcou o lugar certo."
        )

    # --- Fase 1: ataca enquanto a opcao de abandonar (vermelha) existir ---
    print("Batalha: atacando...")
    inicio_ataque = time.time()
    while True:
        if _deve_parar():
            return True  # interrompido pelo usuario, nao eh falso positivo
        if time.time() - inicio_ataque > TIMEOUT_BATALHA_ATAQUE:
            print(
                f"Aviso: mais de {TIMEOUT_BATALHA_ATAQUE:.0f}s atacando sem "
                "mudanca de estado - provavel falso positivo. Voltando pra perseguicao."
            )
            return False
        pydirectinput.press(TECLA_ATAQUE)
        time.sleep(1)
        if _aguardar_pixel_mudar(capturar_frame, ponto_opcao, INTERVALO_SPAM, atualizar_gui):
            print("Opcao de abandonar sumiu - oponente derrotado.")
            break

    # --- Fase 2: decide o que fazer (por enquanto so descarte) ---
    _esperar_pump(DELAY_ANTES_DESCARTE, capturar_frame, atualizar_gui)  # da tempo da UI assentar

    if MODO_CAPTURA:
        # TODO: implementar fluxo de captura quando a logica for definida
        print("Modo captura ainda nao implementado - descartando por seguranca.")

    # --- Fase 3: aperta descarte, confirma pela transicao preta, com retry ---
    for tentativa in range(1, MAX_TENTATIVAS_DESCARTE + 1):
        if _deve_parar():
            return True

        _esperar_pump(DELAY_ANTES_TENTATIVA, capturar_frame, atualizar_gui)  # da tempo antes de CADA tentativa

        print(f"Descartando Pokemon (tentativa {tentativa}/{MAX_TENTATIVAS_DESCARTE})...")
        pydirectinput.press(TECLA_DESCARTE)

        inicio = time.time()
        while time.time() - inicio < TIMEOUT_TRANSICAO_PRETA:
            if _deve_parar():
                return True
            frame = capturar_frame()
            _pump(atualizar_gui, frame)
            if detectar_transicao_preta(frame):
                print("Saida da batalha confirmada.")
                return True
            time.sleep(0.05)

        print(f"Aviso: nao detectei a transicao preta na tentativa {tentativa}.")

    print(f"Esgotei as {MAX_TENTATIVAS_DESCARTE} tentativas de descarte - seguindo em frente mesmo assim.")
    return True