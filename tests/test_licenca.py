"""Testes da licença: leitura do .key, validação (CSAPI simulada), tolerância do mesmo dia e virada do dia."""

import base64
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from mcpsql import licenca

CNPJ = "12345678000199"
USUARIO = "Ana Souza"
HOJE = date(2026, 12, 14)


def _b64(obj) -> str:
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")


def _key(pasta: Path, nome: str = "Licenca.key", cnpjs=(CNPJ,), validade="2027-12-31", aplicativo="CSAgente",
         tipo="Anthropic/OpenAI/Google", assinatura="sig", segmentos=None) -> Path:
    """Grava um .key no formato do CSLicenca (assinatura falsa: quem confere é a CSAPI)."""
    payload = {"aplicativo": aplicativo, "tipo_licenca": tipo, "cnpjs": list(cnpjs), "usuarios": [USUARIO],
               "validade": validade or "9999-12-31"}
    if segmentos is not None:
        payload["segmentos"] = segmentos
    doc = {"aplicativo": aplicativo, "tipo_licenca": tipo, "cnpjs": list(cnpjs), "validade": validade,
           "token": f"{_b64(payload)}.{assinatura}"}
    caminho = pasta / nome
    caminho.write_text(json.dumps(doc), encoding="utf-8")
    return caminho


def _token(caminho: Path) -> str:
    return json.loads(caminho.read_text(encoding="utf-8"))["token"]


class Api:
    """CSAPI simulada: resposta por token; registra as chamadas."""

    def __init__(self, respostas=None, padrao=("sem_conexao", {"mensagem": "timeout"})):
        self.respostas, self.padrao, self.chamadas = respostas or {}, padrao, []

    def __call__(self, cnpj, usuario, token):
        self.chamadas.append((cnpj, usuario, token))
        return self.respostas.get(token, self.padrao)


def _ok(validade="2027-12-31", cnpj=CNPJ, usuario=USUARIO):
    return ("ok", {"ok": True, "cnpj": cnpj, "usuario": usuario, "tipo_licenca": "Anthropic/OpenAI/Google",
                   "validade": validade, "nome_cliente": "EMPRESA A"})


def _negada(motivo="licenca_expirada", mensagem="Licença expirada."):
    return ("negada", {"ok": False, "motivo": motivo, "mensagem": mensagem})


@pytest.fixture
def pastas(tmp_path):
    keys = tmp_path / "mcp-ceosoftware"
    keys.mkdir()
    return keys, tmp_path / "usuario" / "licenca.json"


def _verificar(pastas, api, hoje=HOJE, cnpj=CNPJ, usuario=USUARIO):
    keys, registro = pastas
    return licenca.verificar(cnpj, usuario, hoje=hoje, pasta=keys, registro=registro, consultar=api)


# ------------------------------------------------------------------ arquivos
def test_sem_arquivo(pastas):
    api = Api()
    s = _verificar(pastas, api)
    assert not s.liberada and s.motivo == "sem_arquivo" and api.chamadas == []


def test_ignora_licenca_de_outro_aplicativo_ou_tipo(pastas):
    _key(pastas[0], "coletor.key", aplicativo="CSCollect")
    _key(pastas[0], "ceo.key", tipo="CEOsoftware")
    s = _verificar(pastas, Api())
    assert s.motivo == "sem_arquivo"


def test_arquivo_corrompido_aparece_nos_problemas(pastas):
    (pastas[0] / "ruim.key").write_text("nao e json", encoding="utf-8")
    s = _verificar(pastas, Api())
    assert s.motivo == "sem_arquivo" and "ruim.key" in s.mensagem


def test_le_key_em_ansi(pastas):
    caminho = _key(pastas[0])
    caminho.write_bytes(caminho.read_text(encoding="utf-8").encode("cp1252"))
    assert licenca.ler_arquivo(caminho).cnpjs == (CNPJ,)


def test_cnpj_fora_da_licenca_consulta_a_api_e_explica(pastas):
    """Sem .key com o CNPJ, a CSAPI é consultada (a licença atual pode ter recebido o CNPJ); recusada, o motivo
    continua sendo o CNPJ fora da licença."""
    caminho = _key(pastas[0], cnpjs=("99999999000199",))
    api = Api({_token(caminho): _negada("token_invalido")})
    s = _verificar(pastas, api)
    assert s.motivo == "cnpj_nao_licenciado" and len(api.chamadas) == 1


def test_licenca_sem_validade(pastas):
    lic = licenca.ler_arquivo(_key(pastas[0], validade=""))
    assert lic.validade == licenca.SEM_VALIDADE


# ------------------------------------------------------------------ validação online
def test_online_ok_libera_e_grava_registro_sem_o_token(pastas):
    tok = _token(_key(pastas[0]))
    api = Api({tok: _ok()})
    s = _verificar(pastas, api)
    assert s.liberada and s.motivo == "ok" and s.validade == "2027-12-31" and s.nome_cliente == "EMPRESA A"
    assert api.chamadas == [(CNPJ, USUARIO, tok)]
    texto = pastas[1].read_text(encoding="utf-8")
    assert tok not in texto and licenca.ler_registro(pastas[1])["dia"] == HOJE.isoformat()


@pytest.mark.parametrize("motivo", ["licenca_expirada", "licenca_desativada", "usuario_nao_autorizado",
                                    "token_invalido"])
def test_online_negada_bloqueia_com_a_mensagem_da_csapi(pastas, motivo):
    tok = _token(_key(pastas[0]))
    s = _verificar(pastas, Api({tok: _negada(motivo, "Motivo da CSAPI.")}))
    assert not s.liberada and s.motivo == motivo and s.mensagem.startswith("Motivo da CSAPI.")


def test_resposta_ok_de_outro_cnpj_nao_libera(pastas):
    tok = _token(_key(pastas[0]))
    s = _verificar(pastas, Api({tok: _ok(cnpj="99999999000199")}))
    assert not s.liberada and s.motivo == "sem_conexao"


def test_resposta_ok_de_outro_usuario_nao_libera(pastas):
    tok = _token(_key(pastas[0]))
    s = _verificar(pastas, Api({tok: _ok(usuario="Outro")}))
    assert not s.liberada


def test_usuario_sem_diferenca_de_maiusculas(pastas):
    tok = _token(_key(pastas[0]))
    s = _verificar(pastas, Api({tok: _ok(usuario=USUARIO.upper())}))
    assert s.liberada


def test_varios_arquivos_usa_o_que_vale(pastas):
    antigo = _token(_key(pastas[0], "a_antigo.key", assinatura="velha"))
    novo = _token(_key(pastas[0], "b_novo.key", assinatura="nova"))
    s = _verificar(pastas, Api({antigo: _negada("token_invalido"), novo: _ok()}))
    assert s.liberada and s.arquivo == "b_novo.key"


# ------------------------------------------------------------------ sem conexão
def test_sem_conexao_sem_validacao_hoje_bloqueia(pastas):
    _key(pastas[0])
    s = _verificar(pastas, Api())
    assert not s.liberada and s.motivo == "sem_conexao" and "timeout" in s.mensagem


def test_sem_conexao_com_validacao_de_hoje_libera(pastas):
    tok = _token(_key(pastas[0]))
    assert _verificar(pastas, Api({tok: _ok()})).liberada
    s = _verificar(pastas, Api())
    assert s.liberada and s.motivo == "sem_conexao_mesmo_dia" and s.validade == "2027-12-31"


def test_sem_conexao_com_validacao_de_ontem_bloqueia(pastas):
    tok = _token(_key(pastas[0]))
    assert _verificar(pastas, Api({tok: _ok()}), hoje=HOJE - timedelta(days=1)).liberada
    s = _verificar(pastas, Api())
    assert not s.liberada and s.motivo == "sem_conexao"


def test_sem_conexao_com_validade_da_api_vencida_bloqueia(pastas):
    tok = _token(_key(pastas[0]))
    _verificar(pastas, Api({tok: _ok(validade=(HOJE - timedelta(days=1)).isoformat())}))
    assert not _verificar(pastas, Api()).liberada


def test_sem_conexao_com_validade_do_key_vencida_bloqueia(pastas):
    tok = _token(_key(pastas[0], validade=(HOJE - timedelta(days=1)).isoformat()))
    _verificar(pastas, Api({tok: _ok()}))
    assert not _verificar(pastas, Api()).liberada


def test_sem_conexao_com_registro_alterado_bloqueia(pastas):
    tok = _token(_key(pastas[0]))
    _verificar(pastas, Api({tok: _ok()}))
    dados = json.loads(pastas[1].read_text(encoding="utf-8"))
    dados["validade"] = "2099-12-31"
    pastas[1].write_text(json.dumps(dados), encoding="utf-8")
    assert not _verificar(pastas, Api()).liberada


def test_sem_conexao_com_outro_usuario_bloqueia(pastas):
    tok = _token(_key(pastas[0]))
    _verificar(pastas, Api({tok: _ok()}))
    assert not _verificar(pastas, Api(), usuario="Outro").liberada


def test_negada_apaga_o_registro_e_tira_a_tolerancia(pastas):
    tok = _token(_key(pastas[0]))
    _verificar(pastas, Api({tok: _ok()}))
    assert not _verificar(pastas, Api({tok: _negada("licenca_desativada")})).liberada
    assert not pastas[1].exists()
    assert not _verificar(pastas, Api()).liberada


# ------------------------------------------------------------------ HTTP (servidor local no lugar da CSAPI)
@pytest.fixture
def csapi_local():
    """Servidor HTTP local: responde (status, corpo) da lista `respostas` e guarda o que recebeu."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    estado = {"respostas": [], "recebidos": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            tamanho = int(self.headers.get("Content-Length", 0))
            estado["recebidos"].append((dict(self.headers), json.loads(self.rfile.read(tamanho))))
            status, corpo = estado["respostas"].pop(0)
            dados = corpo.encode() if isinstance(corpo, str) else json.dumps(corpo).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    estado["url"] = f"http://127.0.0.1:{srv.server_address[1]}/csagente/validar-licenca"
    yield estado
    srv.shutdown()


def test_http_ok_envia_os_campos_sem_authorization(csapi_local):
    csapi_local["respostas"].append((200, {"ok": True, "cnpj": CNPJ}))
    estado, dados = licenca.consultar_api(CNPJ, USUARIO, "tok", timeout=5, url=csapi_local["url"], perguntas_versao=4)
    cabecalhos, corpo = csapi_local["recebidos"][0]
    assert estado == "ok" and dados["cnpj"] == CNPJ
    from version import VERSION
    assert corpo == {"cnpj": CNPJ, "tipo_licenca": "Anthropic/OpenAI/Google", "usuario": USUARIO, "token": "tok",
                     "perguntas_versao": 4, "programa_versao": VERSION}
    assert "Authorization" not in cabecalhos


def test_http_envia_o_perfil_instalado(csapi_local):
    csapi_local["respostas"].append((200, {"ok": True, "cnpj": CNPJ}))
    perfil = licenca.dados_perfil("ceosoft-008", " CEOSOFT-008\\SQL2025DEV ", "LOCAL")
    licenca.consultar_api(CNPJ, USUARIO, "tok", timeout=5, url=csapi_local["url"], perfil=perfil)
    _, corpo = csapi_local["recebidos"][0]
    assert corpo["perfil"] == {"nome": "ceosoft-008", "servidor": "CEOSOFT-008\\SQL2025DEV", "banco": "LOCAL"}
    assert licenca.dados_perfil("", "S", "B")["nome"] == "padrao"


def test_http_403_com_motivo_conhecido_e_negada(csapi_local):
    csapi_local["respostas"].append((403, {"ok": False, "motivo": "licenca_expirada", "mensagem": "Licença expirada."}))
    estado, dados = licenca.consultar_api(CNPJ, USUARIO, "tok", timeout=5, url=csapi_local["url"])
    assert estado == "negada" and dados["motivo"] == "licenca_expirada"


@pytest.mark.parametrize("status,corpo", [(503, {"ok": False, "motivo": "erro_servidor"}), (422, {"detail": []}),
                                          (502, "<html>Bad Gateway</html>")])
def test_http_falha_do_servidor_e_sem_conexao(csapi_local, status, corpo):
    csapi_local["respostas"].append((status, corpo))
    estado, dados = licenca.consultar_api(CNPJ, USUARIO, "tok", timeout=5, url=csapi_local["url"])
    assert estado == "sem_conexao" and str(status) in dados["mensagem"]


def test_http_servidor_fora_do_ar_e_sem_conexao():
    estado, _ = licenca.consultar_api(CNPJ, USUARIO, "tok", timeout=2, url="http://127.0.0.1:9/x")
    assert estado == "sem_conexao"


# ------------------------------------------------------------------ controle (início e virada do dia)
class Relogio:
    def __init__(self, dia):
        self.dia = dia

    def __call__(self):
        return self.dia


def test_controle_verifica_uma_vez_por_dia_e_de_novo_na_virada(pastas):
    relogio = Relogio(HOJE)
    chamadas = []

    def verificar_fn(cnpj, usuario, hoje):
        chamadas.append(hoje)
        return licenca.Situacao(hoje == HOJE, "ok" if hoje == HOJE else "licenca_expirada", "", hoje)

    registradas = []
    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), registradas.append, verificar_fn, relogio)
    c.iniciar()
    assert c.atual(5).liberada
    assert c.atual(5).liberada and chamadas == [HOJE]  # mesmo dia: não consulta de novo
    relogio.dia = HOJE + timedelta(days=1)  # virou o dia com o aplicativo aberto
    s = c.atual(5)
    assert not s.liberada and chamadas == [HOJE, HOJE + timedelta(days=1)] and len(registradas) == 2


def test_controle_virada_do_dia_com_a_thread_anterior_ainda_registrando():
    """A verificação de ontem já deixou o resultado, mas a thread ainda está gravando o log: a de hoje não
    pode reaproveitar essa thread."""
    import threading
    relogio = Relogio(HOJE)
    liberar_registro = threading.Event()

    def registrar(s):
        if s.dia == HOJE:
            liberar_registro.wait(5)

    def verificar_fn(cnpj, usuario, hoje):
        return licenca.Situacao(True, "ok", "", hoje)

    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), registrar, verificar_fn, relogio)
    c.iniciar()
    for _ in range(100):  # espera o resultado de hoje aparecer (a thread continua viva, presa no registro)
        if c.atual(0.05) is not None:
            break
    relogio.dia = HOJE + timedelta(days=1)
    s = c.atual(5)
    liberar_registro.set()
    assert s is not None and s.dia == HOJE + timedelta(days=1)


def test_controle_erro_ao_ler_dados_bloqueia_com_a_mensagem():
    def dados():
        raise RuntimeError("não foi possível ler o CNPJ da empresa no ERP")

    c = licenca.ControleLicenca(dados, hoje=Relogio(HOJE))
    s = c.atual(5)
    assert not s.liberada and s.motivo == "erro" and "CNPJ" in s.mensagem


def test_controle_reverificar_consulta_de_novo():
    chamadas = []

    def verificar_fn(cnpj, usuario, hoje):
        chamadas.append(1)
        return licenca.Situacao(len(chamadas) > 1, "x", "", hoje)

    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), verificar_fn=verificar_fn, hoje=Relogio(HOJE))
    assert not c.atual(5).liberada
    assert c.reverificar(5).liberada and len(chamadas) == 2


def test_controle_sem_resultado_ainda_devolve_none():
    import threading
    liberar = threading.Event()

    def verificar_fn(cnpj, usuario, hoje):
        liberar.wait(5)
        return licenca.Situacao(True, "ok", "", hoje)

    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), verificar_fn=verificar_fn, hoje=Relogio(HOJE))
    assert c.atual(0.05) is None
    liberar.set()
    assert c.atual(5).liberada


# ------------------------------------------------------------------ atualização automática do .key
def _token_novo(cnpjs=(CNPJ,), usuarios=(USUARIO,), validade="2028-06-30"):
    payload = {"aplicativo": "CSAgente", "tipo_licenca": "Anthropic/OpenAI/Google", "cnpjs": list(cnpjs),
               "nomes": ["EMPRESA A"] * len(cnpjs), "usuarios": list(usuarios), "validade": validade,
               "nome_cliente": "EMPRESA A", "sql_servidor": "SRV", "sql_banco": "ERP"}
    return f"{_b64(payload)}.assinatura-nova"


def _ok_atualizada(token, **kw):
    estado, dados = _ok(**kw)
    return estado, {**dados, "licenca_atualizada": {"token": token}}


def test_token_anterior_regrava_o_key(pastas):
    caminho = _key(pastas[0])
    antigo, novo = _token(caminho), _token_novo()
    s = _verificar(pastas, Api({antigo: _ok_atualizada(novo)}))
    assert s.liberada and "Licença atualizada no arquivo Licenca.key" in s.mensagem
    doc = json.loads(caminho.read_text(encoding="utf-8"))
    assert doc["token"] == novo and doc["validade"] == "2028-06-30" and doc["usuarios"] == [USUARIO]
    assert doc["aplicativo"] == "CSAgente" and doc["qtde_cnpjs"] == 1
    # na próxima verificação já vai o token novo, e a tolerância sem conexão vale para ele
    api = Api()
    assert _verificar(pastas, api).motivo == "sem_conexao_mesmo_dia"
    assert api.chamadas[0][2] == novo


def test_cnpj_incluido_na_licenca_entra_pela_atualizacao(pastas):
    """O .key antigo não tem o CNPJ novo: a CSAPI troca o token e o arquivo passa a ter os dois CNPJs."""
    outro = "99999999000199"
    caminho = _key(pastas[0], cnpjs=(outro,))
    novo = _token_novo(cnpjs=(outro, CNPJ))
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(novo)}))
    assert s.liberada
    assert licenca.ler_arquivo(caminho).cnpjs == (outro, CNPJ)


def test_sem_permissao_de_gravar_so_avisa(pastas, monkeypatch):
    caminho = _key(pastas[0])
    antes = caminho.read_bytes()
    def negar(*a):
        raise PermissionError("acesso negado")
    monkeypatch.setattr(licenca, "_regravar", negar)
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(_token_novo())}))
    assert s.liberada and "não pode gravar em Licenca.key" in s.mensagem
    assert caminho.read_bytes() == antes


@pytest.mark.parametrize("token", ["sem-ponto", "abc.def", _b64({"aplicativo": "Outro"}) + ".sig"])
def test_token_devolvido_invalido_nao_estraga_o_key(pastas, token):
    caminho = _key(pastas[0])
    antes = caminho.read_bytes()
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(token)}))
    assert s.liberada and "não foi possível gravá-la" in s.mensagem
    assert caminho.read_bytes() == antes


def test_gravacao_que_nao_confere_volta_o_conteudo(pastas, monkeypatch):
    caminho = _key(pastas[0])
    antes = caminho.read_bytes()
    original = licenca._regravar
    def estragar(c, conteudo):
        original(c, b"{quebrado" if conteudo != antes else conteudo)
    monkeypatch.setattr(licenca, "_regravar", estragar)
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(_token_novo())}))
    assert s.liberada and caminho.read_bytes() == antes


def test_mesmo_token_nao_regrava(pastas, monkeypatch):
    caminho = _key(pastas[0])
    monkeypatch.setattr(licenca, "_regravar", lambda *a: pytest.fail("não devia gravar"))
    assert _verificar(pastas, Api({_token(caminho): _ok_atualizada(_token(caminho))})).mensagem == "Licença válida."


# ------------------------------------------------------------------ proteção do .key na atualização
def test_atualizacao_guarda_copia_do_key_anterior(pastas):
    caminho = _key(pastas[0])
    anterior = caminho.read_bytes()
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(_token_novo())}))
    assert s.liberada and "Licença atualizada" in s.mensagem
    copias = list((pastas[1].parent / licenca.PASTA_COPIAS).glob("Licenca_*.key"))
    assert len(copias) == 1 and copias[0].read_bytes() == anterior


def test_copias_guardadas_ficam_nas_mais_novas(tmp_path):
    origem = tmp_path / "Licenca.key"
    for i in range(licenca.MAX_COPIAS + 3):
        licenca.guardar_copia(origem, f"v{i}".encode(), tmp_path / "copias")
    copias = sorted((tmp_path / "copias").glob("Licenca_*.key"))
    assert len(copias) == licenca.MAX_COPIAS
    assert copias[-1].read_bytes() == f"v{licenca.MAX_COPIAS + 2}".encode()


def test_sem_copia_o_key_nao_e_regravado(pastas, monkeypatch):
    caminho = _key(pastas[0])
    anterior = caminho.read_bytes()
    def falha(*a, **k):
        raise PermissionError("sem acesso")
    monkeypatch.setattr(licenca, "guardar_copia", falha)
    s = _verificar(pastas, Api({_token(caminho): _ok_atualizada(_token_novo())}))
    assert s.liberada and "não pode gravar" in s.mensagem
    assert caminho.read_bytes() == anterior


def test_token_de_outro_key_da_pasta_nao_e_gravado(pastas):
    keys = pastas[0]
    meu = _key(keys)
    outro = keys / "Outra.key"
    outro_token = _token_novo(cnpjs=(CNPJ, "99999999000199"))
    outro.write_bytes(licenca.conteudo_arquivo(outro_token))
    anterior = meu.read_bytes()
    # a CSAPI (com o erro já corrigido) devolveria o token da outra licença para o .key antigo
    s = _verificar(pastas, Api({_token(meu): _ok_atualizada(outro_token), outro_token: _ok()}))
    assert s.liberada and "Licença atualizada" not in s.mensagem
    assert meu.read_bytes() == anterior and outro.read_bytes() == licenca.conteudo_arquivo(outro_token)


# ------------------------------------------------------------------ perguntas prontas
def _lista_perguntas(versao):
    return {"versao": versao, "perguntas": [{"id": "geral", "titulo": "O que posso consultar?", "texto": "Explique."}]}


def test_licenca_ok_grava_perguntas_novas(pastas):
    caminho = _key(pastas[0])
    estado, dados = _ok()
    dados["perguntas_atualizadas"] = {"versao": 900, "conteudo": _lista_perguntas(900)}
    s = _verificar(pastas, Api({_token(caminho): (estado, dados)}))
    assert s.liberada and s.perguntas == "versão 900 gravada (1 perguntas)"
    assert json.loads((pastas[0] / "perguntas.json").read_text(encoding="utf-8"))["versao"] == 900


def test_perguntas_invalidas_nao_mudam_a_licenca(pastas):
    caminho = _key(pastas[0])
    estado, dados = _ok()
    dados["perguntas_atualizadas"] = {"versao": 900, "conteudo": {"versao": "x"}}
    s = _verificar(pastas, Api({_token(caminho): (estado, dados)}))
    assert s.liberada and s.motivo == "ok" and s.perguntas.startswith("lista recusada")
    assert not (pastas[0] / "perguntas.json").exists()


def test_sem_perguntas_novas_nada_muda(pastas):
    caminho = _key(pastas[0])
    s = _verificar(pastas, Api({_token(caminho): _ok()}))
    assert s.liberada and s.perguntas == ""


# ------------------------------------------------------------------ falha temporária verificada de novo
class Cronometro:
    def __init__(self):
        self.agora = 1000.0

    def __call__(self):
        return self.agora


@pytest.mark.parametrize("motivo", ["sem_conexao", "erro"])
def test_controle_falha_temporaria_e_verificada_de_novo_depois_de_um_minuto(motivo):
    """Banco ou CSAPI fora do ar ao abrir o aplicativo: depois de 1 minuto, a próxima chamada verifica de novo
    (antes, a recusa valia o dia todo, até reabrir o aplicativo)."""
    chamadas = []

    def verificar_fn(cnpj, usuario, hoje):
        chamadas.append(1)
        if len(chamadas) == 1:
            return licenca.Situacao(False, motivo, "fora do ar", hoje)
        return licenca.Situacao(True, "ok", "Licença válida.", hoje)

    cron = Cronometro()
    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), verificar_fn=verificar_fn, hoje=Relogio(HOJE), relogio=cron)
    assert not c.atual(5).liberada
    cron.agora += 30
    assert not c.atual(5).liberada and len(chamadas) == 1  # antes de 1 minuto: não insiste
    cron.agora += licenca.RETENTAR_FALHA
    assert c.atual(5).liberada and len(chamadas) == 2


def test_controle_recusa_da_csapi_nao_e_verificada_de_novo_no_mesmo_dia():
    chamadas = []

    def verificar_fn(cnpj, usuario, hoje):
        chamadas.append(1)
        return licenca.Situacao(False, "licenca_expirada", "Licença expirada.", hoje)

    cron = Cronometro()
    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), verificar_fn=verificar_fn, hoje=Relogio(HOJE), relogio=cron)
    assert not c.atual(5).liberada
    cron.agora += 10 * licenca.RETENTAR_FALHA
    assert not c.atual(5).liberada and len(chamadas) == 1


def test_controle_ultima_nao_dispara_verificacao():
    c = licenca.ControleLicenca(lambda: (CNPJ, USUARIO), verificar_fn=lambda *a, **k: None, hoje=Relogio(HOJE))
    assert c.ultima() is None and c._thread is None


# ------------------------------------------------------------------ aviso de vencimento
def _liberada(validade, arquivo="Licenca.key"):
    return licenca.Situacao(True, "ok", "Licença válida.", HOJE, validade, arquivo)


@pytest.mark.parametrize("dias,trecho", [(0, "vale só até hoje (14/12/2026)"), (1, "vence amanhã"),
                                         (15, "vence em 15 dias: vale até 29/12/2026")])
def test_aviso_vencimento_nos_ultimos_15_dias(tmp_path, dias, trecho):
    s = _liberada((HOJE + timedelta(days=dias)).isoformat())
    aviso = licenca.aviso_vencimento(s, HOJE, tmp_path / "aviso.json")
    assert aviso.startswith("AVISO AO USUÁRIO") and trecho in aviso and "renovação" in aviso
    assert s.para_dict()["dias_para_vencer"] == dias


@pytest.mark.parametrize("validade", [(HOJE + timedelta(days=16)).isoformat(), None, "9999-12-31",
                                      (HOJE - timedelta(days=1)).isoformat()])
def test_sem_aviso_fora_da_janela_ou_sem_validade(tmp_path, validade):
    assert licenca.aviso_vencimento(_liberada(validade), HOJE, tmp_path / "aviso.json") == ""


def test_sem_aviso_com_licenca_recusada(tmp_path):
    s = licenca.Situacao(False, "sem_conexao", "x", HOJE, (HOJE + timedelta(days=3)).isoformat())
    assert licenca.aviso_vencimento(s, HOJE, tmp_path / "aviso.json") == ""
    assert licenca.aviso_vencimento(None, HOJE, tmp_path / "aviso.json") == ""


def test_aviso_vencimento_uma_vez_por_dia_e_por_licenca(tmp_path):
    arq = tmp_path / "aviso.json"
    a = _liberada((HOJE + timedelta(days=5)).isoformat(), "A.key")
    b = _liberada((HOJE + timedelta(days=9)).isoformat(), "B.key")
    assert licenca.aviso_vencimento(a, HOJE, arq)
    assert licenca.aviso_vencimento(a, HOJE, arq) == ""  # outro perfil, mesma licença: não repete hoje
    assert licenca.aviso_vencimento(b, HOJE, arq)       # outra licença: avisa
    assert licenca.aviso_vencimento(a, HOJE + timedelta(days=1), arq)  # dia seguinte: avisa de novo


def test_aviso_vencimento_com_arquivo_corrompido(tmp_path):
    arq = tmp_path / "aviso.json"
    arq.write_text("{nao é json", encoding="utf-8")
    assert licenca.aviso_vencimento(_liberada((HOJE + timedelta(days=2)).isoformat()), HOJE, arq)


# ------------------------------------------------------------------ segmentos do cliente
def test_segmentos_lidos_do_token_e_estranhos_ignorados(pastas):
    lic = licenca.ler_arquivo(_key(pastas[0], segmentos=["comercio_varejista", "Auto Peças", 3, "comercio_varejista",
                                                         "auto_pecas"]))
    assert lic.segmentos == ("comercio_varejista", "auto_pecas")
    assert licenca.ler_arquivo(_key(pastas[0], "b.key", segmentos="auto_pecas")).segmentos == ()
    assert licenca.ler_arquivo(_key(pastas[0], "c.key")).segmentos == ()


def test_situacao_liberada_traz_os_segmentos(pastas):
    tok = _token(_key(pastas[0], segmentos=["auto_pecas"]))
    s = _verificar(pastas, Api({tok: _ok()}))
    assert s.liberada and s.segmentos == ("auto_pecas",)
    # sem a CSAPI, no mesmo dia: a tolerância mantém os segmentos
    s = _verificar(pastas, Api())
    assert s.motivo == "sem_conexao_mesmo_dia" and s.segmentos == ("auto_pecas",)


def test_situacao_recusada_nao_traz_segmentos(pastas):
    tok = _token(_key(pastas[0], segmentos=["auto_pecas"]))
    assert _verificar(pastas, Api({tok: _negada()})).segmentos == ()


def test_varias_empresas_juntam_os_segmentos(pastas):
    outro = "98765432000155"
    t1 = _token(_key(pastas[0], "a.key", segmentos=["auto_pecas"]))
    t2 = _token(_key(pastas[0], "b.key", cnpjs=(outro,), segmentos=["auto_center", "auto_pecas"]))
    api = Api({t1: _ok(), t2: _ok(cnpj=outro)})
    s = licenca.verificar_empresas([("1", CNPJ), ("2", outro)], USUARIO, hoje=HOJE, pasta=pastas[0],
                                   registro=pastas[1], consultar=api)
    assert s.liberada and s.segmentos == ("auto_pecas", "auto_center")


def test_segmentos_locais_pelo_cnpj_da_ultima_validacao(pastas):
    keys, registro = pastas
    assert licenca.segmentos_locais(registro, keys) == ()  # sem registro: nada
    tok = _token(_key(keys, "a.key", segmentos=["comercio_varejista"]))
    _key(keys, "outro.key", cnpjs=("98765432000155",), segmentos=["industria"])
    _verificar(pastas, Api({tok: _ok()}))
    assert licenca.segmentos_locais(registro, keys) == ("comercio_varejista",)


def test_key_regravado_mantem_os_segmentos(pastas):
    tok = _token(_key(pastas[0], segmentos=["auto_pecas"]))
    doc = json.loads(licenca.conteudo_arquivo(tok))
    assert doc["segmentos"] == ["auto_pecas"]
