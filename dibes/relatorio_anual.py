"""Relatórios do Monitoramento Anual DIBES: Excel e PDF (A4 paisagem)."""

from __future__ import annotations

import io
from datetime import datetime

import pandas as pd
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer

from . import anual
from .config import rotulo_mes
from .relatorio_pdf import CELULA, SECAO, SUBTITULO, TEXTO, TINTA_2, TITULO, num, tabela

FORMATO_EXCEL = {"n": "#,##0", "R$": '"R$" #,##0.00', "%": '0.0"%"'}


def valor_texto(v, unidade: str) -> str:
    if v is None or pd.isna(v):
        return "—"
    if unidade == "R$":
        return "R$ " + num(v, 2)
    if unidade == "%":
        return num(v, 1, "%")
    if unidade == "n2":
        return num(v, 2)
    return num(v)


def _so_meses(tabela: pd.DataFrame, nums: list[int]) -> pd.DataFrame:
    """Mantém só as colunas dos meses do período (1..12) e recalcula o Total."""
    if tabela.empty:
        return tabela
    fora = [m for m in range(1, 13) if m not in nums]
    tabela = tabela.drop(columns=fora)
    tabela["Total"] = tabela[nums].sum(axis=1, min_count=1)
    return tabela


def periodo_texto(nums: list[int]) -> str:
    if len(nums) == 12:
        return ""
    meses = anual.MESES_COLUNAS
    return meses[nums[0] - 1] if len(nums) == 1 else f"{meses[nums[0] - 1]} a {meses[nums[-1] - 1]}"


def gerar_excel_anual(quadro: pd.DataFrame, ano: str, por_sas: pd.DataFrame, por_unidade: pd.DataFrame,
                      lancamentos: pd.DataFrame, nums: list[int] | None = None,
                      quinzenas: pd.DataFrame | None = None) -> bytes:
    """`nums`: meses do período (1..12); o quadro já deve vir calculado só com esses meses.
    `quinzenas`: passagens por quinzena (anual.passagens_por_quinzena), já no período."""
    nums = list(range(1, 13)) if nums is None else nums
    quadro = quadro.drop(columns=[m for m in range(1, 13) if m not in nums])
    por_sas, por_unidade = _so_meses(por_sas.copy(), nums), _so_meses(por_unidade.copy(), nums)
    meses = [anual.MESES_COLUNAS[i - 1] for i in nums]
    q = quadro.rename(columns={i: anual.MESES_COLUNAS[i - 1] for i in nums})
    q = q.rename(columns={"atividade": "Atividade", "indicador": "Indicador"})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xl:
        q[["Atividade", "Indicador", *meses, "Total"]].to_excel(xl, sheet_name="Quadro anual", index=False)
        aba = xl.sheets["Quadro anual"]
        for linha, unidade in enumerate(quadro["unidade"], start=2):
            for col in range(3, 3 + len(meses) + 1):
                aba.cell(row=linha, column=col).number_format = FORMATO_EXCEL.get(unidade, "#,##0")
        if not por_sas.empty:
            por_sas.rename(columns={i: anual.MESES_COLUNAS[i - 1] for i in nums}).reset_index() \
                .rename(columns={"sas": "SAS"}).to_excel(xl, sheet_name="Cestas por SAS", index=False)
        if not por_unidade.empty:
            por_unidade.rename(columns={i: anual.MESES_COLUNAS[i - 1] for i in nums}) \
                .rename(columns={"sas": "SAS", "unidade": "Unidade", "tipo": "Tipo"}) \
                .to_excel(xl, sheet_name="Cestas por unidade", index=False)
        if quinzenas is not None and not quinzenas.empty:
            quinzenas.assign(mes=quinzenas["mes"].map(rotulo_mes)) \
                .rename(columns={"mes": "Mês", "quinzena": "Quinzena"}) \
                .to_excel(xl, sheet_name="Passagens por quinzena", index=False)
            aba = xl.sheets["Passagens por quinzena"]
            for col, nome in enumerate(quinzenas.columns[2:], start=3):
                formato = ('"R$" #,##0.00' if nome in ("Valor gasto com passagens", "Custo médio por passagem")
                           else '0.0"%"' if nome.startswith("Taxa") else "#,##0")
                for linha in range(2, len(quinzenas) + 2):
                    aba.cell(row=linha, column=col).number_format = formato
        lanc = lancamentos[lancamentos["mes"].str.startswith(ano)
                           & lancamentos["mes"].str[5:7].astype(int).isin(nums)].copy()
        lanc["indicador"] = lanc["indicador"].map(lambda i: anual.ROTULO.get(i, i))
        lanc.rename(columns={"mes": "Mês", "atividade": "Atividade", "indicador": "Indicador", "valor": "Valor"}) \
            [["Mês", "Atividade", "Indicador", "Valor"]].sort_values(["Mês", "Atividade"]) \
            .to_excel(xl, sheet_name="Lançamentos", index=False)
        for aba in xl.sheets.values():
            for coluna in aba.columns:
                largura = max(len(str(c.value or "")) for c in coluna)
                aba.column_dimensions[coluna[0].column_letter].width = min(max(9, largura + 2), 55)
            aba.freeze_panes = "C2" if aba.title == "Quadro anual" else "A2"
    return buf.getvalue()


def tabela_quinzenas(quinzenas: pd.DataFrame):
    """Tabela do PDF com as passagens por quinzena (uma linha por mês e quinzena)."""
    curtos = {"Solicitações": "Solicitações", "Solicitações atendidas": "Solicitações\natendidas",
              "Pessoas beneficiadas": "Pessoas\nbeneficiadas", "Passagens compradas": "Passagens\ncompradas",
              "Passagens não utilizadas": "Passagens não\nutilizadas", "Valor gasto com passagens": "Valor gasto\n(R$)",
              "Taxa de atendimento das solicitações": "Taxa de\natendimento",
              "Custo médio por passagem": "Custo médio\npor passagem (R$)"}
    colunas = list(quinzenas.columns[2:])
    linhas = [["Mês", "Quinzena", *[curtos.get(c, c) for c in colunas]]]
    for _, r in quinzenas.iterrows():
        linhas.append([rotulo_mes(r["mes"]), Paragraph(r["quinzena"], CELULA), *[
            valor_texto(r[c], "n2" if c in ("Valor gasto com passagens", "Custo médio por passagem")
                        else "%" if c.startswith("Taxa") else "n") for c in colunas]])
    t = tabela(linhas, [1.8 * cm, 4.2 * cm] + [2.3 * cm] * 5 + [2.8 * cm, 2.1 * cm, 2.6 * cm])
    t.setStyle([("FONTSIZE", (0, 0), (-1, -1), 7)])
    return t


def gerar_pdf_anual(quadro: pd.DataFrame, ano: str, por_sas: pd.DataFrame, nums: list[int] | None = None,
                    quinzenas: pd.DataFrame | None = None) -> bytes:
    """`nums`: meses do período (1..12); o quadro já deve vir calculado só com esses meses.
    `quinzenas`: passagens por quinzena (anual.passagens_por_quinzena), já no período."""
    nums = list(range(1, 13)) if nums is None else nums
    por_sas = _so_meses(por_sas.copy(), nums)
    meses = [anual.MESES_COLUNAS[i - 1] for i in nums]
    periodo = periodo_texto(nums)
    # com menos meses, a coluna do indicador fica mais larga (até 10 cm)
    larguras = [min(10 * cm, 26.7 * cm - 2.2 * cm - 1.6 * cm * len(nums))] + [1.6 * cm] * len(nums) + [2.2 * cm]
    atividades = [a for a in [*anual.CATALOGO, anual.OUTROS] if a in set(quadro["atividade"])]
    todas = len(atividades) == len(anual.CATALOGO) + 1
    corpo = [Paragraph(f"Monitoramento Anual DIBES — {ano}" + (f" ({periodo})" if periodo else ""), TITULO),
             Paragraph("Atividades lançadas mês a mês · " + ("Benefícios Eventuais, SIGRC, SEI, PBF, Carteira da "
                       "Pessoa Idosa e outras ações" if todas else ", ".join(atividades)), SUBTITULO)]
    for atividade in [*anual.CATALOGO, anual.OUTROS]:
        parte = quadro[quadro["atividade"] == atividade]
        if parte.empty:
            continue
        linhas = [["Indicador", *meses, "Total"]]
        destaque = []
        for _, r in parte.iterrows():
            # em R$, a unidade vai no nome do indicador para o valor caber na coluna do mês
            rotulo = r["indicador"] + (" (R$)" if r["unidade"] == "R$" else "")
            nome = Paragraph(("<i>%s</i>" if r["calculado"] else "%s") % rotulo, CELULA)
            unidade = "n2" if r["unidade"] == "R$" else r["unidade"]
            linhas.append([nome, *[valor_texto(r[m], unidade) for m in nums],
                           valor_texto(r["Total"], unidade)])
            if r["calculado"]:
                destaque.append(len(linhas) - 1)
        t = tabela(linhas, larguras, tuple(destaque))
        t.setStyle([("FONTSIZE", (0, 0), (-1, -1), 7), ("FONT", (-1, 1), (-1, -1), "Helvetica-Bold", 7)])
        corpo.append(KeepTogether([Paragraph(atividade, SECAO), t, Spacer(1, 4)]))
        if atividade == anual.PASSAGENS and quinzenas is not None and not quinzenas.empty:
            corpo.append(KeepTogether([Paragraph("Passagens por quinzena", TEXTO), tabela_quinzenas(quinzenas),
                                       Spacer(1, 4)]))
    nota = "Linhas em itálico e destacadas são calculadas a partir dos valores lançados."
    if anual.ALIMENTACAO in atividades:
        nota += (" As cestas concedidas pelas SAS/unidades e em emergências vêm do sistema de Cestas Básicas.")
    corpo.append(Paragraph(nota, TEXTO))
    if not por_sas.empty:
        corpo.append(PageBreak())
        corpo.append(Paragraph(f"Cestas concedidas por SAS — {ano}" + (f" ({periodo})" if periodo else ""), SECAO))
        linhas = [["SAS", *meses, "Total"]]
        for sas, r in por_sas.iterrows():
            linhas.append([Paragraph(sas, CELULA), *[num(r[m]) for m in nums], num(r["Total"])])
        totais = por_sas.sum(min_count=1)
        linhas.append(["Total", *[num(totais[m]) for m in nums], num(totais["Total"])])
        t = tabela(linhas, larguras, (len(linhas) - 1,))
        t.setStyle([("FONTSIZE", (0, 0), (-1, -1), 7)])
        corpo.append(t)

    emitido = datetime.now().strftime("%d/%m/%Y %H:%M")

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(TINTA_2)
        canvas.drawString(1.5 * cm, 1 * cm, f"Monitoramento Anual DIBES · {ano}" + (f" ({periodo})" if periodo else "")
                          + f" · emitido em {emitido}")
        canvas.drawRightString(landscape(A4)[0] - 1.5 * cm, 1 * cm, f"Página {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                            topMargin=1.3 * cm, bottomMargin=1.6 * cm, title=f"Monitoramento Anual DIBES {ano}")
    doc.build(corpo, onFirstPage=rodape, onLaterPages=rodape)
    return buf.getvalue()
