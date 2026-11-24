# Cadastro de equipes no Monitor de Turnos

O botão **Cadastro de equipes** abre uma lista pesquisável do cadastro compartilhado
`dds_teams`, usado pelo formulário existente do monitor. É possível filtrar ativas
e inativas, consultar os campos da planilha e abrir **Editar**.

Em **Conferir tabela do Excel**, cole as 14 colunas na ordem:
VEÍCULO, Contrato, Agencia, Base2, Turno, Tablet, Tipo, Nº Tablet, Elet. 1,
Elet.2, Rastreio, BLOQUEIO, PLACA, SEGURO. O cabeçalho é opcional.
Linhas com quantidade incorreta de colunas ou veículo repetido são recusadas.
Não há gravação automática ou importação em lote.

**Revisar** só fica disponível quando o veículo corresponde unicamente ao ID ou
nome de uma equipe existente. O ID do cadastro permanece o mesmo. Correspondências
ausentes ou ambíguas exigem conferência do vínculo; a planilha não cria equipes.
Células vazias preservam o valor atual. Integrantes só são preenchidos quando os
dois nomes estão disponíveis, para evitar remoção por dado incompleto.
Depois da revisão, **Salvar** usa o formulário existente, incluindo o histórico
de alteração de tablet e as regras de permissão de escrita do monitor no servidor.

Os novos campos opcionais são `contract`, `agency`, `city` (Base2), `workSchedule`,
`tracker`, `vehicleBlock`, `licensePlate` e `insurance`. `workSchedule` é texto de
escala prevista e é independente dos horários operacionais de abertura/fechamento.
Cadastros existentes também usam `workSchedule` estruturado com `days`. Esse
formato é apresentado com dias, folgas e intervalos. Descrições de turno digitadas
no site são gravadas em `workScheduleNote` quando já existe a escala estruturada,
preservando a compatibilidade do aplicativo; a descrição não edita os dias da escala.
Clientes antigos que omitem esses campos preservam os valores cadastrados.
Não há migração destrutiva nem alteração do coletor ou do aplicativo Android.

API de leitura: `GET /api/teams/catalog`, sob a permissão `monitor`, igual ao
cadastro compartilhado existente. Edição: `PUT /api/team-form`. A lista usa cache
do serviço de equipes, invalidado após salvar; **Recarregar lista** renova a tela.

## Atualização com observações do Orange Pi

O botão **Atualizar**, em cada equipe, abre a comparação lado a lado: cadastro
atual no Firestore e dados observados pelo coletor. Nenhum campo começa marcado.
O usuário seleciona os campos, pode corrigir os valores e confirma **Salvar campos
selecionados no Firebase**. Campos não selecionados permanecem intactos.
As três colunas são **Cadastro atual**, **Recebido do Orange Pi** e **Como ficará**.
A última começa com o valor atual e pode ser digitada manualmente. **Manter atual**
desmarca a alteração; **Usar Orange Pi** copia a observação confirmada para o valor
final. O botão de preencher diferenças prepara os campos sem gravar. As diferenças
são destacadas e podem ser filtradas. A lista oferece **Resumo** e **Todos os campos**,
com os integrantes em linhas separadas. Lista e comparação têm botão **Maximizar**;
a comparação inicia maximizada. **Editar manualmente** abre o formulário existente.

## Nova equipe manual

**Nova equipe** abre um formulário independente da coleta do Orange Pi. O código
da equipe é obrigatório e fica estável; nome, integrantes, matrículas, veículo e
metadados podem ser preenchidos conforme disponíveis. A inclusão usa
`POST /api/teams/catalog` com permissão de escrita `monitor`, cria o documento
exclusivamente e grava auditoria em `history` na mesma transação. Código duplicado
ou presente na lixeira retorna 409 e não substitui o cadastro existente. Reenvios
da mesma inclusão são idempotentes. Cada equipe recebe uma identidade interna
`teamId` independente do veículo e não recebe um `rotalogTeamId` inventado.
A inclusão não cria turno operacional nem eventos falsos. A descrição de escala
manual usa `workScheduleNote`, preservando o formato estruturado do aplicativo.

Leitura: `GET /api/teams/{teamKey}/orange-review?empresa=ChicoEletro`.
Gravação: `POST /api/teams/orange-review`, com `reviewToken` e `changes`.
A autenticação e a permissão de escrita `monitor` são verificadas no backend.
O token assinado expira após 30 minutos e identifica a versão do cadastro e a
observação apresentada. Se outro usuário alterar o documento, a resposta é 409
e a comparação precisa ser atualizada. Repetir o mesmo salvamento é idempotente.

A transação grava os campos escolhidos em `dds_teams/{teamKey}` e uma decisão em
`assignment_decisions/{reviewId}`, com usuário, horário, antes/depois e observação
de origem. Alterações no tablet também geram `equipment_history`. O `teamKey`
permanece estável; `rotalogTeamId` vincula a identidade permanente do coletor e
`vehicleCode` guarda o veículo observado sem renomear o documento.

O índice é lido pelo leitor existente, Orange privado primeiro e Firebase Storage
como alternativa. O cadastro `equipes/team-registry.json.gz` e o índice
`eletricistas/diario/AAAA-MM-DD.json.gz` complementam os nomes/matrículas/tablet.
O leitor também consulta `quilometragem/diario/AAAA-MM-DD.json.gz`, em
`resumoEquipes.registros`, onde o coletor publica agência e contrato mesmo nas
versões do cadastro sem `assignmentHistory`. Busca o último resumo da equipe em
até sete dias. A referência do turno determina qual linha é a mais recente;
`collectedAt` não é tratado como horário da observação. Divergências no mesmo
turno são sinalizadas para conferência. O vínculo temporal do veículo com a
identidade da equipe é respeitado. A data histórica permanece visível por campo.
A versão publicada antes de `assignmentHistory` usa a formação de `crewHistory`
pelos IDs exatos dos profissionais, nunca toda a lista histórica de profissionais.
Datas e caminhos de origem são apresentados por campo. Dados históricos não
recebem artificialmente a data da coleta atual. Índices diários com mais de dois
eletricistas não são usados como confirmação de formação. Dado insuficiente é
identificado, e não vira remoção. O turno operacional é informativo, separado da
escala prevista. Campos não publicados exigem preenchimento manual explícito.

A gravação altera o cadastro aceito do DDS no Firebase, preservando as observações
brutas do Orange e seus arquivos no Storage. Não corrige o ROTALOG de origem nem
autoriza aprovação automática em coletas futuras. Não há migração destrutiva.
As ações de cada equipe ficam fixas na primeira coluna da tabela. A lista mostra
o cadastro confirmado, e **Atualizar com Orange Pi** abre as observações recebidas.

Validação: `node --test dds-webtools/tests/test_team_catalog.js`, verificações de
sintaxe JavaScript, testes de autenticação/hosting e geração de assets com
`python dds-webtools/scripts/build_hosting.py`. Para publicar a funcionalidade,
é necessário publicar backend e hosting; gerar assets não publica o site.
