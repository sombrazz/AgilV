# AGILV — Documento-Mestre de Contexto Técnico para LLMs

> **Versão:** 1.0 — 16 de novembro de 2026  
> **Idioma:** português brasileiro  
> **Finalidade:** fornecer a uma LLM, em um único arquivo, o contexto histórico, técnico, funcional e as restrições do projeto AGILV, sem que seja necessário reexplicar tudo em novas conversas.  
> **Natureza:** memória de projeto baseada em decisões e discussões anteriores. **Não** equivale a documentação de montagem final, inspeção de repositório ou prova de funcionamento do robô físico.

---

## 0. LEIA PRIMEIRO — Resumo essencial para qualquer LLM

O **AGILV** é um projeto de robótica educacional em equipe, destinado a uma apresentação/demonstração. É um **veículo terrestre autônomo com locomoção por duas esteiras**, baseado em **Raspberry Pi 4 Model B**, que busca operar em **ambientes internos desconhecidos**, evitando obstáculos, formando um mapa progressivo, identificando um **bloco/objeto-alvo por câmera** e realizando sua **entrega em uma área de destino**.

**A demonstração ideal não depende de um mapa da sala previamente criado nem de seeds decoradas.** A equipe pretende posicionar o robô em um ponto de origem, colocar um bloco em um local que o robô inicialmente desconhece e permitir que ele explore, descubra o ambiente, localize o bloco e o leve ao destino designado. O destino pode ser uma região descoberta anteriormente durante a própria exploração. A área de trabalho não deve ser tratada como grade já conhecida pelo robô.

**Hardware discutido/confirmado:** Raspberry Pi 4 Model B, 2 motores DC com redução do tipo TT amarelo, duas esteiras laterais, ponte H L298N, encoders **externos adaptados**, IMU, câmera, sensores ultrassônicos HC-SR04 em quantidade ajustável. A mecânica teve problema anterior de **eixos/rodas se soltando sob o peso**. A alimentação avaliada é composta por **duas células 18650 em série (2S)** e um **conversor buck XL4005** para a alimentação regulada do Pi, mas essa solução ainda precisa de dimensionamento e validação elétrica sob carga.

**Navegação pretendida:** origem local `(0,0)` com orientação inicial de referência; mapa em células de **15 cm** (resolução de grade discutida); encoders + IMU para estimar deslocamento/orientação; HC-SR04 para detectar obstáculos; câmera para reconhecer objetos; exploração de áreas desconhecidas e planejamento de caminhos. **A\***, **exploração por fronteiras** e fusão de odometria/IMU são **propostas de abordagem**, não algoritmos comprovadamente embarcados no Raspberry Pi. Evitar presumir que já existe SLAM confiável.

**Missão de exemplo, não posições pré-definidas:** explorar a partir da origem; descobrir um bloco em uma célula como `(5,5)`; descobrir/selecionar um destino como `(3,7)`; aproximar-se e transportar ou empurrar o bloco à região designada. Esses números ilustram as coordenadas do mapa emergente e não representam informações que o AGILV possuirá antes de explorar.

**Visão computacional:** preferência explícita por **inferência local**, com arquivos de pesos utilizáveis no Raspberry Pi, sem depender de APIs pagas ou conexão à Internet. Foram considerados YOLO/OpenCV, YOLO-World e o treinamento de um detector leve próprio; **nenhum modelo foi confirmado como integrado e testado no bloco real**.

**Software paralelo:** existe um projeto de **website AGILV** e uma **simulação 3D de missão**. O briefing do site prevê Next.js, React, TypeScript, Tailwind, Three.js/React Three Fiber, documentação MDX, controles e telemetria **simulados**. Um trabalho anterior relatou uma implementação conceitual de site/simulador com alguns testes de lógica bem-sucedidos, **mas sem validação integral de build/visual e sem integração confirmada com o hardware**. O site **não deve ser confundido com o software embarcado**.

**Regra central para LLMs:** diferenciar rigorosamente **(a) o que o usuário possui/decidiu, (b) o que foi proposto ou implementado somente em simulação e (c) o que foi testado em hardware**. Não inventar GPIO, dimensões, medições, arquivos do repositório, circuitos, câmeras, modelos de IA ou resultados.

---

## 1. Identidade, propósito e escopo

### 1.1. Nome

- **Nome do projeto:** AGILV.
- **Descrição:** veículo terrestre autônomo experimental/educacional para exploração, percepção e transporte de objetos.
- **Nome de apresentação do site:** **“AGILV — Autonomia em movimento.”**
- A sigla AGV (*Automated Guided Vehicle*) é empregada informalmente ao longo do desenvolvimento. Pelo requisito de explorar um ambiente desconhecido e tomar decisões de navegação, o comportamento buscado se aproxima do conceito de **AMR (Autonomous Mobile Robot)**. Isso **não altera o nome AGILV**.

### 1.2. Problema que o projeto busca resolver

Construir uma plataforma que perceba o próprio ambiente, descubra uma rota onde inicialmente não dispõe de mapa, identifique visualmente um alvo e execute uma tarefa física de deslocamento do alvo até um destino, com intervenção humana mínima durante a missão.

### 1.3. Objetivos principais

1. Locomover-se autonomamente em superfície interna usando duas esteiras.
2. Detectar obstáculos e impedir colisões previsíveis.
3. Registrar a evolução de sua posição relativa a uma origem inicial.
4. Explorar o ambiente desconhecido e construir uma representação espacial incremental.
5. Identificar um objeto/bloco-alvo usando uma câmera, possivelmente por forma geométrica e/ou cor.
6. Decidir como alcançar o objeto de forma viável.
7. Deslocar o bloco (por empurrão ou mecanismo de coleta a definir).
8. Alcançar uma região de entrega conhecida ou descoberta durante a própria missão.
9. Demonstrar visualmente a exploração, os estados e as decisões por meio de um simulador/site.

### 1.4. Restrições do projeto

- **Orçamento baixo**, com preferência por reaproveitar os componentes já adquiridos. Na escolha do buck, foi colocado um teto de **R$ 10**.
- **Prazo curto** na fase de novembro de 2026; foi mencionada uma janela de cerca de **15 dias**, que não deve ser tomada como cronograma atualizado.
- Hardware com **dois motores TT**, **L298N**, sensores econômicos e **Raspberry Pi 4**, e não uma plataforma industrial cara.
- A demonstração deve funcionar **na sala real**, não apenas em cenas virtuais com posição de blocos e obstáculos conhecida de antemão.
- Preferência por **processamento local** e por não depender de serviços externos pagos para a atividade fundamental.
- O requisito de autonomia não significa que todas as funcionalidades já estejam implementadas.

---

## 2. Cenário de demonstração e evolução da ideia

### 2.1. Ideia anterior

Inicialmente foi considerada uma **arena aproximadamente de 1,5 m × 1,5 m**, com blocos identificáveis e destinos em uma grade. Essa era uma formulação inicial de protótipo/demonstração, **não uma limitação definitiva para a arquitetura**.

### 2.2. Requisito mais recente e prioritário

O robô será colocado em uma **sala ou espaço interno inicialmente desconhecido**. O grupo poderá posicionar o bloco em um lugar qualquer compatível com o alcance e os limites do robô. O AGILV deverá:

1. Iniciar em um ponto estabelecido como **origem**.
2. Considerar a sua orientação inicial como referência.
3. **Não** ter previamente o desenho da sala, as paredes ou a posição do bloco.
4. Explorar áreas sucessivas e atualizar seu mapa conforme observa o ambiente.
5. Identificar o bloco-alvo.
6. Planejar aproximação e transporte.
7. Entregar em uma **região de destino** definida pelas regras da missão e representada em seu sistema de coordenadas.
8. Terminar a missão em condição verificável.

A arquitetura não pode depender de “testar várias seeds até achar uma em que a demonstração funcione”. Sementes/ambientes sintéticos são úteis para **testes de simulação**, mas **não** são substitutos do mapeamento real.

### 2.3. Sistema de coordenadas discutido

- A origem pode ser descrita como **`(x=0, y=0, θ=0)`** na largada.
- A discretização discutida usa células de **0,15 m × 0,15 m**.
- Célula `(i,j)` corresponde aproximadamente ao deslocamento `(0,15·i, 0,15·j)` metros em relação à origem, a depender da convenção adotada para centro/borda de células.
- Exemplo ilustrativo: bloco descoberto em `(5,5)` e entrega em `(3,7)`.
- Posições e destino não devem ser rigidamente inseridos no software como “verdades do mundo” se o objetivo é exploração autônoma.

**Atenção:** o uso de `(0,0,0)` em conversas anteriores representa posição planar + orientação. Não significa que o AGILV precise mapear um volume 3D. O mapa de navegação principal tende a ser **2D**, embora o objeto físico tenha geometria 3D e a simulação WebGL seja tridimensional.

### 2.4. Critério de sucesso de missão

Sucesso não significa apenas “o robô andou” ou “a câmera encontrou algo”. O sucesso completo exige **detecção válida, deslocamento do bloco até a região de destino e conclusão de maneira rastreável**. A etapa de transporte físico ainda necessita de uma solução mecânica e de controle devidamente testada.

---

## 3. Inventário físico e status de cada item

| Componente | Situação conhecida | Papel no AGILV | Cuidados/pendências |
|---|---|---|---|
| **Raspberry Pi 4 Model B** | Confirmado como computador do projeto | Processamento, câmera, lógica de navegação, interfaces | Dimensionamento de energia, software e GPIO definitivos ainda não documentados |
| **2 motores DC TT amarelos com redução** | Confirmados | Tração das duas esteiras | Torque, corrente, velocidade e relação de redução exatos não documentados |
| **2 esteiras laterais** | Confirmadas | Locomoção tipo tanque | Escorregamento durante manobras, tensão, alinhamento e carga |
| **Ponte H L298N** | Confirmada | Acionamento dos 2 motores | Perdas de tensão e aquecimento; interface elétrica com Pi exige cuidado |
| **Encoders externos** | Confirmados; adaptação necessária | Medição de deslocamento relativo | Fixação, contagem, calibração e proteção contra falhas |
| **IMU** | Confirmada; modelo não informado | Auxílio à estimativa de orientação e movimento | Calibração, deriva e orientação dos eixos |
| **HC-SR04** | Confirmado; quantidade flexível | Medida de distância a obstáculos | Campo de medição limitado, ecos falsos e integração 3,3 V do Pi |
| **Câmera** | Confirmada; interface/modelo não informados | Visão computacional e reconhecimento do alvo | Tipo USB/CSI, resolução, campo de visão e desempenho não documentados |
| **2 baterias 18650** | Configuração de alimentação considerada | Fonte portátil planejada | Não há ensaio de autonomia/corrente; proteção elétrica e montagem precisam ser verificadas |
| **Buck XL4005** | Modelo selecionado como alternativa econômica a avaliar | Converter tensão do pack para uma alimentação regulada | Não está validado como solução definitiva para alimentar o Pi com margem |
| **Chassi, eixos, suportes** | Há protótipo físico anterior | Fixação e sustentação do sistema | Houve perda de retenção de eixos/rodas devido à carga |
| **Mecanismo de coleta** | Não confirmado | Mover bloco-alvo | Empurrador/guia/concha/garra são possibilidades, não hardware instalado confirmado |

**Não presumir:** existência de servo motor, LiDAR, GPS, magnetômetro específico, sensores infravermelhos, braço robótico, microcontrolador auxiliar, câmera Pi oficial ou modelo de IMU específico. Não foram confirmados no histórico disponível.

---

## 4. Mecânica: tração por esteiras e problema já observado

### 4.1. Configuração

O AGILV possui duas esteiras paralelas, uma em cada lado, acionadas pelos dois motores TT. Diferentemente de um chassi de rodas direcionais, a rotação pode ser obtida por **velocidades diferentes nos dois lados**, inclusive com giros em sentidos opostos para uma manobra aproximada no próprio eixo.

### 4.2. Consequências técnicas

- Na progressão retilínea, velocidades semelhantes tendem a produzir movimento aproximadamente reto.
- Em curva, diferenças de velocidade produzem giro.
- Em uma rotação no próprio eixo, as esteiras frequentemente **arrastam lateralmente**, produzindo escorregamento.
- A relação entre pulsos de encoder, percurso e ângulo **não é perfeitamente constante** quando existe derrapagem.
- Uma estimativa de posição baseada apenas em encoder acumulará erros, especialmente em curvas.

### 4.3. Problema mecânico real já encontrado

O primeiro protótipo apresentou um problema de fixação: **os eixos das rodas tendiam a escapar devido ao peso do robô**. A equipe buscou um arranjo de fixação inferior mais confiável.

**Status:** problema identificado. **Não existe confirmação de que uma solução mecânica definitiva já foi implementada.**

### 4.4. Direções de solução a avaliar, não fatos implementados

- Apoios de eixo adequados e alinhados, sem apoiar excessiva carga radial diretamente em pontos frágeis.
- Retenção mecânica positiva de rodas/eixos, em vez de depender apenas de atrito improvisado.
- Distribuição equilibrada de peso e centro de gravidade baixo.
- Reforço local do chassi e dos suportes de esteira.
- Inspeção de folgas, desalinhamento e tensão das esteiras antes dos testes.

A solução precisa ser compatível com as dimensões reais e com o tipo de eixo dos motores utilizados. Desenhos de referência gerados anteriormente são **conceituais**, não plantas de fabricação aprovadas.

---

## 5. Alimentação elétrica: situação e riscos a resolver

### 5.1. Escolha considerada

- **Duas células 18650 em série (2S)**: tensão nominal total tipicamente próxima de 7,4 V; variação dependente da carga e estado das células.
- **Conversor DC-DC buck XL4005**: avaliado por ser acessível e, em princípio, permitir ajuste para perto de **5,1 V**.
- **Raspberry Pi 4 Model B**: demanda uma alimentação de aproximadamente **5 V com capacidade de até 3 A**, respeitando qualidade/regulação e quedas nos cabos.
- O orçamento para o módulo buck foi de **até R$ 10**.

### 5.2. Questão técnica central ainda em aberto

A pergunta não é simplesmente se o XL4005 “tem 5 V no multímetro”. A solução precisa sustentar a tensão **sob picos e carga real** do Raspberry Pi e continuar operando quando a tensão da bateria baixar.

Um buck comum **somente reduz** tensão. Próximo ao limite inferior de um pack 2S, pode faltar margem para manter 5 V/5,1 V estáveis. Nessa circunstância, a solução deve ser **reavaliada**, e não considerada pronta porque a tensão em vazio parece correta.

### 5.3. Outros pontos

- O L298N introduz perdas de tensão; o comportamento real dos motores depende da alimentação e da carga.
- A alimentação dos motores não deve ser tratada como uma saída confiável para alimentar diretamente o Raspberry Pi.
- Picos dos motores podem causar interferência e reinicialização do computador se o sistema de energia não for projetado corretamente.
- Proteção apropriada para baterias de lítio, isolamento, fixação, dimensionamento e verificação com supervisão técnica são requisitos de segurança, não detalhes opcionais.

**Status final:** topologia de alimentação **em avaliação**. Não há tensão estável testada, esquema elétrico final, BMS confirmado, autonomia medida ou ensaio de corrente registrados.

---

## 6. Sensores e percepção física

### 6.1. Ultrassom HC-SR04

Tem a função de medir a distância aproximada até superfícies detectáveis. Pode apoiar parada, prevenção de colisão e atualização de ocupação de partes do mapa.

**Limitações relevantes:**
- A medição observa uma direção/campo limitado e não “vê” a sala inteira.
- Geometria, ângulo, superfície e obstáculos baixos podem distorcer medidas.
- Múltiplos módulos disparados sem coordenação podem interferir entre si.
- O HC-SR04 usual utiliza sinal de **Echo de 5 V**; os GPIOs do Raspberry Pi são **3,3 V** e exigem interface elétrica apropriada. **Não conectar diretamente o Echo de 5 V ao GPIO.**
- A posição física e a orientação de cada módulo serão importantes para interpretar distâncias.

**Pendente:** quantidade final, locais, inclinações, montagem e taxas de amostragem.

### 6.2. Encoders externos

Medem rotação/deslocamento do trem de tração e ajudam a obter odometria incremental. Como são **externos adaptados**, não se deve assumir que a resolução, polaridade ou montagem correspondam às de um motor com encoder interno de fábrica.

**Pendente:** pulsos por volta, diâmetros efetivos, relação de transmissão aplicável, sentido, qualidade dos sinais e tolerância a vibração.

### 6.3. IMU

Ajuda a estimar aceleração/velocidade angular e principalmente a **variação de orientação** durante manobras. Uma IMU não oferece, isoladamente, posicionamento absoluto preciso de longo prazo; a integração de erros provoca deriva.

**Pendente:** modelo, interfaces, eixos, calibração e algoritmo de fusão.

### 6.4. Câmera

Utilizada para perceber o objeto-alvo e distinguir blocos por aparência, classe, forma geométrica e/ou cor. As imagens da câmera são **2D**; reconhecer um **objeto físico 3D** não significa necessariamente executar detecção de caixas 3D ou reconstrução tridimensional.

**Pendente:** câmera USB ou CSI, suporte físico, altura/ângulo, resolução, FPS, iluminação e testes reais.

---

## 7. Localização e odometria — arquitetura desejada

### 7.1. Estado estimado do robô

Uma representação mínima é:

`pose = (x, y, θ)`

em que `x`/`y` são coordenadas relativas a uma origem e `θ` é a orientação.

### 7.2. Odometria diferencial

Uma aproximação cinemática inicial, se devidamente calibrada, usa deslocamentos esquerdo e direito:

- `Δs ≈ (Δs_esquerda + Δs_direita)/2`
- `Δθ ≈ (Δs_direita − Δs_esquerda)/distância_entre_esteiras`

Essas expressões são um **modelo ideal**, não uma garantia no mundo real. As esteiras escorregam, e sua largura/distância efetiva pode exigir calibração empírica.

### 7.3. Fusão de sensores

**Direção técnica proposta:** combinar encoders para deslocamento e IMU para orientação, por exemplo mediante filtro complementar ou estimador mais elaborado, validado em testes.

Não declarar que um filtro de Kalman, EKF ou SLAM já foi implementado sem evidência do código.

### 7.4. Deriva e limitação

O mapa pode deformar gradualmente quando a estimativa de pose acumula erro. O protótipo pode demonstrar exploração simples via odometria + IMU, mas o requisito de navegar por toda uma sala com precisão pode demandar mecanismos de correção/relocalização. **SLAM é uma possibilidade de evolução, não componente já confirmado.**

---

## 8. Mapeamento incremental do ambiente

### 8.1. Ideia do mapa

O robô deve manter uma representação de **grade de ocupação (occupancy grid)** que começa desconhecida e é atualizada conforme surgem leituras de sensores.

Estados conceituais de célula:
- **DESCONHECIDA:** ainda sem observações suficientes.
- **LIVRE:** considerada transitável a partir da percepção disponível.
- **OCUPADA:** há evidência de obstáculo.
- **RESERVADA/OBJETO/DESTINO:** camadas semânticas opcionais para missão.

As categorias semânticas não devem substituir as informações de ocupação necessárias ao planejamento.

### 8.2. Resolução

Resolução discutida: **15 cm por célula**. É um parâmetro de trabalho, não uma verdade imutável: deve ser confrontado com a largura real do robô, os corredores, as distâncias de frenagem e a precisão dos sensores.

Para evitar colisões, considerar a **área ocupada pelo corpo do robô** e margem de segurança na navegação (inflação de obstáculos), não tratá-lo como um ponto matemático.

### 8.3. Mapa expansível

É preferível um mapa capaz de **crescer/recentrar** dinamicamente em vez de pressupor que a sala tenha, de antemão, 10 × 10 células ou outra dimensão fixa. A arena inicial de 1,5 m × 1,5 m foi exemplo de trabalho, não limite definitivo do mapeamento.

### 8.4. Atualização por sensoriamento

A distância informada pelo ultrassom só pode alterar regiões que realmente correspondem ao campo observado e à pose estimada. O robô não deve “descobrir” paredes atrás dele ou longe de seus sensores apenas porque o simulador conhece o ambiente verdadeiro.

---

## 9. Exploração e planejamento de caminhos

### 9.1. Comportamento de exploração

A missão começa com um mapa quase vazio. O robô precisa escolher áreas ainda não exploradas, deslocar-se com segurança e atualizar o mapa conforme observa obstáculos.

**Proposta:** exploração **por fronteiras**, selecionando células livres próximas de áreas desconhecidas. É uma estratégia sugerida, ainda não verificada no robô físico.

### 9.2. Planejamento

**Proposta:** planejar deslocamentos em uma grade usando **A\*** ou algoritmo equivalente, respeitando obstáculos, dimensão do robô e o que já é conhecido.

Replanejamento é necessário quando:
- há obstáculo inesperado;
- uma rota não está livre;
- a estimativa de pose muda;
- um bloco altera o espaço transitável;
- o alvo ou destino passa a ser conhecido.

### 9.3. Evitar armadilhas conceituais

- **Exploração não é movimentação aleatória sem memória.**
- **Um mapa verdadeiro da simulação não é equivalente ao mapa que o robô conhece.**
- **Detectar visualmente o bloco não significa saber automaticamente suas coordenadas métricas.**
- **Planejar até a célula do bloco não basta**: a posição de abordagem deve deixar espaço para movê-lo na direção desejada.
- **Não usar teleportes**, saltos de orientação ou rota atravessando obstáculos na simulação.
- Manobras por esteiras têm erro; o controle deve admitir correção e tolerância.

---

## 10. Reconhecimento de objetos e visão computacional

### 10.1. Objetivo de visão

A câmera deve permitir identificar blocos/objetos físicos de interesse, possivelmente com distinções de **forma geométrica**, **cor** e/ou classe de objeto.

Exemplos discutidos no estudo de modelos: **cubo, cilindro, esfera, cone e pirâmide**. A lista é de possíveis classes a investigar, **não** uma promessa de detecção confiável de todas.

### 10.2. Preferência de integração

O usuário deseja modelos que disponibilizem **pesos locais** para executar inferência no Raspberry Pi, em vez de depender de chamadas a APIs externas.

Tecnologias discutidas:
- **OpenCV**, para aquisição, segmentação por cor, contornos e processamento clássico;
- **YOLO** para detecção;
- **YOLO-World**, com uso proposto do arquivo de pesos `yolov8s-worldv2.pt`;
- treinamento de um detector leve específico para os blocos, com arquivo de pesos como `best.pt` (nome típico do treinamento, não arquivo que se saiba existir agora).

### 10.3. Atenção especial à capacidade do Raspberry Pi

O Raspberry Pi 4 tem recursos computacionais limitados. A escolha do detector e resolução de entrada deve considerar **latência, memória, consumo e FPS**, medidos no dispositivo real.

A simples possibilidade de baixar pesos **não comprova** que o modelo executará rapidamente ou reconhecerá os blocos do projeto.

### 10.4. Pipeline proposto

1. Capturar imagem.
2. Ajustar iluminação/resolução conforme necessário.
3. Executar reconhecimento local.
4. Filtrar falsos positivos, considerar confiança e repetição temporal.
5. Estimar posição/direção relativa do objeto em relação ao robô.
6. Aproximar-se com informação de distância/obstáculos.
7. Confirmar que o alvo é o bloco esperado.

**Pendente:** selecionar e testar modelo ou visão clássica, coletar dados reais, calibrar câmera e validar as classes. Perguntas sobre Roboflow/API foram feitas no contexto de pesquisa; **isso não significa que o projeto dependa de API do Roboflow**.

---

## 11. Manipulação do objeto e entrega

Este é um dos **maiores pontos ainda indefinidos** no contexto recuperado.

A meta exige que o AGILV **movimente fisicamente um bloco**. Porém, não está documentado um mecanismo definitivo de garra, elevador, concha ou empurrador instalado e testado.

### 11.1. Opções conceituais

- **Empurrar:** encostar de forma controlada e deslocar o objeto no chão, possivelmente com guia frontal.
- **Coletar/carregar:** usar um mecanismo de retenção, concha ou garra se for viável mecanicamente.

Nenhuma dessas alternativas deve ser escrita como fato concluído.

### 11.2. Dificuldade de planejamento

Para empurrar um objeto até uma célula-destino, muitas vezes é necessário **chegar ao lado oposto ao sentido desejado**, orientar o robô e manter uma trajetória que não prenda o bloco contra paredes/obstáculos.

O AGILV pode precisar planejar **posições de aproximação**, e não só o caminho da sua própria posição até o bloco.

### 11.3. Critérios a definir

- Tamanho, massa e textura do bloco.
- Atrito com o piso.
- Altura/largura de contato com o robô.
- Se o objeto deve ser **empurrado**, **preso** ou **erguido**.
- Como confirmar que o bloco acompanhou o deslocamento.
- Tolerância de chegada à zona de entrega.
- O que fazer em caso de perda do bloco.

---

## 12. Máquina de estados da missão

O briefing de simulação prevê explicitamente esta sequência:

`IDLE → EXPLORING → OBJECT_DETECTED → APPROACHING → COLLECTING → RETURNING → COMPLETED`

### Significado pretendido

| Estado | Interpretação |
|---|---|
| `IDLE` | Aguardando início/configuração |
| `EXPLORING` | Investigando regiões desconhecidas e atualizando o mapa |
| `OBJECT_DETECTED` | Alvo identificado, sujeito a validação |
| `APPROACHING` | Planejando e executando a aproximação |
| `COLLECTING` | Etapa de interação física com bloco, incluindo empurrar/coletar conforme mecanismo final |
| `RETURNING` | Transportando o alvo à área de destino definida |
| `COMPLETED` | Missão concluída segundo os critérios de entrega |

Estados adicionais desejáveis: `PAUSED`, `REPLANNING`, `OBSTACLE_BLOCKED`, `TARGET_LOST`, `ERROR`, `ABORTED`. **São sugestões de modelagem**, não enums comprovados no código.

**Importante:** o nome `RETURNING` não impõe retorno literal ao ponto `(0,0)`. Na missão atual, pode significar seguir **até a zona de entrega**, que pode ser diferente da origem. A terminologia pode ser refinada em software como `DELIVERING` para eliminar ambiguidade.

---

## 13. Arquitetura de software embarcado — proposta de separação de responsabilidades

**A estrutura abaixo é uma arquitetura recomendada para desenvolvimento, não uma transcrição de arquivos existentes.** Antes de alterar código, a LLM deve inspecionar o repositório real.

### 13.1. Camadas sugeridas

1. **Hardware/Drivers:** interface para motores, L298N, encoders, HC-SR04, IMU, câmera e monitoramento da alimentação.
2. **Aquisição e filtragem:** leitura periódica, timestamps, rejeição de medidas inválidas e filtros.
3. **Estimativa de estado:** pose `(x,y,θ)`, velocidade e incerteza.
4. **Percepção:** obstáculos, blocos e classes visuais.
5. **Mapa:** grade incremental de ocupação e regiões exploradas.
6. **Planejamento:** escolha de objetivo de exploração, A* ou equivalente, rota até alvo/destino.
7. **Controle:** comandos de velocidade e direção para cada esteira; monitoramento de divergência entre estimado e executado.
8. **Missão:** máquina de estados, critérios de transição, falhas e recuperação.
9. **Telemetria/logs:** observabilidade, registros e eventualmente transmissão para painel.
10. **Interface/simulação:** camada externa que pode consumir o mesmo modelo lógico, mas não deve fingir que dados simulados são sensores reais.

### 13.2. Interfaces conceituais

```text
camera ──────────────┐
ultrassons ──────────┼──> percepção ──> mapa / objetos ──┐
encoders ─┐          │                                   │
          ├──> pose / orientação ─────────────────────────┼──> planejador
IMU ──────┘                                              │
                                                         ↓
                                                  controlador/missão
                                                         ↓
                                            L298N ──> motores/esteiras
```

A telemetria deve coletar estados dessas camadas, registrando se são **reais**, **estimados** ou **simulados**.

### 13.3. Linguagem e ferramentas

Python/OpenCV foram cogitados para o Raspberry Pi. **Não há confirmação de linguagem/estrutura final do programa embarcado, framework ROS, versão de sistema operacional ou nomes de módulos.** Para tarefas de implementação, preservar o código existente e verificar o ambiente antes de introduzir uma arquitetura nova.

---

## 14. Simulação: papel, requisitos e separação da realidade

### 14.1. Finalidade

Há uma simulação da missão que foi sendo aprimorada para se aproximar da tarefa real. O simulador deve ser útil **para desenvolver e explicar o comportamento**, não somente para apresentar uma animação decorativa.

### 14.2. Comportamento esperado

- Sala virtual 3D com piso, paredes, obstáculos e bloco-alvo.
- Ponto inicial e área de destino.
- Mapa interno que começa desconhecido e se revela progressivamente.
- Robô controlado por uma lógica de exploração/navegação consistente.
- Simulação de sensores orientados e alcance limitado.
- Detecção do objeto, aproximação e fase de deslocamento.
- Registro de caminho percorrido, pose estimada, estado da missão, objetivos e distâncias de sensores.
- Colisões coerentes; nenhuma passagem por paredes ou “teleporte”.
- Replanejamento quando o cenário muda, conforme alcance funcional da implementação.
- Reposicionamento do bloco e múltiplos cenários para testar robustez.

### 14.3. Interface prevista

- Visualização WebGL 3D.
- Controles para **iniciar, pausar, continuar e reiniciar**.
- Velocidade de simulação e seleção/alteração de cenários, quando implementados.
- Câmeras orbital, frontal, superior, isométrica e de acompanhamento.
- Camadas visuais de campo de visão, ultrassom, eixos de IMU, mapa, obstáculos e trajetória.
- Telemetria simulada claramente identificada.

### 14.4. Estado do desenvolvimento recuperado

Em conversa anterior, foi relatado um projeto de website/simulador com uma implementação conceitual e **7 de 7 testes de lógica reportados como aprovados**. Entretanto, também foi registrado que **o build e a aparência não estavam plenamente validados**, com dependências não instaladas naquele contexto, e **não havia conexão confirmada com o Raspberry Pi físico**.

Esse registro **não prova que o estado atual do repositório seja idêntico** ao da conversa, nem que a simulação cubra todos os algoritmos desejados. Qualquer LLM com acesso ao código deve inspecioná-lo antes de afirmar funcionalidades existentes.

---

## 15. Website AGILV — projeto paralelo de apresentação e documentação

Existe um briefing detalhado intitulado **“AGILV | Website Experience”** para apresentar a plataforma como produto de engenharia com aparência e animações de alto nível.

### 15.1. Objetivo e identidade visual

- Título: **AGILV — Autonomia em movimento.**
- Experiência inspirada na **qualidade editorial e fluidez de páginas de produtos da Apple**, sem cópia de propriedade intelectual.
- Paleta proposta: preto `#050505`, branco `#FFFFFF`, cinza claro `#F5F5F7`, cinza secundário `#86868B`, azul `#007AFF`, azul luminoso `#40A9FF`.
- Texto em **português brasileiro**.
- Animações de scroll, inspeção 3D, microinterações, transições e documentação profissional.
- Performance, responsividade e acessibilidade são requisitos, não extras.

### 15.2. Stack **prevista no briefing** (não verificar como instalada sem ler o código)

- Next.js + App Router.
- React + TypeScript.
- Tailwind CSS.
- Three.js / React Three Fiber / Drei.
- GSAP + ScrollTrigger.
- Motion/Framer Motion para microinterações.
- Lenis, se adequado.
- MDX para documentação.

### 15.3. Rotas previstas

| Rota | Função |
|---|---|
| `/` | Apresentação cinematográfica/home |
| `/tecnologia` | Engenharia, componentes, sensoriamento e navegação |
| `/demo` | Simulação interativa da missão |
| `/docs` | Documentação técnica |
| `/sobre` | Histórico e evolução do projeto |

### 15.4. Requisitos marcantes

- Modelo 3D coerente com o protótipo, com **duas esteiras** e componentes identificáveis.
- Inspeção 360º e **vista explodida** da montagem.
- Se não houver `.glb/.gltf`, modelo procedural de Three.js claramente **conceitual**.
- Simulação baseada em estados e regras do mundo virtual, não vídeo estático.
- Nenhum dado de sensor virtual pode ser rotulado como medição real.
- Links, botões e controles devem ser funcionais.
- Documentação organizada por hardware, software, navegação, visão, simulação e desenvolvimento.
- Nunca inventar precisão, FPS, torque, capacidade de carga, GPIO, testes ou percentual de reconhecimento de objetos.
- Não exigir APIs pagas para funcionalidades que podem executar localmente.

### 15.5. Separação obrigatória

**Website ≠ firmware/software embarcado.**  
**Animação 3D ≠ robô real executando a ação.**  
**Telemetria simulada ≠ dados do Raspberry Pi.**

Essas distinções são fundamentais para qualquer apresentação honesta do desenvolvimento.

---

## 16. Raspberry Pi e ferramentas já utilizadas

### 16.1. Acesso remoto

O usuário configurou acesso remoto ao Raspberry Pi a partir de um PC Windows, por **XRDP** e **Conexão de Área de Trabalho Remota (`mstsc`)**. Houve inicialmente um problema de desconexão após autenticação, mas o acesso remoto **passou a funcionar** após ajustes.

### 16.2. Câmera

O usuário já investigou como abrir/visualizar a câmera e inverter sua imagem. Isso mostra que a etapa de câmera está em investigação; **não é comprovação de streaming funcional nem reconhecimento integrado**.

### 16.3. Respeitar o estado real do ambiente

Não presumir:
- versão exata do Raspberry Pi OS;
- câmera CSI ou USB;
- interface gráfica ou servidor de câmera definido;
- driver específico, pipeline GStreamer, rpicam, Picamera2 ou OpenCV já instalado;
- conexão GPIO pronta.

---

## 17. Pendências organizadas por prioridade

### PRIORIDADE ALTA — necessárias para demonstração física

1. **Reforçar/reter adequadamente eixos e rodas**, resolvendo o problema mecânico sob peso.
2. **Validar a alimentação** do Pi e dos motores sob carga e com proteção apropriada.
3. Determinar como o robô **empurra ou transporta** o bloco fisicamente.
4. Confirmar câmera, captura contínua e integração ao código.
5. Calibrar **encoders**, IMU e geometria efetiva do sistema por esteiras.
6. Montar sensores HC-SR04 com proteção adequada da interface elétrica.
7. Implementar controle de locomoção estável e **parada segura** diante de obstáculos.
8. Integrar detecção do bloco com a navegação e o mecanismo de transporte.

### PRIORIDADE MÉDIA — autonomia e robustez

9. Mapear incrementalmente a sala em grade de ocupação.
10. Implementar decisão de exploração que não dependa de mapa pré-carregado.
11. Planejar trajetórias, replanejar e verificar regiões transitáveis com a largura do robô.
12. Minimizar deriva de odometria/IMU.
13. Tratar perda do alvo, bloqueios e medidas inválidas.
14. Medir tempos, distâncias, taxa de sucesso e autonomia em cenários reais.

### PRIORIDADE DE DEMONSTRAÇÃO/SOFTWARE

15. Aproximar o simulador da lógica real do robô.
16. Validar build e funcionamento do website em desktop e mobile.
17. Documentar diferenças entre funções prontas, simuladas e planejadas.
18. Se desejado, integrar telemetria **real** ao website, identificando a origem.

---

## 18. Plano de validação e critérios de aceite sugeridos

Estes são **testes propostos**, não relatos de ensaios já aprovados.

| Teste | O que comprovar | Estado |
|---|---|---|
| Alimentação do Pi sob carga | Estabilidade, ausência de falhas por subtensão | Pendente |
| Locomoção reta | Controle e resposta de ambos os motores/esteiras | Pendente |
| Curvas e rotação | Manobrabilidade e calibração de erro | Pendente |
| Encoders | Coerência de contagem e distância estimada | Pendente |
| IMU | Orientação consistente ao girar | Pendente |
| Obstáculos | Parada/desvio antes de colisão | Pendente |
| Câmera | Frames utilizáveis nas condições reais da sala | Pendente |
| Visão | Identificação robusta do bloco real em várias posições | Pendente |
| Mapeamento | Mapa cresce com exploração sem conhecimento prévio da sala | Pendente |
| Planejamento | Rota evita células ocupadas e replaneja | Pendente |
| Manipulação | Bloco é deslocado fisicamente sem ficar preso | Pendente |
| Entrega | Bloco chega à zona correta | Pendente |
| Missão integrada | Explora → encontra → transporta → entrega | Pendente |
| Website | Build, links, controles, responsividade e 3D | Validação completa não confirmada |
| Simulador | Lógica coerente em cenários variados | Testes limitados anteriormente reportados; revalidar |

Se um teste for executado no futuro, registrar: **data, configuração, cenário, resultado, falha observada, evidências e commit do código**.

---

## 19. Questões abertas — não preencher com suposições

1. Qual é o **modelo exato da IMU** e como ela se comunica com o Pi?
2. Qual é o **modelo da câmera**, seu tipo de conexão e campo de visão?
3. Qual o diâmetro efetivo das rodas motrizes, bitola entre esteiras e dimensões do chassi?
4. Qual a relação de redução exata dos motores TT e a corrente sob carga?
5. Como os **encoders externos** estão sendo fixados e lidos?
6. Quantos HC-SR04 serão instalados e em que posições?
7. Qual mecanismo real moverá o bloco: empurrador, guia, concha, garra ou outra solução?
8. Qual a dimensão/massa do bloco e a textura do piso?
9. Como se define a região de entrega: coordenada conhecida, marca visual, área descoberta, ponto inicial ou instrução do operador?
10. Qual topologia de alimentação final, proteção da bateria, distribuição elétrica e conversor realmente aprovado em testes?
11. Qual repositório contém o código embarcado? Qual é a árvore de diretórios atual?
12. Qual repositório/versão contém o site e o simulador atuais?
13. Já existe algum modelo de visão com pesos baixados e desempenho medido no Pi?
14. Há um mapa incremental funcional ou apenas o plano/simulação?
15. Qual a largura dos corredores, iluminação e obstáculos esperados na apresentação?
16. Existe conexão entre telemetria real do Raspberry Pi e a interface web?
17. Quais testes já foram de fato feitos no chassi construído?

Uma LLM deve manter esses itens **desconhecidos** até que o usuário ou o repositório os confirme.

---

## 20. Como uma nova LLM deve usar este documento

### 20.1. Prioridades e tom de resposta

- Responder em **português brasileiro**, preferencialmente de modo direto, técnico e acessível.
- Não fazer o usuário repetir informações já registradas neste documento.
- Quando o pedido for amplo, propor primeiro uma **solução viável com o hardware e orçamento atuais**, não uma lista de equipamentos industriais.
- Se uma opção exigir componentes adicionais, distinguir claramente o que existe do que seria necessário comprar.
- Distinguir software **simulado**, **planejado**, **implementado** e **validado no hardware**.
- Para código, primeiro procurar encaixar a solução na arquitetura real, caso o repositório seja disponibilizado.
- Não supor nomes de arquivos, parâmetros GPIO, pinos, barramentos, endereços I²C ou modelos de sensores não fornecidos.
- Não atribuir métricas não medidas.
- Quando citar blocos em `(5,5)` e destino `(3,7)`, deixar claro que são **exemplos ilustrativos**, não mapa real.
- Não assumir que SLAM, A*, YOLO-World ou qualquer mecanismo de coleta já funciona no AGILV.
- Favorecer testes incrementais, logs e diagnóstico de falhas antes de elevar a complexidade.
- Levar em consideração limitações reais: **Raspberry Pi 4, motores TT, esteiras, HC-SR04, L298N, encoders adaptados e orçamento limitado**.
- Considerar segurança elétrica/mecânica em qualquer recomendação sobre baterias, motores e GPIO.

### 20.2. Regra sobre projeto versus implementação

Sempre que produzir documentação, código ou apresentação:
1. **Fato confirmado:** explicitamente dito pelo usuário ou evidenciado pelo código/hardware analisado.
2. **Decisão de projeto:** requisito ou arquitetura que a equipe pretende seguir.
3. **Hipótese/proposta:** sugestão técnica ainda não aprovada.
4. **Demonstração virtual:** comportamento da simulação.
5. **Teste real:** resultado documentado de execução física, com evidência.

Não elevar uma categoria à seguinte sem evidências.

### 20.3. Instrução que pode ser colocada antes de novos pedidos

> Use o arquivo **AGILV_CONTEXT.md** como a fonte primária de contexto do projeto. Considere como conhecidos os componentes, os objetivos, as restrições e o histórico nele registrados. Não me peça para repetir dados que já constam do arquivo. Respeite a distinção entre hardware confirmado, arquitetura planejada, simulação e software realmente testado. Antes de implementar mudanças, verifique o repositório/código que eu fornecer e sinalize qualquer incompatibilidade com o contexto.

---

## 21. Histórico resumido das decisões

| Período | Marco |
|---|---|
| 15/11/2026 | Discussões sobre AGV autônomo com Raspberry Pi, exploração, reconhecimento de blocos e demonstração. |
| 15/11/2026 | Ideia inicial de arena 1,5 × 1,5 m evolui para missão em sala desconhecida, sem mapas/seeds pré-carregados. |
| 15/11/2026 | Discute-se origem local, células de 15 cm, coordenadas incrementais, busca do bloco e entrega a um destino. |
| 15/11/2026 | Confirmação de motores TT amarelos, duas esteiras, sensores HC-SR04, IMU, câmera, encoders externos e L298N. |
| 15–16/11/2026 | Discussão da estrutura mecânica, especialmente retenção dos eixos/rodas que escapavam sob a carga. |
| 16/11/2026 | Acesso remoto via XRDP no Raspberry Pi passa a funcionar; integração da câmera segue em investigação. |
| 16/11/2026 | Pesquisa de modelos com pesos para reconhecimento local de formas/objetos, evitando dependência de API. |
| 16/11/2026 | Briefing detalhado de website AGILV, visualizador 3D, simulador de missão e documentação técnica. |
| 16/11/2026 | Discussão de alimentação via duas 18650 e buck XL4005, respeitando orçamento muito limitado. |
| 16/11/2026 | Consolidação deste documento de contexto para reutilização com múltiplas LLMs. |

---

## 22. Registro para futuras atualizações

Ao modificar este arquivo, acrescente entradas no formato:

```text
Data:
Área: [mecânica / elétrica / firmware / percepção / navegação / simulação / website]
Mudança/decisão:
Motivo:
Estado: [planejado / implementado / testado / descartado]
Evidência: [foto, log, commit, teste, medição ou "não disponível"]
Impacto nos demais subsistemas:
```

### Regras de manutenção

- Atualizar o inventário quando um componente for trocado.
- Transformar pendências em resultados comprovados **somente com evidência**.
- Registrar modelos e pesos de IA efetivamente testados.
- Registrar pinos/circuitos definitivos somente após conferência.
- Caso a resolução de 15 cm, hardware ou método de transporte mude, atualizar também as seções de mapeamento e missão.
- Manter este documento útil para **outra LLM que nunca conversou com o usuário**.

---

**Frase de referência final:** o AGILV é um robô terrestre de duas esteiras, baseado em Raspberry Pi 4, que deve explorar uma sala desconhecida, descobrir um bloco e entregá-lo a um destino, combinando sensores acessíveis, odometria, visão local e planejamento; o projeto ainda exige integração e validação física, e sua simulação/site são ferramentas paralelas de desenvolvimento e demonstração.
