# Operação e Produção no ChicoEletro360

A branch de desenvolvimento operacao-producao-dev foi criada somente com a estrutura de production. O destino é produtividade. O banco fiscal e a branch homologacao são independentes deste trabalho.

Use Node com as dependências de dds-webtools/frota360 instaladas e Neon CLI autenticado. A partir da raiz execute `node database/operacao/migrar-dev.cjs`. O script valida a identidade da branch antes de escrever, aplica os arquivos numerados em ordem e reverte os dados de teste. Acrescente novas migrações sem editar as já aplicadas.

## Regras

- Cada equipe possui UUID próprio. A troca de veículo mantém esse UUID. Os códigos E3 identificam veículos. O campo frota360_id é opcional até a conciliação com a frota em JSON.
- O início é inclusivo e o fim exclusivo. Uma troca em 20/10 encerra o vínculo anterior em 20/10, com último dia de uso em 19/10. Feche e abra os vínculos na mesma transação.
- Município nulo indica localização desconhecida. Um veículo disponível não possui alocação naquele período.
- O backend deve definir dds.usuario com set_config na transação usando a identidade autenticada. Sem isso, o histórico registra o usuário SQL.
- A produção mensal é única por veículo, contrato e competência. A visão producao.atribuicoes associa um único vínculo compatível ou sinaliza ausência, ambiguidade ou decisão desatualizada. Utilize somente os estados automatica e manual nos totais por equipe. Um mês sem decisão não pode ser rateado automaticamente.
- Fonte dos 399 municípios: [IBGE](https://servicodados.ibge.gov.br/api/v1/localidades/estados/41/municipios?orderBy=nome).

## Integração pendente

O portal continua no Firestore. Antes de migrar, concilie códigos, contratos e datas com os registros históricos. Os identificadores de equipe operacional precisam de confirmação quando houver troca de código. Não deduza a equipe somente pela cidade. Configure permissões de aplicação separadas antes do uso pelo portal.

## Pré-migração local

A partir de database/operacao, execute extrair.py com DDS_READ_TOKEN de curta duração apenas no ambiente do processo. Execute extrair-frota.cjs com PG_LINK do banco frota de produção também apenas no ambiente do processo. Use python conciliar.py para gerar a conferência local. Os arquivos de trabalho ficam em saida_equipes/pre_migracao, ignorados pelo Git. Não publicar no Hosting.

A data do Firestore e a revisão do Frota360 identificam cada leitura. Refaça as extrações antes da carga. Uma placa única sugere correspondência física e não determina a data de substituição ou a identidade de uma equipe. Os campos de auditoria projetados não substituem o histórico completo. A simulação não é um backup nem uma migração definitiva.

## Produção no ChicoEletro360

Na branch production, o banco frota mantém frota360.garagens. O banco fiscal é independente. O banco produtividade mantém os schemas operacao e producao. A conexão do portal usa o segredo DDS_PRODUCAO_DATABASE_URL e a conta dds_producao_app, com leitura e inserção de ordens e ajustes e leitura da visão preliminar.

Para validar as versões, migrar_producao.py compara os arquivos SQL com operacao.migracoes no banco produtividade da branch operacao-producao-dev. Use DDS_DEV_LINK e DDS_ADMIN_LINK com as conexões diretas dos bancos produtividade de desenvolvimento e produção, respectivamente. O script verifica as duas branches e não grava credenciais.

Uma revisão anterior à renomeação pode referenciar a versão 1 de DDS_FROTA360_CONFIG. Ao reimplantar uma imagem anterior, use a conexão da frota a partir da versão 2. A mudança de nome foi feita apenas na branch production.
