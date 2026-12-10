# Auditoria de QA — Cadmus

**Data:** 05/12/2026 (horário de São Paulo)  
**Escopo:** plugin Cadmus para QGIS, código-fonte e documentação local  
**Tipo:** auditoria estática orientada a riscos  
**Status:** diagnóstico; nenhuma correção funcional foi aplicada nesta auditoria

## 1. Resumo executivo

Foram encontrados problemas relevantes em cinco frentes:

1. **Segurança e distribuição:** o `PackageManager` permite que o manifesto de um pacote determine caminhos de escrita sem validação de contenção; há chaves criptográficas embutidas no código; e o modo offline cria/aceita uma licença genérica.
2. **Concorrência com QGIS:** várias tarefas de fundo recebem e manipulam objetos C++ do QGIS (`QgsVectorLayer`, `QgsProject`, feições e geometrias). Isso pode provocar travamentos, corrupção ou resultados intermitentes.
3. **Correção do RGB Style Standardizer:** a ferramenta fixa as bandas 1, 2 e 3, não trata NoData/NaN, calcula percentis carregando a banda inteira na memória e aplica uma faixa global aos três canais. Além disso, o QML ignora parte dos percentis informados pelo usuário.
4. **Implementação incompleta:** diversas APIs públicas de raster/vetor são apenas `pass` e não entregam o contrato sugerido pelos nomes e pela documentação.
5. **Qualidade de entrega:** há divergência de versões, ausência de suíte de testes executável identificada, 12 arquivos com BOM que falham na análise sintática padrão e 3.457 ocorrências do Flake8 no escopo analisado.

A auditoria separa abaixo os defeitos confirmados por inspeção dos riscos que ainda precisam de teste manual no QGIS.

## 2. Método e limitações

Foram utilizados:

- inspeção estática dos 269 arquivos Python do projeto;
- busca de referências, contratos, tarefas, algoritmos Processing e caminhos de arquivo;
- análise AST de todos os arquivos Python;
- `flake8` no código do plugin, excluindo `.git`, caches, `docs/OLD`, `docs/tests` e `teste.py`;
- `bandit` no código do projeto, com as mesmas exclusões principais;
- leitura das skills e contratos existentes em `docs/skills/`.

Não foi executado um ciclo completo dentro do QGIS com dados reais, nem foram testadas todas as combinações de QGIS 3/4, Qt5/Qt6, GDAL, permissões, cancelamento e grandes rasters. Portanto, os itens marcados como **potencial** precisam de reprodução manual ou teste automatizado antes de serem classificados como regressão confirmada.

### Classificação

- **Crítica:** pode permitir escrita arbitrária, bypass de controle, perda grave de dados ou indisponibilidade do QGIS.
- **Alta:** pode travar o QGIS, produzir resultado incorreto ou quebrar um fluxo principal.
- **Média:** falha funcional localizada, incompatibilidade, perda de diagnóstico ou risco operacional relevante.
- **Baixa:** débito de manutenção, consistência, documentação ou ergonomia.

## 3. Achados críticos e altos

### CAD-QA-001 — Extração de pacote sem contenção de caminho

- **Severidade:** Crítica
- **Confiança:** Confirmada por inspeção
- **Evidência:** `core/services/PackageManager.py:289-319`

O `install_package` lê `directory` e `filename` do manifesto e concatena esses valores com o diretório do plugin. Não há validação de que o caminho final permaneça dentro da raiz autorizada. Um pacote malformado pode usar `..`, caminho absoluto ou caminho de unidade do Windows para escrever fora da pasta do plugin e sobrescrever arquivos arbitrários com os privilégios do processo do QGIS.

**Correção recomendada:** normalizar com `Path.resolve()`, rejeitar caminhos absolutos e verificar `final_path.is_relative_to(plugin_root)` — ou equivalente compatível com Python 3.7 — antes de criar diretórios ou gravar arquivos. Validar também o manifesto antes da extração e limitar extensões/arquivos permitidos.

### CAD-QA-002 — Licença offline genérica pode conceder acesso irrestrito

- **Severidade:** Crítica, se o licenciamento for usado em produção
- **Confiança:** Confirmada por inspeção; impacto de negócio depende da intenção do modo offline
- **Evidência:** `core/config/RegistryManager.py:20-24,158-174`

O registro está configurado com `ENABLE_REGISTRY=True` e `OFFLINE_MODE=True`. Nesse modo, `_ensure_offline_license` cria/aceita uma licença genérica de nível 5. Assim, qualquer instalação que receba o código pode aparentar estar licenciada sem prova vinculada à máquina, ao cliente ou ao pacote.

**Correção recomendada:** separar modo de desenvolvimento de modo de produção; desabilitar o fallback genérico no build distribuído; validar assinatura, expiração, produto, máquina/tenant e versão contra uma autoridade confiável. Se o modo offline for requisito, usar uma licença assinada e verificável, com política explícita de expiração.

### CAD-QA-003 — Segredos e chaves criptográficas embutidos no código

- **Severidade:** Crítica para confidencialidade; Alta para integridade
- **Confiança:** Confirmada por inspeção
- **Evidência:** `core/services/PackageManager.py:55-56`, `core/config/RegistryFileManager.py:50-52`, `build_distribution.py:40`

Há chaves fixas no código-fonte e uma `DISTRIBUTION_KEY` em texto claro. O `PackageManager` usa XOR/HMAC com chaves que acompanham o software; isso pode dificultar leitura casual, mas não protege o segredo contra quem possui o plugin. Um atacante pode extrair as chaves, gerar artefatos aceitos pelo sistema ou descriptografar dados que deveriam ser secretos.

**Correção recomendada:** retirar segredos do repositório e do pacote; usar armazenamento seguro do sistema operacional, segredo injetado no processo de build/CI e assinatura assimétrica para distribuição. Não tratar obfuscação/XOR como criptografia de confidencialidade.

### CAD-QA-004 — Objetos QGIS manipulados em tarefas de fundo

- **Severidade:** Alta
- **Confiança:** Confirmada por inspeção; reprodução depende da carga e da versão do QGIS
- **Evidência:** `core/task/LineFieldsTask.py:29,47-57,99`, `core/task/PolygonFieldsTask.py:29,68-73`, `core/task/PointFieldsTask.py:20`, `core/task/SaveVectorLayerTask.py:26,37-45`, `core/task/PhotoEnrichmentTask.py:209-239`

As tarefas armazenam `QgsVectorLayer` e acessam `featureCount`, `getFeatures`, campos, geometrias, CRS e `QgsProject.instance()` no worker. O contrato assinado pelo projeto proíbe objetos C++ do QGIS em tarefas de fundo. Em QGIS, esses objetos não são geralmente seguros para acesso concorrente.

**Impacto:** travamentos, deadlocks, corrupção de estado, resultados inconsistentes e falhas que desaparecem quando o código é depurado.

**Correção recomendada:** capturar no thread principal apenas dados serializáveis — caminhos, IDs, atributos, WKB, parâmetros e snapshots —; executar no worker somente cálculo Python/GDAL puro; aplicar alterações em camadas e projeto em `on_success` no thread principal. O mesmo padrão deve ser aplicado aos respectivos `LineFieldsStep`, `PolygonFieldsStep`, `PointFieldsStep` e `SaveVectorStep`.

### CAD-QA-005 — `processing.run()` chamado por fluxo que pode estar em worker

- **Severidade:** Alta
- **Confiança:** Confirmada como violação de contrato; falha em runtime é potencial
- **Evidência:** `utils/vector/VectorLayerGeometry.py:611-652`, `core/task/BufferLayerTask.py:53-64`; também `utils/raster/RasterVectorBridge.py:53-125`

`create_buffer_to_path_safe` se apresenta como seguro para `QgsTask`, mas chama `processing.run("native:buffer", ...)`. O `BufferLayerTask` usa esse método no worker. O mesmo padrão aparece no recorte raster por máscara, com `processing.run("gdal:cliprasterbymasklayer", ...)` em uma classe documentada como segura para worker.

**Correção recomendada:** substituir por API GDAL/OGR apropriada sem objetos QGIS, ou mover explicitamente a operação para o thread principal. Renomear métodos para remover o sufixo `safe` enquanto não houver garantia real e testes de concorrência.

### CAD-QA-006 — Percentis do RGB podem produzir classificação de cor incorreta

- **Severidade:** Alta
- **Confiança:** Confirmada por inspeção
- **Evidência:** `processing/RgbStyleStandardizer.py:95-100`, `utils/raster/RasterLayerMetrics.py:41-106`, `utils/raster/RasterLayerRendering.py:249-299`, `utils/XmlUtil.py:274-299`

O algoritmo sempre usa as bandas `[1, 2, 3]`, sem permitir a seleção R/G/B ou alfa. Cada banda é lida inteira via `ReadAsArray()` e o percentil é calculado sem máscara explícita de NoData/NaN. Depois, o menor percentil inferior e o maior percentil superior de todas as bandas viram uma única faixa global aplicada aos três canais. O QML ainda fixa `cumulativeCutLower=0.02` e `cumulativeCutUpper=0.98`, independentemente dos parâmetros informados pelo usuário.

**Impacto:** cores lavadas ou saturadas, contraste desigual, interpretação visual errada e estouro de memória em rasters grandes.

**Correção recomendada:** validar número de bandas; oferecer parâmetros de banda e alfa; calcular estatísticas por canal com máscara de NoData/NaN; usar amostragem/chunks; preservar limites independentes por banda e propagar os percentis efetivamente escolhidos para o QML. Adicionar testes com NoData, valores extremos, rasters de uma/duas bandas e rasters grandes.

### CAD-QA-007 — Escrita do QML é destrutiva e não atômica

- **Severidade:** Alta
- **Confiança:** Confirmada por inspeção
- **Evidência:** `processing/RgbStyleStandardizer.py:75-80,117-129`, `utils/raster/RasterLayerRendering.py:285-307`, `utils/XmlUtil.py:119-299`

O estilo é salvo ao lado do raster original e aplicado em memória. Um QML existente pode ser sobrescrito sem confirmação. A gravação usa `open` diretamente e não há arquivo temporário seguido de `replace`, backup do estado anterior ou validação do XML antes da substituição.

**Correção recomendada:** pedir confirmação quando houver QML; gerar arquivo temporário no mesmo diretório; validar XML; substituir atomicamente; preservar backup recuperável; retornar o caminho e o resultado ao Processing. Não alterar o arquivo original quando o usuário não solicitou operação destrutiva.

## 4. Falhas funcionais e de contrato

### CAD-QA-008 — Parâmetros e documentação do RGB não correspondem à implementação

- **Severidade:** Média/Alta
- **Confiança:** Confirmada por inspeção
- **Evidência:** `resources/instructions/html/HtmlInstructions_pt_BR.py:232-258`, `processing/RgbStyleStandardizer.py:35-129`

O help informa que o usuário pode configurar bandas R/G/B/alfa e que são calculados percentis por banda, mas o algoritmo expõe apenas raster e limites percentuais, fixa as três primeiras bandas e não expõe alfa. A ferramenta também não declara `OPEN_OUTPUT_FOLDER`, não retorna uma saída útil no dicionário do Processing e mistura mensagens de interface com exceções.

**Correção recomendada:** alinhar help, parâmetros, retorno e implementação. Incluir as opções obrigatórias do contrato Processing (`OPEN_OUTPUT_FOLDER` e `DISPLAY_HELP`), registrar preferências, retornar estado/caminho do estilo e usar strings centralizadas.

### CAD-QA-009 — Algoritmos Processing sem opções obrigatórias

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `processing/DifferenceFields.py`, `processing/GeometryLineFromPoints.py`, `processing/GridGenerator.py`, `processing/RgbStyleStandardizer.py`, `processing/RasterOptimizer.py`

Os quatro primeiros não declaram `OPEN_OUTPUT_FOLDER`; `RasterOptimizer` não declara `DISPLAY_HELP` e não possui parâmetro de saída. Isso quebra o contrato operacional comum e torna o comportamento inconsistente entre ferramentas.

**Correção recomendada:** revisar todos os `initAlgorithm`, chamar `load_preferences()` no início e salvar preferências ao final; adicionar os parâmetros comuns quando aplicáveis; quando uma ferramenta for deliberadamente in-place, documentar isso e retornar um resultado explícito.

### CAD-QA-010 — Ajuda ausente para cinco ferramentas

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `resources/HtmlInstructionsProvider.py:43-57`

Não foi encontrada entrada de help em `HtmlInstructions_pt_BR.py` para `CalculateChm`, `GliCalculator`, `NdreCalculator`, `RasterMaskClipper` e `RasterWeightedAverage`. O provider retorna apenas “Instruções não disponíveis para este algoritmo”.

**Correção recomendada:** criar documentação mínima por ferramenta com finalidade, entradas, parâmetros, exemplos, limitações, saída e cancelamento. Adicionar teste que compare todos os `TOOL_KEY` registrados com as chaves de help.

### CAD-QA-011 — Locale alemão é ignorado

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `resources/HtmlInstructionsProvider.py:31-40`

O normalizador só trata `en` e `es`; qualquer outro locale cai em `pt_BR`. Assim, embora exista `HtmlInstructions_de.py`, a ajuda alemã nunca é selecionada.

**Correção recomendada:** suportar explicitamente `de`, definir fallback documentado e testar `pt_BR`, `en`, `es`, `de` e locale desconhecido.

### CAD-QA-012 — `ToolKey` não é enum e há identificadores literais divergentes

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `utils/ToolKeys.py:4`, `core/task/BaseTask.py:22`, `core/engine_tasks/AsyncPipelineEngine.py:15`, `utils/XmlUtil.py:9`, `utils/SVGUtils.py:28`

O contrato exige enum para `ToolKey`, mas a implementação usa uma classe de strings. Existem ainda valores como `SYSTEM`, `untraceable`, `Untraceable` e nomes literais de classes. Isso fragmenta logs, preferências e filtros de diagnóstico.

**Correção recomendada:** criar enum único, migrar todos os consumidores, validar que cada tarefa/algoritmo tenha uma chave conhecida e reservar um valor único para componentes sem ferramenta.

### CAD-QA-013 — Falhas do motor assíncrono podem deixar o pipeline preso

- **Severidade:** Alta
- **Confiança:** Confirmada por inspeção; reprodução precisa de teste de exceção/cancelamento
- **Evidência:** `core/engine_tasks/AsyncPipelineEngine.py:72-125`

`start`/`_run_next_step` não protegem adequadamente chamadas a `should_run` e `create_task`. Se uma dessas chamadas falhar, `_is_running` pode permanecer verdadeiro e a tarefa do pipeline pode ficar registrada. `cancel()` também finaliza imediatamente enquanto a tarefa atual ainda pode emitir callbacks, abrindo possibilidade de dupla finalização ou callback após o estado final.

**Correção recomendada:** envolver criação e avanço de etapa em tratamento centralizado; garantir finalização idempotente; desregistrar tarefas em todos os caminhos; aguardar o callback final de cancelamento antes de emitir sucesso/falha/cancelado; adicionar testes de exceção, cancelamento repetido e callback tardio.

### CAD-QA-014 — `ExecutionContext` permite estado incompleto e acesso concorrente sem proteção

- **Severidade:** Média/Alta
- **Confiança:** Confirmada por inspeção; severidade depende do uso paralelo
- **Evidência:** `core/context/ExecutionContext.py` e usos em `core/engine_tasks/`

O contexto é mutável, sem lock, e é compartilhado por etapas paralelas. `require()` verifica apenas `None`, permitindo string vazia como valor obrigatório. Atributos canônicos declarados em nível de classe podem mascarar estado ausente. O código ainda usa amplamente `get/set` legados em vez de `get_result/set_result`.

**Correção recomendada:** inicializar estado por instância; tornar leituras/escritas de resultados sincronizadas ou imutáveis; rejeitar valores vazios para requisitos textuais; migrar para a API canônica e validar o contexto antes de iniciar o pipeline.

## 5. APIs incompletas ou potencialmente enganosas

### CAD-QA-015 — Métodos públicos são stubs (`pass`)

- **Severidade:** Alta quando chamados; Média como dívida estrutural
- **Confiança:** Confirmada por inspeção

Há famílias inteiras de métodos sem implementação efetiva:

- `utils/vector/VectorLayerAttributes.py:288-344` — criação, remoção, renomeação, leitura e atualização de atributos;
- `utils/vector/VectorLayerProjection.py:159-209` — CRS, unidades, extensão e compatibilidade;
- `utils/vector/VectorLayerMetrics.py:28-80` — área, comprimento, densidade e centróide;
- `utils/vector/VectorLayerGeometry.py:878-960` — diferença, conversão, simplificação, validação, união e dissolve;
- `utils/raster/RasterLayerMetrics.py:191-261` — estatísticas e NoData;
- `utils/raster/RasterLayerProjection.py:90-94,219-300` — projeção, resolução, alinhamento e conversões;
- `utils/raster/RasterLayerProcessing.py:386-450` — álgebra, máscaras, filtros e normalização;
- `utils/raster/RasterLayerSource.py:141-189` — criação, salvamento, metadados e cópia;
- `utils/raster/RasterLayerRendering.py:447-522` — renderização e estilos;
- `utils/raster/RasterVectorBridge.py:29-51,137-187` — rasterização, polygonização, amostragem e estatísticas zonais.

**Correção recomendada:** definir o contrato de cada método; implementar ou remover APIs não suportadas; trocar `pass` por erro explícito quando a operação ainda não for disponível; cobrir cada método público com teste unitário/integração. Não deixar um método com nome operacional retornar silenciosamente `None`.

## 6. Problemas de acesso ao projeto e UI

### CAD-QA-016 — Acesso direto a `QgsProject.instance()` fora do utilitário central

- **Severidade:** Média; Alta quando ocorre em worker
- **Confiança:** Confirmada por inspeção
- **Evidência:** usos em `plugins/ExportAllLayoutsPlugin.py`, `plugins/LoadFolderLayers.py`, `processing/AttributeStatistics.py`, `processing/RasterMassClipper.py`, `processing/RasterMaskClipper.py`, `plugins/GenerateTrailPlugin.py`, `plugins/ReportMetadataPlugin.py`, `core/engine_tasks/LoadFilesStep.py`, `core/engine_tasks/JsonVectorizationStep.py`, entre outros

O contrato determina `ProjectUtils` como ponto único para manipulação do projeto. Há múltiplos acessos diretos, inclusive dentro de tarefas. Isso espalha regras de thread, logging e tratamento de camadas.

**Correção recomendada:** centralizar operações em `ProjectUtils`; manter chamadas somente no thread principal; criar testes de projeto vazio, camada inexistente e projeto fechado.

### CAD-QA-017 — Bloqueio e reentrância no thread principal

- **Severidade:** Média/Alta
- **Confiança:** Confirmada por inspeção; impacto de tempo depende do fluxo
- **Evidência:** `core/engine_tasks/LoadFilesStep.py:70,151`

Há `time.sleep(0.1)` e chamadas manuais a `QApplication.processEvents()`. Isso pode congelar a interface, reentrar em callbacks enquanto o estado está inconsistente e mascarar condições de corrida.

**Correção recomendada:** substituir espera por sinal, timer ou callback; remover `processEvents()` como mecanismo de sincronização; manter toda operação custosa em tarefa segura.

### CAD-QA-018 — Textos, mensagens e estilos fora das camadas previstas

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `processing/provider.py:27`, `plugins/AboutDialog.py:106`, `core/ui/TemporaryDialog.py:136`, `processing/model/attribute_statistics_model.py:106,197`, `plugins/logcat/ui/logcat_dialog.py:783-907`, `plugins/BaseDialog.py:79`, `core/ui/TemporaryDialog.py:59,76`

Existem `print`, `QMessageBox` com textos hardcoded e `setStyleSheet` fora dos componentes previstos. Isso impede tradução, dificulta testes, quebra o padrão de logging e pode produzir UI inconsistente.

**Correção recomendada:** usar `LogUtils` para diagnóstico, `QgisMessageUtil` para feedback ao usuário, `STR`/recursos para textos e `AppStyles`/`ThemeManager` para estilos. Exceções inesperadas devem usar `logger.exception` e manter contexto.

### CAD-QA-019 — Provider Processing usa `print`

- **Severidade:** Baixa/Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `processing/provider.py:27`

O registro de algoritmos escreve diretamente no stdout. Em execução pelo QGIS isso pode desaparecer, poluir logs ou escapar do mecanismo de nível/ferramenta.

**Correção recomendada:** trocar por logger com `ToolKey` estável e nível apropriado; deixar `print` apenas em scripts CLI isolados.

## 7. Dados, performance e persistência

### CAD-QA-020 — Percentil carrega raster inteiro na memória

- **Severidade:** Alta para rasters grandes
- **Confiança:** Confirmada por inspeção
- **Evidência:** `utils/raster/RasterLayerMetrics.py:92-99`

`ReadAsArray()` lê a banda completa antes do `numpy.percentile`. Em imagens grandes isso pode consumir centenas de megabytes ou mais e provocar swap, lentidão ou encerramento do processo.

**Correção recomendada:** usar blocos/windowed reads, amostragem controlada, máscara de NoData e limite de memória; registrar progresso e permitir cancelamento.

### CAD-QA-021 — Preferências e JSON são gravados sem atomicidade

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção
- **Evidência:** `utils/Preferences.py:31-32,208-253` e `utils/JsonUtil.py:121-186`

Os arquivos são truncados e regravados diretamente. Falha de energia, encerramento do QGIS ou gravações concorrentes podem deixar JSON inválido ou perder atualização. Preferências corrompidas são tratadas como vazias, ocultando a causa e reinicializando o estado.

**Correção recomendada:** gravar em arquivo temporário no mesmo diretório e substituir atomicamente; usar lock quando necessário; preservar backup `.bak`; registrar corrupção e oferecer recuperação. Remover ou isolar a API global legada para evitar divergência com a API de classe.

### CAD-QA-022 — `requests.Session` compartilhada por workers

- **Severidade:** Média
- **Confiança:** Risco potencial
- **Evidência:** `core/api/ImageryApi.py:33-65`

Uma sessão HTTP global é reutilizada por múltiplas tarefas. A biblioteca não garante que mutações de sessão, headers, cookies e conexões sejam seguras nesse desenho.

**Correção recomendada:** criar sessão por tarefa/thread ou encapsular o pool com sincronização; definir timeout de conexão/leitura, política de retry, limite de tamanho e cancelamento.

### CAD-QA-023 — QML fixa versão de QGIS

- **Severidade:** Média
- **Confiança:** Risco de compatibilidade
- **Evidência:** `utils/XmlUtil.py:152`

O XML usa `3.34.12-Prizren` enquanto o contrato declara compatibilidade com QGIS 3.16–4.99. Um QML emitido com versão fixa pode ser rejeitado, migrado de forma diferente ou perder propriedades em versões distintas.

**Correção recomendada:** gerar a versão compatível com o ambiente atual quando necessário, manter um schema mínimo compatível e testar abertura/aplicação em versões suportadas.

## 8. Qualidade de código, testes e empacotamento

### CAD-QA-024 — BOM inválido para a análise Python padrão

- **Severidade:** Alta se os arquivos forem importados/analisados com UTF-8 sem BOM
- **Confiança:** Confirmada por análise AST

12 arquivos falharam no `ast.parse` por caractere não imprimível `U+FEFF` na primeira linha:

`plugins/ReportMetadataPlugin.py`, `utils/Preferences.py`, `utils/ProjectUtils.py`, `utils/mrk/CustomPhotosFieldsUtil.py`, `utils/mrk/ExifUtil.py`, `utils/mrk/PhotoMetadata.py`, `utils/mrk/XmpUtil.py`, `utils/raster/RasterLayerSource.py`, `utils/report/RangeMetadataManager.py`, `utils/report/RenderEngine.py`, `utils/report/ReportPapelineManager.py` e `utils/report/__init__.py`.

**Correção recomendada:** padronizar os fontes em UTF-8 sem BOM — ou usar declaração/loader compatível de forma consistente — e adicionar validação AST/compilação ao CI.

### CAD-QA-025 — Alto volume de violações de estilo

- **Severidade:** Média como dívida; pode esconder defeitos
- **Confiança:** Confirmada por ferramenta
- **Evidência:** `flake8 . --exclude=.git,__pycache__,docs/OLD,docs/tests,teste.py`

Resultado: **3.457 ocorrências**, sendo **3.451 E501** (linhas longas), 3 E302 e 3 W292. Linhas muito longas reduzem legibilidade e tornam revisões e diagnósticos mais difíceis.

**Correção recomendada:** configurar limites e exclusões conscientemente, corrigir primeiro arquivos de produção e impedir aumento do baseline no CI. Não fazer uma reformatção massiva sem revisão de comportamento.

### CAD-QA-026 — Cobertura de testes insuficiente para o risco do projeto

- **Severidade:** Alta para manutenção
- **Confiança:** Confirmada por inventário

Não foi identificada uma suíte `tests/` convencional nem configuração de pytest voltada ao plugin; os arquivos encontrados estão concentrados em `docs/tests`. Não há evidência de testes sistemáticos para cancelamento, thread-safety, QML, NoData, licenciamento, extração de pacotes ou compatibilidade entre versões do QGIS.

**Correção recomendada:** criar testes unitários puros para utilitários e contexto; testes de contrato para Processing; testes de integração com fixtures raster/vetor pequenas; testes de segurança para manifesto; smoke tests em cada versão suportada do QGIS.

### CAD-QA-027 — Versões de distribuição, metadata e changelog divergentes

- **Severidade:** Média
- **Confiança:** Confirmada por inspeção

No momento da auditoria:

- `build_distribution.py` declarava `3.1.0.50`;
- `metadata.txt` declarava `3.1.0.41`;
- o topo de `docs/ia/changelog.txt` estava em `3.1.0.50`, enquanto o metadata não acompanhava a versão de distribuição.

**Correção recomendada:** manter uma única fonte de versão no build, gerar artefatos derivados por processo oficial e adicionar uma checagem que falhe quando `metadata`, pacote e changelog estiverem inconsistentes. O build de distribuição não foi executado nesta auditoria porque a própria documentação informa que ele remove/gera artefatos.

### CAD-QA-028 — Nomenclatura de arquivos não segue a convenção do projeto

- **Severidade:** Baixa/Média
- **Confiança:** Confirmada por inventário

Foram encontrados 29 nomes fora do PascalCase prescrito, incluindo `cadmus_plugin.py`, `build_distribution.py`, `utils/qt_compat.py`, módulos de `plugins/logcat` e `processing/model/attribute_statistics_model.py`. Isso não é, por si só, defeito funcional, mas aumenta inconsistência e dificulta localização/refatoração.

**Correção recomendada:** aplicar a convenção apenas em migrações controladas, atualizando todos os imports e referências; não renomear em lote sem testes.

## 9. Observações positivas e limites das ferramentas

- A análise `bandit` terminou com **0 issues identified** em 60.665 linhas analisadas e 15 supressões `#nosec`. Isso é positivo para os padrões detectados pelo Bandit, mas não cobre segurança de manifesto, licenciamento, thread-safety, integridade de dados ou arquitetura QGIS.
- Há proteção contra traversal em `utils/FileCompressUtils.py`, mas ela não é reutilizada pelo `PackageManager`; os dois caminhos de extração devem compartilhar uma validação única e testada.
- O uso de `QgisMessageUtil`, `Preferences`, `ProjectUtils` e `ExplorerUtils` mostra que já existem pontos centrais para corrigir parte da dispersão. O principal risco é que vários módulos ainda contornam esses pontos.

## 10. Plano de correção recomendado

### Fase 0 — Bloqueio imediato

1. Desabilitar o modo de licença offline genérico nos builds de produção.
2. Corrigir contenção de caminho no `PackageManager` e testar caminhos relativos, absolutos, UNC e nomes com separadores do Windows.
3. Retirar chaves do código e revisar o modelo de assinatura dos pacotes.
4. Impedir que tarefas recebam `QgsProject`, `QgsVectorLayer`, feições ou geometrias.
5. Suspender o uso de `*_safe` que chama `processing.run()` em worker.

### Fase 1 — Correção funcional

1. Corrigir o RGB Standardizer: NoData/NaN, blocos, bandas configuráveis, limites por canal, QML consistente, backup e saída Processing.
2. Corrigir o ciclo de cancelamento/falha do `AsyncPipelineEngine`.
3. Eliminar BOMs e fazer o AST/compile passar em todos os arquivos.
4. Completar ou remover stubs públicos prioritários.
5. Sincronizar help, locale alemão, parâmetros e mensagens.

### Fase 2 — Qualidade sustentável

1. Adicionar suíte de testes e fixtures pequenas.
2. Criar CI com AST, Flake8 incremental, testes, verificação de ToolKey, help e versões.
3. Testar QGIS/Qt/GDAL nas versões realmente suportadas.
4. Migrar logs, strings, projeto, estilos e preferências para os utilitários centrais.
5. Medir memória e tempo do processamento raster com arquivos representativos.

## 11. Matriz mínima de testes de aceitação

| Área | Cenário | Resultado esperado |
|---|---|---|
| Pacote | `../`, caminho absoluto, UNC e arquivo duplicado | instalação bloqueada fora da raiz e erro auditável |
| Licença | instalação sem licença, licença expirada e pacote adulterado | acesso negado sem fallback genérico |
| RGB | 1, 2, 3 e 4 bandas; NoData; NaN; extremos | validação clara, estatística correta e QML por canal |
| RGB | raster grande | memória limitada, progresso e cancelamento funcionais |
| Pipeline | falha em `should_run`, `create_task` e callback tardio | finalização única e estado liberado |
| Worker | processamento paralelo de vetor/raster | nenhum objeto QGIS acessado fora do thread principal |
| Persistência | interrupção durante gravação de JSON | arquivo anterior preservado e recuperação possível |
| I18N | `pt_BR`, `en`, `es`, `de` e locale desconhecido | locale correto e fallback documentado |
| Processing | cada algoritmo registrado | help, preferências e opções comuns presentes |
| Compatibilidade | QGIS/Qt/GDAL suportados | plugin carrega, processa e descarrega sem erro |

## 12. Conclusão

O risco mais urgente está na combinação de empacotamento/licenciamento e no uso de objetos QGIS em workers. O problema funcional mais importante para a ferramenta mencionada é o RGB Standardizer: seus percentis e o QML não representam de forma fiel os parâmetros e os dados de entrada em vários cenários. A próxima entrega deve priorizar segurança, thread-safety e testes de regressão antes de ampliar novas ferramentas.
