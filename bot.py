# -*- coding: utf-8 -*-

# --- Requisitos ---
# pip install python-telegram-bot efipay pytz

import asyncio
import sys
import logging
import sqlite3
import html
from datetime import datetime, timedelta
import pytz
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot, constants
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes, PicklePersistence, MessageHandler, filters
from telegram.error import BadRequest, Forbidden
from efipay import EfiPay

# --- Importa as credenciais e configurações do arquivo senhas.py ---
from senhas import (
    TOKEN_BOT,
    EFI_CLIENT_ID, EFI_CLIENT_SECRET, EFI_PRODUCAO, EFI_PIX_KEY,
    EFI_CERTIFICATE_PATH,
    ID_DONOS,
    PRECO_PROMOCIONAL,
    ID_CANAL_PRIVADO,
    ID_LOGS
)

# -----------------------------------------------------------------------------
# 🤖 CLASSE DE LOGGING PARA O TELEGRAM (COM CONTROLE DE ERRO)
# -----------------------------------------------------------------------------
class TelegramLogHandler(logging.Handler):
    def __init__(self, bot: Bot, chat_id: int):
        super().__init__()
        self.bot = bot
        self.chat_id = chat_id
        self.disabled = False

    def emit(self, record):
        if self.disabled:
            return
        log_entry = self.format(record)
        escaped_log_entry = html.escape(log_entry)
        if len(escaped_log_entry) > 4000:
            escaped_log_entry = escaped_log_entry[:4000] + "\n\n[LOG TRUNCADO]"
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.bot.send_message(
                chat_id=self.chat_id,
                text=f"<pre>{escaped_log_entry}</pre>",
                parse_mode=constants.ParseMode.HTML
            ))
        except Forbidden:
            print("\n--- ERRO CRÍTICO DE LOG: O bot não tem permissão para enviar mensagens no chat de logs (ID_LOGS). Logs no Telegram desativados. ---\n")
            self.disabled = True
        except (RuntimeError, Exception) as e:
            print(f"ERRO INESPERADO no handler de log do Telegram: {e}")

# -----------------------------------------------------------------------------
# ⚙️ CONFIGURAÇÕES INICIAIS
# -----------------------------------------------------------------------------
try:
    credentials = {
        'client_id': EFI_CLIENT_ID,
        'client_secret': EFI_CLIENT_SECRET,
        'sandbox': not EFI_PRODUCAO,
        'certificate': EFI_CERTIFICATE_PATH
    }
    efi = EfiPay(credentials)
except Exception as e:
    logging.critical(f"Falha CRÍTICA ao inicializar a API da Efí. Erro: {e}")
    sys.exit("Erro fatal na inicialização da Efí.")

DB_FILE = 'pagamentos.db'
logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# 🗂️ FUNÇÕES DO BANCO DE DADOS
# -----------------------------------------------------------------------------
def criar_db():
    """Cria e configura o banco de dados."""
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE, timeout=10)
        cursor = conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS pagamentos (
                txid TEXT PRIMARY KEY, user_id INTEGER NOT NULL, username TEXT NOT NULL,
                status TEXT NOT NULL, data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                data_aprovacao TIMESTAMP, pix_message_id INTEGER,
                tipo_plano TEXT, valor REAL
            )
        ''')
        conn.commit()
        logger.info("Banco de dados verificado e pronto para uso.")
    except sqlite3.Error as e:
        logger.critical(f"Erro CRÍTICO no banco de dados: {e}")
        sys.exit(f"Falha ao inicializar o banco de dados: {e}")
    finally:
        if conn:
            conn.close()

# -----------------------------------------------------------------------------
# 💳 FUNÇÃO DE PAGAMENTO
# -----------------------------------------------------------------------------
def criar_pagamento_efi(valor: float, user_id: int):
    """Cria uma cobrança PIX na Efí."""
    try:
        body = {
            "calendario": {"expiracao": 900},  # 15 minutos
            "valor": {"original": f"{valor:.2f}"},
            "chave": EFI_PIX_KEY,
            "solicitacaoPagador": f"Acesso Promocional para user ID {user_id}"
        }
        response_charge = efi.pix_create_immediate_charge(body=body)
        txid = response_charge.get('txid')
        loc_id = response_charge.get('loc', {}).get('id')
        if not txid or not loc_id:
            raise ValueError(f"API não retornou 'txid' ou 'loc.id': {response_charge}")

        response_qrcode = efi.pix_generate_qrcode(params={'id': loc_id})
        pix_copia_cola = response_qrcode.get('pixCopiaECola') or response_qrcode.get('qrcode')
        if not pix_copia_cola:
            raise ValueError(f"'pixCopiaECola' ou 'qrcode' não encontrados: {response_qrcode}")
            
        logger.info(f"Cobrança {txid} (Valor: {valor}) criada para user {user_id}.")
        return {"txid": txid, "pixCopiaECola": pix_copia_cola}
    except Exception as e:
        logger.error(f"Erro CRÍTICO na API Efí ao criar cobrança para {user_id}: {e}", exc_info=True)
        return None

# -----------------------------------------------------------------------------
# 🤖 HANDLERS DE COMANDOS E CALLBACKS DO TELEGRAM
# -----------------------------------------------------------------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler para o comando /start. Apresenta a oferta direta."""
    user = update.effective_user
    if not user: return
    logger.info(f"Usuário {user.id} ({user.first_name}) iniciou o bot.")

    texto_boas_vindas = (
        f"Oi, {user.first_name}... 😏\n\n"
        "Gosto de gente com atitude.\n\n"
        "Você não veio aqui por acaso. Aquele 'presente' que te prometi está te esperando no meu canal VIP. E como te escolhi a dedo, preparei uma **condição especial** pra você entrar.\n\n"
        f"🔥 **Acesso VIP por apenas R$ {PRECO_PROMOCIONAL}!** 🔥\n\n"
        "É só clicar abaixo pra pegar sua vaga."
    )
    
    keyboard = [
        [InlineKeyboardButton(f"😈 Quero meu acesso por R$ {PRECO_PROMOCIONAL}", callback_data="gerar_pagamento")],
        [InlineKeyboardButton("📞 Falar com Suporte", url="https://t.me/suportedaviluan")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    context.user_data.clear()

    if update.message:
        await update.message.reply_text(texto_boas_vindas, reply_markup=reply_markup, parse_mode=constants.ParseMode.MARKDOWN)
    elif update.callback_query:
        try:
            await update.callback_query.edit_message_text(texto_boas_vindas, reply_markup=reply_markup, parse_mode=constants.ParseMode.MARKDOWN)
        except BadRequest as e:
            if "Message is not modified" not in str(e):
                logger.warning(f"Erro ao editar mensagem para /start: {e}")

async def gerar_pagamento(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Gera a cobrança PIX diretamente."""
    query = update.callback_query
    if not query or not query.from_user: return
    user_id = query.from_user.id
    
    await query.edit_message_text("⏳ Preparando seu ingresso VIP... um instante.")
    
    valor_plano = float(PRECO_PROMOCIONAL)
    pagamento_info = criar_pagamento_efi(valor_plano, user_id)

    if pagamento_info and pagamento_info.get("txid") and pagamento_info.get("pixCopiaECola"):
        txid_gerado = pagamento_info["txid"]
        pix_copia_cola = pagamento_info["pixCopiaECola"]
        username = query.from_user.username or f"id_{user_id}"
        
        valor_plano_str = f"{valor_plano:.2f}".replace('.', ',')
        texto_instrucoes = (
            f"💳 *Pagamento para Acesso VIP gerado!*\n\n"
            f"O valor é *R$ {valor_plano_str}*. Copie o código PIX abaixo para pagar e liberar seu acesso.\n\n"
            "*IMPORTANTE:* Após pagar, aguarde alguns segundos e clique no botão para confirmar."
        )

        await query.edit_message_text(
            text=texto_instrucoes, parse_mode=constants.ParseMode.MARKDOWN,
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Já paguei, verificar acesso", callback_data="verificar")]])
        )
        
        pix_copia_cola_escaped = html.escape(pix_copia_cola)
        pix_message = await context.bot.send_message(
            chat_id=user_id, text=f"<pre><code>{pix_copia_cola_escaped}</code></pre>",
            parse_mode=constants.ParseMode.HTML, disable_web_page_preview=True
        )
        
        conn = sqlite3.connect(DB_FILE, timeout=10)
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE pagamentos SET status = ? WHERE user_id = ? AND status = ?", ('cancelada', user_id, 'pendente'))
            cursor.execute(
                'INSERT INTO pagamentos (txid, user_id, username, status, pix_message_id, tipo_plano, valor) VALUES (?, ?, ?, ?, ?, ?, ?)', 
                (txid_gerado, user_id, username, "pendente", pix_message.message_id, "promocional", valor_plano)
            )
            conn.commit()
            logger.info(f"Cobrança {txid_gerado} (plano: promocional) salva no DB para {user_id}.")
        finally:
            conn.close()
    else:
        logger.error(f"Falha crítica ao gerar cobrança Efí para {user_id}.")
        await query.edit_message_text("❌ Algo deu errado ao gerar o pagamento. Por favor, contate o suporte.",
                                      reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Voltar", callback_data="start")]]))

async def verificar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Verifica o status do pagamento e concede o acesso."""
    query = update.callback_query
    if not query or not query.from_user: return
    user_id = query.from_user.id

    await query.answer("Verificando seu pagamento, um momento...")

    txid = None
    conn = sqlite3.connect(DB_FILE, timeout=10)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT txid FROM pagamentos WHERE user_id = ? AND status = 'pendente' ORDER BY data_criacao DESC LIMIT 1", (user_id,))
        resultado_db = cursor.fetchone()
        if resultado_db:
            txid = resultado_db[0]
    finally:
        conn.close()

    if not txid:
        await query.edit_message_text(
            "❌ Nenhuma cobrança ativa foi encontrada. Clique abaixo para gerar uma nova.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔥 Gerar Pagamento", callback_data="gerar_pagamento")]])
        )
        return

    try:
        resultado_api = efi.pix_detail_charge(params={'txid': txid})
        status_api = resultado_api.get('status')

        if status_api == 'CONCLUIDA':
            conn = sqlite3.connect(DB_FILE, timeout=10)
            try:
                cursor = conn.cursor()
                cursor.execute("UPDATE pagamentos SET status = ?, data_aprovacao = CURRENT_TIMESTAMP WHERE txid = ?", ('aprovado', txid))
                conn.commit()
            finally:
                conn.close()

            logger.info(f"PAGAMENTO APROVADO! (txid {txid}) para usuário {user_id}.")
            
            user = query.from_user
            user_details = f"{user.first_name or ''} (@{user.username or 'N/A'}, ID: {user.id})"
            
            try:
                expire_time = datetime.now() + timedelta(hours=3)
                expire_timestamp = int(expire_time.timestamp())
                
                link = await context.bot.create_chat_invite_link(
                    chat_id=ID_CANAL_PRIVADO, expire_date=expire_timestamp, member_limit=1
                )
                safe_link = html.escape(link.invite_link)
                
                texto_final = (
                    f"✅ <b>Pagamento confirmado!</b>\n\n"
                    f"Seja bem-vindo(a) ao meu cantinho VIP! Seu acesso foi liberado.\n\n"
                    f'Clique no link abaixo para entrar:\n<a href="{safe_link}">{safe_link}</a>\n\n'
                    f"<i>Atenção: O link é de uso único e pessoal. Ele expira em 3 horas.</i>"
                )
                await query.edit_message_text(text=texto_final, parse_mode=constants.ParseMode.HTML, disable_web_page_preview=True)
                
                texto_notificacao_admin = (
                    f"💰 Nova assinatura <b>PROMOCIONAL</b> confirmada!\n\n"
                    f"<b>Usuário:</b> {html.escape(user_details)}"
                )
                for admin_id in ID_DONOS:
                    await context.bot.send_message(chat_id=admin_id, text=texto_notificacao_admin, parse_mode=constants.ParseMode.HTML)
            
            except Exception as e:
                logger.error(f"PAGAMENTO APROVADO, MAS FALHOU AO GERAR/ENVIAR LINK para {user_id} ({txid}): {e}", exc_info=True)
                texto_erro_html = (
                    f"✅ Pagamento aprovado, mas tive um problema ao gerar seu link!\n\n"
                    f"<b>Não se preocupe!</b> Contate o suporte informando seu ID (<code>{user.id}</code>) para receber o acesso."
                )
                await query.edit_message_text(text=texto_erro_html, parse_mode=constants.ParseMode.HTML)
        else:
            safe_status_api = html.escape(status_api)
            texto_espera = (f"❌ Pagamento ainda não confirmado (status: <b>{safe_status_api}</b>).\n\n"
                            "Se você já pagou, aguarde alguns instantes e tente novamente. A confirmação pode levar alguns minutos.")
            keyboard_falha = InlineKeyboardMarkup([
                [InlineKeyboardButton("Tentar novamente", callback_data="verificar")],
                [InlineKeyboardButton("⬅️ Voltar", callback_data="start")]
            ])
            await query.edit_message_text(text=texto_espera, reply_markup=keyboard_falha, parse_mode=constants.ParseMode.HTML)
    except Exception as e:
        logger.error(f"Erro geral em 'verificar' para {user_id}: {e}", exc_info=True)
        await query.edit_message_text("❌ Ocorreu um erro interno. A equipe de suporte já foi notificada.",
                                      reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Voltar", callback_data="start")]]))

# -----------------------------------------------------------------------------
# 🚀 FUNÇÃO PRINCIPAL E INICIALIZAÇÃO DO BOT
# -----------------------------------------------------------------------------
def main():
    """Função principal que configura e executa o bot."""
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    logging.basicConfig(level=logging.INFO, format=log_format, stream=sys.stdout)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram.ext").setLevel(logging.WARNING)
    logging.getLogger("efipay").setLevel(logging.INFO)

    persistence = PicklePersistence(filepath="bot_persistence")
    app = Application.builder().token(TOKEN_BOT).persistence(persistence).build()
    
    # --- Handlers Simplificados ---
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(start, pattern="^start$"))
    app.add_handler(CallbackQueryHandler(gerar_pagamento, pattern="^gerar_pagamento$"))
    app.add_handler(CallbackQueryHandler(verificar, pattern="^verificar$"))

    # Adiciona o handler de logs para o Telegram
    telegram_handler = TelegramLogHandler(bot=app.bot, chat_id=ID_LOGS)
    telegram_handler.setFormatter(logging.Formatter('LEVEL: %(levelname)s\nFILE: %(name)s\nMESSAGE: %(message)s'))
    logging.getLogger().addHandler(telegram_handler)

    app.run_polling()

if __name__ == "__main__":
    criar_db()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    main()
