# Evomon - Automação de Jogo Pokémon Evolution

Projeto Python para automação de gameplay em um jogo de Pokémon, incluindo detecção automática de batalhas, sistema de perseguição de criaturas e gerenciamento inteligente de ataques.

## 🎮 Funcionalidades

- **Batalha Automática**: Sistema inteligente de ataque com detecção de transições de estado
- **Detector de Nível**: Identifica mudanças de nível e evoluções das criaturas
- **Perseguição**: Rastreamento e perseguição automática de alvos com timeout inteligente
- **Captura de Tela**: Sistema de captura e seleção customizável de regiões de interesse
- **Controle Remoto**: Hotkeys globais para controlar o programa (F12 para parar)

## 📋 Requisitos

- Python 3.8+
- Windows (devido ao uso de `pydirectinput` e captura de tela)

## 🔧 Instalação

1. Clone o repositório:
```bash
git clone https://github.com/isamuh/Evomon.git
cd Evomon
```

2. Crie um ambiente virtual (opcional mas recomendado):
```bash
python -m venv venv
venv\Scripts\activate
```

3. Instale as dependências:
```bash
pip install -r requirements.txt
```

## 🚀 Como Usar

Execute o script principal:
```bash
python perseguicao.py
```

### Configuração Inicial

Na primeira execução, o programa:
1. Capturará a tela inteira
2. Solicitará a seleção da área de jogo
3. Configurará as zonas de indicadores e exclusões
4. Iniciará o monitoramento automático

### Hotkeys

- **F12**: Encerra o programa com segurança

### Personalização

Edite as constantes no início de cada arquivo para ajustar:
- Sensibilidade de detecção
- Intervalos de ataque
- Timeouts de batalha
- Teclas de controle

## 📁 Estrutura do Projeto

```
Evomon/
├── batalha.py           # Lógica de batalha automática
├── detector_nivel.py    # Detecção de níveis e captura de tela
├── perseguicao.py       # Sistema de perseguição e loop principal
├── requirements.txt     # Dependências Python
├── README.md            # Este arquivo
└── .gitignore          # Arquivos ignorados pelo git
```

## ⚙️ Configurações Principais

### batalha.py
- `MODO_CAPTURA`: Ativa/desativa tentativas de captura (padrão: desativado)
- `INTERVALO_SPAM`: Tempo entre ataques (padrão: 0.4s)
- `TIMEOUT_BATALHA_ATAQUE`: Tempo máximo de batalha (padrão: 30s)
- `SENSIBILIDADE_VERMELHO`: Sensibilidade de detecção de indicador vermelho

### perseguicao.py
- `TECLA_PARAR`: Hotkey para encerrar (padrão: F12)

## 🐛 Troubleshooting

### A janela de seleção não abre
- Certifique-se de que o jogo está em foco
- Tente desativar o modo fullscreen do jogo

### Detecção imprecisa
- Ajuste `SENSIBILIDADE_VERMELHO` em `batalha.py`
- Verifique a iluminação da sua tela

### Inputs não funcionam
- Verifique se o jogo está em foco
- Tente usar o administrador

## 📝 Notas de Desenvolvimento

- Os arquivos em `bkp/` são cópias de segurança de versões anteriores
- O projeto usa captura de tela em tempo real para detecção de estado
- Imagens são processadas usando OpenCV e NumPy

## 📜 Licença

Este projeto é fornecido como está, para fins educacionais e de entretenimento.

## ⚠️ Aviso Legal

Este projeto é para uso pessoal em máquinas próprias. Respeite os termos de serviço do jogo.

---

**Desenvolvido com ❤️ ódio ❤️**
