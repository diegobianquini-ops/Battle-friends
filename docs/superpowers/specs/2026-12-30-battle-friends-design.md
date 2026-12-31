# Battle Friends — Documento de Design (v1)

**Data:** 2026-12-30  
**Status:** Rascunho para revisão e aprovação  
**Repositório:** `/opt/projetos/Battle friends`

---

## 1. Intenção e Porquê

Criar um jogo web multiplayer em tempo real de perguntas e respostas para grupos de amigos (até 12 pessoas), onde cada participante joga pelo próprio celular conectado à mesma sala. O diferencial divertido do jogo é o sistema de **prendas**: quando um jogador erra uma pergunta, o oponente que girou a roleta de categorias digita uma prenda livre que aparece na tela de todos os participantes.

O objetivo desta primeira versão (v1) é validar e entregar **100% da mecânica, cadastro básico e jogabilidade em tempo real**, deixando nome final, identidade visual elaborada, imagens e customização detalhada de avatar para uma etapa posterior.

---

## 2. Objetivos, Não-Objetivos e Anti-Objetivos

### Objetivos (v1)
- Cadastro e login na tela inicial com **Nome de usuário**, **E-mail** e **Senha**, deixando estrutura pronta para **Avatar** (placeholder visual na v1; editor de avatar em versão futura).
- Criação e entrada em salas multiplayer via código curto/link, suportando de **2 a 12 jogadores** simultâneos nos próprios celulares.
- Configuração da **pontuação-alvo** da partida (ex.: 5 pontos) antes de iniciar.
- Sorteio inicial de ordem dos jogadores (roleta de ordem).
- Loop completo de rodadas em tempo real:
  - Oponente gira a roleta de categorias (categorias podem se repetir entre rodadas).
  - Sistema seleciona uma pergunta de 4 alternativas daquela categoria com dificuldade progressiva (**níveis 1, 2 e 3** — nível 3 apenas na última pergunta para fechar a meta).
  - **Acertou:** +1 ponto; quem atinge a meta primeiro fecha o 1º lugar e sai das rodadas; os demais continuam até fechar todo o ranking/pódio.
  - **Errou:** oponente digita uma mensagem de **prenda**, exibida para todos na sala, até confirmação de "Prenda paga / Próxima rodada".
- Banco de perguntas próprio em **PostgreSQL**, com tela/ferramenta simples de administração (`/admin`) para cadastrar perguntas e importar lotes em JSON (facilitando popular com IA e curadoria).
- Tudo empacotado em **containers Docker** (app + PostgreSQL) para portabilidade e migração simples, compartilhando o servidor atual via **DDNS** junto aos outros 2 sites já hospedados.

### Não-Objetivos (fora da v1)
- Identidade visual final, logo definitiva, ilustrações/sons e editor completo de avatar (ficam para v2).
- Recuperação de senha por e-mail (SMTP), OAuth social ou verificação de e-mail.
- Chat livre permanente, lista de amigos, matchmaking público ou ranking global histórico.
- Cronômetro obrigatório por pergunta (sem timer na v1 para manter o clima presencial/descontraído; pode ser adicionado depois).

### Anti-Objetivos (o que faria o projeto falhar mesmo funcionando tecnicamente)
- Dependência de serviços pagos ou acoplamento a cloud específica (AWS/Vercel/Supabase).
- Qualquer impacto ou risco sobre os 2 sites e o banco de dados de produção já ativos neste servidor (`validador-tiss-*`).
- Interface mobile travada ou que perca o estado da sala se a tela do celular bloquear por alguns segundos.

---

## 3. Restrições

- **Infraestrutura atual:** servidor Linux com Docker e proxy reverso Caddy (`validador-tiss-web-1`) escutando nas portas 80/443. O novo projeto deve rodar em seu próprio `docker-compose.yml` com PostgreSQL dedicado (sem tocar no `validador-tiss-banco-1`).
- **Acesso externo:** via DDNS **`battlefriends.duckdns.org`**, roteado pelo proxy reverso existente (`validador-tiss-web-1`) com HTTPS automático e suporte a WebSockets, mantendo todos os sites existentes no ar sem interrupção.
- **Portabilidade:** toda a aplicação e o banco devem subir com um único `docker compose up -d` em qualquer outro servidor no futuro.
- **Filosofia de implementação (Ponytail):** mínimo de código e dependências que resolva o problema completo, sem abstrações especulativas.

---

## 4. Abordagens Consideradas

| Abordagem | Descrição | Trade-offs |
|---|---|---|
| **1. Docker self-hosted: Python (FastAPI + WebSockets) + PostgreSQL + Frontend HTML/CSS/JS puro** *(Escolhida)* | 2 containers (`app` + `postgres:18-alpine`) no servidor atual. Backend Python gerencia auth, banco de perguntas e salas em tempo real via WebSocket nativo; frontend mobile-first leve servido pelo próprio backend. | **Prós:** Custo R\$ 0, mínimo de dependências, fácil migração via Docker Compose, zero acoplamento em nuvem. **Trade-off:** Salas em andamento vivem em memória (reiniciar container encerra partidas ativas). |
| **2. Docker self-hosted: Node.js (Socket.IO) + PostgreSQL + Frontend HTML/CSS/JS** | Mesmo formato em containers no servidor atual, usando JS no back e no front com Socket.IO. | **Prós:** Linguagem única e reconexão pronta no Socket.IO. **Trade-off:** Mais dependências (`node_modules`) que a Opção 1. |
| **3. Cloud gerenciada (AWS Amplify ou Vercel + Supabase)** | Frontend na nuvem + tempo real gerenciado (AppSync/DynamoDB ou Supabase Realtime). | **Prós:** Escala automática fora do servidor local. **Trade-off:** Alta complexidade de setup, limites de free tier e risco de custo recorrente desnecessário para salas de até 12 pessoas. |

**Decisão do usuário:** **Opção 1 com PostgreSQL em container próprio**, rodando neste servidor via DDNS compartilhado com os 2 sites existentes.

---

## 5. Arquitetura e Componentes

### 5.1 Containers (`docker-compose.yml`)
1. **`app`**: Python 3.12 + FastAPI + Uvicorn (HTTP + WebSockets) + `psycopg` (PostgreSQL). Serve também os arquivos estáticos do frontend (`static/`).
2. **`db`**: `postgres:18-alpine` com volume persistente dedicado (`battle_friends_pgdata`), isolado na rede interna do compose.

### 5.2 Integração com Proxy Reverso (DDNS)
- O container `app` expõe a porta interna `8000` (sem publicar 80/443 no host).
- Conecta-se a uma rede compartilhada com o Caddy (`validador-tiss-web-1`) e adiciona um bloco de host `battlefriends.duckdns.org` fazendo `reverse_proxy` para `battle-friends-app:8000` (Caddy faz TLS automático e upgrade de WebSocket nativamente).
- A configuração dos 2 sites existentes não é alterada; antes de recarregar o Caddy (`caddy reload`, sem downtime), será feito backup do Caddyfile e validação prévia de sintaxe (`caddy validate`), seguida de verificação HTTP dos sites existentes e de `https://battlefriends.duckdns.org`.

---

## 6. Modelo de Dados (PostgreSQL)

1. **`users`**
   - `id` (SERIAL PK)
   - `username` (TEXT UNIQUE NOT NULL — exibido no jogo)
   - `email` (TEXT UNIQUE NOT NULL — usado no login)
   - `password_hash` (TEXT NOT NULL — `scrypt` ou `argon2` com salt)
   - `avatar_config` (JSONB NOT NULL DEFAULT `'{}'` — reservado para futura customização; v1 usa iniciais + cor derivada/padrão)
   - `is_admin` (BOOLEAN NOT NULL DEFAULT FALSE)
   - `created_at` (TIMESTAMPTZ NOT NULL DEFAULT NOW())

2. **`categories`**
   - `id` (SERIAL PK)
   - `name` (TEXT UNIQUE NOT NULL)
   - `active` (BOOLEAN NOT NULL DEFAULT TRUE)

3. **`questions`**
   - `id` (SERIAL PK)
   - `category_id` (INT REFERENCES `categories(id)` ON DELETE CASCADE)
   - `difficulty` (SMALLINT NOT NULL CHECK (`difficulty IN (1, 2, 3)`))
   - `prompt` (TEXT NOT NULL)
   - `option_a`, `option_b`, `option_c`, `option_d` (TEXT NOT NULL)
   - `correct_option` (CHAR(1) NOT NULL CHECK (`correct_option IN ('A','B','C','D')`))
   - `created_at` (TIMESTAMPTZ NOT NULL DEFAULT NOW())

*(Decisão de design: sessões de usuário via cookie `HttpOnly` + `SameSite=Lax` assinado com `HMAC-SHA256` usando `SECRET_KEY` de ambiente — sem precisar de tabela de sessões na v1.)*

---

## 7. Fluxo de Jogo e Regras (Máquina de Estados da Sala)

Cada sala existe em memória no servidor identificada por um **código curto** (ex.: 4–6 caracteres alfanuméricos, fácil de digitar no celular) e mantém o estado sincronizado com todos os celulares conectados via WebSocket.

### Estados da Sala
1. **`LOBBY`**
   - O **Criador (Host)** abre a sala definindo a **pontuação-alvo** (`target_score`, padrão `5`, mínimo `2`, máximo `20`).
   - Jogadores logados entram pelo código/link (mínimo **2**, máximo **12** jogadores).
   - Todos veem a lista de participantes em tempo real (nome + avatar placeholder).
   - Host clica em **"Iniciar Partida"**.

2. **`ORDER_DRAW`** (Roleta inicial de ordem)
   - O servidor embaralha os jogadores e envia a ordem sorteada com uma animação rápida de roleta/sorteio nos celulares.
   - Define `active_index = 0` (primeiro jogador a responder).

3. **`SPINNING_CATEGORY`** (Oponente gira a roleta)
   - **Jogador Ativo (`responder`)**: próximo jogador na ordem que ainda não atingiu `target_score`.
   - **Oponente (`spinner`)**: o próximo jogador elegível após o `responder` na ordem circular (dentre os que ainda não atingiram `target_score`).
   - O celular do **Oponente** exibe o botão **"Girar Roleta de Categorias"** (todos veem a roleta girar e cair na categoria sorteada). Categorias podem se repetir entre rodadas.

4. **`ANSWERING`** (Pergunta na tela)
   - **Cálculo de dificuldade** baseado na pontuação atual (`score`) do `responder`:
     - `score == target_score - 1` → **Nível 3** (última pergunta para fechar)
     - `score >= target_score // 2` → **Nível 2**
     - `score < target_score // 2` → **Nível 1**
     - *(Ex. meta 5: 0–1 pts = Nível 1; 2–3 pts = Nível 2; 4 pts = Nível 3.)*
   - O servidor busca uma pergunta aleatória na categoria sorteada e dificuldade calculada, evitando perguntas já usadas nesta partida.
     - *Fallback seguro (decisão do builder/design):* se acabar o estoque naquela categoria + nível, tenta outro nível da mesma categoria; se ainda não houver, permite reutilizar pergunta já sorteada na partida para nunca travar o jogo.
   - Todos veem a pergunta e as 4 alternativas (`A`, `B`, `C`, `D`), mas **somente o Jogador Ativo** pode clicar para responder.

5. **`RESULT_CORRECT`** (Acertou)
   - Mostra feedback visual de acerto + alternativa correta para todos.
   - `responder.score += 1`.
   - Se `responder.score == target_score`:
     - `responder` entra na lista de **Ranking Final (`placements`)** (1º lugar, depois 2º, 3º...) e sai da fila de rodadas.
     - Verifica quantos jogadores ainda restam sem fechar a meta:
       - Se restar **apenas 1 jogador**, ele entra automaticamente na última colocação do `placements` e a sala vai para **`FINISHED`**.
       - Se restarem **2 ou mais**, após breve confirmação (ou botão "Próxima rodada" do Host/auto-avanço de 3s), avança para o próximo jogador ativo em **`SPINNING_CATEGORY`**.
   - Se ainda não atingiu a meta, avança a vez para o próximo jogador ativo em **`SPINNING_CATEGORY`**.

6. **`DARE_INPUT`** (Errou — Oponente escreve a prenda)
   - Mostra feedback visual de erro + qual era a alternativa correta.
   - O celular do **Oponente (`spinner`)** abre um campo de texto para digitar a **prenda** (limite razoável, ex.: 280 caracteres) e enviar.
   - Demais celulares exibem *"Aguardando [Oponente] escolher a prenda para [Jogador]..."*.

7. **`DARE_DISPLAY`** (Prenda exibida para todos)
   - A mensagem da prenda aparece em destaque na tela de **todos os jogadores da sala**.
   - O **Oponente** (ou o **Host**, como segurança) clica em **"Prenda paga — Próxima rodada"** para avançar a vez para o próximo jogador ativo em **`SPINNING_CATEGORY`**.

8. **`FINISHED`** (Pódio / Ranking completo)
   - Exibe a classificação final completa (1º, 2º, 3º... até o último).
   - Host pode clicar em **"Jogar novamente"** (volta ao `LOBBY` com os mesmos jogadores) ou encerrar a sala.

### Casos de Borda Operacionais
- **Reconexão de celular:** se o jogador recarregar a página ou perder sinal momentaneamente, ao reconectar no mesmo código de sala estando autenticado, o servidor reenvia o estado completo atual da partida (`snapshot`).
- **Desconexão/travamento de jogador:** o **Host** tem um controle discreto de **"Pular vez / Remover jogador"** para que um celular que saia no meio da partida nunca trave o grupo.
- **Desconexão do Host:** se o Host sair da sala, o sistema promove automaticamente o próximo jogador conectado a Host.

---

## 8. Administração do Banco de Perguntas (`/admin`)

- Acessível apenas por usuários com `is_admin = TRUE` (o primeiro admin é definido via variável de ambiente `ADMIN_EMAIL` no `.env` ou promovido no banco).
- Funcionalidades mínimas na v1:
  - Criar/ativar/desativar **categorias**.
  - Cadastrar, listar e excluir **perguntas** (categoria, dificuldade 1/2/3, enunciado, 4 alternativas, gabarito).
  - **Importação em lote via JSON** (colar ou enviar arquivo JSON com lista de perguntas) para facilitar subir perguntas geradas com IA.
- O projeto inclui um **seed inicial** com categorias e perguntas de exemplo (níveis 1, 2 e 3) para que o jogo já possa ser testado imediatamente após o deploy.

---

## 9. O que fica a cargo do implementador (Builder)

- Organização exata dos módulos Python, rotas REST/WebSocket e arquivos CSS/JS.
- Layout visual minimalista mobile-first (cores neutras/limpas, foco em legibilidade e toque fácil no celular — sem gastar tempo em arte final nesta fase).
- Script de migração/inicialização automática do schema SQL na subida do container (`app` cria tabelas se não existirem + roda seed apenas se o banco estiver vazio).
- Testes automatizados da máquina de estados da partida (pontuação, escala de dificuldade 1/2/3, ordem circular, eliminação ao bater a meta, último lugar automático, prenda e reconexão).
