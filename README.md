# VFI — Vamos Falar de Investimentos (GitHub Pages)

Portal de mercado e ferramentas de análise, com atualização diária automática dos dados — sem servidor pago e sem chave de API.

- **Portal:** `index.html` — Painel, Otimizador, Comparador, Análise de ativos, Curva de juros, Diversificação, Estudos e Calculadora de renda fixa.
- **Fontes:** `fontes.html` — o catálogo das 37 fontes analisadas, com o que é oficial, o que é gratuito e como cada número é citado.
- **Dados:** `data/data.json` — gerado todo dia pelo GitHub Actions a partir das fontes oficiais. Cada número traz produtor, série/código e data de referência.
- **Busca:** `scripts/fetch_data.py` — o robô que baixa os dados (Python puro, só a biblioteca `requests`).

## 1. Criar o repositório no GitHub

1. Entre em [github.com](https://github.com) e clique em **New repository** (ou no `+` no canto superior).
2. Nome do repositório: `vfi` (ou `vamos-falar-de-investimentos`, como preferir).
3. Deixe em **Public** (o GitHub Pages gratuito funciona melhor com repositório público).
4. **Não** marque "Add a README" nem "Add .gitignore" — o pacote já traz os arquivos.
5. Clique em **Create repository**.

## 2. Subir estes arquivos

A forma mais simples, sem instalar nada:

1. Na página do repositório novo, clique em **uploading an existing file**.
2. Arraste **todos** os arquivos desta pasta — incluindo as pastas `.github`, `data` e `scripts` e os arquivos escondidos `.gitignore` e `.nojekyll`. Atenção: o arquivo `data/tesouro.csv` é grande (cerca de 15 MB) e **não precisa ser enviado** — ele é baixado de novo a cada atualização. Se ele estiver na pasta, apague-o antes de subir.
3. Clique em **Commit changes**.

Quem usa Git no computador pode usar, no lugar disso:

```bash
git init
git add .
git commit -m "Portal VFI"
git branch -M main
git remote add origin https://github.com/SEU-USUARIO/vfi.git
git push -u origin main
```

## 3. Ativar o GitHub Pages

1. No repositório, vá em **Settings** (Configurações) → **Pages** (no menu da esquerda).
2. Em **Build and deployment**, em **Source**, escolha **Deploy from a branch**.
3. Em **Branch**, escolha **main** e a pasta **/(root)**.
4. Clique em **Save**.
5. Aguarde alguns minutos. O endereço do site aparece na mesma tela, mais ou menos assim: `https://SEU-USUARIO.github.io/vfi/`
6. Abra o endereço e confira o portal e a página de Fontes.

## 4. Rodar a primeira atualização

O robô roda sozinho todo dia às 12:00 UTC (09:00 em Brasília). Para não esperar até amanhã:

1. Vá em **Actions** (no topo do repositório) → **Atualizar dados do VFI** → **Run workflow** → **Run workflow**.
2. Aguarde 1 a 2 minutos. Se aparecer um sinal verde, `data/data.json` foi atualizado.
3. Recarregue o site: o topo do portal mostra "Dados atualizados em..." com a data e a hora da coleta.

Depois disso, todo dia o robô busca os dados de novo e, se algo mudou, publica sozinho. Você não precisa fazer nada.

## O que atualiza sozinho todo dia

| Dado | Fonte | Atualização |
|---|---|---|
| Selic meta (432), Selic diária (11), CDI diário (12), CDI anualizado (4389), CDI no mês (4391), Selic no mês (4390), IPCA mensal (433), IPCA 12 meses (13522), IGP-M (189), IGP-DI (190), TR (226), poupança (195) | BCB SGS (API pública, sem chave) | Dia útil |
| Dólar PTAX com os 5 boletins (abertura, 3 intermediários e fechamento) | BCB Olinda | Dia útil, fechamento por volta das 13h |
| Expectativas do Boletim Focus | BCB Olinda | Semanal (toda segunda, em geral) |
| IPCA mensal e em 12 meses | IBGE SIDRA, tabela 1737 | Mensal |
| Taxas e PUs do Tesouro Direto (58 títulos do pregão) | Tesouro Transparente (CKAN) | Dia útil, taxas da manhã |
| Ibovespa, dólar, S&P 500, ouro e Brent | Yahoo Finance (fallback) | Durante o pregão |

Observação: os dados do Tesouro e da ANBIMA são do **pregão anterior** (taxas da manhã), enquanto BCB e PTAX são do dia. Isso é normal para essas fontes e está escrito em cada número da página.

## O que NÃO atualiza sozinho (e por quê)

- **Fundos da CVM (Informe Diário, CDA, DFP/ITR):** os arquivos ZIP são grandes e precisam de ingestão em lote. Hoje a aba de Fundos do portal usa os dados embutidos. Para atualizar, é preciso baixar os ZIPs em `dados.cvm.gov.br` e rodar um script de carga — dá para automatizar depois, mas não está neste pacote.
- **COTAHIST da B3 (histórico de preços):** a B3 permite o download para consulta, mas **veda a coleta automatizada**. Por isso o robô não baixa o COTAHIST sozinho. O preço do dia vem do Yahoo como fallback e deve ser conferido com a B3.
- **ANBIMA Feed (curvas e debêntures):** API paga (OAuth2, a partir de centenas de reais por mês por produto). O ANBIMA Data gratuito só permite consulta manual dos últimos 5 dias úteis. A curva do portal hoje usa o Tesouro, e está rotulada como tal.
- **Fundamentus, Status Invest e Investidor10:** não têm API oficial. Servem só para conferência visual, não dá para alimentar o portal com eles.
- **Fundamentos calculados (P/L, P/VP, DY, ROE) e volatilidade:** nenhum órgão entrega pronto. O cálculo é do VFI, a partir dos balanços da CVM e dos preços da B3 — por isso essas abas usam valores de exemplo/editáveis até a carga da CVM estar pronta.
- **Carteira sugerida da XP (Estudos):** ainda são os 3 modelos editáveis. Falta a composição oficial da XP para trocar.

## Se uma fonte falhar

O robô **não quebra o site**: ele registra o erro em `data.json` (campo `errors`), mantém o último valor válido com a data antiga e o portal avisa no topo ("Atenção: N fonte(s) falharam..."). Na coleta seguinte ele tenta de novo.

## Licenças e citação

BCB, CVM e Tesouro publicam sob licença ODbL (atribuição + share-alike para base derivada). Cada número do `data.json` traz produtor, série/código e data de referência — é isso que faz o VFI poder ser citado como referência por outros. Yahoo Finance é só fallback, sem API oficial: não use como fonte primária.

## Custos

Zero. GitHub Pages e GitHub Actions são gratuitos para repositório público. Não há senha, token nem chave neste pacote.
