# -*- coding: utf-8 -*-
import os

# ===================================================================
# 🤖 CONFIGURAÇÕES DO TELEGRAM
# ===================================================================
# Token do seu bot do Telegram, obtido com o @BotFather.
TOKEN_BOT = "8278613688:AAGlMq-mX2g--FeHxhLux06IcnZmBK3-iJ0"

# Lista de IDs de usuários do Telegram que são donos/administradores do bot.
ID_DONOS = [7885440781, 7609805114]

# ID do canal para onde os logs de execução serão enviados.
ID_LOGS = 6912464825

# ID do seu canal privado/exclusivo onde os membros serão adicionados.
ID_CANAL_PRIVADO = -1002601244621

# ===================================================================
# 💳 CONFIGURAÇÕES DO PLANO
# ===================================================================
# Preço único da promoção. Use formato de string com ponto.
PRECO_PROMOCIONAL = "7.90"

# ===================================================================
# 🏦 CONFIGURAÇÕES DA EFÍ BANK
# ===================================================================
# Suas credenciais da API da Efí.
EFI_CLIENT_ID = "Client_Id_bb18900094272c019c0f27731259a8c75e423853"
EFI_CLIENT_SECRET = "Client_Secret_1fc16f6c319cdaba2f4864efcf8191983ff53034"

# Define se o ambiente é de produção (True) ou de homologação/sandbox (False).
EFI_PRODUCAO = True 

# Chave PIX que será usada para gerar as cobranças.
EFI_PIX_KEY = "programadorpaleoselli@gmail.com"

# Caminho para o arquivo de certificado .pem da Efí para o ambiente de PRODUÇÃO.
DIRETORIO_ATUAL = os.path.dirname(__file__)
EFI_CERTIFICATE_PATH = os.path.join(DIRETORIO_ATUAL, 'certificados', 'certificado_producao.pem')
