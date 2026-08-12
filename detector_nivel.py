import cv2
import numpy as np
import mss


def capturar_tela_inteira(sct: mss.MSS, monitor_index: int = 1) -> np.ndarray:
    """Captura o monitor inteiro. Usado SO uma vez, pra voce escolher a regiao."""
    monitor = sct.monitors[monitor_index]
    img = np.array(sct.grab(monitor))
    return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)


def selecionar_regiao(frame: np.ndarray, offset_x: int = 0, offset_y: int = 0) -> dict:
    """
    Abre uma janela pra voce desenhar (arrastando o mouse) a area exata do
    jogo que sera capturada. Aperte ENTER pra confirmar.

    IMPORTANTE: essa regiao deve cobrir so a area do mapa que te interessa,
    e a janela de debug (aberta depois) deve ficar FORA dela na tela. Assim
    a captura nunca inclui a propria janela de debug, e nao ha espelho infinito.

    offset_x/offset_y sao usados se o frame passado ja for um recorte de um
    monitor que nao comeca em (0,0) (monitores secundarios, por exemplo).

    Retorna um dict no formato que o mss.grab() espera:
    {"left": ..., "top": ..., "width": ..., "height": ...}
    """
    print("Desenhe um retangulo cobrindo so a area do mapa e aperte ENTER.")
    print("Deixe espaco livre numa parte da tela pra janela de debug nao sobrepor essa area.")

    nome_janela = "Selecionar area de captura"
    cv2.namedWindow(nome_janela, cv2.WINDOW_NORMAL)
    # Forca a janela a abrir em primeiro plano. Sem isso, no Windows, a janela
    # as vezes abre atras do terminal e o teclado/mouse nao chegam nela -
    # o que trava o selectROI esperando input que nunca chega.
    cv2.setWindowProperty(nome_janela, cv2.WND_PROP_TOPMOST, 1)
    cv2.waitKey(1)

    x, y, w, h = cv2.selectROI(nome_janela, frame, showCrosshair=True)
    cv2.destroyWindow(nome_janela)

    if w == 0 or h == 0:
        raise RuntimeError("Nenhuma area foi selecionada.")

    return {
        "left": offset_x + x,
        "top": offset_y + y,
        "width": w,
        "height": h,
    }


def capturar_regiao(sct: mss.MSS, regiao: dict) -> np.ndarray:
    """Captura so a regiao definida (mais rapido e evita pegar a janela de debug)."""
    img = np.array(sct.grab(regiao))
    return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)


def binarizar(frame: np.ndarray, limiar_branco: int = 235) -> np.ndarray:
    """Isola pixels quase-brancos (onde o texto do nivel vive). Reaproveitado no debug."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, limiar_branco, 255, cv2.THRESH_BINARY)
    return mask


def selecionar_exclusoes(frame: np.ndarray) -> list[tuple[int, int, int, int]]:
    """
    Deixa voce marcar UMA OU MAIS areas fixas pra ignorar completamente na
    deteccao (ex: o nome do seu proprio personagem, que fica sempre no
    mesmo lugar da tela). Arraste um retangulo, aperte ENTER/SPACE pra
    confirmar aquele e continuar marcando outro, ou ESC pra terminar sem
    adicionar mais nenhum.

    Retorna lista de (x, y, w, h) relativos ao frame recebido (mesmas
    coordenadas da regiao de captura, ja que e sobre ela que desenhamos).
    """
    print("Marque areas fixas pra IGNORAR (ex: nome do seu personagem).")
    print("ENTER confirma e continua marcando outra. ESC termina sem marcar mais nenhuma.")

    nome_janela = "Selecionar zonas de exclusao (ESC quando terminar)"
    cv2.namedWindow(nome_janela, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(nome_janela, cv2.WND_PROP_TOPMOST, 1)
    cv2.waitKey(1)

    boxes = cv2.selectROIs(nome_janela, frame)
    cv2.destroyWindow(nome_janela)

    return [tuple(map(int, b)) for b in boxes if b[2] > 0 and b[3] > 0]


def _dentro_de_alguma_zona(bbox: tuple[int, int, int, int], zonas: list[tuple[int, int, int, int]]) -> bool:
    """Verifica se o centro de bbox cai dentro de alguma zona de exclusao."""
    x, y, w, h = bbox
    cx, cy = x + w // 2, y + h // 2
    for (zx, zy, zw, zh) in zonas:
        if zx <= cx <= zx + zw and zy <= cy <= zy + zh:
            return True
    return False


def _contar_componentes(mask_original: np.ndarray, bbox: tuple[int, int, int, int], area_min_componente: int = 3) -> int:
    """
    Conta quantos blobs SEPARADOS existem dentro da caixa, usando a mascara
    original (antes do close/dilate). Texto "Lv.123" tem varios (cada letra/
    digito eh um blob), uma mancha solida de cenario/pokemon eh so 1.
    Ignora ruido de poucos pixels via area_min_componente.
    """
    x, y, w, h = bbox
    recorte = mask_original[y:y + h, x:x + w]
    n_labels, _, stats, _ = cv2.connectedComponentsWithStats(recorte, connectivity=8)
    # stats[0] eh sempre o fundo, entao ignoramos
    componentes_validos = sum(1 for i in range(1, n_labels) if stats[i, cv2.CC_STAT_AREA] >= area_min_componente)
    return componentes_validos


def detectar_niveis(
    frame: np.ndarray,
    limiar_branco: int = 235,
    area_min: int = 40,
    area_max: int = 8000,
    aspecto_min: float = 1.4,
    aspecto_max: float = 6.0,
    extent_min: float = 0.12,
    extent_max: float = 0.55,
    componentes_min: int = 2,
    zonas_excluidas: list[tuple[int, int, int, int]] | None = None,
) -> list[tuple[int, int, int, int]]:
    """
    Detecta blobs de texto quase-branco que provavelmente sao indicadores "Lv.XXX".
    Invariante a escala (funciona pra Pokemon perto ou longe).

    Filtros aplicados, do mais generico ao mais especifico:
    - area: descarta blobs minusculos (ruido) ou enormes (impossivel ser o texto)
    - aspecto (w/h): texto eh mais largo que alto, mas nao um traco fininho
    - extent (preenchimento): fracao de pixels brancos dentro da caixa. Texto
      tem varios espacos vazios entre letras (~15-40% preenchido). Manchas
      solidas (corpo de pokemon, cacto) costumam preencher 60-100% da caixa.
    - componentes_min: quantidade de blobs separados dentro da caixa. Texto
      "Lv.123" tem varias letras/digitos = varios componentes. Uma mancha
      solida de cenario eh normalmente 1 componente so.
    - zonas_excluidas: areas fixas da tela pra ignorar completamente (ex: o
      nome do seu proprio personagem, que fica sempre no mesmo lugar).

    Retorna lista de bounding boxes (x, y, w, h) relativos ao frame recebido.
    """
    mask_original = binarizar(frame, limiar_branco)

    # Conecta as letras de "Lv.123" num unico blob (kernel horizontal), so
    # para fins de ACHAR a regiao candidata - os filtros finos usam mask_original
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 5))
    mask_fechada = cv2.morphologyEx(mask_original, cv2.MORPH_CLOSE, kernel)
    mask_fechada = cv2.dilate(mask_fechada, kernel, iterations=1)

    contornos, _ = cv2.findContours(mask_fechada, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    candidatos = []
    for c in contornos:
        x, y, w, h = cv2.boundingRect(c)
        area = w * h
        if area < area_min or area > area_max:
            continue
        aspecto = w / float(h)
        if aspecto < aspecto_min or aspecto > aspecto_max:
            continue

        extent = cv2.countNonZero(mask_original[y:y + h, x:x + w]) / float(area)
        if extent < extent_min or extent > extent_max:
            continue

        if _contar_componentes(mask_original, (x, y, w, h)) < componentes_min:
            continue

        if zonas_excluidas and _dentro_de_alguma_zona((x, y, w, h), zonas_excluidas):
            continue

        candidatos.append((x, y, w, h))

    return candidatos


def desenhar_debug(
    frame: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
    mask_original: np.ndarray | None = None,
    zonas_excluidas: list[tuple[int, int, int, int]] | None = None,
) -> np.ndarray:
    """
    Desenha as caixas detectadas + centro, pra facilitar calibrar os parametros.
    Se mask_original for passado, mostra tambem extent (E) e componentes (C)
    de cada caixa - util pra achar os limites certos de extent_min/max e
    componentes_min olhando os numeros reais dos falsos positivos.
    Zonas excluidas sao desenhadas em vermelho, pra confirmar visualmente
    que estao cobrindo o lugar certo (ex: nome do personagem).
    """
    vis = frame.copy()

    if zonas_excluidas:
        for (zx, zy, zw, zh) in zonas_excluidas:
            cv2.rectangle(vis, (zx, zy), (zx + zw, zy + zh), (0, 0, 255), 2)

    for (x, y, w, h) in boxes:
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cx, cy = x + w // 2, y + h // 2
        cv2.circle(vis, (cx, cy), 3, (0, 0, 255), -1)

        rotulo = f"{w}x{h}"
        if mask_original is not None:
            area = w * h
            extent = cv2.countNonZero(mask_original[y:y + h, x:x + w]) / float(area)
            n_comp = _contar_componentes(mask_original, (x, y, w, h))
            rotulo += f" E{extent:.2f} C{n_comp}"

        cv2.putText(vis, rotulo, (x, y - 5), cv2.FONT_HERSHEY_SIMPLEX,
                    0.4, (0, 255, 0), 1)
    return vis


def selecionar_zona_indicador_batalha(frame: np.ndarray) -> tuple[int, int, int, int]:
    """
    Marca a area do fundo branco atras do nome do Pokemon em batalha. Essa
    area SO fica branca durante a batalha - durante exploracao normal
    mostra cenario (terreno/ceu), entao serve como indicador confiavel e
    PERSISTENTE (dura a batalha inteira, ao contrario do flash preto).

    IMPORTANTE: entre numa batalha manualmente antes de chamar isso, pra
    poder marcar a area certa enquanto ela esta visivel na tela.
    """
    print("Marque a area do fundo branco atras do nome do Pokemon em batalha.")
    nome = "Selecionar indicador de batalha"
    cv2.namedWindow(nome, cv2.WINDOW_NORMAL)
    cv2.setWindowProperty(nome, cv2.WND_PROP_TOPMOST, 1)
    cv2.waitKey(1)
    x, y, w, h = cv2.selectROI(nome, frame, showCrosshair=True)
    cv2.destroyWindow(nome)
    return (x, y, w, h)


def _fracao_quase_branco(recorte: np.ndarray, limiar: int = 200) -> float:
    if recorte.size == 0:
        return 0.0
    gray = cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY)
    quase_branco = cv2.countNonZero((gray >= limiar).astype(np.uint8))
    return quase_branco / float(gray.shape[0] * gray.shape[1])


def detectar_transicao_preta(frame: np.ndarray, limiar: int = 15, fracao_min: float = 0.85) -> bool:
    """
    Detecta o flash preto do EXATO momento da colisao (ou de apertar C pra
    sair da batalha). Gatilho RAPIDO - mas eh transitorio (dura pouco),
    entao nao deve ser a UNICA confirmacao onde uma alternativa persistente
    existir.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    quase_preto = cv2.countNonZero((gray <= limiar).astype(np.uint8))
    fracao = quase_preto / float(gray.shape[0] * gray.shape[1])
    return fracao >= fracao_min


def detectar_em_batalha(
    frame: np.ndarray,
    zona_indicador: tuple[int, int, int, int],
    fracao_min: float = 0.5,
) -> bool:
    """
    Confirmacao PERSISTENTE de que estamos em batalha: verifica se a area
    marcada (fundo branco atras do nome) esta predominantemente branca.
    Mais confiavel que o flash preto porque dura a batalha inteira, entao
    nao depende de pegar o frame exato da transicao.
    """
    x, y, w, h = zona_indicador
    recorte = frame[y:y + h, x:x + w]
    return _fracao_quase_branco(recorte) >= fracao_min


if __name__ == "__main__":
    with mss.MSS() as sct:
        # --- Passo 1: captura o monitor inteiro UMA VEZ pra voce marcar a regiao ---
        monitor_index = 1  # 1 = monitor principal; ajuste se usar multi-monitor
        frame_inicial = capturar_tela_inteira(sct, monitor_index)
        monitor_info = sct.monitors[monitor_index]
        regiao = selecionar_regiao(frame_inicial, monitor_info["left"], monitor_info["top"])
        print(f"Regiao de captura: {regiao}")

        # --- Passo 1.5: marca areas fixas pra ignorar (ex: nome do personagem) ---
        # Recaptura ja dentro da regiao escolhida, pra desenhar as exclusoes
        # nas mesmas coordenadas usadas pela deteccao.
        frame_para_exclusao = capturar_regiao(sct, regiao)
        zonas_excluidas = selecionar_exclusoes(frame_para_exclusao)
        print(f"Zonas excluidas: {zonas_excluidas}")

        # --- Passo 2: abre a janela de debug FORA da regiao capturada ---
        # Posiciona a janela de debug num canto que fique de fora da regiao
        # selecionada. Se sua regiao cobrir a tela toda, mova-a pra um
        # segundo monitor ou reduza a regiao selecionada no passo 1.
        nome_janela = "Debug - Deteccao de Niveis (q sai, r regiao, e exclusoes)"
        cv2.namedWindow(nome_janela, cv2.WINDOW_NORMAL)
        cv2.moveWindow(nome_janela, 0, 0)
        cv2.resizeWindow(nome_janela, 480, 320)

        # --- Passo 3: loop de deteccao ---
        # Ajuste area_min/area_max/aspecto_* em detectar_niveis() ate as
        # caixas verdes ficarem "coladas" nos textos Lv.XXX e nada mais.
        while True:
            frame = capturar_regiao(sct, regiao)
            boxes = detectar_niveis(frame, zonas_excluidas=zonas_excluidas)
            mask_debug = binarizar(frame)
            vis = desenhar_debug(frame, boxes, mask_debug, zonas_excluidas)

            cv2.imshow(nome_janela, vis)
            tecla = cv2.waitKey(1) & 0xFF
            if tecla == ord("q"):
                break
            if tecla == ord("r"):
                frame_full = capturar_tela_inteira(sct, monitor_index)
                regiao = selecionar_regiao(frame_full, monitor_info["left"], monitor_info["top"])
                print(f"Nova regiao: {regiao}")
            if tecla == ord("e"):
                zonas_excluidas = selecionar_exclusoes(capturar_regiao(sct, regiao))
                print(f"Novas zonas excluidas: {zonas_excluidas}")

    cv2.destroyAllWindows()