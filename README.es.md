# INEMA Traffic AI — agencia de publicidad de pago con freno

[![INEMA Traffic AI](guia/assets/banner-es.jpg)](https://inematds.github.io/agencia-japa/guia/es/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

## Qué es

**Instalas en tu ordenador o en un servidor alquilado una agencia que se ocupa de tus anuncios en Meta y Google, y no se gasta ni un real más sin tu aprobación.** El kit incluye tres cosas:

- el motor: recoge las métricas cada 5 minutos, evalúa cada anuncio con reglas fijas y propone cambios;
- el panel: ves los clientes, apruebas o rechazas cada propuesta y puedes detenerlo todo con un botón;
- el simulador: versiones simuladas de Meta y Google para probarlo todo sin gastar nada.

Por ahora solo funciona en simulación. Tú decides cuándo conectarlo a las cuentas reales con tus propias claves. Esa conexión empieza en modo de solo lectura.

## 📖 Guía de uso

Guía completa (página de presentación y pasos): **https://inematds.github.io/agencia-japa/guia/es/** · Construir desde cero: [PLAYBOOK.md](PLAYBOOK.md)

¿No programas? Con la guía te basta. Incluye una instrucción lista para pegar en tu IA. A partir de aquí viene la parte técnica.

---


Sistema que se ocupa de los anuncios en **Meta Ads** y **Google Ads** para varios clientes: recoge las métricas, evalúa
cada anuncio con una regla fija, propone pausarlo o ajustar el presupuesto, pide tu aprobación en el panel y solo entonces
ejecuta el cambio, siempre dentro de los límites que has aprobado. La IA sugiere. **El dinero lo maneja código determinista**.

> **Estado actual (v0.6.0): en desarrollo, solo en SIMULACIÓN.** Meta y Google son simuladores que imitan las API oficiales.
> No se ha tocado ninguna cuenta real. La prueba de 48 h seguidas en la VPS **falló** (14 a 16/12/2026). Un error en el reloj de la
> simulación impidió todas las lecturas. El error ya está corregido en el código y hay que repetir la prueba ([`VALIDACAO.md`](VALIDACAO.md)). En
> [`VALIDAR-COM-CHAVES.md`](VALIDAR-COM-CHAVES.md) se detalla lo que queda por probar con las claves reales.

## Probar ahora (simulación)

| Dónde | Dirección | Usuario / contraseña |
|---|---|---|
| VPS de prueba (versión anterior, métricas sin cambios hasta la próxima actualización) | https://japa.inema.club | `admin` / `simulacao123` (todo) · `cliente` / `simulacao123` (solo SIM-A) |
| Tu equipo | `operacao/demo-local.sh` → http://127.0.0.1:8710 | los mismos |

En tu equipo, ejecuta primero `git clone https://github.com/inematds/agencia-japa && cd agencia-japa` y
`pip install fastapi uvicorn jinja2 python-multipart`.

La contraseña `simulacao123` solo es válida en la simulación. Con el modo real activado, el panel rechaza esa contraseña al iniciar sesión.

- **[`SIMULACAO.md`](SIMULACAO.md)** describe qué se simula, cómo hacer una prueba en el panel y cómo ejecutar el sistema
  en tu equipo o en una VPS. También explica los escenarios de fallo, qué demuestra la simulación y qué queda por comprobar.
- **[`TORNAR-REAL.md`](TORNAR-REAL.md)** explica paso a paso cómo pasar a las cuentas reales de Meta y Google.
  Describe las credenciales, el cliente real, la fase en sombra de solo lectura, la escritura con aprobación y lo que
  aún falta implementar en el código.

## Qué hace

| Motor | Qué hace | Dónde |
|---|---|---|
| Inteligencia | diagnóstico, estrategia y piezas creativas en archivos para su aprobación. Los hechos llevan su fuente y las hipótesis se identifican como tales | `trafego/ia.py`, `clientes/<id>/conteudo/` |
| Ejecución | adaptadores de Meta (Graph API) y Google (REST). El mismo código se comunica con el simulador y con las plataformas reales | `trafego/adaptadores/` |
| Optimización | evalúa los anuncios con las reglas del kit `meta-ads-com-freio` (72 h sin cambios, recorte por coste, fatiga, anuncio ganador) | `trafego/juiz.py`, `trafego/freio.py` |
| Control financiero | límites aprobados mediante hash, exposición en el peor caso, envío de cada operación una sola vez, conciliación mediante lectura de la plataforma y parada general | `trafego/limites.py`, `trafego/executor.py`, `trafego/controle.py` |
| Creación de campañas | la IA escribe la campaña en un archivo, el código la valida, tú la apruebas y se crea **pausada** en Meta o Google | `trafego/criacao.py`, `clientes/<id>/criar/` |
| Ventas e ingresos | pedidos de la tienda, ingresos atribuidos × ingresos confirmados × beneficio estimado, supervisión de la página de venta y envío de cada venta una sola vez | `trafego/conversoes.py` |
| Búsquedas en Google | consultas que escribieron las personas, palabras clave y regiones. Sugiere excluir las búsquedas que generan gasto sin ventas | `trafego/pesquisa.py` |
| Piezas creativas | imágenes con control de versiones, aprobación y resultados. Solo las imágenes aprobadas se usan en anuncios | `trafego/criativos.py` |
| Panel | ver, aprobar, crear, solicitar la activación, detener, reanudar y cambiar la autonomía. Roles de administrador y cliente | `painel/` |

Las 4 operaciones de escritura son **pausar, reducir el presupuesto, aumentarlo hasta un 20% y activar**. Desde la v0.3.0 hay una quinta
operación con su propio flujo. Para **crear una campaña**, siempre tienes que hacer clic y la campaña se crea pausada (consulta la sección siguiente).

## Crear una campaña pausada, solo en el simulador

Hasta ahora el sistema solo gestionaba campañas que ya existían. Ahora también las **crea** con dos aprobaciones tuyas.
Funciona en la simulación de tu equipo (`operacao/demo-local.sh`). El panel de prueba en línea sigue en una versión anterior.


1. **La IA escribe la campaña en un archivo** (`clientes/<id>/criar/<nome>.json`) con el presupuesto diario, el público o las
   palabras clave, la región, los anuncios y el enlace. Usa la estrategia y las piezas creativas del cliente. También puedes
   escribir el archivo a mano.
2. **El código valida la campaña sin IA.** Comprueba que el presupuesto respete el límite por campaña, que el enlace pertenezca
   al dominio del cliente, que los anuncios no contengan expresiones prohibidas por la política publicitaria («cura», «garantizado»,
   «antes y después»…) y que los títulos y textos respeten los límites de longitud. Si algo está mal, el panel te indica qué corregir y bloquea el avance.
3. **La apruebas en el panel**, en el bloque "Campanhas para criar" (Campañas para crear). Antes de aprobarla, ves los anuncios, el público y el
   cálculo del gasto: «si activas la campaña, en el peor caso el gasto del día será de R$ X de R$ Y».
4. **Se crea PAUSADA**, junto con el conjunto de anuncios (Meta) o el grupo de anuncios y las palabras clave (Google), además de los propios anuncios.
   La campaña funciona como interruptor general. Mientras esté desactivada, no genera gastos. Si la plataforma devuelve la campaña activa,
   el sistema la desactiva de inmediato y envía una alerta crítica.
5. **Para activarla, haces un segundo clic** en "pedir para ativar" (solicitar la activación) en la tabla de campañas. El sistema comprueba
   los límites del día y de la plataforma. Luego espera a que pulses "Aprovar" (Aprobar), como con cualquier aumento de gasto.

Protecciones durante la creación:

- **Cada elemento se crea una sola vez.** Su nombre incluye una referencia (`[ij:3f9a1c20]`). Si la plataforma no responde, el
  sistema consulta la cuenta antes de volver a intentarlo y reutiliza lo que ya existe.
- **Si hay un fallo a mitad del proceso, todo sigue pausado.** La solicitud queda en estado «parcial» y el botón "Continuar criação"
  (Continuar la creación) termina el proceso sin duplicar elementos.
- **El botón Parar (Detener) también funciona aquí.** El sistema comprueba si se ha pulsado antes de crear cada elemento.
- **Como máximo 2 creaciones al día por cliente** (`criacoes_por_dia` en `limites.json`). Cada una cuenta como una
  operación de escritura del día.
- **Si la credencial carece de permiso** de creación, la solicitud se detiene y la autonomía del cliente baja a AL3.

Probado en el simulador (10 escenarios, `python3 -m trafego e2e --cenarios criacao`): creación completa en ambas
plataformas, pérdida de respuesta sin duplicados, fallo a mitad del proceso y reanudación, campaña creada activa, anuncio
rechazado en la revisión, uso de Parar antes y durante la creación, dos ejecutores simultáneos, límite de presupuesto, falta de permiso y 20 interrupciones
del proceso a mitad de la creación, con 0 duplicados y 0 campañas activadas sin aprobación.

**Lo que queda por comprobar fuera del simulador** incluye la revisión de anuncios por Meta y Google, la subida de imágenes y
vídeos, la conexión de la página de Facebook y la cuenta de Instagram, el funcionamiento del píxel real, las categorías especiales (crédito, empleo, vivienda)
y el presupuesto mínimo de cada plataforma. En el modo real, la creación se habilita después del Paso 4 de `TORNAR-REAL.md`.

## Ventas, búsquedas e imágenes (v0.4.0 a v0.6.0), solo en el simulador

También en la simulación de tu computadora, en la página de cada cliente.

**Ventas e ingresos.** La plataforma cuenta las ventas a su manera, y la cifra no siempre coincide con la caja. El panel y el
informe muestran tres cifras de los últimos 7 días completos, en total y por campaña:

| Cifra | Qué significa |
|---|---|
| Ingresos atribuidos | lo que Meta o Google dice que vendió |
| Ingresos confirmados | los pedidos pagados en la tienda, excluidos los devueltos o cancelados |
| Beneficio estimado | ingresos confirmados × el margen del cliente (`margem_pct` en `cliente.json`) − gasto publicitario |

- Los datos que no se han leído aparecen como «—», nunca como cero.
- Cada venta se envía una sola vez a la plataforma de origen. El correo electrónico se envía codificado y solo si el comprador
  dio su consentimiento. Google nunca recibe el correo electrónico.
- Si la página de venta está caída, se emite una alerta crítica y se propone pausar las campañas activas.

**Pesquisa no Google (Búsqueda en Google).** En las campañas de búsqueda que crea el sistema, el panel muestra qué escribió la
gente antes de hacer clic, el gasto por palabra clave y por región, y cuánto se gastó en búsquedas que no generaron ventas.
Las reglas fijas, sin IA, hacen las sugerencias y tú decides:

- búsqueda con R$ 30 o más en 14 días, 5 clics o más y ninguna venta → «Não aparecer mais para…» (Dejar de aparecer para…)
- palabra clave con R$ 60 o más y ninguna venta → pausar (nunca la última palabra clave activa)
- búsqueda que generó 2 ventas → se convierte en una palabra clave propia.

Ningún ajuste cambia el presupuesto y todos requieren que hagas clic, incluso en AL5.

**Criativos (Creatividades).** Para cada imagen se registra la versión, la aprobación, el gasto, las ventas y el costo por venta
de los anuncios de Meta que la usaron. Solo se usan imágenes aprobadas en los anuncios. Si cambias el archivo después, se pierde
la aprobación. La imagen nueva se solicita en el panel y se genera con `python3 -m trafego gerar-criativos --cliente <id>` en
la máquina que tiene la suscripción a Codex. Esta generación aún no se ha probado de principio a fin. Si falla, el elemento
queda como «pendiente de generar» y el resto sigue su curso.

Probado en el simulador con 7 escenarios de ventas, 7 de búsquedas y 3 de imágenes
(`python3 -m trafego e2e --cenarios conversao`, `pesquisa` o `criativo`).

**Lo que el simulador no demuestra** es que Meta y Google acepten y vinculen las ventas enviadas, que excluir una búsqueda
aumente las ventas ni cuál es el beneficio real (no descuenta impuestos, gastos de envío ni costos fijos). Los anuncios en
video quedan fuera del alcance. La tienda real todavía necesita un adaptador (pendiente L4 de `TORNAR-REAL.md`).

## Niveles de autonomía

| Nivel | Qué ocurre |
|---|---|
| AL3 | solo observa y no ejecuta nada (el nivel baja automáticamente si caduca una credencial o se pierde un permiso) |
| SOMBRA | propone y registra lo que habría hecho, y después evalúa si habría acertado. No ejecuta nada |
| AL4 | solo ejecuta lo que una persona aprobó en el panel (código de operación válido durante 30 min y de un solo uso) |
| AL5 | ejecuta por su cuenta las acciones que `limites.json` marca como `al5` (p. ej., pausar o reducir). El resto sigue en AL4 |

Solo una persona puede subir el nivel escribiendo el nivel y el cliente en el panel. El nivel baja automáticamente.

## El proceso, de principio a fin

🧠 sesión con Nei · ⚙️ script/temporizador · 🤖 `claude -p`

| # | Paso | Comando | Quién |
|---|---|---|---|
| 1 | Pruebas locales (unitarias, del panel y del mecanismo de parada) | `python3 -m unittest discover -s testes -t . -v` | ⚙️ |
| 2 | Prueba de carga con varios procesos compitiendo por el mismo presupuesto reservado | `python3 testes/carga/duas_maos.py --processos 8 --ops 200` | ⚙️ |
| 3 | Prueba acelerada de principio a fin (44 escenarios + 30 días, 2 clientes) | `python3 -m trafego e2e --dias 30 --cenarios todos --semente 42` | ⚙️ |
| 3b | Ejecutar la simulación en tu máquina (sin Docker) | `operacao/demo-local.sh` | ⚙️ |
| 4 | Desplegar en la VPS (la primera vez carga clientes simulados y usuarios) | `operacao/instalar.sh --primeira` | 🧠 |
| 5 | Actualizar la VPS | `operacao/instalar.sh` | 🧠 |
| 6 | Recopilar datos, evaluar y ejecutar las propuestas aprobadas cada 5 min | servicio `nucleo` de Compose (`trafego daemon`) | ⚙️ |
| 7 | Aprobar o rechazar propuestas, detener y reanudar | panel `https://japa.inema.club` | 🧠 |
| 8 | Copia de seguridad cifrada diaria (14 días) | temporizador `agencia-japa-backup.timer` → `operacao/backup.sh` | ⚙️ |
| 9 | Comprobar el estado del sistema | `docker compose -p agencia-japa exec nucleo python3 -m trafego saude --janela 48h` | ⚙️ |
| 10 | Diagnóstico, estrategia y creatividades de un cliente (siempre mediante la suscripción) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia --cliente <id>` | 🤖 |
| 10b | La IA redacta una campaña para que la apruebes (no se crea nada sin que hagas clic) | `TRAFEGO_IA_MOTOR=assinatura python3 -m trafego ia-campanha --cliente <id> --plataforma meta --slug <nome>` | 🤖 |
| 10c | Aprobar la creación y luego solicitar la activación | panel, bloques «Campanhas para criar» (Campañas para crear) y «Campanhas» (Campañas) | 🧠 |
| 10d | Generar las imágenes solicitadas en el panel (máquina con la suscripción a Codex) | `python3 -m trafego gerar-criativos --cliente <id>` | 🤖 |
| 10e | Aprobar imágenes y exclusiones de búsquedas | panel, bloques «Criativos» y «Pesquisa no Google» | 🧠 |
| 11 | Pasar una plataforma al modo real (una vez que tengas las claves y la autorización, sigue los pasos de `TORNAR-REAL.md`) | `operacao/modo.sh real meta <cliente> --por <nome>` | 🧠 |

## Línea de comandos

```
python3 -m trafego estado --cliente SIM-A           # modo, bloqueo, campañas activas, operaciones por estado
python3 -m trafego juiz --cliente SIM-A             # veredictos del juez
python3 -m trafego relatorio --cliente SIM-A        # informe diario (marcado como SIMULADO)
python3 -m trafego parar --cliente SIM-A --por nei  # bloquea y pausa todas las campañas
python3 -m trafego retomar --cliente SIM-A --por nei --confirmacao "RETOMAR SIM-A"
python3 -m trafego limites --cliente SIM-A --conferir
python3 -m trafego pendencias-reais > VALIDAR-COM-CHAVES.md
python3 -m trafego ia-campanha --cliente SIM-A --plataforma google --slug teste   # la IA escribe criar/teste.json
python3 -m trafego criar --cliente SIM-A --spec serum-meta    # verifica y prepara para la aprobación
python3 -m trafego criacoes --cliente SIM-A                   # lista con estado y código (hash)
python3 -m trafego aprovar-criacao --cliente SIM-A --criacao 1 --hash <código> --usuario nei
python3 -m trafego continuar-criacao --cliente SIM-A --criacao 1 --usuario nei   # después de un estado 'parcial'
python3 -m trafego pesquisa --cliente SIM-A --visao termo     # gasto por búsqueda (otros valores: palavra, regiao)
python3 -m trafego ajustes --cliente SIM-A                    # recortes y cambios sugeridos, con el código
python3 -m trafego aprovar-ajuste --cliente SIM-A --ajuste 1 --hash <código> --usuario nei
python3 -m trafego criativos --cliente SIM-A                  # imágenes, versiones y resultado
```

Códigos de salida: 0 ok · 2 entrada · 3 bloqueado por una regla · 4 parada general · 5 modo (sombra/AL3) · 6 aprobación rechazada.

## Despliegue

- Docker Compose con 3 servicios (`simulador`, `nucleo`, `painel`), límites de memoria (160/256/192 MB),
  contenedores sin privilegios y de solo lectura. Solo el panel expone un puerto, y solo en `127.0.0.1`.
- En la simulación, el núcleo y el simulador están en una red **sin salida a internet**: el propio diseño
  impide llamar por error a la API real.
- nginx en el host con HTTPS (certbot), cortafuegos con 22/80/443 y copia de seguridad diaria cifrada.

## Próximas fases (todo primero en el simulador)

Nei aprobó el 15/12/2026 construir el sistema completo, **siempre primero en el simulador**, con cuentas ficticias y dinero simulado. El plan completo está en
[`PLANO-SIMULACAO-COMPLETA.md`](PLANO-SIMULACAO-COMPLETA.md).

| Fase | Qué obtienes | Estado |
|---|---|---|
| F1 | La IA prepara la campaña (presupuesto, público, anuncios, palabras clave). Tú la apruebas y se crea **en pausa** en Meta y Google. Después pides activarla desde «ativar» (activar) en el panel | **completada (v0.3.0)** |
| F4 | Ventas e ingresos: pedidos de la tienda, supervisión de la página de ventas y comparación entre ingresos atribuidos, ingresos confirmados y beneficio | **completada (v0.4.0)** |
| F2 | Google completo: palabras clave, palabras clave negativas, búsquedas, región y pujas | **completada (v0.5.0)** |
| F3 | Imágenes de los anuncios: biblioteca con versiones, aprobación y resultados (el vídeo quedó fuera) | **completada (v0.6.0)**. Falta probar la generación real |
| F5 | Optimización general: reasignar presupuesto entre campañas, realizar pruebas A/B y revertir los cambios que empeoraron los resultados | planificada |
| F6 | Panel y portal completos: registro de clientes, incorporación mediante formulario, filtros e informes semanales y mensuales en PDF | planificada |
| F7 | Inteligencia de mercado: competidores y biblioteca de anuncios, con fuente y fecha | planificada |
| F8 | Documentación completa, credenciales cifradas y prueba con 50 clientes | planificada |

Reglas que se mantienen en todas las fases: las campañas siempre se crean con tu clic y quedan en pausa. Para activarlas o aumentar su presupuesto, se comprueba el límite y hace falta tu clic. El botón «Parar» (Detener) se aplica a todo. Los 17 escenarios de prueba actuales siguen dando el mismo resultado. Al completar cada fase, se documenta en este README y en la guía, indicando también qué queda por comprobar fuera del simulador.

## Límites reales

- El simulador se creó a partir de la documentación pública, sin consultar respuestas reales. Sirve para probar la lógica del sistema. La fidelidad a la plataforma queda por verificar. El primer paso con una clave real es registrar las respuestas y compararlas con el contrato.
- Al pausar una campaña, el gasto tarda en detenerse y los datos de gasto llegan con retraso. El sistema mide cuánto se gasta después de la pausa y te avisa. El límite puede superarse.
- Las cifras del informe carecen de valor como garantía de resultados. Ingresos atribuidos ≠ ingresos confirmados ≠ beneficio.

## Archivos

`SIMULACAO.md` (guía de la simulación), `TORNAR-REAL.md` (paso al entorno real), `PLANO.md` (plan), `ANALISE.md` (análisis de la solicitud original), `DECISOES.md`, `SEGURANCA.md`, `FALHAS.md`,
`CHANGELOG.md`, `VALIDAR-COM-CHAVES.md`, `CONTINUAR.md` (para retomar el trabajo), `simulador/contrato/` (contrato de las API).
