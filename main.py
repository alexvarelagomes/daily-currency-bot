import datetime
import os
import sys
from dotenv import load_dotenv

load_dotenv()

from cotacao import buscar_cotacoes
from notificacao import enviar_telegram
from utils.logger import obter_logger
from utils.database import InicializarBanco, SalvarCotacoesDoDia, ConsultarHistoricoDeExecucao

token_telegram = os.getenv("TELEGRAM_BOT_TOKEN")
chat_id = os.getenv("CHAT_ID")
hg_api_key = os.getenv("HG_API_KEY")
database_url = os.getenv("DATABASE_URL")

log = obter_logger(__name__)

# Feriados nacionais de data fixa (mês, dia): sem pregão/mercado novo,
# o pipeline não executa — mesma lógica do fim de semana.
FERIADOS_FIXOS = {
    (1, 1),    # Ano Novo
    (4, 21),   # Tiradentes
    (5, 1),    # Dia do Trabalhador
    (9, 7),    # Independência
    (10, 12),  # Nossa Senhora Aparecida
    (11, 2),   # Finados
    (11, 15),  # Proclamação da República
    (11, 20),  # Consciência Negra
    (12, 24),  # Véspera de Natal: sem pregão na B3
    (12, 25),  # Natal
    (12, 31),  # Véspera de Ano Novo: sem pregão nem expediente bancário
}

def _pascoa(ano):
    a = ano % 19
    b, c = divmod(ano, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return datetime.date(ano, mes, dia)


def _feriados_moveis(ano):
    pascoa = _pascoa(ano)
    return {
        pascoa - datetime.timedelta(days=48),  # Segunda de Carnaval
        pascoa - datetime.timedelta(days=47),  # Terça de Carnaval
        pascoa - datetime.timedelta(days=2),   # Sexta-feira Santa
        pascoa + datetime.timedelta(days=60),  # Corpus Christi
    }

if __name__ == "__main__":
    hoje = datetime.date.today()
    if (hoje.month, hoje.day) in FERIADOS_FIXOS or hoje in _feriados_moveis(hoje.year):
        log.info("Feriado: pipeline não executado hoje.")
        sys.exit(0)  # sucesso, sem salvar nem notificar
    if not hg_api_key or not database_url:
        log.error("Chave de API da HG Brasil ou URL do banco de dados não encontrada. Verificar situação.")
        sys.exit(1)

    # Inicia o banco de dados e cria a tabela, caso ela ainda não exista. 
    # Pode ser chamada várias vezes sem causar erros ou criar tabelas duplicadas.
    InicializarBanco()

    if ConsultarHistoricoDeExecucao():
        log.warning("Cotações do dia já foram salvas no banco de dados.")
        sys.exit(0) # Status 0 indica que a execução foi bem-sucedida, mesmo que as cotações já tenham sido salvas anteriormente.    

    valores_hoje = buscar_cotacoes(hg_api_key)

    if valores_hoje:
        log.info("Extração concluída. Iniciando fase de entrega.")

        # Salvando as cotações do dia no banco de dados
        SalvarCotacoesDoDia(valores_hoje)

        # Enviando a mensagem para o Telegram
        sucesso = enviar_telegram(valores_hoje, token_telegram, chat_id)
        
        if sucesso:
            log.info("Pipeline executado sem erros. Encerrando operação.")
        else:
            log.error("Pipeline concluído com falhas na entrega.")
            sys.exit(1)
    else:
        log.error("Pipeline abortado na origem dos dados.")
        sys.exit(1)
