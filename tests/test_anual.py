import io

import pandas as pd

from dibes import anual, banco, relatorio_anual

A, P = anual.ALIMENTACAO, anual.PASSAGENS


def _lancar(caminho, mes, valores, outros=()):
    linhas = [{"atividade": anual.ATIVIDADE_DO[i], "indicador": i, "valor": v} for i, v in valores.items()]
    linhas += [{"atividade": anual.OUTROS, "indicador": n, "valor": v} for n, v in outros]
    return banco.salvar_atividades(mes, pd.DataFrame(linhas), caminho)


def test_quadro_anual_com_sistema_de_cestas_e_digitado(tmp_path):
    caminho = tmp_path / "t.db"
    _lancar(caminho, "2026-01", {"cestas_compradas": 5000, "valor_cestas": 750000.5, "cestas_concedidas_sas": 1,
                                 "solicitacoes": 100, "solicitacoes_atendidas": 80, "passagens_compradas": 90,
                                 "passagens_nao_utilizadas": 9, "valor_passagens": 9000, "pessoas_beneficiadas": 75,
                                 "manutencoes_lote": 300, "manutencoes_manuais": 20},
            outros=[("Capacitações", 3)])
    _lancar(caminho, "2026-02", {"cestas_concedidas_sas": 4800, "protocolos_respondidos": 12},
            outros=[("Capacitações", 2), ("Visitas técnicas", 5)])
    registros = pd.DataFrame([{"mes": "2026-01", "sas": "SAS X", "unidade": "SAS X", "tipo": "SAS",
                               "cota_disponivel": 1, "quantidade_solicitada": 1, "demanda_registrada": 1,
                               "atendimento_social": 1, "recibos_emitidos": 1, "cestas_concedidas": 5298}])
    emerg = pd.DataFrame({"mes": ["2026-01"], "ocorrencias": [1.0], "cestas": [199.0]})
    base = anual.lancamentos(banco.carregar_atividades(caminho), anual.cestas_do_sistema(registros, emerg))
    q = anual.quadro_anual(base, "2026").set_index(["atividade", "indicador"])

    concedidas = q.loc[(A, anual.ROTULO["cestas_concedidas_sas"])]
    assert concedidas[1] == 5298  # o sistema de cestas prevalece sobre o digitado (1)
    assert concedidas[2] == 4800  # mês fora do sistema: vale o digitado
    assert q.loc[(A, "Total de cestas concedidas"), "Total"] == 5298 + 199 + 4800
    assert round(q.loc[(A, "Custo médio por cesta comprada"), 1], 2) == 150.0
    assert q.loc[(P, "Taxa de atendimento das solicitações"), "Total"] == 80
    assert q.loc[(P, "Passagens não utilizadas (% das compradas)"), 1] == 10
    assert q.loc[(P, "Custo médio por pessoa beneficiada"), 1] == 120
    assert q.loc[(anual.PBF, "Total de manutenções"), "Total"] == 320
    assert q.loc[(anual.OUTROS, "Capacitações"), "Total"] == 5
    assert q.loc[(anual.OUTROS, "Visitas técnicas"), 2] == 5
    assert anual.meses_lancados(banco.carregar_atividades(caminho), "2026") == {1: 12, 2: 4}

    quadro = anual.quadro_anual(base, "2026")
    xlsx = relatorio_anual.gerar_excel_anual(quadro, "2026", pd.DataFrame(), pd.DataFrame(), base)
    abas = pd.read_excel(io.BytesIO(xlsx), sheet_name=None)
    assert {"Quadro anual", "Lançamentos"} <= set(abas)
    assert relatorio_anual.gerar_pdf_anual(quadro, "2026", pd.DataFrame()).startswith(b"%PDF")


def test_relancar_mes_substitui(tmp_path):
    caminho = tmp_path / "t.db"
    _lancar(caminho, "2026-03", {"processos_respondidos": 40}, outros=[("Reuniões", 4)])
    _lancar(caminho, "2026-03", {"processos_respondidos": 42})  # correção: 'Reuniões' foi apagada
    d = banco.carregar_atividades(caminho)
    assert d[["indicador", "valor"]].values.tolist() == [["processos_respondidos", 42.0]]


# ------------------------------------------------------------------ importação

from dibes import importador_anual  # noqa: E402


def _valores(r):
    return {(m, i): v for m, i, v in r.dados[["mes", "indicador", "valor"]].itertuples(index=False)}


def _quadro_exemplo(tmp_path):
    caminho = tmp_path / "t.db"
    _lancar(caminho, "2026-01", {"cestas_compradas": 5000, "valor_cestas": 750000.5, "solicitacoes": 100,
                                 "solicitacoes_atendidas": 80, "passagens_compradas": 90, "valor_passagens": 9000,
                                 "protocolos_respondidos": 30, "manutencoes_lote": 300},
            outros=[("Visitas a processos", 3)])
    _lancar(caminho, "2026-02", {"cestas_compradas": 4000, "processos_respondidos": 55})
    base = anual.lancamentos(banco.carregar_atividades(caminho), anual.cestas_do_sistema(pd.DataFrame(),
                                                                                         pd.DataFrame()))
    return base, anual.quadro_anual(base, "2026")


ESPERADO = {("2026-01", "cestas_compradas"): 5000, ("2026-01", "valor_cestas"): 750000.5,
            ("2026-01", "solicitacoes"): 100, ("2026-01", "solicitacoes_atendidas"): 80,
            ("2026-01", "passagens_compradas"): 90, ("2026-01", "valor_passagens"): 9000,
            ("2026-01", "protocolos_respondidos"): 30, ("2026-01", "manutencoes_lote"): 300,
            ("2026-01", "Visitas a processos"): 3, ("2026-02", "cestas_compradas"): 4000,
            ("2026-02", "processos_respondidos"): 55}


def test_reimporta_o_excel_e_o_pdf_gerados_pelo_sistema(tmp_path):
    base, quadro = _quadro_exemplo(tmp_path)
    xlsx = relatorio_anual.gerar_excel_anual(quadro, "2026", pd.DataFrame(), pd.DataFrame(), base)
    r = importador_anual.importar_arquivo(xlsx, "monitoramento_anual_dibes_2026.xlsx")
    assert _valores(r) == ESPERADO and not r.avisos  # linhas calculadas ignoradas; 'Outros' não vira SEI
    pdf = relatorio_anual.gerar_pdf_anual(quadro, "2026", pd.DataFrame(
        {1: [10.0], 2: [12.0], "Total": [22.0]}, index=["SAS NORTE"]).reindex(columns=[*range(1, 13), "Total"]))
    r = importador_anual.importar_arquivo(pdf, "monitoramento_anual_dibes_2026.pdf")
    assert _valores(r) == ESPERADO, r.avisos  # sem rodapé nem tabela de cestas por SAS


def test_modelo_preenchido(tmp_path):
    modelo = pd.read_excel(io.BytesIO(importador_anual.modelo_excel("2026")))
    modelo.loc[modelo["Indicador"] == "Cestas compradas", "Mar"] = 6000
    modelo.loc[modelo["Indicador"] == "Passagens não utilizadas", "Mar"] = 7
    modelo.loc[modelo["Indicador"] == "(nome da atividade)", ["Indicador", "Mar"]] = ["Capacitações", 2]
    arquivo = tmp_path / "modelo_2026.xlsx"
    modelo.to_excel(arquivo, index=False)
    r = importador_anual.importar_arquivo(arquivo.read_bytes(), arquivo.name)
    assert _valores(r) == {("2026-03", "cestas_compradas"): 6000, ("2026-03", "passagens_nao_utilizadas"): 7,
                           ("2026-03", "Capacitações"): 2}


def test_formulario_de_um_mes_e_lista_e_meses_nas_linhas():
    formulario = ("Relatório de atividades - Abril/2026\n"
                  "BENEFÍCIO EVENTUAL PASSAGENS;\nN.º de solicitações;40\nValor gasto;R$ 1.234,56\n"
                  "SIGRC;\nN.º de protocolos respondidos;18\n")
    r = importador_anual.importar_arquivo(formulario.encode(), "atividades.csv", "2026", "2026-01")
    assert _valores(r) == {("2026-04", "solicitacoes"): 40, ("2026-04", "valor_passagens"): 1234.56,
                           ("2026-04", "protocolos_respondidos"): 18}

    lista = "Mês;Indicador;Valor\nmai/2026;Cestas compradas;100\nmai/2026;Processos SEI respondidos;7\n"
    r = importador_anual.importar_arquivo(lista.encode(), "lista.csv")
    assert _valores(r) == {("2026-05", "cestas_compradas"): 100, ("2026-05", "processos_respondidos"): 7}

    linhas = "Mês;Manutenções em lote;Manutenções manuais\n06/2026;300;12\n07/2026;280;9\n"
    r = importador_anual.importar_arquivo(linhas.encode(), "pbf.csv")
    assert _valores(r) == {("2026-06", "manutencoes_lote"): 300, ("2026-06", "manutencoes_manuais"): 12,
                           ("2026-07", "manutencoes_lote"): 280, ("2026-07", "manutencoes_manuais"): 9}


def test_mes_sem_lancamentos_nao_quebra_filtros():
    vazio = pd.DataFrame(columns=["mes", "atividade", "indicador", "valor"])
    sistema = pd.DataFrame({"mes": ["2026-01"], "atividade": [A], "indicador": ["cestas_concedidas_sas"],
                            "valor": [10.0]})
    base = anual.lancamentos(vazio, sistema)
    assert list(base.columns) == ["mes", "atividade", "indicador", "valor"] and len(base) == 1


def test_carteira_da_pessoa_idosa_no_quadro_e_na_importacao():
    csv = "Indicador;Jan;Fev\nCarteira da Pessoa Idosa emitida;12;30\nProtocolos SIGRC respondidos;5;6\n"
    r = importador_anual.importar_arquivo(csv.encode(), "carteira.csv", "2026")
    assert _valores(r)[("2026-02", "carteiras_idoso_emitidas")] == 30
    assert _valores(r)[("2026-01", "protocolos_respondidos")] == 5
    q = anual.quadro_anual(r.dados, "2026")
    linha = q[q["indicador"] == "Carteiras da Pessoa Idosa emitidas"].iloc[0]
    assert linha["atividade"] == anual.CARTEIRA_IDOSO and linha["Total"] == 42


def test_relatorios_por_periodo():
    base = pd.DataFrame({"mes": ["2026-01", "2026-03", "2026-04"], "atividade": [anual.PASSAGENS] * 3,
                         "indicador": ["passagens_compradas"] * 3, "valor": [10.0, 20.0, 5.0]})
    nums = [3, 4]
    q = anual.quadro_anual(base[base["mes"].str[5:7].astype(int).isin(nums)], "2026")
    assert q.set_index("indicador").loc["Passagens compradas", "Total"] == 25
    xl = pd.read_excel(io.BytesIO(relatorio_anual.gerar_excel_anual(q, "2026", pd.DataFrame(), pd.DataFrame(),
                                                                    base, nums)), sheet_name=None)
    assert list(xl["Quadro anual"].columns) == ["Atividade", "Indicador", "Mar", "Abr", "Total"]
    assert set(xl["Lançamentos"]["Mês"]) == {"2026-03", "2026-04"}
    assert relatorio_anual.periodo_texto(nums) == "Mar a Abr"
    assert relatorio_anual.gerar_pdf_anual(q, "2026", pd.DataFrame(), nums)[:4] == b"%PDF"


def test_passagens_por_quinzena():
    P = anual.PASSAGENS
    q = anual.chave_quinzena
    atividades = pd.DataFrame({
        "mes": ["2026-01", "2026-02", "2026-02", "2026-02", "2026-02", "2026-02"],
        "atividade": [P] * 6,
        "indicador": ["passagens_compradas", q("passagens_compradas", 1), q("passagens_compradas", 2),
                      q("valor_passagens", 1), q("valor_passagens", 2), "passagens_compradas"],
        "valor": [7.0, 10.0, 30.0, 100.0, 300.0, 99.0]})
    base = anual.lancamentos(atividades, pd.DataFrame())
    mensal = base.set_index(["mes", "indicador"])["valor"]
    # o mês soma as quinzenas; o total mensal antigo do mesmo item (99) não conta duas vezes
    assert mensal[("2026-02", "passagens_compradas")] == 40
    assert mensal[("2026-02", "valor_passagens")] == 400
    assert mensal[("2026-01", "passagens_compradas")] == 7  # mês lançado antes das quinzenas
    quadro = anual.quadro_anual(base, "2026").set_index("indicador")
    assert quadro.loc["Passagens compradas", "Total"] == 47

    t = anual.passagens_por_quinzena(atividades, "2026")
    assert t["quinzena"].tolist() == [anual.MES_INTEIRO, anual.QUINZENAS[1], anual.QUINZENAS[2]]
    assert t["Passagens compradas"].tolist() == [7, 10, 30]
    assert t["Custo médio por passagem"].tolist()[1:] == [10, 10]
    assert anual.passagens_por_quinzena(atividades, "2026", [2])["mes"].unique().tolist() == ["2026-02"]
    pdf = relatorio_anual.gerar_pdf_anual(quadro.reset_index(), "2026", pd.DataFrame(), quinzenas=t)
    assert pdf[:4] == b"%PDF"
    xl = pd.read_excel(io.BytesIO(relatorio_anual.gerar_excel_anual(
        quadro.reset_index(), "2026", pd.DataFrame(), pd.DataFrame(), base, quinzenas=t)), sheet_name=None)
    assert xl["Passagens por quinzena"]["Quinzena"].tolist()[1] == "1ª quinzena (1 a 15)"


def test_forma_das_passagens_do_mes():
    q = anual.chave_quinzena
    assert anual.forma_passagens("2026-07", []) == anual.MENSAL  # até julho: mensal
    assert anual.forma_passagens("2026-08", []) == anual.QUINZENAL
    assert anual.forma_passagens("2026-09", ["passagens_compradas"]) == anual.MENSAL  # o que já foi lançado vale
    assert anual.forma_passagens("2026-03", [q("solicitacoes", 1), "protocolos_respondidos"]) == anual.QUINZENAL
    assert anual.forma_passagens("2026-09", ["protocolos_respondidos"]) == anual.QUINZENAL
